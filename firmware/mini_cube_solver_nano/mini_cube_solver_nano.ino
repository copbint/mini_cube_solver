/*
 * mini_cube_solver Nano 舵机控制固件
 * 项目：魔方自动还原（笔记本 + Arduino Nano）
 *
 * 硬件接线（见 docs/项目方案.md 第 3.1 节）：
 *   D9  -> 底部舵机信号（托盘转动），电源来自 5V5A 舵机电源板
 *   D10 -> 顶部舵机信号（翻转盖），  电源来自 5V5A 舵机电源板
 *   GND -> 电源板 G（共地，必须接）
 *   注意：不要把电源板 5V 接到 Nano 的 5V 引脚；舵机电源不能取自 Nano。
 *
 * 舵机：DS3225MG，270°，脉宽 500~2500 µs。
 *
 * 串口协议：115200 8N1，文本行命令（\n 结尾），JSON 行应答。
 *
 * 电脑 -> Nano 命令：
 *   SETID 0..254          保存机器人编号，0 清除编号
 *   PING                  应答 pong（用于测延迟）
 *   VER                   应答固件版本
 *   STATUS                立即输出一条 status
 *   STREAM 1 / STREAM 0   开/关 100ms 周期 status 流（默认开）
 *   MOV <b|t> <角度> [速度]   平滑移动到 0~270 度，速度单位 °/s（可选，默认 120）
 *   STOP [b|t]            立即停（目标=当前）；不带参数则两个都停
 *   ATTACH <b|t|all> [角度b] [角度t]   指定上电角度，首次未指定时默认 135°
 *   DETACH <b|t|all>      断信号（舵机失去力矩，可手掰）
 *
 * Nano -> 电脑 事件（均为单行 JSON，"t" 为类型）：
 *   {"t":"pong","fw":"...","up":<毫秒>,"id":<编号>}
 *   {"t":"ver","fw":"..."}
 *   {"t":"status","fw":"...","up":<毫秒>,"hz":<循环频率>,
 *    "s":{"b":{"att":0|1,"pos":<度>,"tgt":<度>,"spd":<°/s>,"us":<脉宽>,"mov":0|1},
 *         "t":{...}}}
 *   {"t":"done","s":"b|t","pos":<度>}       到位事件
 *   {"t":"err","msg":"..."}                 命令错误
 */
#include <Servo.h>
#include <EEPROM.h>

#define FW_VERSION "0.2.0"

// EEPROM[0] 标记本项目，EEPROM[1] 保存编号。0 表示使用默认配置。
static const uint8_t ID_MARK = 0xA5;

static const uint8_t  PIN_BOTTOM = 9;    // 底部舵机（托盘）
static const uint8_t  PIN_TOP    = 10;   // 顶部舵机（翻转盖）

static const uint16_t MIN_US = 500;      // DS3225MG 0°
static const uint16_t MAX_US = 2500;     // DS3225MG 270°
static const float    RANGE_DEG = 270.0;
static const float    DEFAULT_SPEED = 120.0;  // °/s
static const float    ATTACH_ANGLE = 135.0;   // 初始角度（中位）
static const float    ATTACH_SLACK_TOP = 2.0;  // 顶轴上电软起动余量（度，朝闭合侧=盖子沉降方向）：
                                               // 先输出 resting 估计角再慢速爬回目标，消除上电那一下全速补位的抖动。
                                               // 实测无沉降（硬限位托住）反而看到盖子下探时，改成 0 关闭软起动
static const uint32_t ATTACH_RAMP_MS = 400;   // 上电软起动爬回时长

static const uint32_t STATUS_INTERVAL_MS = 100;

struct Axis {
  Servo servo;
  uint8_t pin;
  char id;
  bool attached;
  bool moving;
  float pos;    // 当前角度
  float tgt;    // 目标角度
  float speed;  // °/s
  uint32_t attachAtMs;  // 本次 ATTACH 时刻，0=不在软起动窗口
};

static Axis ax[2];

static bool streamOn = true;
static uint32_t lastStatusMs = 0;
static uint32_t lastMoveMs = 0;
static uint32_t hzWindowStart = 0;
static uint32_t hzWindowCount = 0;
static uint16_t loopHz = 0;
static String inputLine;

// ---------- 工具 ----------

static uint16_t angleToUs(float deg) {
  if (deg < 0) deg = 0;
  if (deg > RANGE_DEG) deg = RANGE_DEG;
  return (uint16_t)(MIN_US + deg * (float)(MAX_US - MIN_US) / RANGE_DEG + 0.5f);
}

static void writeAxis(uint8_t i) {
  if (ax[i].attached) ax[i].servo.writeMicroseconds(angleToUs(ax[i].pos));
}

static Axis* findById(char c) {
  for (uint8_t i = 0; i < 2; i++) if (ax[i].id == c) return &ax[i];
  return NULL;
}

