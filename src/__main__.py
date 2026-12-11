"""运行连接 Arduino 和摄像头的 src 真机。"""
import argparse

from src.window import run_window


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m src", description="src 真机演示")
    # None 留给模拟器，空字符串表示真机自动探测。
    parser.add_argument("--port", default="", help="Arduino 串口，如 COM5；缺省自动探测")
    args = parser.parse_args(argv)
    run_window(port=args.port)


if __name__ == "__main__":
    main()
