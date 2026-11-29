import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from queryquota.allocation import route_online
from queryquota.expansion_report import BATCHES, NEW_PHRASE, analyze, revised_route, write_report


def fixture(early_counts, gains_by_batch=None):
    """早到的额外字面信号挤出末尾按名额选中的单，结果由合成收益表指定。"""
    batches, records = {}, {}
    gains_by_batch = gains_by_batch or {}
    for name, count in zip(BATCHES, early_counts):
        stories, rows = [], []
        for i in range(20):
            normal_ref = i == 15
            literal = i < count or i == 19
            message = NEW_PHRASE if literal else "接着前一段说的办" if normal_ref else "申请办理"
            stories.append({"id": f"{name}-{i}", "message": message,
                            "family_id": f"{name}-family-{i}", "refersBack": literal or normal_ref,
                            "feasible": True})
            for rep in range(1, 6):
                gain = gains_by_batch.get(name, {}).get(i, 0)
                if isinstance(gain, tuple):
                    gain = gain[rep-1]
                for path in ("direct", "lookup"):
                    success = int(gain == (1 if path == "lookup" else -1))
                    rows.append({"storyId": f"{name}-{i}", "path": path, "repeat": rep, "status": "valid",
                                 "totalTokens": 15 if path == "lookup" else 10,
                                 "modelVersion": "offline-fixture",
                                 "score": {"success": success, "severe_error": 0,
                                           "outcome": "correct" if success else "missed"}})
        batches[name], records[name] = stories, rows
    return batches, records


