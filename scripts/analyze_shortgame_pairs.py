"""Offline paired analysis of complete seed-<number>.json short-game exports."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.shortgame_experiment import TERMINAL, replay, summarize

SEATS = ("P1", "P2", "P3", "P4")
STRATEGIES = ("state", "history")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def action_key(action):
    return {"play": sorted(action["play"])} if "play" in action else action


def observation(row):
    view = json.loads(row["prompt"].rsplit("\n", 1)[1])
    view.pop("public_history", None)
    return view


def outcome(run):
    if run["report"]["status"] != "SUCCEEDED":
        return "execution_failure"
    return run["steps"][-1]["reason"]


def pair_result(state, history):
    runs = {"state": state, "history": history}
    result = {
        "seed": state["config"]["seed"], "seat": state["config"]["seat"],
        "runIds": {k: r["runId"] for k, r in runs.items()},
        "outcomes": {k: outcome(r) for k, r in runs.items()},
        "bothReservedSecond": all(r["report"]["callCount"] >= 2 for r in runs.values()),
        "bothCommittedSecond": all(len(r["steps"]) >= 2 for r in runs.values()),
        "firstDifference": None,
    }
    for left, right in zip(state["steps"], history["steps"]):
        view = observation(left)
        require(view == observation(right), f"{result['runIds']}: observations differ before first action difference")
        if action_key(left["action"]) != action_key(right["action"]):
            result.update(comparison="different", firstDifference={
                "step": left["step"], "phase": view["phase"],
                "state": left["action"], "history": right["action"],
            })
            break
    else:
        if "execution_failure" in result["outcomes"].values():
            result["comparison"] = "unresolved"
        else:
            require(len(state["steps"]) == len(history["steps"]) and outcome(state) == outcome(history),
                    f"{result['runIds']}: identical actions led to inconsistent trajectories")
            result["comparison"] = "identical"
    return result


def token_counts(run):
    # With maxAttempts=1 every finished error is the final case result.
    rows = run["steps"] + [r for r in run.get("caseResults", []) if r["outcome"] == "ERROR"]
    return tuple(sum(row.get(key) or 0 for row in rows) for key in ("promptTokens", "completionTokens"))


def validate_run(run):
    cfg, report, rid = run["config"], run["report"], run["runId"]
    require(cfg["suiteVersion"] == "shortgame-v1" and cfg["maxAttempts"] == 1
            and cfg["maxCalls"] == cfg["stepLimit"], f"{rid}: unsupported suite or budget")
    require(report["runId"] == rid and report["mode"] == cfg["mode"]
            and report["suiteVersion"] == cfg["suiteVersion"] and report["status"] in TERMINAL,
            f"{rid}: report identity or status mismatch")
    replay(run)
    errors = Counter(r["errorType"] for r in run.get("caseResults", []) if r["outcome"] == "ERROR")
    require(dict(errors) == report["errorCounts"], f"{rid}: failed attempts missing from case results")
    require(report["callCount"] == len(run["steps"]) + sum(errors.values()) + report["unfinishedAttempts"]
            and 0 <= report["unfinishedAttempts"] <= report["callCount"] <= cfg["maxCalls"],
            f"{rid}: reserved attempts do not reconcile")
    require(sum(token_counts(run)) == report["totalTokens"], f"{rid}: returned token counts disagree")


def read_exports(directory, seeds=None):
    files = []
    for path in directory.glob("seed-*.json"):
        match = re.fullmatch(r"seed-([0-9]+)\.json", path.name)
        require(match, f"invalid seed filename: {path.name}")
        files.append((int(match[1]), path))
    require(files, f"{directory}: no seed exports")
    require(len(set(seed for seed, _ in files)) == len(files), "duplicate numerical seed")
    if seeds is not None:
        require(len(set(seeds)) == len(seeds), "duplicate selected seed")
        files = [(seed, path) for seed, path in files if seed in seeds]
        require(len(files) == len(seeds), "missing selected seed export")
    runs, sources, run_ids = [], [], set()
    shared = None
    for seed, path in sorted(files):
        # Match the LF-normalized bytes published by Git on every platform.
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        data = json.loads(raw)
        require(not sources or data["experiment"] == sources[0]["experiment"], f"{path.name}: different experiment")
        group = data["runs"]
        require(data["suiteVersion"] == "shortgame-v1" and data["plannedRuns"] == len(group) == 8,
                f"{path.name}: each seed must contain eight runs")
        keys = {(r["config"]["seed"], r["config"]["seat"], r["config"]["strategy"]) for r in group}
        require(keys == {(seed, seat, strategy) for seat in SEATS for strategy in STRATEGIES},
                f"{path.name}: incomplete or duplicate pairs")
        for run in group:
            require(run["runId"] not in run_ids, f"{path.name}: duplicate run ID")
            run_ids.add(run["runId"])
            base = {k: v for k, v in run["config"].items() if k not in ("seed", "seat", "strategy")}
            if shared is None:
                shared = base
            require(shared == base, f"{path.name}: inconsistent model or experiment settings")
            validate_run(run)
        require(summarize(group) == data["summary"], f"{path.name}: stored summary differs from runs")
        sources.append({"seed": seed, "file": path.name, "experiment": data["experiment"],
                        "sha256": hashlib.sha256(raw).hexdigest()})
        runs.extend(group)
    return shared, runs, sources


def analyze(directory, seeds=None):
    config, runs, sources = read_exports(directory, seeds)
    groups = summarize(runs)
    for strategy, group in groups.items():
        arm = [r for r in runs if r["config"]["strategy"] == strategy]
        outcomes = Counter(outcome(r) for r in arm)
        inputs, outputs = zip(*(token_counts(r) for r in arm))
        group.update(
            outcomes={k: outcomes[k] for k in ("step_limit", "winner", "eliminated", "execution_failure")},
            reservedSecond=sum(r["report"]["callCount"] >= 2 for r in arm),
            committedSecond=sum(len(r["steps"]) >= 2 for r in arm),
            promptTokens=sum(inputs), completionTokens=sum(outputs),
            tokensPerScheduledGame=(sum(inputs) + sum(outputs)) / len(arm),
        )
    by_key = {(r["config"]["seed"], r["config"]["seat"], r["config"]["strategy"]): r for r in runs}
    pairs = [pair_result(by_key[seed, seat, "state"], by_key[seed, seat, "history"])
             for seed in sorted({key[0] for key in by_key}) for seat in SEATS]
    comparisons = Counter(p["comparison"] for p in pairs)
    by_step = Counter(p["firstDifference"]["step"] for p in pairs if p["firstDifference"])
    by_phase = Counter(p["firstDifference"]["phase"] for p in pairs if p["firstDifference"])
    paired_survival = Counter()
    for pair in pairs:
        outcomes = pair["outcomes"]
        if "execution_failure" in outcomes.values():
            paired_survival["unresolved"] += 1
            continue
        survivors = tuple(k for k in STRATEGIES if outcomes[k] in ("winner", "step_limit"))
        bucket = {(): "neither", ("state",): "state", ("history",): "history", STRATEGIES: "both"}[survivors]
        paired_survival[bucket] += 1
    return {
        "config": config, "sources": sources, "strategies": groups, "pairs": pairs,
        "pairCounts": {"total": len(pairs), **{k: comparisons[k] for k in ("different", "identical", "unresolved")},
                       "bothReservedSecond": sum(p["bothReservedSecond"] for p in pairs),
                       "bothCommittedSecond": sum(p["bothCommittedSecond"] for p in pairs),
                       "firstDifferenceSteps": dict(sorted(by_step.items())),
                       "firstDifferencePhases": dict(sorted(by_phase.items())),
                       "windowSurvivors": {k: paired_survival[k] for k in ("both", "state", "history", "neither", "unresolved")}},
        "failures": [{"runId": r["runId"], "seed": r["config"]["seed"], "seat": r["config"]["seat"],
                      "strategy": r["config"]["strategy"], "status": r["report"]["status"],
                      "lastError": r["report"]["lastError"]} for r in runs if outcome(r) == "execution_failure"],
    }


def action_label(action):
    if "challenge" in action:
        return "质疑" if action["challenge"] else "不质疑"
    return "出 " + "、".join(sorted(action["play"]))


def render(report, input_dir, report_file):
    cfg, counts, arms = report["config"], report["pairCounts"], report["strategies"]
    total = counts["total"]
    limit = cfg["stepLimit"]
    st, hi = arms["state"], arms["history"]
    total_calls = st["reservedCalls"] + hi["reservedCalls"]
    unknown = st["unknownAttempts"] + hi["unknownAttempts"]
    total_tokens = sum(a["promptTokens"] + a["completionTokens"] for a in arms.values())
    step_counts = counts["firstDifferenceSteps"]
    step_histogram = "，".join(f"第 {step} 步 {step_counts.get(step, 0)} 对" for step in range(1, limit + 1))
    phases = counts["firstDifferencePhases"]
    lines = [
        "# 公开历史对短局决策的影响", "",
        f"模型 `{cfg['model']}`（`{cfg['mode']}`），温度 {cfg['temperature']}。"
        f"{len(report['sources'])} 个种子，每个种子轮换四个受测座位，共 {total} 对、{total * 2} 局。"
        f"每局上限 {limit} 步，每步最多一次请求。其余三席使用固定机器人策略。", "",
        f"在共享局面上，**{counts['different']}/{total} 对**至少一次给出不同合法动作，"
        f"{counts['identical']} 对走完整段观察轨迹且动作一致，{counts['unresolved']} 对因执行失败未判定。"
        f"双方均预留第 2 次调用的有 {counts['bothReservedSecond']} 对，"
        f"双方均提交第 2 个合法动作的有 {counts['bothCommittedSecond']} 对。", "",
        f"首次分歧出现在{step_histogram}。其中 {phases.get('challenge', 0)} 对在是否质疑时分歧，"
        f"{phases.get('play', 0)} 对在出牌时分歧。", "",
        f"共预留 **{total_calls}/{total * 2 * cfg['maxCalls']} 次**，"
        f"其中 {unknown} 次结果未知。已回传用量合计 {total_tokens:,} tokens。", "",
        "| 指标 | 仅当前局面 state | 增加公开历史 history |", "|---|---:|---:|",
    ]
    def row(label, a, b):
        lines.append(f"| {label} | {a} | {b} |")

    for title, key in (("计划局数", "scheduled"), ("预留第 2 次调用的局数", "reservedSecond"),
                       ("提交第 2 个合法动作的局数", "committedSecond"), ("提交的合法动作", "committedActions")):
        row(title, st[key], hi[key])
    for title, key in ((f"达到 {limit} 步仍存活（截断）", "step_limit"), ("胜出", "winner"),
                       ("被淘汰", "eliminated"), ("执行失败或取消", "execution_failure")):
        row(title, st["outcomes"][key], hi["outcomes"][key])
    row("观察窗存活（截断或胜出）", sum(st["outcomes"][k] for k in ("winner", "step_limit")),
        sum(hi["outcomes"][k] for k in ("winner", "step_limit")))
    for title, key in (("预留调用", "reservedCalls"), ("未知尝试", "unknownAttempts"),
                       ("输入 tokens", "promptTokens"), ("输出 tokens", "completionTokens")):
        row(title, f"{st[key]:,}", f"{hi[key]:,}")
    for title, key in (("每计划局平均预留调用", "callsPerScheduledGame"), ("每计划局平均 tokens", "tokensPerScheduledGame")):
        row(title, f"{st[key]:,.2f}", f"{hi[key]:,.2f}")
    for error in sorted(set(st["errorCounts"]) | set(hi["errorCounts"])):
        row(f"调用错误 `{error}`", st["errorCounts"].get(error, 0), hi["errorCounts"].get(error, 0))
    survival = counts["windowSurvivors"]
    lines += ["", f"配对看观察窗存活，双方都存活 {survival['both']} 对，仅 state 存活 {survival['state']} 对，"
              f"仅 history 存活 {survival['history']} 对，双方都淘汰 {survival['neither']} 对，"
              f"因执行失败结局不全 {survival['unresolved']} 对。"]
    lines += ["", "## 逐对复核", "", "同种子、同座位，从第一步起对齐。每次比较前验证两边去掉公开历史后的可见局面一致。"
              "暗出的牌按牌面和张数比较。出现首个分歧后，两条轨迹可能进入不同局面，后续动作不参与同局面比较。", "",
              "| 种子 | 座位 | 首个分歧步 | state 动作 | history 动作 | state 结局 | history 结局 |",
              "|---:|---|---|---|---|---|---|"]
    labels = {"step_limit": "存活截断", "winner": "胜出", "eliminated": "淘汰", "execution_failure": "执行失败"}
    for pair in report["pairs"]:
        diff = pair["firstDifference"]
        step = diff["step"] if diff else ("全程一致" if pair["comparison"] == "identical" else "失败前未见分歧")
        left, right = (action_label(diff[k]) if diff else "—" for k in STRATEGIES)
        ends = pair["outcomes"]
        lines.append(f"| {pair['seed']} | {pair['seat']} | {step} | {left} | {right} | "
                     f"{labels[ends['state']]} | {labels[ends['history']]} |")
    lines += ["", "## 适用范围与原始记录", "",
              "同一发牌种子下的四个座位共享随机条件，每个配置仅运行一次。动作分歧只能描述当前模型和这些牌局的行为，"
              "单次模型输出可能有波动。达到步数上限时仍存活的牌局尚未分出胜负。", "",
              "输入和输出 token 仅计供应商已回传的 usage，每局均值含执行失败和提前终止的局。"
              "实际费用还取决于模型单价和缓存计费。原始文件含提示词、动作与运行编号，SHA-256 可逐文件复核。", ""]
    def link(filename):
        source = (input_dir / filename).resolve()
        try:
            rel = Path(os.path.relpath(source, report_file.parent)).as_posix()
        except ValueError:  # Windows paths on separate drives
            rel = source.as_posix()
        return f"<{rel}>"

    study_files = (("运行方案", "protocol.json"), ("先导扩样判定", "pilot-gate.json"))
    study_links = [f"[{label}]({link(filename)})" for label, filename in study_files if (input_dir / filename).is_file()]
    if study_links:
        lines += [" · ".join(study_links), ""]
    for src in report["sources"]:
        lines.append(f"- [{src['file']}]({link(src['file'])}) · `{src['sha256']}`")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing complete seed-<number>.json exports")
    parser.add_argument("--seeds", nargs="+", type=int, help="require and analyze just these seed numbers")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--summary", "--json", type=Path)
    args = parser.parse_args()
    md = args.report or args.directory / "paired-report.md"
    summary = args.summary or args.directory / "paired-summary.json"
    inputs = {p.resolve() for p in args.directory.glob("*.json") if p.name.startswith("seed-") or p.name == "protocol.json"}
    require(md.resolve() != summary.resolve() and not ({md.resolve(), summary.resolve()} & inputs),
            "report and summary need distinct paths outside the raw inputs")
    result = analyze(args.directory, args.seeds)
    for path, content in ((md, render(result, args.directory, md)),
                          (summary, json.dumps(result, ensure_ascii=False, indent=2) + "\n")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    print(json.dumps(result["pairCounts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
