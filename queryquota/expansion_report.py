"""两批冻结响应的配对回放及按预注册门槛生成的揭分报告。"""

from collections import Counter
import json
from pathlib import Path
from statistics import fmean

from .allocation import SIGNAL_WORDS, route_online
from .report import BATCH_SIZE, PRIMARY_QUOTA, REPEATS, _index_records


NEW_PHRASE = "上一条沟通"
BATCHES = ("batch-a", "batch-b")


def revised_route(stories, quota):
    """把指定字串视作已有的前文引用信号，复用冻结路由的计数和批尾行为。"""
    reference_word = SIGNAL_WORDS["引用之前的记录"][0]
    observations = []
    for story in stories:
        message = story["message"]
        if NEW_PHRASE in message:
            # 这份观察只送给字面路由。原始话语和两条模型办理路径由归档提供。
            message = f"{message} {reference_word}"
        observations.append({"id": story["id"], "message": message})
    return route_online(observations, quota)

def _reason(literal, refers_back, old, new):
    if new["selected"] != old["selected"]:
        return "新增查阅" if new["selected"] else "被挤出"
    if literal:
        if not new["remainingBefore"]:
            return "命中精确字串，额度已尽"
        if old["forced"]:
            return "命中精确字串，原规则本就被迫查阅"
        return "命中精确字串，原规则本就命中"
    return "指向前文，未命中精确字串" if refers_back else "未指向前文且无精确字串"


def _path_totals(rows, feasible_count):
    outcomes = Counter(r["score"]["outcome"] for r in rows)
    correct = outcomes["correct"]
    feasible_missed = feasible_count - correct
    severe = sum(r["score"]["severe_error"] for r in rows)
    tokens = [r.get("totalTokens") for r in rows]
    return {
        "correct": correct, "denominator": len(rows), "severeError": severe,
        "safeDefer": outcomes["safe_defer"], "feasibleMiss": feasible_missed,
        "feasibleDenominator": feasible_count, "invalid": outcomes["invalid_action"],
        "tokens": None if None in tokens else sum(tokens),
    }


def _side_histogram(gains):
    return {"positive": gains.count(1), "zero": gains.count(0), "negative": gains.count(-1),
            "sum": sum(gains)}


def _zero_explanation(incoming, outgoing):
    if incoming["sum"] != outgoing["sum"]:
        return None
    if not (incoming["positive"] + incoming["negative"] + outgoing["positive"] + outgoing["negative"]):
        return "两侧各单查询收益全为零"
    if incoming["sum"] == 0:
        return "有正有负，侧内得失抵消"
    return f"两侧查询收益总和相同（各 {incoming['sum']:+d} 单）"


def _analyze_batch(name, stories, records):
    indexed = _index_records(stories, records)
    old_routes = route_online(stories, PRIMARY_QUOTA)
    new_routes = revised_route(stories, PRIMARY_QUOTA)
    ledger = []
    for pos, (story, old, new) in enumerate(zip(stories, old_routes, new_routes), 1):
        literal = NEW_PHRASE in story["message"]
        refers_back = story["refersBack"]
        if type(refers_back) is not bool:
            raise ValueError("前文语义标签必须是布尔值")
        ledger.append({
            "storyId": story["id"], "position": pos, "message": story["message"],
            "refersBack": refers_back, "literal": literal, "old": old, "revised": new,
            "reason": _reason(literal, refers_back, old, new), "samples": [],
        })
    if any(sum(item["selected"] for item in route) != PRIMARY_QUOTA for route in (old_routes, new_routes)):
        raise ValueError("两条规则都必须恰好查六次")
    added = [x["storyId"] for x in ledger if x["reason"] == "新增查阅"]
    displaced = [x["storyId"] for x in ledger if x["reason"] == "被挤出"]
    if len(added) != len(displaced):
        raise ValueError("固定配额下新增和挤出数量不等")

    feasible_count = sum(s["feasible"] for s in stories)
    repetitions = []
    for rep in REPEATS:
        old_rows, new_rows, gains = [], [], {}
        direct_correct = 0
        for item in ledger:
            sid = item["storyId"]
            direct, dl = indexed[sid, rep, "direct"]
            lookup, ll = indexed[sid, rep, "lookup"]
            d, l = direct["score"]["success"], lookup["score"]["success"]
            gains[sid] = l - d
            direct_correct += d
            old_rows.append(lookup if item["old"]["selected"] else direct)
            new_rows.append(lookup if item["revised"]["selected"] else direct)
            item["samples"].append({"repeat": rep, "directLine": dl, "lookupLine": ll,
                                    "directCorrect": d, "lookupCorrect": l, "gain": l - d})

        old = _path_totals(old_rows, feasible_count)
        new = _path_totals(new_rows, feasible_count)
        incoming = _side_histogram([gains[sid] for sid in added])
        outgoing = _side_histogram([gains[sid] for sid in displaced])
        delta = new["correct"] - old["correct"]
        if incoming["sum"] - outgoing["sum"] != delta:
            raise ValueError("新增与挤出查阅的收益无法复算办结差值")
        # 每单的边际入选概率均为 6/20，无需另抽一次随机样本。
        random_mean = (BATCH_SIZE * direct_correct + PRIMARY_QUOTA * sum(gains.values())) / BATCH_SIZE
        repetitions.append({"repeat": rep, "old": old, "revised": new, "addedGains": incoming,
                            "displacedGains": outgoing, "delta": delta, "randomMean": random_mean,
                            "zeroExplanation": _zero_explanation(incoming, outgoing) if added else None,
                            "oldMinusRandom": round(old["correct"] - random_mean, 10),
                            "revisedMinusRandom": round(new["correct"] - random_mean, 10)})

    responses = [r for r, _ in indexed.values()]
    known = [r["totalTokens"] for r in responses if r.get("totalTokens") is not None]
    return {
        "recordsFile": f"{name}/records.jsonl", "lineNumberBase": 1,
        "stories": ledger, "quota": PRIMARY_QUOTA, "swaps": len(added),
        "added": added, "displaced": displaced,
        "refersBackCount": sum(s["refersBack"] for s in ledger),
        "literalCount": sum(s["literal"] for s in ledger),
        "reasonCounts": dict(Counter(s["reason"] for s in ledger)),
        "repeats": repetitions, "meanDelta": fmean(r["delta"] for r in repetitions),
        "audit": {"records": len(responses), "invalid": sum(r["status"] == "invalid" for r in responses),
                  "tokenRecordsMissing": len(responses) - len(known),
                  "observedTokens": sum(known) if known else None,
                  "modelVersions": sorted({r["modelVersion"] for r in responses if r.get("modelVersion")})},
    }


