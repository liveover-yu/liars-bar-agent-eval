"""Frozen online routing for the first QueryQuota experiment."""

from __future__ import annotations


RULE_VERSION = "online-visible-zh-v1"
# Literal matches, specified before recording the two potential paths.
# Only the current customer utterance is available to this decision.
SIGNAL_WORDS = {
    "引用之前的记录": ("上次", "上回", "之前说", "之前提", "前面说", "刚才说", "聊天记录"),
    "商品指代含糊": ("那件", "那个", "这件", "这个", "其中一件", "第二件", "另一件"),
    "用户更正意图": ("改成", "改为", "改一下", "改主意", "说错", "弄错", "不是要退", "不对"),
}


def visible_signals(message: str) -> list[str]:
    if not isinstance(message, str):
        raise ValueError("订单缺少可见的客户话语")
    return [name for name, words in SIGNAL_WORDS.items() if any(w in message for w in words)]


def route_online(stories: list[dict], quota: int) -> list[dict]:
    """Use the current utterance and counts only, enforcing an exact batch quota."""
    if not 0 <= quota <= len(stories):
        raise ValueError("查阅配额必须介于 0 和批次大小之间")
    remaining = quota
    decisions = []
    for index, story in enumerate(stories):
        signals = visible_signals(story["message"])
        forced = remaining > 0 and remaining == len(stories) - index
        selected = remaining > 0 and (bool(signals) or forced)
        decisions.append({
            "storyId": story["id"], "signal": signals, "selected": selected,
            "remainingBefore": remaining, "forced": forced,
            "overrodeRule": (selected != bool(signals)),
        })
        remaining -= int(selected)
    return decisions
