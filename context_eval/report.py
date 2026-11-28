"""Summarize a supervised context experiment on its original, paired plan.

Run `python -m context_eval.report RUN_DIRECTORY` to regenerate all reports.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from .report_views import accuracy_chart, comparison_chart, markdown_report
from .suite import build_prompt, parse_answer


def _unique_ids(values, field):
    if (not isinstance(values, list) or not values
            or not all(isinstance(key, str) and key for key in values)
            or len(values) != len(set(values))):
        raise ValueError(f"{field} 必须是非空、无重复的标识列表")
    return values


def _usage_summary(rows, planned, field):
    amounts = []
    for row in rows:
        amount = row.get(field)
        if field == "totalTokens" and amount is None:
            prompt, completion = row.get("promptTokens"), row.get("completionTokens")
            if prompt is not None and completion is not None:
                amount = prompt + completion
        if amount is not None:
            if type(amount) is not int or amount < 0:
                raise ValueError(f"{field} 必须是非负整数或 null")
            amounts.append(amount)
    known = len(amounts)
    known_sum = sum(amounts) if known else None
    lower = known_sum / planned if known_sum is not None else None
    return {"knownRecords": known, "unknownRecords": planned - known,
            "knownSum": known_sum, "knownPerPlanned": lower,
            "meanPerPlanned": lower if known == planned else None}


def _variant_summary(variant, rows, repeats, n_cases):
    planned = n_cases * repeats
    outcomes = Counter(row["status"] for row in rows)
    attempts = Counter(row["repeat"] for row in rows)
    by_repeat = Counter(row["repeat"] for row in rows if row["correct"])
    repeat_scores = [{"repeat": i, "planned": n_cases, "recorded": attempts[i],
                      "correct": by_repeat[i], "accuracy": by_repeat[i] / n_cases}
                     for i in range(repeats)]
    correct = sum(by_repeat.values())
    lengths = [len(row["prompt"]) for row in rows if isinstance(row.get("prompt"), str)]
    return {
        "id": variant["id"], "title": variant.get("title", variant["id"]),
        "planned": planned, "recorded": len(rows), "missing": planned - len(rows),
        "valid": outcomes["valid"], "invalid": outcomes["invalid"], "errors": outcomes["error"],
        "correct": correct, "accuracy": correct / planned, "repeatAccuracy": repeat_scores,
        "usage": {key: _usage_summary(rows, planned, field)
                  for key, field in (("input", "promptTokens"), ("output", "completionTokens"), ("total", "totalTokens"))},
        "meanPromptChars": sum(lengths) / len(lengths) if lengths else None,
    }


def _comparison(left, right, case_ids, repeats, samples):
    counts = Counter()
    changes = []
    for case in case_ids:
        for repeat in range(repeats):
            a = samples.get((left["id"], case, repeat))
            b = samples.get((right["id"], case, repeat))
            if a is None or b is None or a["status"] != "valid" or b["status"] != "valid":
                counts["unscored"] += 1
                continue
            if a["correct"] == b["correct"]:
                counts["bothCorrect" if b["correct"] else "bothWrong"] += 1
                continue
            direction = "wrongToRight" if b["correct"] else "rightToWrong"
            counts[direction] += 1
            changes.append({"caseId": case, "repeat": repeat, "direction": direction,
                            "fromAnswer": a["answer"], "toAnswer": b["answer"]})
    previous = left["usage"]["total"]["meanPerPlanned"]
    current = right["usage"]["total"]["meanPerPlanned"]
    return {
        "from": left["id"], "to": right["id"], "planned": left["planned"],
        **{k: counts[k] for k in ("bothCorrect", "bothWrong", "wrongToRight", "rightToWrong", "unscored")},
        "accuracyDeltaPp": (right["accuracy"] - left["accuracy"]) * 100,
        "totalTokensChangePct": (current / previous - 1) * 100 if previous and current is not None else None,
        "changes": changes,
    }


def build_report(manifest, suite, rows):
    """Aggregate one planned grid. Incomplete / invalid pairs never become wrong-to-right flips."""
    case_ids = _unique_ids(manifest["caseIds"], "caseIds")
    variant_ids = _unique_ids(manifest["variants"], "variants")
    repeats = manifest["repeats"]
    if type(repeats) is not int or repeats < 1:
        raise ValueError("repeats 必须是正整数")
    if manifest["suiteId"] != suite["id"]:
        raise ValueError("运行与题库标识不一致")
    if manifest.get("suiteHash"):
        snapshot = json.dumps(suite, ensure_ascii=False, sort_keys=True, allow_nan=False)
        if sha256(snapshot.encode("utf-8")).hexdigest() != manifest["suiteHash"]:
            raise ValueError("题库快照与运行清单的 SHA-256 不一致")
    planned = len(case_ids) * len(variant_ids) * repeats
    if manifest["planned"] != planned:
        raise ValueError("manifest 中的计划数与题目、方案和重复数不符")
    definitions = {v["id"]: v for v in suite["variants"]}
    cases = {c["id"]: c for c in suite["cases"]}
    case_set = set(case_ids)
    if not case_set <= cases.keys() or not set(variant_ids) <= definitions.keys():
        raise ValueError("计划中有未知题目或方案")
    selected = set(variant_ids)
    grouped = defaultdict(list)
    indexed = {}
    for row in rows:
        variant, case, repeat = row["variantId"], row["caseId"], row["repeat"]
        key = (variant, case, repeat)
        if variant not in selected or case not in case_set or type(repeat) is not int or not 0 <= repeat < repeats:
            raise ValueError(f"记录不在计划内：{key}")
        if key in indexed:
            raise ValueError(f"同题、同方案、同次重复存在两条记录：{key}")
        if row["mode"] != manifest["mode"]:
            raise ValueError("记录与实验运行模式不一致")
        if row["status"] not in ("valid", "invalid", "error") or type(row["correct"]) is not bool:
            raise ValueError(f"计分状态不合法：{key}")
        if row["status"] != "valid" and row["correct"]:
            raise ValueError(f"无效回答不能标记为正确：{key}")
        if manifest.get("promptProtocol") == "context-eval/1":
            frozen_case = cases[case]
            prompt = build_prompt(suite, frozen_case, definitions[variant])
            if row["prompt"] != prompt or row["promptHash"] != sha256(prompt.encode("utf-8")).hexdigest():
                raise ValueError(f"实际输入与题库快照不符：{key}")
            answer = parse_answer(row["raw"], suite["choices"])
            accepted = frozen_case.get("accepted", [frozen_case["expected"]])
            status = "error" if row.get("errorType") else ("invalid" if answer is None else "valid")
            if (row["status"] != status or row["answer"] != answer
                    or row["correct"] != (status == "valid" and answer in accepted)
                    or row["expected"] != frozen_case["expected"]):
                raise ValueError(f"成绩与原始回答及题库标注不符：{key}")
        indexed[key] = row
        grouped[variant].append(row)
    variants = [_variant_summary(definitions[key], grouped[key], repeats, len(case_ids)) for key in variant_ids]
    return {
        "schemaVersion": 1, "suiteId": suite["id"], "title": suite.get("title", suite["id"]),
        "mode": manifest["mode"], "model": manifest.get("model"), "repeats": repeats,
        "planned": planned, "recorded": len(indexed), "caseCount": len(case_ids),
        "baseVariant": variant_ids[0], "variants": variants,
        "comparisons": [_comparison(left, right, case_ids, repeats, indexed)
                        for left, right in combinations(variants, 2)],
    }


def _write_text(path, content):
    # The browser may download a report while the same directory is being summarized.
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(content)
        except BaseException:
            handle.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def write_report(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    suite = json.loads((directory / "suite.json").read_text(encoding="utf-8"))
    records = directory / "records.jsonl"
    with records.open(encoding="utf-8") as stream:
        report = build_report(manifest, suite, (json.loads(line) for line in stream if line.strip()))
    outputs = {
        "report.json": json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        "accuracy-tokens.svg": accuracy_chart(report),
        "paired-changes.svg": comparison_chart(report),
        "report.md": markdown_report(report),
    }
    for name, content in outputs.items():
        _write_text(directory / name, content)
    return report


def main():
    parser = argparse.ArgumentParser(description="按计划分母复算准确率、配对变化及 token，并导出图表")
    parser.add_argument("directory", type=Path, help="包含 manifest.json、suite.json 和 records.jsonl 的实验目录")
    report = write_report(parser.parse_args().directory)
    print(f"{report['suiteId']} · {report['mode']} · {report['recorded']}/{report['planned']}")


if __name__ == "__main__":
    main()
