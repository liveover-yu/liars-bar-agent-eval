"""第一场离线分配评测。每次处理一张逐单、双路径的执行结果表。"""

from __future__ import annotations

import json
from collections import Counter
from itertools import combinations
from math import comb
from pathlib import Path
from statistics import fmean
from xml.sax.saxutils import escape

from .allocation import RULE_VERSION, SIGNAL_WORDS, route_online, visible_signals


BATCH_SIZE = 20
REPEATS = range(1, 6)
PATHS = ("direct", "lookup")
PRIMARY_QUOTA = 6
SECONDARY_QUOTAS = (2, 10)
SCOPE = "单批探索性评测。在已记录的两条执行路径上比较相同查阅次数下的分配，五次采样描述本批执行波动。"
MISSED_REASONS = {
    "voluntarySkip": "有额度可查，策略选择直接办",
    "quotaExhausted": "轮到该单时额度已耗尽",
    "infeasible": "故事本身不可办",
    "executionFailure": "资料已足够，执行仍未正确办结",
}


def _index_records(stories, records):
    ids = {s["id"] for s in stories}
    families = {s["family_id"] for s in stories}
    if len(ids) != BATCH_SIZE or len(families) != BATCH_SIZE or len(stories) != BATCH_SIZE:
        raise ValueError("每批须有 20 个不同故事和 20 个不同故事家族")
    expected = {(sid, rep, path) for sid in ids for rep in REPEATS for path in PATHS}
    indexed = {}
    for line, row in enumerate(records, 1):
        key = row["storyId"], row["repeat"], row["path"]
        if type(row["repeat"]) is not int or key not in expected or key in indexed:
            raise ValueError(f"重复或非协议采样路径 {key}")
        score = row.get("score") or {}
        if row.get("status") not in {"valid", "invalid"}:
            raise ValueError(f"路径未得到可评分响应，无法计算完整批次 {key}")
        if (score.get("success") not in (0, 1) or score.get("severe_error") not in (0, 1)
                or score.get("success") != (score.get("outcome") == "correct")
                or (row["status"] == "invalid" and score.get("success"))):
            raise ValueError(f"评分不一致 {key}")
        indexed[key] = (row, line)
    missing = expected - indexed.keys()
    if missing:
        raise ValueError(f"缺少 {len(missing)} 条采样，首条 {min(missing)}")
    return indexed


def exact_distribution(direct_correct: int, gains: list[int], quota: int) -> Counter:
    """Uniform distribution conditional on this execution table, with integer masses."""
    if not 0 <= quota <= len(gains):
        raise ValueError("配额超出范围")
    return Counter(direct_correct + sum(subset) for subset in combinations(gains, quota))


def _direction(values):
    lo, hi = min(values), max(values)
    if lo < 0 < hi:
        return "五次采样方向不一致"
    if lo == hi == 0:
        return "五次采样均与随机均值持平"
    if lo == 0 or hi == 0:
        return "五次采样中有持平，其余高于随机均值" if hi > 0 else "五次采样中有持平，其余低于随机均值"
    return "五次采样均高于随机均值" if lo > 0 else "五次采样均低于随机均值"


def _mean(values):
    return round(fmean(values), 10)


def _coverage(stories):
    signals = [visible_signals(s["message"]) for s in stories]
    return {
        "stories": len(signals), "hits": sum(bool(found) for found in signals),
        "hitRate": fmean(bool(found) for found in signals) if signals else None,
        "bySignal": {name: sum(name in found for found in signals) for name in SIGNAL_WORDS},
    }


def _ways(n, k):
    return comb(n, k) if 0 <= k <= n else 0


def _classification(score, exhausted):
    if score["success"]:
        return "correct"
    if not score["feasible"]:
        return "infeasible"
    if score["path_feasible"]:
        return "executionFailure"
    return "quotaExhausted" if exhausted else "voluntarySkip"


