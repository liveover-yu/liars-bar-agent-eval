"""CLI for portable labelled case banks and controlled comparisons."""
import argparse
import json
import sys
from pathlib import Path

from . import import_cases_csv, load_suite_json, plan_experiment, run_experiment


def main(argv=None):
    parser = argparse.ArgumentParser(description="在同一批标注题上比较不同上下文的准确率与 token 消耗。")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("plan", "run"):
        part = commands.add_parser(command, help="查看计划" if command == "plan" else "执行完整实验")
        part.add_argument("suite", type=Path, help="JSON 题库路径")
        part.add_argument("--mode", choices=("mock", "llm"), default="mock")
        part.add_argument("--repeats", type=int, default=3)
        part.add_argument("--variants", nargs="+", help="依次指定版本；首项作为对照")
        part.add_argument("--model", default="deepseek-chat")
        part.add_argument("--seed", type=int, default=42)
        part.add_argument("--temperature", type=float, default=0.0)
        part.add_argument("--max-output-tokens", type=int, default=128)
        part.add_argument("--thinking", choices=("enabled", "disabled"), help="供应商支持时显式配置思考模式")
        if command == "run":
            part.add_argument("--out", type=Path, required=True, help="新建输出目录")
            part.add_argument("--max-calls", type=int, help="真实模式必须显式设置，并能容纳完整计划")
            part.add_argument("--workers", type=int, default=1)
            part.add_argument("--timeout", type=float, default=45.0)
    importer = commands.add_parser("import-csv", help="用 CSV 业务记录替换模板题库中的案例")
    importer.add_argument("suite", type=Path, help="JSON 题库模板")
    importer.add_argument("csv", type=Path)
    importer.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        suite = load_suite_json(args.suite.read_text(encoding="utf-8-sig"))
        if args.command == "import-csv":
            imported = import_cases_csv(suite, args.csv.read_text(encoding="utf-8-sig"))
            with args.out.open("x", encoding="utf-8") as stream:
                json.dump(imported, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            print(f"已导入 {len(imported['cases'])} 个案例")
            return 0
        options = {k: getattr(args, k) for k in
                   ("repeats", "variants", "mode", "model", "seed", "temperature", "max_output_tokens", "thinking")}
        if args.command == "plan":
            manifest = plan_experiment(suite, **options)
        else:
            manifest = run_experiment(suite, args.out, **options, max_calls=args.max_calls,
                                      workers=args.workers, timeout=args.timeout)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 1 if manifest.get("state") in ("stopped", "interrupted") else 0
    except (OSError, ValueError) as exc:
        parser.exit(2, f"错误：{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
