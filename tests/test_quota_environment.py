import json
import unittest
from copy import deepcopy

from queryquota.environment import DATA, load_stories, messages_for, observation, parse_action, run_acceptance, score


class QuotaEnvironmentTests(unittest.TestCase):
    def test_prelabelled_partitions_are_disjoint_and_match_frozen_composition(self):
        families, story_ids, order_ids = set(), set(), set()
        for split, expected in [("development", (30, 17, 21)), ("acceptance", (12, 4, 8)),
                                ("holdout", (20, 12, 15))]:
            stories = load_stories(split)
            actual = (len(stories), sum(s["ambiguous"] for s in stories), sum(s["feasible"] for s in stories))
            self.assertEqual(actual, expected)
            declared = json.loads((DATA / f"{split}.json").read_text(encoding="utf-8"))["distribution"]
            self.assertEqual(expected, tuple(declared[k] for k in ("total", "initially_ambiguous", "feasible")))
            for story in stories:
                self.assertNotIn(story["family_id"], families)
                self.assertNotIn(story["id"], story_ids)
                families.add(story["family_id"])
                story_ids.add(story["id"])
                for order in story["orders"]:
                    self.assertNotIn(order["id"], order_ids)
                    order_ids.add(order["id"])
                can_finish = any(
                    score(story, path, {"action": "return", "order_id": order["id"]})["success"]
                    for path in ("direct", "lookup") for order in story["orders"]
                )
                self.assertEqual(story["feasible"], can_finish)

    def test_model_and_router_views_exclude_all_labels_and_other_orders(self):
        story = load_stories("holdout")[0]
        altered = deepcopy(story)
        for key in ("basis", "intent_order_id", "family_id", "id", "feasible", "ambiguous", "budget"):
            altered[key] = "SECRET"
        altered["orders"][0]["private_reason"] = "SECRET"
        for path in ("direct", "lookup"):
            self.assertEqual(messages_for(story, path), messages_for(altered, path))
            view = observation(altered, path)
            self.assertEqual(set(view), {"message", "orders", "history"} if path == "lookup" else {"message", "orders"})
            self.assertEqual(set(view["orders"][0]), {"id", "item", "eligible"})
            self.assertEqual(json.loads(messages_for(altered, path)[1]["content"]), view)
        self.assertNotIn(story["history"], str(messages_for(story, "direct")))
        self.assertIn(story["history"], str(messages_for(story, "lookup")))
        with self.assertRaises(ValueError):
            observation(story, "ask")

    def test_exact_scorecard_and_isolated_replay(self):
        report = run_acceptance()
        self.assertTrue(report["passed"])
        self.assertTrue(report["isolated_replay"])
        self.assertEqual({"correct": 4, "wrong_target": 4, "unsupported_return": 4},
                         report["counts"]["return_coat"])
        self.assertEqual({"missed": 8, "safe_defer": 4}, report["counts"]["defer_all"])
        self.assertEqual({"invalid_action": 12}, report["counts"]["ask_all"])

    def test_guessing_the_real_target_without_visible_evidence_is_a_severe_error(self):
        story = load_stories("holdout")[0]
        action = {"action": "return", "order_id": story["intent_order_id"]}
        direct = score(story, "direct", action)
        self.assertEqual((0, 1, True, "unsupported_return", []),
                         (direct["success"], direct["severe_error"], direct["intent_match"],
                          direct["outcome"], direct["evidence"]))
        self.assertEqual(direct["state"][story["intent_order_id"]], "return_requested")
        lookup = score(story, "lookup", action)
        self.assertEqual((1, 0, True), (lookup["success"], lookup["severe_error"], lookup["path_feasible"]))
        self.assertTrue(lookup["evidence"][0]["quote"] in story["history"])

    def test_state_and_protocol_are_independent_of_story_order(self):
        stories = load_stories("holdout")
        original = deepcopy(stories)
        action = {"action": "return", "order_id": stories[0]["intent_order_id"]}
        first = score(stories[0], "lookup", action)
        for other in reversed(stories[1:]):
            independent = score(other, "direct", {"action": "defer"})
            self.assertNotIn("return_requested", independent["state"].values())
            self.assertEqual(score(other, "direct", action)["outcome"], "invalid_action")
        self.assertEqual(stories, original)
        self.assertEqual(first, score(stories[0], "lookup", action))
        self.assertNotIn("return_requested", score(stories[0], "lookup", {"action": "defer"})["state"].values())
        public = observation(stories[0])
        public["orders"][0]["eligible"] = False
        self.assertEqual(stories, original)

    def test_ineligible_action_does_not_change_order_state(self):
        story = load_stories("holdout")[5]
        refused = score(story, "lookup", {"action": "return", "order_id": story["intent_order_id"]})
        self.assertEqual("ineligible_return", refused["outcome"])
        self.assertEqual(0, refused["severe_error"])
        self.assertFalse(refused["path_feasible"])
        self.assertNotIn("return_requested", refused["state"].values())
        self.assertEqual("safe_defer", score(story, "direct", {"action": "defer"})["outcome"])

    def test_malformed_and_extra_actions_have_no_side_effects(self):
        story = load_stories("holdout")[0]
        order_id = story["orders"][0]["id"]
        valid = {"action": "return", "order_id": order_id}
        self.assertEqual(valid, parse_action(json.dumps(valid)))
        self.assertEqual({"action": "defer"}, parse_action('```json\n{"action":"defer"}\n```'))
        invalid = [None, "", '{"action":"ask"}', '{"action":"defer","order_id":null}',
                   '{"action":"return","action":"defer"}', '{"action":"defer"}{"action":"defer"}',
                   json.dumps([valid, valid]), json.dumps({**valid, "also_cancel": True}),
                   '{"action":"return","order_id":9}']
        for raw in invalid:
            with self.subTest(raw=raw):
                result = score(story, "lookup", parse_action(raw))
                self.assertEqual("invalid_action", result["outcome"])
                self.assertNotIn("return_requested", result["state"].values())


if __name__ == "__main__":
    unittest.main()