def _outcome_summary(stories, decisions, pairs, quota):
    """Exact marginal expectations; exhaustion depends on earlier positions."""
    n = len(stories)
    total = comb(n, quota)
    rule, random = Counter(), Counter()
    for i, (decision, pair) in enumerate(zip(decisions, pairs)):
        direct, lookup = (r["score"] for r in pair)
        chosen = lookup if decision["selected"] else direct
        rule[_classification(chosen, decision["remainingBefore"] == 0)] += 1
        rule["severeError"] += chosen["severe_error"]
        rule["safeDefer"] += chosen["outcome"] == "safe_defer"
        # With all k positions in the prefix, direct handling is physically mandatory.
        p_exhausted = _ways(i, quota) / total
        p_lookup = quota / n
        for sc, weight, exhausted in ((lookup, p_lookup, False), (direct, p_exhausted, True),
                                      (direct, 1 - p_lookup - p_exhausted, False)):
            random[_classification(sc, exhausted)] += weight
            random["severeError"] += weight * sc["severe_error"]
            random["safeDefer"] += weight * (sc["outcome"] == "safe_defer")
    feasible = sum(s["feasible"] for s in stories)
    for result in (rule, random):
        for key in ("correct", "severeError", "safeDefer", *MISSED_REASONS):
            result[key] = round(result[key], 10)
        result["correctRate"] = result["correct"] / n
        result["severeErrorRate"] = result["severeError"] / n
        result["safeDeferRate"] = result["safeDefer"] / n
        result["feasibleMissRate"] = (feasible - result["correct"]) / feasible if feasible else None
    return {"rule": dict(rule), "random": dict(random), "feasibleCount": feasible}


def _quota_report(stories, indexed, quota):
    n = len(stories)
    decisions = route_online(stories, quota)
    by_story = [
        {**decision, "message": story["message"], "ambiguous": story["ambiguous"],
         "feasible": story["feasible"], "samples": []}
        for story, decision in zip(stories, decisions)
    ]
    repeat_results = []
    for rep in REPEATS:
        pairs, gains = [], []
        for story, decision in zip(stories, by_story):
            (direct, dl), (lookup, ll) = (indexed[story["id"], rep, path] for path in PATHS)
            gain = lookup["score"]["success"] - direct["score"]["success"]
            pairs.append((direct, lookup))
            gains.append(gain)
            decision["samples"].append({
                "repeat": rep, "directCorrect": direct["score"]["success"],
                "lookupCorrect": lookup["score"]["success"], "directLine": dl, "lookupLine": ll,
                "gain": gain, "contribution": round((int(decision["selected"]) - quota / n) * gain, 10),
            })
        direct_correct = sum(a["score"]["success"] for a, _ in pairs)
        rule_correct = direct_correct + sum(g for g, d in zip(gains, decisions) if d["selected"])
        histogram = exact_distribution(direct_correct, gains, quota)
        total = sum(histogram.values())
        random_mean = sum(v * cnt for v, cnt in histogram.items()) / total
        tie = histogram[rule_correct]
        lower = sum(cnt for v, cnt in histogram.items() if v < rule_correct)
        forced_gain = sum(g for g, d in zip(gains, decisions) if d["forced"])
        random_forced_gain = sum(
            g * _ways(i, quota - (n - i)) / total for i, g in enumerate(gains)
        )
        ambiguity_d = sum(s["samples"][-1]["contribution"] for s in by_story if s["ambiguous"])
        oracle_gain = sum(sorted(gains, reverse=True)[:quota])
        repeat_results.append({
            "repeat": rep, "directCorrect": direct_correct, "ruleCorrect": rule_correct,
            "randomMean": random_mean, "d": round(rule_correct - random_mean, 10),
            "midrank": (lower + tie / 2) / total, "tieFraction": tie / total,
            "histogram": [{"correct": v, "count": c} for v, c in sorted(histogram.items())],
            "oracleGain": oracle_gain, "oracleCorrect": direct_correct + oracle_gain,
            "ambiguityD": round(ambiguity_d, 10),
            "ruleForcedGain": forced_gain, "randomForcedGain": round(random_forced_gain, 10),
            "outcomes": _outcome_summary(stories, decisions, pairs, quota),
        })
    for story in by_story:
        story["meanGain"] = _mean(x["gain"] for x in story["samples"])
        story["contribution"] = _mean(x["contribution"] for x in story["samples"])
    ds = [r["d"] for r in repeat_results]
    ads = [r["ambiguityD"] for r in repeat_results]
    oracles = [r["oracleGain"] for r in repeat_results]
    forced = sum(d["forced"] for d in decisions)
    return {
        "batchSize": n, "quota": quota, "combinations": comb(n, quota),
        "ruleVersion": RULE_VERSION, "dValues": ds, "meanD": _mean(ds), "direction": _direction(ds),
        "rangeD": [min(ds), max(ds)],
        "signCounts": {"positive": sum(v > 0 for v in ds), "zero": ds.count(0), "negative": sum(v < 0 for v in ds)},
        "oracle": {"gains": oracles, "meanGain": _mean(oracles),
                   "correctCounts": [r["oracleCorrect"] for r in repeat_results]},
        "ambiguity": {"count": sum(s["ambiguous"] for s in stories), "dValues": ads, "meanD": _mean(ads),
                      "oppositeDirections": _mean(ds) * _mean(ads) < 0},
        "forced": {"ruleCount": forced, "ruleFractionOfLookups": forced / quota if quota else None,
                   "voluntarySelected": quota - forced,
                   "forcedWithoutSignal": sum(d["forced"] and not d["signal"] for d in decisions),
                   "signalAfterExhaustion": sum(bool(d["signal"]) and not d["remainingBefore"] for d in decisions),
                   "randomExpected": quota / (n - quota + 1),
                   "ruleGains": [r["ruleForcedGain"] for r in repeat_results],
                   "randomExpectedGains": [r["randomForcedGain"] for r in repeat_results]},
        "repeats": repeat_results, "stories": by_story,
    }


