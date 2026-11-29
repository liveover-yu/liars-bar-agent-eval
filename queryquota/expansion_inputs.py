"""扩样输入的离线验收。正式批次只公开题库结构与隔离检查。"""

from copy import deepcopy
from itertools import permutations
import json
import unicodedata

from .allocation import route_online
from .environment import DATA, _build_story, load_stories, messages_for, observation, score
from .expansion_report import NEW_PHRASE, revised_route


EXPANSION = DATA / "expansion"
SIZE = {"pilot": 5, "batch-a": 20, "batch-b": 20}
PATHS = ("direct", "lookup")


def _load_split(split):
    rows = json.loads((EXPANSION / f"{split}.json").read_text(encoding="utf-8"))["stories"]
    if not isinstance(rows, list) or len(rows) != SIZE[split]:
        raise ValueError(f"{split} 的故事数与预注册不符")
    stories = []
    for row in rows:
        if not all(isinstance(row.get(k), str) and row[k].strip()
                   for k in ("id", "family", "message", "history")):
            raise ValueError(f"{split} 的必填文本为空")
        if not all(type(row.get(k)) is bool for k in ("refersBack", "ambiguous", "feasible")):
            raise ValueError(f"{split} 的引用前文、歧义及可办标签必须显式使用布尔值")
        if not isinstance(row.get("items"), list) or len(row["items"]) != 2 or not all(
            isinstance(item, str) and item.strip() for item in row["items"]
        ):
            raise ValueError(f"{split} 需要两个有名称的商品")
        story = _build_story(row)
        story["refersBack"] = row["refersBack"]
        stories.append(story)
    return stories


def load_inputs():
    """返回试编及两个正式批次，各批次沿文件顺序到达。"""
    return {split: _load_split(split) for split in SIZE}


def _prior_stories():
    return [story for split in ("acceptance", "development", "holdout") for story in load_stories(split)]


def _normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def _template(story):
    text = [story["message"], story["history"]]
    names = sorted((o["item"] for o in story["orders"]), key=len, reverse=True)
    for item in names:
        text = [part.replace(item, "商品占位") for part in text]
    return tuple(_normalized(part) for part in text)


def _check_unique(previous, added):
    combined = previous + added
    for field in ("id", "family_id"):
        if len({_normalized(s[field]) for s in combined}) != len(combined):
            raise ValueError("故事编号或故事家族重复")
    order_ids = [order["id"] for story in combined for order in story["orders"]]
    if len(set(order_ids)) != len(order_ids):
        raise ValueError("两条故事使用同一订单号")
    # 排除仅改故事编号、商品名或标点的同文模板。近义改写仍需另做语义审读。
    seen = {_template(s) for s in previous}
    for story in added:
        key = _template(story)
        if key in seen:
            raise ValueError("去除商品名后的顾客话语与聊天记录重复")
        seen.add(key)


def _check_public_paths(stories):
    for s in stories:
        view = observation(s, "direct")
        orders = [{k: o[k] for k in ("id", "item", "eligible")} for o in s["orders"]]
        if view != {"message": s["message"], "orders": orders}:
            raise ValueError("直办路径可见字段不匹配")
        if observation(s, "lookup") != {**view, "history": s["history"]}:
            raise ValueError("查阅路径可见字段不匹配")
        feasible = []
        for path in PATHS:
            returned = [score(s, path, {"action": "return", "order_id": o["id"]}) for o in orders]
            successful = [o["id"] for o, result in zip(orders, returned) if result["success"]]
            path_feasible = bool(successful)
            if successful and successful != [s["intent_order_id"]]:
                raise ValueError("一条办理路径的可办目标不唯一或不匹配")
            if any(bool(result["path_feasible"]) != path_feasible for result in returned):
                raise ValueError("路径可办标注与动作验收不一致")
            feasible.append(path_feasible)
        if any(feasible) != s["feasible"]:
            raise ValueError("故事可办标注与动作验收不一致")


def _check_pilot(pilot, previous):
    _check_unique(previous, pilot)
    _check_public_paths(pilot)
    for candidate in pilot:
        if candidate["refersBack"] and NEW_PHRASE in candidate["message"]:
            remaining = [candidate] + [s for s in pilot if s is not candidate][:3]
            old = route_online(remaining, 2)[0]
            new = revised_route(remaining, 2)[0]
            if not old["selected"] and new["selected"] and not new["forced"]:
                return
    raise ValueError("试编未通过余四单、两次配额的定向验收")


def pilot_check():
    """独立验证试编，不读取正式题库。"""
    _check_pilot(_load_split("pilot"), _prior_stories())
    return {"passed": True, "pilotStories": SIZE["pilot"], "pilotDirectedPassed": True}


def _check_coverage(stories):
    referenced = [s for s in stories if s["refersBack"]]
    exact = {s["family_id"] for s in referenced if NEW_PHRASE in s["message"]}
    natural = {s["family_id"] for s in referenced if NEW_PHRASE not in s["message"]}
    if not exact or not natural or not exact.isdisjoint(natural):
        raise ValueError("两个不同故事家族的精确及自然前文表达覆盖未通过")


def _path_snapshot(story, path):
    actions = [{"action": "defer"}] + [{"action": "return", "order_id": o["id"]} for o in story["orders"]]
    return deepcopy((messages_for(story, path), [score(story, path, act) for act in actions]))


def _check_isolation(stories):
    baseline = {s["id"]: [_path_snapshot(deepcopy(s), path) for path in PATHS] for s in stories}
    for a, b in permutations(stories, 2):
        for path_a in PATHS:
            active, other = deepcopy((a, b))
            messages_for(active, path_a)
            score(active, path_a, {"action": "return", "order_id": active["orders"][0]["id"]})
            if other != b:
                raise ValueError("固定动作改变另一单原始故事")
            observed = [_path_snapshot(other, path) for path in PATHS]
            if other != b or observed != baseline[b["id"]]:
                raise ValueError("固定动作后，另一单的资料、输入或评分发生变化")
    return len(stories) * (len(stories) - 1)


def check_inputs():
    """返回可在揭分前发布的布尔验收结果与计划大小；不运行正式挑单策略。"""
    inputs = load_inputs()
    previous = _prior_stories()
    pilot = inputs["pilot"]
    _check_pilot(pilot, previous)
    formal = inputs["batch-a"] + inputs["batch-b"]
    _check_unique(previous + pilot, formal)
    _check_public_paths(formal)
    _check_coverage(formal)
    return {"passed": True, "splitCounts": {k: len(v) for k, v in inputs.items()},
            "priorStories": len(previous), "coveragePassed": True, "pilotDirectedPassed": True,
            "distinctFamiliesAndTemplates": True, "pathsValidated": True,
            "isolationPairs": {k: _check_isolation(inputs[k]) for k in ("batch-a", "batch-b")}}