static void emitErr(const char* msg) {
  Serial.print(F("{\"t\":\"err\",\"msg\":\""));
  Serial.print(msg);
  Serial.println(F("\"}"));
}

static void emitStatus() {
  // AVR snprintf 不支持 %f，所有浮点先用 dtostrf 转成字符串
  char posB[8], tgtB[8], spdB[8], posT[8], tgtT[8], spdT[8];
  dtostrf(ax[0].pos, 5, 1, posB);
  dtostrf(ax[0].tgt, 5, 1, tgtB);
  dtostrf(ax[0].speed, 3, 0, spdB);
  dtostrf(ax[1].pos, 5, 1, posT);
  dtostrf(ax[1].tgt, 5, 1, tgtT);
  dtostrf(ax[1].speed, 3, 0, spdT);
  char buf[384];
  snprintf_P(buf, sizeof(buf),
    PSTR("{\"t\":\"status\",\"fw\":\"%s\",\"up\":%lu,\"hz\":%u,"
         "\"s\":{\"b\":{\"att\":%d,\"pos\":%s,\"tgt\":%s,\"spd\":%s,\"us\":%u,\"mov\":%d},"
         "\"t\":{\"att\":%d,\"pos\":%s,\"tgt\":%s,\"spd\":%s,\"us\":%u,\"mov\":%d}}}"),
    FW_VERSION, (unsigned long)millis(), (unsigned)loopHz,
    ax[0].attached ? 1 : 0, posB, tgtB, spdB, angleToUs(ax[0].pos), ax[0].moving ? 1 : 0,
    ax[1].attached ? 1 : 0, posT, tgtT, spdT, angleToUs(ax[1].pos), ax[1].moving ? 1 : 0);
  Serial.println(buf);
}

static void emitDone(Axis& a) {
  char posB[8];
  dtostrf(a.pos, 5, 1, posB);  // AVR snprintf 不支持 %f，先转字符串
  char buf[64];
  snprintf_P(buf, sizeof(buf), PSTR("{\"t\":\"done\",\"s\":\"%c\",\"pos\":%s}"), a.id, posB);
  Serial.println(buf);
}

// ---------- 运动更新 ----------

static void updateAxes(uint32_t now) {
  uint32_t elapsed = now - lastMoveMs;
  if (elapsed == 0) return;  // 同一毫秒内只更新一次，避免重复计时
  lastMoveMs = now;
  float dt = elapsed / 1000.0f;
  if (dt > 0.1f) dt = 0.001f;  // 长时间停顿保护
  for (uint8_t i = 0; i < 2; i++) {
    Axis& a = ax[i];
    if (!a.attached) { a.moving = false; continue; }
    // 上电软起动：从 resting 估计角（tgt+slack）慢速爬回 tgt，避免全速补位抖动
    if (a.attachAtMs) {
      uint32_t el = now - a.attachAtMs;
      if (el >= ATTACH_RAMP_MS) {
        a.attachAtMs = 0;
        a.pos = a.tgt;
        writeAxis(i);
      } else {
        float slack = (a.id == 't') ? ATTACH_SLACK_TOP : 0.0f;
        a.pos = a.tgt + slack * (1.0f - (float)el / (float)ATTACH_RAMP_MS);
        writeAxis(i);
        continue;
      }
    }
    float diff = a.tgt - a.pos;
    if (fabs(diff) < 0.05f) {
      if (a.moving) {
        a.pos = a.tgt;
        a.moving = false;
        writeAxis(i);
        emitDone(a);
      }
      continue;
    }
    float step = a.speed * dt;
    if (fabs(diff) <= step) a.pos = a.tgt;
    else a.pos += (diff > 0) ? step : -step;
    a.moving = true;
    writeAxis(i);
  }
}

// ---------- 命令处理 ----------