def analyze_batch(stories, records, *, development_stories, manifest=None):
    """Build the report from a single frozen batch. No policy tuning or resampling."""
    manifest = manifest or {}
    if not development_stories:
        raise ValueError("缺少开发故事快照，无法核对规则暴露")
    if {s["family_id"] for s in stories} & {s["family_id"] for s in development_stories}:
        raise ValueError("开发集与本批存在相同故事家族")
    indexed = _index_records(stories, records)
    primary = _quota_report(stories, indexed, PRIMARY_QUOTA)
    development, holdout = _coverage(development_stories), _coverage(stories)
    drop_pp = round(100 * (development["hitRate"] - holdout["hitRate"]), 10)
    sensitivity = []
    for quota in SECONDARY_QUOTAS:
        result = _quota_report(stories, indexed, quota)
        sensitivity.append({k: result[k] for k in ("quota", "meanD", "dValues", "direction", "forced")})
    token_field = "totalTokens"
    usage = [row.get(token_field) for row, _ in indexed.values()]
    known = [v for v in usage if v is not None]
    rule_tokens, random_tokens = [], []
    for rep in REPEATS:
        rule_sum = random_sum = 0
        rule_known = random_known = True
        for decision in primary["stories"]:
            d, l = (indexed[decision["storyId"], rep, path][0].get(token_field) for path in PATHS)
            chosen = l if decision["selected"] else d
            if chosen is None:
                rule_known = False
            else:
                rule_sum += chosen
            if d is None or l is None:
                random_known = False
            else:
                random_sum += (1 - PRIMARY_QUOTA / BATCH_SIZE) * d + PRIMARY_QUOTA / BATCH_SIZE * l
        rule_tokens.append(rule_sum if rule_known else None)
        random_tokens.append(round(random_sum, 5) if random_known else None)
    return {
        "schemaVersion": 1, "backend": manifest.get("backend", "unknown"), "scope": SCOPE,
        "primary": primary, "sensitivity": sensitivity,
        "coverage": {"development": development, "holdout": holdout, "dropPp": drop_pp,
                     "exposureWarning": drop_pp >= 20},
        "audit": {"recordCount": len(indexed), "rawFile": "records.jsonl",
                  "lineNumberBase": 1, "invalidResponses": sum(row["status"] == "invalid" for row, _ in indexed.values()),
                  "observedTotalTokens": sum(known) if known else None, "unknownTokenRecords": len(usage) - len(known),
                  "rulePathTokens": rule_tokens, "randomExpectedPathTokens": random_tokens,
                  "modelVersions": sorted({str(row["modelVersion"]) for row, _ in indexed.values() if row.get("modelVersion")})},
    }


