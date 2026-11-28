import json
import tempfile
import unittest
from collections import Counter
from itertools import combinations
from math import comb
from pathlib import Path
from xml.etree import ElementTree

from queryquota.allocation import route_online, visible_signals
from queryquota.report import analyze_batch, exact_distribution, write_report


class QuotaReportTests(unittest.TestCase):
    def setUp(self):
        self.stories = [{"id": str(i), "family_id": f"hold-{i}", "ambiguous": i < 10,
                         "feasible": i != 19, "message": "退货 <&>" + ("那件" if i < 6 else "")}
                        for i in range(20)]
        self.dev = [{"family_id": "dev", "message": "上次说错"}]
        self.rows = []
        for r in range(1, 6):
            for s in self.stories:
                for p in ("direct", "lookup"):
                    # Odd draws benefit from checking early cases; even draws have the reverse effect.
                    correct = int(s["feasible"] and ((r % 2 == 1) == (p == "lookup")) and int(s["id"]) < 6)
                    reason = "correct" if correct else "missed" if s["feasible"] else "safe_defer"
                    self.rows.append({"storyId": s["id"], "repeat": r, "path": p, "status": "valid",
                                      "totalTokens": 12 if p == "lookup" else 8,
                                      "score": {"success": correct, "outcome": reason, "severe_error": 0,
                                                "feasible": s["feasible"], "path_feasible": s["feasible"] and
                                                (correct or p == "lookup")}})

    def test_allocations_use_public_utterance_and_distinguish_forced_from_capped(self):
        for s in self.stories:
            s["history"] = "上次那个"
            s["message"] = "常规退货"
        self.stories[-1]["message"] = "就那个"
        route = route_online(self.stories, 6)
        self.assertEqual(sum(d["selected"] for d in route), 6)
        self.assertEqual(sum(d["forced"] for d in route), 6)
        self.assertEqual(sum(d["overrodeRule"] for d in route), 5)
        self.assertTrue(route[-1]["signal"])
        self.assertFalse(route[0]["signal"])
        self.assertEqual(visible_signals(""), [])
        self.stories[0]["message"] = "上次那件"
        route = route_online(self.stories, 1)
        self.assertTrue(route[-1]["overrodeRule"])
        self.assertFalse(route[-1]["forced"])

    def test_conditional_distribution_counts_ties_and_negative_gains(self):
        self.assertEqual(exact_distribution(2, [-1, 0, 1, 1], 2), Counter({1: 1, 2: 2, 3: 2, 4: 1}))
        self.assertEqual(exact_distribution(4, [0] * 20, 6), {4: 38760})

    def test_ledger_reconstructs_every_conditional_comparison(self):
        report = analyze_batch(self.stories, self.rows, development_stories=self.dev)
        p = report["primary"]
        self.assertEqual(p["dValues"], [4.2, -4.2, 4.2, -4.2, 4.2])
        self.assertEqual(p["direction"], "五次采样方向不一致")
        self.assertAlmostEqual(p["meanD"], .84)
        self.assertEqual(p["oracle"]["gains"], [6, 0, 6, 0, 6])
        self.assertEqual(p["ambiguity"]["dValues"], p["dValues"])
        self.assertEqual(p["forced"]["randomExpected"], .4)
        self.assertEqual(p["forced"]["ruleCount"], 0)
        self.assertTrue(report["coverage"]["exposureWarning"])
        self.assertEqual(report["audit"]["rulePathTokens"], [184] * 5)
        self.assertEqual(report["audit"]["randomExpectedPathTokens"], [184] * 5)
        self.assertEqual(report["audit"]["observedTotalTokens"], 2000)
        for i, r in enumerate(p["repeats"]):
            self.assertEqual(sum(h["count"] for h in r["histogram"]), 38760)
            self.assertAlmostEqual(sum(s["samples"][i]["contribution"] for s in p["stories"]), r["d"])
            for group in ("random", "rule"):
                summary = r["outcomes"][group]
                self.assertAlmostEqual(sum(summary[k] for k in ("correct", "infeasible", "voluntarySkip",
                                                                "quotaExhausted", "executionFailure")), 20)
        self.assertEqual([s["quota"] for s in report["sensitivity"]], [2, 10])
        self.assertEqual(p["stories"][0]["samples"][0]["lookupLine"], 2)

    def test_random_exhaustion_and_forced_gain_match_literal_allocation_replay(self):
        report = analyze_batch(self.stories, self.rows, development_stories=self.dev)
        p = report["primary"]
        r = p["repeats"][0]
        gains = [s["samples"][0]["gain"] for s in p["stories"]]
        total_forced, forced_gain, exhausted_misses = 0, 0, 0
        for draws in combinations(range(20), 6):
            selected = set(draws)
            remaining = 6
            for i in range(20):
                if i in selected:
                    if remaining == 20 - i:
                        total_forced += 1
                        forced_gain += gains[i]
                    remaining -= 1
                elif remaining == 0 and i < 19:
                    exhausted_misses += 1
        self.assertAlmostEqual(total_forced / comb(20, 6), p["forced"]["randomExpected"])
        self.assertAlmostEqual(forced_gain / comb(20, 6), r["randomForcedGain"])
        self.assertAlmostEqual(exhausted_misses / comb(20, 6), r["outcomes"]["random"]["quotaExhausted"])

    def test_incomplete_and_duplicate_data_cannot_be_reported(self):
        for rows in (self.rows[:-1], [*self.rows, self.rows[-1]],
                     [dict(self.rows[0], status="error"), *self.rows[1:]]):
            with self.assertRaises(ValueError):
                analyze_batch(self.stories, rows, development_stories=self.dev)
        with self.assertRaises(ValueError):
            analyze_batch(self.stories, self.rows, development_stories=self.stories)

    def test_ties_and_repeatable_artifacts_with_missing_metadata(self):
        for row in self.rows:
            row["score"].update(success=0, outcome="invalid_action")
            row["status"] = "invalid"
            row["totalTokens"] = None
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name, obj in (("stories", self.stories), ("development", self.dev),
                              ("manifest", {"backend": "本地 <&>"})):
                (directory / f"{name}.json").write_text(json.dumps(obj), encoding="utf-8")
            (directory / "records.jsonl").write_text("\n".join(map(json.dumps, self.rows)), encoding="utf-8")
            report = write_report(directory)
            self.assertEqual(report, json.loads((directory / "report.json").read_text(encoding="utf-8")))
            r = report["primary"]["repeats"][0]
            self.assertEqual((r["midrank"], r["tieFraction"], r["d"]), (.5, 1, 0))
            self.assertEqual(report["audit"]["unknownTokenRecords"], 200)
            self.assertEqual(report["audit"]["rulePathTokens"], [None] * 5)
            self.assertIsNone(report["audit"]["observedTotalTokens"])
            figure = (directory / "quota-summary.svg").read_bytes()
            self.assertIn("本地 <&>", "".join(ElementTree.fromstring(figure).itertext()))
            self.assertIn("可办未办率", (directory / "report.md").read_text(encoding="utf-8"))
            write_report(directory)
            self.assertEqual(figure, (directory / "quota-summary.svg").read_bytes())


if __name__ == "__main__":
    unittest.main()
