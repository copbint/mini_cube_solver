"""运行连接 Arduino 和摄像头的魔方机器人。"""
import argparse

from src.window import run_window


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="魔方机器人真机演示")
    # None 留给模拟器，空字符串表示真机自动探测。
    parser.add_argument("--port", default="", help="Arduino 串口，如 COM5；缺省自动探测")
    parser.add_argument("--exposure", type=int, help="固定曝光，默认 -6，室外强光可试 -9")
    args = parser.parse_args(argv)
    run_window(port=args.port, exposure=args.exposure)


if __name__ == "__main__":
    main()
