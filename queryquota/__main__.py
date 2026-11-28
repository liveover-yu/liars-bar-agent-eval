"""运行 python -m queryquota --help 查看命令。"""

import argparse
import json
from pathlib import Path

from .experiment import CALLS, check_environment, collect, verify


def main():
    parser = argparse.ArgumentParser(description="QueryQuota 第一场 · 客服查阅配额评测")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="离线核对评分器、数据分区与顺序隔离")
    run = commands.add_parser("run", help="在新目录采集完整单批，并生成报告")
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--mode", choices=("mock", "llm"), default="mock")
    run.add_argument("--model", default="deepseek-flash")
    run.add_argument("--max-calls", type=int, default=CALLS)
    run.add_argument("--workers", type=int, default=6)
    for name in ("verify", "report"):
        cmd = commands.add_parser(name, help="离线复核归档" if name == "verify" else "离线复核后重新生成图表")
        cmd.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "check":
        result = check_environment()
    else:
        folder = args.folder if args.command != "run" else collect(
            args.out, args.mode, args.model, args.max_calls, args.workers)
        result = verify(folder)
        if args.command != "verify":
            from .report import write_report
            write_report(folder)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
