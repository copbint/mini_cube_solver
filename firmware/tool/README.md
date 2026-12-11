# Windows 10 1803 及以上（64 位）离线编译与烧录

仅支持新版引导程序的经典 Arduino Nano（ATmega328P，115200）。连接 USB，关闭占用串口的程序，双击上级目录的 upload.bat，输入串口号（例如 COM5）并回车。直接回车取消。

首次运行使用系统 tar.exe 将 avr.zip 解压到 tool/data。包内含 Arduino AVR Boards 1.8.8、AVRDUDE 8.0.0-arduino1、CLI 内置工具和本地索引。无需联网安装。若系统未识别串口，需另行安装对应 USB 串口驱动。

修改源码后，双击上级目录的 compile.bat。首次编译会从本目录解压 AVR-GCC 7.3.0 和 Servo 1.3.0。编译无需连接开发板，成功后会用 build 目录生成的普通 HEX 覆盖 mini_cube_solver_nano/mini_cube_solver_nano.ino.hex。upload.bat 直接烧录此文件，不会自动编译。

Arduino CLI 1.6.0 许可证见 LICENSE.txt。[对应版本源码](https://github.com/arduino/arduino-cli/tree/v1.6.0)
