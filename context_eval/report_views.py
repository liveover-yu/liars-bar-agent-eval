"""Portable, script-free SVG and Markdown views of a context evaluation report."""
from __future__ import annotations

from html import escape

TEAL = "#08675d"
NAVY = "#263b65"
INK = "#182b35"
MUTED = "#4e6370"
GRID = "#d6e0e2"
WIDTH = 1000


def text(x, y, label, size=15, color=INK, bold=False, anchor="start"):
    weight = "650" if bold else "400"
    return (f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}">{escape(str(label))}</text>')


def rect(x, y, width, height, color):
    return f'<rect x="{x}" y="{y}" width="{width:.2f}" height="{height}" fill="{color}"/>'


def clipped(label, maximum=22):
    label = " ".join(str(label).split())
    return label if len(label) <= maximum else label[:maximum - 1] + "…"


def scope(report):
    mode = report['mode']
    if mode == "mock":
        return "本地模拟 · 固定策略 · 未调用模型"
    return f"模型实测 · {report.get('model') or '未记录型号'}"


def svg(title, height, parts):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
            f'viewBox="0 0 {WIDTH} {height}" role="img" aria-label="{escape(title, quote=True)}">\n'
            f'<title>{escape(title)}</title>\n'
            '<style>text{font-family:"Microsoft YaHei","Noto Sans CJK SC","PingFang SC",Arial,sans-serif;}</style>\n'
            + rect(0, 0, WIDTH, height, "#ffffff") + "\n" + "\n".join(parts) + "\n</svg>\n")


def header(report, title):
    return [
        text(28, 39, title, 24, bold=True),
        text(28, 68, f"{clipped(report['title'],30)}　·　{report['caseCount']} 题 × {report['repeats']} 轮　·　{clipped(scope(report),43)}", 15, MUTED),
        rect(28, 86, WIDTH - 56, 1, GRID),
    ]


def num(value):
    return "—" if value is None else f"{value:,.1f}"


def accuracy_chart(report):
    title = "各上下文方案的准确率与 token"
    parts = header(report, title)
    left, mid, right = 28, 350, 655
    parts += [text(left, 117, "上下文方案", bold=True),
              text(mid, 117, "准确率  /  答对数 ÷ 计划数", bold=True),
              text(right, 117, "每个计划样本的 token", bold=True)]
    maximum = max([1] + [v["usage"][kind]["meanPerPlanned"] or 0
                         for v in report["variants"] for kind in ("input", "total")])
    bar_width = 185
    for i, v in enumerate(report["variants"]):
        y = 154 + i * 102
        parts.append(text(left, y, clipped(v["title"], 18), 18, bold=True))
        parts.append(text(left, y + 25, f"{v['correct']}/{v['planned']} 答对   ·   {v['invalid'] + v['errors'] + v['missing']} 无有效回答", 14, MUTED))
        parts.append(text(mid, y, f"{v['accuracy']:.1%}", 19, TEAL, bold=True))
        parts.append(rect(mid, y + 11, 230, 8, GRID))
        parts.append(rect(mid, y + 11, 230 * v["accuracy"], 8, TEAL))
        scores = [r["accuracy"] for r in v["repeatAccuracy"]]
        parts.append(text(mid, y + 40, f"各轮范围 {min(scores):.1%} – {max(scores):.1%}", 13, MUTED))
        for j, (kind, label, color) in enumerate((("input", "输入", "#839aae"), ("total", "合计", NAVY))):
            stat = v["usage"][kind]
            value = stat["meanPerPlanned"]
            baseline = y - 7 + 26 * j
            parts.append(text(right, baseline + 8, label, 14, MUTED))
            parts.append(rect(right + 41, baseline, bar_width, 8, "#e9edf0"))
            if value is not None:
                parts.append(rect(right + 41, baseline, bar_width * value / maximum, 8, color))
            parts.append(text(right + 310, baseline + 8, num(value), 14, color, anchor="end"))
        parts.append(text(right, y + 55, f"合计用量可核对 {v['usage']['total']['knownRecords']}/{v['planned']}", 13, MUTED))
        parts.append(rect(left, y + 74, WIDTH - 56, 1, GRID))
    footer = 154 + (len(report["variants"]) - 1) * 102 + 105
    note = "模拟运行用量为 0，图中准确率来自固定策略，不能估计模型效果。" if report["mode"] == "mock" else "合计包括输入与输出。用量缺失以 — 显示，已知小计见报告。"
    parts.append(text(left, footer, note, 15, MUTED))
    parts.append(text(left, footer + 24, "各轮范围是同一题库重复运行的最低及最高准确率；失败和漏跑保留在计划分母。", 14, MUTED))
    return svg(title, footer + 46, parts)