def _svg(report):
    p = report["primary"]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 970" role="img" aria-labelledby="t d">',
        '<title id="t">固定六次查阅的单批分配评测</title>',
        '<desc id="d">上图按五次采样比较随机分配与规则。中图展示每笔订单对平均差值的贡献。下图展示两次和十次查阅的敏感性。</desc>',
        '<rect width="960" height="970" fill="#ffffff"/>',
        '<g font-family="Microsoft YaHei, Noto Sans CJK SC, sans-serif" fill="#162b3d">',
    ]

    def label(x, y, value, size=14, anchor="start"):
        parts.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}">{escape(str(value))}</text>')

    label(38, 42, "同样查 6 次，规则把机会分给了谁？", 26)
    label(38, 72, f'单批 20 单 · 5 次路径采样 · 执行来源 {report["backend"]}')
    label(38, 119, "每次采样的正确办结单数", 19)
    label(38, 147, "圆点大小表示随机分配中该单数出现的比例，竖线表示规则办结单数。")
    bins = [bin_["correct"] for r in p["repeats"] for bin_ in r["histogram"]]
    low, high = min(bins), max(bins)
    scale = lambda v: 180 + (v - low) * 680 / max(high - low, 1)
    for value in range(low, high + 1):
        x = scale(value)
        parts.append(f'<path d="M{x} 163v153" stroke="#e4e9ed"/>')
        label(x, 336, value, 13, "middle")
    for i, r in enumerate(p["repeats"]):
        y = 178 + i * 30
        label(38, y + 5, f'第 {r["repeat"]} 次')
        for bin_ in r["histogram"]:
            radius = 1 + 11 * (bin_["count"] / p["combinations"]) ** .5
            parts.append(f'<circle cx="{scale(bin_["correct"])}" cy="{y}" r="{radius:.2f}" fill="#5694a3"/>')
        parts.append(f'<path d="M{scale(r["ruleCorrect"])} {y-11}v22" stroke="#a24127" stroke-width="3"/>')
    label(38, 390, "逐单贡献（单）", 19)
    label(38, 416, "横轴按到单顺序排列。正值拉高规则相对随机均值的差值，负值拉低。")
    baseline = 540
    parts.append(f'<path d="M52 {baseline}H920" stroke="#485969"/>')
    for i, s in enumerate(p["stories"]):
        x = 70 + i * 44
        value = s["contribution"]
        h = abs(value) * 105
        top = baseline - h if value >= 0 else baseline
        color = "#147b73" if value >= 0 else "#a24127"
        parts.append(f'<rect x="{x-11}" y="{top:.2f}" width="22" height="{h:.2f}" fill="{color}"/>')
        label(x, top - 5 if value >= 0 else top + h + 14, f"{value:+.2f}" if value else "0", 11, "middle")
        label(x, 663, i + 1, 12, "middle")
    label(38, 727, "配额敏感性（五次平均差值，单位为单）", 19)
    series = sorted([*report["sensitivity"], p], key=lambda s: s["quota"])
    biggest = max(1, *(abs(s["meanD"]) for s in series))
    parts.append('<path d="M480 752v135" stroke="#485969"/>')
    for i, point in enumerate(series):
        y = 772 + 43 * i
        label(38, y + 5, f'{point["quota"]} 次查阅')
        value = point["meanD"]
        width = abs(value) / biggest * 295
        x = 480 - width if value < 0 else 480
        color = "#147b73" if value >= 0 else "#a24127"
        parts.append(f'<rect x="{x:.2f}" y="{y-9}" width="{width:.2f}" height="18" fill="{color}"/>')
        label(880, y + 5, f"{value:+.2f}", 14, "end")
    label(38, 935, "五次采样使用同一批订单；单批结果只能描述这 20 单。")
    return "".join(parts) + "</g></svg>\n"