static void handleCommand(String line) {
  line.trim();
  if (line.length() == 0) return;

  // 拆成 token（最多 4 个）
  String tok[4];
  uint8_t n = 0;
  int start = 0;
  while (n < 4) {
    int sp = line.indexOf(' ', start);
    if (sp < 0) { tok[n++] = line.substring(start); break; }
    tok[n++] = line.substring(start, sp);
    start = sp + 1;
    while (start < (int)line.length() && line[start] == ' ') start++;
  }
  String verb = tok[0];
  verb.toUpperCase();

  if (verb == "PING") {
    unsigned int id = EEPROM.read(0) == ID_MARK ? EEPROM.read(1) : 0;
    char buf[72];
    snprintf_P(buf, sizeof(buf), PSTR("{\"t\":\"pong\",\"fw\":\"%s\",\"up\":%lu,\"id\":%u}"),
               FW_VERSION, (unsigned long)millis(), id);
    Serial.println(buf);
  }
  else if (verb == "SETID") {
    if (n != 2 || !tok[1].length() || tok[1].length() > 3 ||
        strspn(tok[1].c_str(), "0123456789") != tok[1].length() || tok[1].toInt() > 254) {
      emitErr("SETID: expected 0-254");
      return;
    }
    EEPROM.update(1, tok[1].toInt());
    EEPROM.update(0, ID_MARK);
  }
  else if (verb == "VER") {
    Serial.print(F("{\"t\":\"ver\",\"fw\":\""));
    Serial.print(FW_VERSION);
    Serial.println(F("\"}"));
  }
  else if (verb == "STATUS") {
    emitStatus();
  }
  else if (verb == "STREAM") {
    streamOn = (tok[1] == "1");
    emitStatus();
  }
  else if (verb == "MOV") {
    Axis* a = findById(tok[1].length() ? tok[1][0] : 0);
    if (!a) { emitErr("MOV: servo must be b or t"); return; }
    float angle = tok[2].toFloat();
    if (tok[2].length() == 0 || angle < 0 || angle > RANGE_DEG) {
      emitErr("MOV: angle out of range 0-270"); return;
    }
    if (tok[3].length()) {
      float spd = tok[3].toFloat();
      if (spd >= 1.0f && spd <= 720.0f) a->speed = spd;
    }
    a->tgt = angle;
    if (a->attachAtMs && fabs(a->tgt - angle) > 0.05f) a->attachAtMs = 0;  // 目标变了：结束软起动，从当前脉宽位置正常斜坡
    a->moving = true;
    if (!a->attached) emitErr("MOV: servo detached, ignored");
  }
  else if (verb == "STOP") {
    for (uint8_t i = 0; i < 2; i++) {
      if (tok[1].length() && tok[1][0] != ax[i].id) continue;
      ax[i].tgt = ax[i].pos;
      ax[i].moving = false;
      ax[i].attachAtMs = 0;
    }
    emitStatus();
  }
  else if (verb == "ATTACH" || verb == "DETACH") {
    bool attach = (verb == "ATTACH");
    for (uint8_t i = 0; i < 2; i++) {
      if (tok[1] != "all" && (tok[1].length() == 0 || tok[1][0] != ax[i].id)) continue;
      if (attach) {
        uint8_t argIdx = (tok[1] == "all") ? (uint8_t)(2 + i) : 2;
        if (tok[argIdx].length()) {
          float v = tok[argIdx].toFloat();
          if (v >= 0 && v <= RANGE_DEG) { ax[i].pos = ax[i].tgt = v; }
        }
        if (!ax[i].attached) {
          ax[i].servo.attach(ax[i].pin);
          ax[i].attached = true;
          ax[i].attachAtMs = millis();  // 进入软起动窗口
          // 第一帧脉冲就输出 resting 估计角（tgt+slack），舵机励磁时几乎不用补位
          ax[i].pos = ax[i].tgt + ((ax[i].id == 't') ? ATTACH_SLACK_TOP : 0.0f);
          writeAxis(i);
        }
      } else {
        if (ax[i].attached) {
          ax[i].servo.detach();
          ax[i].attached = false;
          ax[i].moving = false;
          ax[i].attachAtMs = 0;
        }
      }
    }
    emitStatus();
  }
  else {
    emitErr("unknown command");
  }
}

// ---------- setup / loop ----------

void setup() {
  Serial.begin(115200);

  ax[0].pin = PIN_BOTTOM; ax[0].id = 'b';
  ax[1].pin = PIN_TOP;    ax[1].id = 't';
  for (uint8_t i = 0; i < 2; i++) {
    ax[i].attached = false;
    ax[i].moving = false;
    ax[i].pos = ATTACH_ANGLE;
    ax[i].tgt = ATTACH_ANGLE;
    ax[i].speed = DEFAULT_SPEED;
    ax[i].attachAtMs = 0;
  }

  uint32_t now = millis();
  lastMoveMs = now;
  lastStatusMs = now;
  hzWindowStart = now;

  Serial.print(F("{\"t\":\"hello\",\"fw\":\""));
  Serial.print(FW_VERSION);
  Serial.println(F("\"}"));
  emitStatus();
}

void loop() {
  uint32_t now = millis();

  // 串口输入按行解析
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (inputLine.length()) handleCommand(inputLine);
      inputLine = "";
    } else if (inputLine.length() < 64) {
      inputLine += c;
    }
  }

  updateAxes(now);

  // 循环频率统计
  hzWindowCount++;
  if (now - hzWindowStart >= 1000) {
    loopHz = (uint16_t)(hzWindowCount * 1000UL / (now - hzWindowStart));
    hzWindowCount = 0;
    hzWindowStart = now;
  }

  if (streamOn && now - lastStatusMs >= STATUS_INTERVAL_MS) {
    lastStatusMs = now;
    emitStatus();
  }
}