def comparison_chart(report):
    title = "同一题、同一轮的答题变化"
    parts = header(report, title)
    parts.append(text(28, 115, "从左侧方案切换到右侧方案，各列为配对样本数。", color=MUTED))
    columns = (("wrongToRight", "错 → 对", TEAL), ("rightToWrong", "对 → 错", "#a9422a"),
               ("bothCorrect", "两次都对", INK), ("bothWrong", "两次都错", INK), ("unscored", "无法配对判对错", MUTED))
    parts.append(text(28, 151, "方案", bold=True))
    for i, (_, label, color) in enumerate(columns):
        parts.append(text(440 + i * 116, 151, label, 14, color, True, "middle"))
    names = {v["id"]: clipped(v["title"], 11) for v in report["variants"]}
    for i, c in enumerate(report["comparisons"]):
        y = 189 + i * 42
        parts.append(text(28, y, names[c["from"]] + " → " + names[c["to"]], 15))
        for j, (key, _, color) in enumerate(columns):
            parts.append(text(440 + j * 116, y, c[key], 17, color, True, "middle"))
        parts.append(rect(28, y + 13, WIDTH - 56, 1, GRID))
    y = 187 + len(report["comparisons"]) * 42
    if not report["comparisons"]:
        parts.append(text(28, y + 1, "仅选择了一个方案，没有可比较的方案对。", color=MUTED))
        y += 45
    parts.append(text(28, y + 3, "任一侧缺失、报错或回答无效，计入“无法配对判对错”。具体翻转题目及回答见 report.json。", 14, MUTED))
    return svg(title, y + 30, parts)


def md_label(value):
    return (escape(" ".join(str(value).split()), quote=False)
            .replace("\\", "\\\\").replace("|", "\\|").replace("[", "\\[").replace("]", "\\]")
            .replace("*", "\\*").replace("_", "\\_").replace("`", "\\`"))


def markdown_report(report):
    title = md_label(report["title"])
    lines = [
        f"# {title} · 上下文对照报告", "",
        f"{md_label(scope(report))}。{report['caseCount']} 道题，每题每方案重复 {report['repeats']} 次。"
        f"计划 {report['planned']} 条，记录 {report['recorded']} 条。",
        "", "![上下文方案的准确率和平均输入、总 token](accuracy-tokens.svg)", "",
        "| 方案 | 答对 / 计划 | 准确率 | 无效回答 | 请求错误 | 缺记录 | 每轮准确率 (%) |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    variants = report["variants"]
    names = {v["id"]: md_label(v["title"]) for v in variants}
    for v in variants:
        by_round = " / ".join(f"{r['accuracy']*100:.1f}" for r in v['repeatAccuracy'])
        lines.append(f"| {names[v['id']]} | {v['correct']} / {v['planned']} | {v['accuracy']:.1%} | "
                     f"{v['invalid']} | {v['errors']} | {v['missing']} | {by_round} |")
    lines.extend(["", "## 用量", "",
                  "| 方案 | 平均输入 token | 平均输出 token | 平均总 token | 总用量已知条数 / 计划 | 已知总 token 小计 |",
                  "|---|---:|---:|---:|---:|---:|"])
    for v in variants:
        u = v["usage"]
        subtotal = u["total"]["knownSum"]
        subtotal = "—" if subtotal is None else f"{subtotal:,}"
        means = [num(u[k]["meanPerPlanned"]) for k in ("input", "output", "total")]
        lines.append(f"| {names[v['id']]} | {' | '.join(means)} | "
                     f"{u['total']['knownRecords']} / {v['planned']} | {subtotal} |")
    lines.extend(["", "平均用量的分母是计划样本数。存在任何缺失时，该项均值显示为 —，另列已知小计。"
                  "用量描述供应商记录的 token；换算费用还需要相应价格与缓存计费。",
                  "", "## 同题配对", "", "![配对正确性变化](paired-changes.svg)", "",
                  "| 方案变化 | 准确率变化（百分点） | 平均总 token 相对变化 | 错→对 | 对→错 | 两次都对 | 两次都错 | 无法配对判对错 |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for c in report["comparisons"]:
        delta = c["totalTokensChangePct"]
        pct = "—" if delta is None else f"{delta:+.1f}%"
        lines.append(f"| {names[c['from']]} → {names[c['to']]} | {c['accuracyDeltaPp']:+.1f} | {pct} | "
                     f"{c['wrongToRight']} | {c['rightToWrong']} | {c['bothCorrect']} | {c['bothWrong']} | {c['unscored']} |")
    lines.extend(["", "相对变化使用前一列方案作为基准。基准用量为零或任一侧用量缺失时，相对变化显示为 —。"
                  "准确率按计划样本计算，翻转仅统计两侧均有效的配对。", "",
                  "每轮准确率描述固定题库上的运行波动。同一题的多次回答共享题目与标注，"
                  "这些轮次不能直接当作独立的新题推断业务总体效果。", "",
                  "[运行配置](manifest.json) · [题库快照](suite.json) · [逐条输入、响应及用量](records.jsonl) · "
                  "[机器可读汇总与翻转明细](report.json)", ""])
    return "\n".join(lines)
