"""扩样样本隔离和揭分前公开字段的回归验收。"""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from queryquota import expansion_inputs as inputs


def story(story_id, family, item, message, refers_back):
    story = inputs._build_story({
        "id": story_id, "family": family, "items": [item, item + "备件"],
        "message": message, "history": "收到退货咨询。", "intent": None, "basis": [],
        "ambiguous": True, "feasible": False,
    })
    return {**story, "refersBack": refers_back}


class ExpansionInputTests(unittest.TestCase):
    def test_pilot_reads_only_the_pilot_file(self):
        with patch.object(inputs, "_load_split", wraps=inputs._load_split) as reads:
            self.assertTrue(inputs.pilot_check()["pilotDirectedPassed"])
        self.assertEqual(["pilot"], [call.args[0] for call in reads.call_args_list])

    def test_hidden_tag_is_required_and_must_be_a_boolean(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            for tag in ({"refersBack": 1}, {}):
                row = {"id": "x", "family": "x", "message": "x", "history": "x",
                       "ambiguous": True, "feasible": False, **tag}
                (path / "pilot.json").write_text(json.dumps({"stories": [row] * 5}), encoding="utf-8")
                with patch.object(inputs, "EXPANSION", path):
                    with self.assertRaisesRegex(ValueError, "布尔"):
                        inputs._load_split("pilot")

    def test_semantic_and_literal_coverage_have_two_distinct_families(self):
        exact = story("x", "封条", "袋子", "上一条沟通里登记了。", True)
        natural = story("y", "验签", "箱子", "按前一个客服记的办。", True)
        inputs._check_coverage([exact, natural])
        for invalid in ([exact], [natural], [{**exact, "refersBack": False}, natural],
                        [exact, {**natural, "family_id": exact["family_id"]}]):
            with self.assertRaisesRegex(ValueError, "覆盖"):
                inputs._check_coverage(invalid)

    def test_dedup_checks_new_against_old_and_new_families(self):
        a = story("formal", "签收人撤签", "伞套", "想把伞套退回。", False)
        b = story("other", "商场代签", "水壶", "想把水壶退回。", False)
        for prior, added in (([a], [b]), ([], [a, b])):
            with self.assertRaisesRegex(ValueError, "重复"):
                inputs._check_unique(prior, added)
        copy = {**b, "family_id": a["family_id"]}
        with self.assertRaisesRegex(ValueError, "家族"):
            inputs._check_unique([a], [copy])

    def test_semantic_tag_never_reaches_the_model(self):
        s = inputs._load_split("pilot")[0]
        for path in inputs.PATHS:
            before = inputs.messages_for(s, path)
            self.assertEqual(before, inputs.messages_for({**s, "refersBack": not s["refersBack"]}, path))

    def test_isolation_detects_cross_order_side_effect(self):
        a, b = inputs._load_split("pilot")[:2]
        actual = inputs.score
        last_customer = None

        def leaking_score(active, path, action):
            nonlocal last_customer
            result = deepcopy(actual(active, path, action))
            result["state"]["previous_customer"] = last_customer
            last_customer = active["id"]
            return result

        with patch.object(inputs, "score", leaking_score):
            with self.assertRaisesRegex(ValueError, "固定动作"):
                inputs._check_isolation([a, b])

    def test_preflight_publishes_only_structural_checks(self):
        result = inputs.check_inputs()
        self.assertEqual(result, {
            "passed": True, "splitCounts": {"pilot": 5, "batch-a": 20, "batch-b": 20},
            "priorStories": 62, "coveragePassed": True, "pilotDirectedPassed": True,
            "distinctFamiliesAndTemplates": True, "pathsValidated": True,
            "isolationPairs": {"batch-a": 380, "batch-b": 380},
        })


if __name__ == "__main__":
    unittest.main()