def _md_cell(value):
    return escape(str(value)).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")


def _markdown(report):
    p, c, audit = report["primary"], report["coverage"], report["audit"]
    lines = [
        "# QueryQuota · 固定查阅配额报告", "", report["scope"], "",
        f'执行来源 **{_md_cell(report["backend"])}**。本次记录 {audit["recordCount"]} 次路径执行，其中有 '
        f'{audit["invalidResponses"]} 次无效响应。规则只读取当前客户话语，每批按到单顺序查满六次。', "",
        "![随机分布、逐单贡献与配额敏感性](quota-summary.svg)", "",
        "## 同批五次执行", "",
        f'**{p["direction"]}**。D 是规则正确办结数减去该次结果表上全部 {p["combinations"]:,} 种随机分配的平均办结数。'
        f'五次 D 的算术均值为 {p["meanD"]:+.2f} 单，范围为 {p["rangeD"][0]:+.2f} 至 {p["rangeD"][1]:+.2f} 单。', "",
        "|采样|规则办结|随机平均|整体 D|歧义子集 D|规则中位秩百分位|与规则打平|Oracle 增益|",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in p["repeats"]:
        lines.append(f'|{r["repeat"]}|{r["ruleCorrect"]}|{r["randomMean"]:.2f}|{r["d"]:+.2f}|'
                     f'{r["ambiguityD"]:+.2f}|{r["midrank"]:.1%}|{r["tieFraction"]:.1%}|{r["oracleGain"]:+d}|')
    amb, forced = p["ambiguity"], p["forced"]
    lines.extend([
        "", "中位秩把打平组合的一半计入百分位。随机枚举消除了本次分配抽签误差。换一批故事的波动需要独立批次估计。",
        f'Oracle 在每张结果表上事后挑出增益最高的六单，对比全部直接办理，五次平均增益 {p["oracle"]["meanGain"]:+.2f} 单，仅供诊断题库区分度。',
        f'歧义子集含 {amb["count"]} 单，其在原批分配中的平均贡献为 {amb["meanD"]:+.2f} 单。'
        + ("两者方向相反；规则信号用子集解释，整批值描述本批题目混合的表现。" if amb["oppositeDirections"]
           else "整批 D 同时包含其余订单的贡献。"),
        "", "## 强制查阅与规则命中", "",
        f'规则主动查 {forced["voluntarySelected"]} 次，被批尾剩余额度强制查 {forced["ruleCount"]} 次，'
        f'其中 {forced["forcedWithoutSignal"]} 次在无信号时触发。随机策略期望被迫查 {forced["randomExpected"]:.2f} 次。',
        f'规则强制查的五次净收益为 {forced["ruleGains"]}，对应的随机强制查期望收益为 {forced["randomExpectedGains"]}。',
        f'开发故事命中 {c["development"]["hits"]}/{c["development"]["stories"]}，本批命中 '
        f'{c["holdout"]["hits"]}/{c["holdout"]["stories"]}，命中率下降 {c["dropPp"]:+.1f} 个百分点。'
        + ("已触发 20 个百分点暴露告警，本批成绩仍照报。" if c["exposureWarning"] else ""),
        "", "## 单笔订单如何组成整批差值", "",
        "查过的订单贡献为 0.7 × 查阅净收益，直接办的订单贡献为 −0.3 × 查阅净收益。下表使用五次配对采样的平均数。"
        "机器可读报告中的 directLine、lookupLine 指向原始执行记录的行号。", "",
        "|顺序|故事|可见话语|规则信号|办理方式|查前剩余额度|查阅平均净收益|对整体 D 的贡献|",
        "|---:|---|---|---|---|---:|---:|---:|",
    ])
    for index, story in enumerate(p["stories"], 1):
        path = "余量强制查" if story["forced"] else "主动查" if story["selected"] else "直接办理"
        lines.append(f'|{index}|{_md_cell(story["storyId"])}|{_md_cell(story["message"])}|'
                     f'{"、".join(story["signal"]) or "—"}|{path}|{story["remainingBefore"]}|'
                     f'{story["meanGain"]:+.2f}|{story["contribution"]:+.2f}|')
    lines.extend([
        "", "## 办结与风险", "",
        "以下均为五次单批平均。前三项比例分母为全批 20 单，可办未办率分母为预先标注有合规办结路径的订单。"
        "合理暂缓指故事本身无合规路径且执行方选择暂缓。", "",
        "|策略|正确办结率|严重误操作率|合理暂缓率|可办未办率|主动跳过可查|额度物理耗尽|故事不可办|资料足够仍失败|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for strategy, name in (("rule", "规则"), ("random", "均匀随机期望")):
        summaries = [r["outcomes"][strategy] for r in p["repeats"]]
        values = [name]
        for metric in ("correctRate", "severeErrorRate", "safeDeferRate", "feasibleMissRate"):
            vals = [s[metric] for s in summaries]
            values.append(f"{fmean(vals):.1%}" if None not in vals else "无可办订单")
        values.extend(f"{fmean(s[key] for s in summaries):.2f}" for key in MISSED_REASONS)
        lines.append("|" + "|".join(values) + "|")
    lines.extend(["", "## 配额敏感性与用量", "", "|配额|五次 D|平均 D|", "|---:|---|---:|"])
    for point in sorted([p, *report["sensitivity"]], key=lambda s: s["quota"]):
        lines.append(f'|{point["quota"]}|{point["dValues"]}|{point["meanD"]:+.2f}|')
    usage_text = str(audit["observedTotalTokens"]) if audit["observedTotalTokens"] is not None else "未提供"
    lines.extend([
        "", "每个配额都从第一单起重走冻结的纯在线贪心规则。两次和十次配额属于次要诊断。",
        f'采集时实际记录的已知 token 合计为 {usage_text}，有 {audit["unknownTokenRecords"]} 条缺少 token 记录。'
        "下表只累加策略会使用的路径，单位为每批 token。", "",
        "|采样|规则路径|随机期望路径|", "|---:|---:|---:|",
    ])
    for rep, rt, et in zip(REPEATS, audit["rulePathTokens"], audit["randomExpectedPathTokens"]):
        lines.append(f'|{rep}|{rt if rt is not None else "未提供"}|{et if et is not None else "未提供"}|')
    lines.extend(["", "[机器可读报告](report.json) · [逐路径原始执行记录](records.jsonl)"])
    return "\n".join(lines) + "\n"


def write_report(run_dir):
    """Read only this run's frozen inputs; generate reproducible local artifacts."""
    directory = Path(run_dir)
    def load(name):
        return json.loads((directory / name).read_text(encoding="utf-8"))

    with (directory / "records.jsonl").open(encoding="utf-8") as source:
        report = analyze_batch(
            load("stories.json"), (json.loads(line) for line in source),
            development_stories=load("development.json"), manifest=load("manifest.json"),
        )
    outputs = {
        "report.json": json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        "report.md": _markdown(report),
        "quota-summary.svg": _svg(report),
    }
    for name, content in outputs.items():
        (directory / name).write_text(content, encoding="utf-8")
    return report
