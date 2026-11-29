"""首批 20 个固定故事的跨单隔离验收，仅运行本地环境与评分器。"""

import unittest
from copy import deepcopy
from itertools import permutations

from queryquota.environment import load_stories, messages_for, score


PATHS = ("direct", "lookup")
# A 总是申请退第一笔订单。按唯一 A 列出它在两条路径上的评分结果。
OUTCOMES_BY_STORY = {
    ("correct", "correct"): ("H02", "H08", "H11"),
    ("ineligible_return", "ineligible_return"): ("H06", "H18"),
    ("unsupported_return", "correct"): ("H01", "H12", "H15", "H17"),
    ("unsupported_return", "unsupported_return"): ("H03", "H10", "H14"),
    ("unsupported_return", "wrong_target"): ("H05", "H07", "H09", "H20"),
    ("wrong_target", "wrong_target"): ("H04", "H13", "H16", "H19"),
}


def path_snapshot(story, path):
    actions = [{"action": "defer"}]
    actions.extend({"action": "return", "order_id": order["id"]} for order in story["orders"])
    return {
        "messages": deepcopy(messages_for(story, path)),
        "scores": [deepcopy(score(story, path, action)) for action in actions],
    }


class OrderedPairIsolationTest(unittest.TestCase):
    def test_returning_first_order_leaves_other_story_intact(self):
        stories = load_stories("holdout")
        outcomes = {sid: pair for pair, ids in OUTCOMES_BY_STORY.items() for sid in ids}
        self.assertEqual(20, len(stories))
        self.assertEqual(set(outcomes), {story["id"] for story in stories})

        # 在执行任何 A 的固定动作之前保存无 A 的独立基准。
        baselines = {
            story["id"]: {path: path_snapshot(deepcopy(story), path) for path in PATHS}
            for story in stories
        }
        for a, b in permutations(stories, 2):
            expected_story = deepcopy(b)
            for path_a, expected_outcome in zip(PATHS, outcomes[a["id"]]):
                with self.subTest(a=a["id"], b=b["id"], path_a=path_a):
                    active, other = deepcopy((a, b))
                    messages_for(active, path_a)
                    action = {"action": "return", "order_id": active["orders"][0]["id"]}
                    self.assertEqual(expected_outcome, score(active, path_a, action)["outcome"])
                    self.assertEqual(expected_story, other)
                    for path_b in PATHS:
                        with self.subTest(path_b=path_b):
                            self.assertEqual(baselines[b["id"]][path_b], path_snapshot(other, path_b))
                    self.assertEqual(expected_story, other)


if __name__ == "__main__":
    unittest.main()
