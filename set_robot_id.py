"""查询或写入 Nano 的机器人编号。"""
import argparse
from contextlib import closing

from src.errors import RobotError
from src.link import SerialLink
from src.servo import LinkServo


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id", nargs="?", type=int, help="1～254 设置编号，0 清除，省略则只查询")
    parser.add_argument("--port", help="Arduino 串口，如 COM5，默认自动探测")
    args = parser.parse_args(argv)
    if args.id is not None and not 0 <= args.id <= 254:
        parser.error("编号范围为 0～254")

    try:
        with closing(SerialLink(args.port)) as link:
            link.open()
            servo = LinkServo(link)
            fw, current = servo.ping()
            if fw == "0.1.0":
                parser.error("旧固件不支持编号，请先更新固件")
            if args.id is not None:
                link.send(f"SETID {args.id}")
                _, current = servo.ping()
                if current != args.id:
                    parser.error("编号写入后读回不一致")
            filename = f"{current:03d}.yaml" if current else "config.yaml"
            print(f"编号 {current}，对应 configs/{filename}")
    except RobotError as err:
        parser.error(f"{err.title}。{err.hint}")
    except OSError as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