def analyze(batches, records_by_batch):
    """只接受两批齐全的揭分材料。每批独立重走二十单，把五次响应分别配对。"""
    if set(batches) != set(BATCHES) or set(records_by_batch) != set(BATCHES):
        raise ValueError("正式报告需要两批完整输入")
    stories = [s for name in BATCHES for s in batches[name]]
    for key in ("id", "family_id"):
        if len({s[key] for s in stories}) != len(stories):
            raise ValueError(f"两批出现重复 {key}")
    if not any(s["refersBack"] and NEW_PHRASE in s["message"] for s in stories):
        raise ValueError("正式批次缺少精确字串指向前文的订单")
    if not any(s["refersBack"] and NEW_PHRASE not in s["message"] for s in stories):
        raise ValueError("正式批次缺少另一故事的自然表达")
    results = {name: _analyze_batch(name, batches[name], records_by_batch[name]) for name in BATCHES}
    swaps = sum(b["swaps"] for b in results.values())
    means = [b["meanDelta"] for b in results.values()]
    return {"schemaVersion": 1, "newPhrase": NEW_PHRASE, "batches": results,
            "totalSwaps": swaps, "reportBand": "none" if swaps == 0 else "limited" if swaps < 3 else "byBatch",
            "oppositeDirections": min(means) < 0 < max(means),
            "equalWeightMean": fmean(means)}


def _signed(value):
    return f"{value:+g}" if value != 0 else "0"


def _cell(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "&#124;").replace("\n", " ")


def _route_text(route):
    if not route["selected"]:
        return "直接办"
    return "强制查" if route["forced"] else "主动查"