class ExpansionReportTests(unittest.TestCase):
    def test_frozen_route_and_inputs_remain_untouched(self):
        stories = [{"id": "first", "message": NEW_PHRASE, "history": "上次那件"},
                   {"id": "second", "message": "常规", "history": NEW_PHRASE},
                   {"id": "third", "message": "常规"}, {"id": "fourth", "message": "常规"}]
        original = deepcopy(stories)
        old = route_online(stories, 2)
        self.assertFalse(old[0]["selected"])
        new = revised_route(stories, 2)
        self.assertTrue(new[0]["selected"])
        self.assertEqual(new[0]["signal"], ["引用之前的记录"])
        self.assertFalse(new[1]["selected"])
        self.assertEqual(original, stories)
        self.assertEqual(old, route_online(stories, 2))
        for quota in range(5):
            self.assertEqual(sum(r["selected"] for r in revised_route(stories, quota)), quota)

    def write(self, batches, records):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            report = write_report(p, batches, records)
            self.assertEqual(report, json.loads((p / "report.json").read_text(encoding="utf-8")))
            return report, (p / "report.md").read_text(encoding="utf-8"), (p / "ledger.md").read_text(encoding="utf-8")

    def test_zero_swaps_due_to_forcing_and_natural_wording(self):
        b, records = fixture((0, 0))
        report, md, ledger = self.write(b, records)
        self.assertEqual(report["totalSwaps"], 0)
        self.assertEqual(report["reportBand"], "none")
        self.assertIn("两条规则在这两批选中的订单相同", md)
        self.assertNotIn("等权描述均值", md)
        for result in report["batches"].values():
            self.assertEqual(result["reasonCounts"]["命中精确字串，原规则本就被迫查阅"], 1)
            self.assertEqual(result["reasonCounts"]["指向前文，未命中精确字串"], 1)
        self.assertIn("batch-a/records.jsonl#L1)", ledger)

    def test_one_swap_keeps_raw_values_but_hides_mean(self):
        b, records = fixture((1, 0))
        for row in records[BATCHES[0]]:
            if row["storyId"].endswith("-0") and row["path"] == "lookup":
                row["score"].update(success=1, outcome="correct")
        # Completion order may differ from scheduling order.
        records[BATCHES[0]].reverse()
        report, md, _ = self.write(b, records)
        a = report["batches"][BATCHES[0]]
        self.assertEqual(report["reportBand"], "limited")
        self.assertEqual(a["added"], ["batch-a-0"])
        self.assertEqual(a["displaced"], ["batch-a-14"])
        self.assertEqual(report["equalWeightMean"], 0.5)
        self.assertNotIn("等权描述均值", md)
        self.assertNotIn("0.5", md)
        self.assertIn("被挤出", md)
        for rep in a["repeats"]:
            self.assertEqual(rep["delta"], 1)
            self.assertEqual(rep["randomMean"], 0.3)
            self.assertEqual(rep["old"]["tokens"], 230)
        for s in a["stories"]:
            for sample in s["samples"]:
                for path in ("direct", "lookup"):
                    row = records["batch-a"][sample[path+"Line"]-1]
                    self.assertEqual((row["storyId"], row["path"], row["repeat"]),
                                     (s["storyId"], path, sample["repeat"]))

    def test_high_exposure_opposing_directions_and_identity(self):
        b, rows = fixture((2, 1), {"batch-a": {0: 1, 1: 1}, "batch-b": {0: (-1, -1, 0, -1, -1)}})
        result, md, _ = self.write(b, rows)
        self.assertEqual(result["totalSwaps"], 3)
        self.assertTrue(result["oppositeDirections"])
        self.assertEqual(result["batches"]["batch-a"]["meanDelta"], 2)
        self.assertEqual(result["batches"]["batch-b"]["meanDelta"], -0.8)
        self.assertIn("两批方向相反", md)
        self.assertIn("等权描述均值", md)
        for batch in result["batches"].values():
            for rep in batch["repeats"]:
                self.assertEqual(rep["addedGains"]["sum"] - rep["displacedGains"]["sum"],
                                 rep["revised"]["correct"] - rep["old"]["correct"])

    def test_overlapping_old_signal_exhaustion_and_missing_usage(self):
        b, rows = fixture((0, 0))
        for s in b["batch-a"][:6]:
            s["message"] = "上次来过"
        b["batch-a"][0]["message"] += NEW_PHRASE
        b["batch-a"][0]["refersBack"] = True
        for row in rows["batch-a"]:
            row["totalTokens"] = None
        result = analyze(b, rows)
        batch = result["batches"]["batch-a"]
        self.assertEqual(batch["reasonCounts"]["命中精确字串，原规则本就命中"], 1)
        self.assertEqual(batch["reasonCounts"]["命中精确字串，额度已尽"], 1)
        self.assertEqual(batch["audit"]["tokenRecordsMissing"], 200)
        self.assertIsNone(batch["audit"]["observedTokens"])
        self.assertIsNone(batch["repeats"][0]["old"]["tokens"])

    def test_zero_after_an_actual_swap_reports_its_mechanism(self):
        b, rows = fixture((1, 0), {"batch-a": {0: (1, 0, 0, -1, 1), 14: (1, 0, 0, -1, 1)}})
        result, md, _ = self.write(b, rows)
        self.assertEqual(result["totalSwaps"], 1)
        self.assertIn("两侧查询收益总和相同（各 +1 单）", md)
        self.assertIn("两侧各单查询收益全为零", md)
        self.assertIn("两侧查询收益总和相同（各 -1 单）", md)
        self.assertNotIn("等权描述均值", md)

    def test_missing_duplicate_error_or_overlapping_batches_rejected(self):
        for kind in ("missing", "duplicate", "error", "families", "coverage", "batch"):
            b, rows = fixture((1, 1))
            a = rows["batch-a"]
            if kind == "missing":
                a.pop()
            elif kind == "duplicate":
                a[-1] = a[0]
            elif kind == "error":
                a[0]["status"] = "error"
            elif kind == "families":
                b["batch-b"][0]["family_id"] = b["batch-a"][0]["family_id"]
            elif kind == "coverage":
                for stories in b.values():
                    for story in stories:
                        story["refersBack"] = False
            else:
                rows.pop("batch-b")
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                analyze(b, rows)
