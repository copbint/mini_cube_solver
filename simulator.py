"""运行 src 模拟还原演示。"""
import argparse

from src.window import run_window


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="魔方还原模拟器，启动后自动放入打乱的魔方")
    parser.add_argument("--seed", type=int, help="随机种子")
    args = parser.parse_args(argv)
    run_window(seed=args.seed)


if __name__ == "__main__":
    main()