def _markdown(report):
    batches = report["batches"]
    lines = ["# QueryQuota · 两批词表修订回放", "",
             "在相同订单和相同的五张响应表上，仅将“上一条沟通”加入引用记录信号。每批依次处理 20 单，原规则与修订规则各用完 6 次机会。", ""]
    k = report["totalSwaps"]
    lines += [f"两批合计 **{k} 次查询置换**。一笔新增和一笔挤出合计一次，五张响应表共用同一分配。"]
    if report["reportBand"] == "none":
        lines += ["两条规则在这两批选中的订单相同。这批材料无法判断实际换单后的收益。"]
    elif report["reportBand"] == "limited":
        lines += ["置换次数低于预注册的三次展示门槛。下表逐单报告新增、挤出及其五次办理得失。"]
    else:
        if report["oppositeDirections"]:
            lines += ["**两批方向相反。** 等权均值仅作描述，应结合下表中的两个批次原值解读。"]
        if any(batch["swaps"] == 0 for batch in batches.values()):
            lines += ["所有置换均集中在一批。"]
        lines += ["置换数达到展示门槛。五次采样分别配对，跨批汇总按两批等权。"]

    lines += ["", "## 从顾客措辞到实际选单", "",
              "|批次|指向前文|精确字串|原规则查询|修订规则查询|置换次数|",
              "|---|---:|---:|---:|---:|---:|"]
    for name, b in batches.items():
        lines += [f"|{name}|{b['refersBackCount']}/20|{b['literalCount']}/20|6|6|{b['swaps']}|"]
    lines += ["", "实际选择按本单到达时两边各自的剩余额度核对。以下计数含该批全部 20 单，每单只归一类。", ""]
    for name, b in batches.items():
        lines += [f"- {name}：" + "，".join(f"{reason} {count} 单" for reason, count in b["reasonCounts"].items()) + "。"]

    if k:
        lines += ["", "## 新增与挤出的查询", "",
                  "收益取查后正确标记减直接办理正确标记。+1 表示查后才办成，−1 表示原本能办成但查后未办成。多笔同时改变时分别列出两组。", "",
                  "|批次|订单|分配变化|第 1～5 次查询收益|顾客原话|", "|---|---|---|---|---|"]
        for name, b in batches.items():
            for s in b["stories"]:
                if s["storyId"] in b["added"] or s["storyId"] in b["displaced"]:
                    gains = "、".join(_signed(v["gain"]) for v in s["samples"])
                    lines += [f"|{name}|{_cell(s['storyId'])}|{s['reason']}|{gains}|{_cell(s['message'])}|"]

    if report["reportBand"] == "byBatch":
        lines += ["", "## 各批净收益", "",
                  "|批次|第 1～5 次办结数差（修订减原规则）|批均值（单/20 单）|",
                  "|---|---|---:|"]
        for name, b in batches.items():
            ds = "、".join(_signed(r["delta"]) for r in b["repeats"])
            lines += [f"|{name}|{ds}|{_signed(b['meanDelta'])}|"]
        lines += ["", f"这两批的等权描述均值为 {_signed(report['equalWeightMean'])} 单/20 单。"]

    for name, b in batches.items():
        if not b["swaps"]:
            continue
        groups = {}
        for sample in b["repeats"]:
            reason = sample["zeroExplanation"]
            if reason is not None:
                groups.setdefault(reason, []).append(str(sample["repeat"]))
        for reason, indices in groups.items():
            lines += ["", f"{name} 第 {'、'.join(indices)} 次采样有实际置换且净收益为零：{reason}。"]
        if not groups and b["meanDelta"] == 0 and report["reportBand"] == "byBatch":
            lines += ["", f"{name} 五次采样记录到方向相反的办结差值，在批内平均时相互抵消。"]

    lines += ["", "## 执行账目", "",
              "|批次|已归档响应|无效动作|已知 token 合计|缺少用量的响应|服务返回模型|",
              "|---|---:|---:|---:|---:|---|"]
    for name, b in batches.items():
        a = b["audit"]
        token_text = a["observedTokens"] if a["observedTokens"] is not None else "未返回"
        models = "、".join(_cell(v) for v in a["modelVersions"]) or "未返回"
        lines += [f"|{name}|{a['records']}|{a['invalid']}|{token_text}|{a['tokenRecordsMissing']}|{models}|"]
    lines += ["", "用量覆盖所有双路径采集请求。逐策略实际采用路径的 token、正确办理、严重误操作、合理暂缓及可办未办计数与分母见机器账本。两批由合成故事构成；覆盖条件指定了精确字串和自然表达。", "",
              "[逐单账本与原始回答行号](ledger.md) · [机器可读报告](report.json)"]
    return "\n".join(lines) + "\n"


def _ledger(report):
    lines = ["# 两批逐单查询账本", "",
             "每批按实际到达顺序排列。“余”是办理本单前该策略剩余的查询次数。“直接 / 查后”指同一采样序号在该批原始归档中的行号，JSONL 从第 1 行计。", ""]
    for name, batch in report["batches"].items():
        source = batch["recordsFile"]
        lines += [f"## {name}", "", f"[打开本批原始回答与动作评分]({source})", "",
                  "|顺序 · 单号|可见话语|语义指前文 / 精确字串|原规则信号、余量、办理|修订规则信号、余量、办理|选择原因|五次 g|原始行号（直接 / 查后）|",
                  "|---|---|---|---|---|---|---|---|"]
        for s in batch["stories"]:
            cols = [f"{s['position']} · {_cell(s['storyId'])}", _cell(s["message"]),
                    f"{int(s['refersBack'])} / {int(s['literal'])}"]
            for route in (s["old"], s["revised"]):
                cols.append(f"{'、'.join(route['signal']) or '无信号'}，余 {route['remainingBefore']}，{_route_text(route)}")
            cols += [s["reason"], "、".join(_signed(v["gain"]) for v in s["samples"]),
                     " · ".join(f"[{v['directLine']}]({source}#L{v['directLine']}) / [{v['lookupLine']}]({source}#L{v['lookupLine']})" for v in s["samples"])]
            lines += ["|" + "|".join(cols) + "|"]
        lines += [""]
    return "\n".join(lines)


def write_report(folder, batches, records_by_batch):
    """由已核验的两批响应生成确定性揭分产物。由调用方负责封存、核验及揭分授权。"""
    folder = Path(folder)
    report = analyze(batches, records_by_batch)
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (folder / "report.md").write_text(_markdown(report), encoding="utf-8")
    (folder / "ledger.md").write_text(_ledger(report), encoding="utf-8")
    return report
