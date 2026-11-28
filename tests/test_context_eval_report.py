from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from context_eval.report import build_report, write_report
from context_eval.runner import run_experiment


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.suite = {"id": "support", "title": "客服 <&> 场景", "cases": [{"id": "one"}, {"id": "two"}],
                      "variants": [{"id": "A", "title": "简写"}, {"id": "B", "title": "详写"}]}
        self.manifest = {"suiteId": "support", "caseIds": ["one", "two"], "variants": ["A", "B"],
                         "repeats": 2, "mode": "llm", "model": "unit-test", "planned": 8}

    def row(self, variant, case, repeat, *, correct=False, status="valid", tokens=(8, 2)):
        return {"caseId": case, "variantId": variant, "repeat": repeat, "correct": correct,
                "status": status, "answer": "a" if correct else "b", "mode": self.manifest["mode"],
                "prompt": "input", "promptTokens": tokens[0], "completionTokens": tokens[1]}

    def test_pairs_use_identical_cases_and_repeats_but_distinguish_missing_from_wrong(self):
        rows = [self.row("A", "one", 0), self.row("B", "one", 0, correct=True, tokens=(20, 2)),
                self.row("A", "two", 0, correct=True), self.row("B", "two", 0, tokens=(20, 2)),
                self.row("A", "one", 1, correct=True), self.row("B", "one", 1, status="invalid", tokens=(20, 2)),
                self.row("B", "two", 1, status="error", tokens=(None, None))]
        result = build_report(self.manifest, self.suite, reversed(rows))
        a, b = result["variants"]
        self.assertEqual((a["missing"], b["invalid"], b["errors"]), (1, 1, 1))
        self.assertEqual([a["accuracy"], b["accuracy"]], [.5, .25])
        self.assertEqual([r["accuracy"] for r in b["repeatAccuracy"]], [.5, 0])
        self.assertIsNone(a["usage"]["total"]["meanPerPlanned"])
        self.assertEqual(a["usage"]["total"]["knownSum"], 30)
        self.assertEqual(b["usage"]["total"]["unknownRecords"], 1)
        pair = result["comparisons"][0]
        self.assertEqual([pair[k] for k in ("wrongToRight", "rightToWrong", "unscored")], [1, 1, 2])
        self.assertEqual(pair["changes"][0]["caseId"], "one")
        self.assertEqual(pair["accuracyDeltaPp"], -25)
        self.assertIsNone(pair["totalTokensChangePct"])

    def test_measured_token_change_includes_outputs_and_keeps_real_zero(self):
        rows = [self.row(v, case, repeat, correct=v == "A", tokens=(8 if v == "A" else 10, 2))
                for v in ["A", "B"] for case in ["one", "two"] for repeat in [0, 1]]
        result = build_report(self.manifest, self.suite, rows)
        self.assertAlmostEqual(result["comparisons"][0]["totalTokensChangePct"], 20)
        for row in rows:
            row["promptTokens"] = row["completionTokens"] = 0
        summary = build_report(self.manifest, self.suite, rows)
        self.assertEqual(summary["variants"][0]["usage"]["total"]["meanPerPlanned"], 0)
        self.assertIsNone(summary["comparisons"][0]["totalTokensChangePct"])

    def test_duplicates_foreign_samples_and_fake_correctness_are_rejected(self):
        row = self.row("A", "one", 0)
        for bad in ([row, row], [dict(row, repeat=2)], [dict(row, mode="mock")],
                    [dict(row, status="invalid", correct=True)], [dict(row, caseId="other")],
                    [dict(row, completionTokens=-1)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build_report(self.manifest, self.suite, bad)

    def test_svg_inputs_and_repeatable_files(self):
        self.manifest["mode"] = "mock"
        self.suite["variants"][0]["title"] = "A & <script>中文</script>"
        rows = [self.row(v, case, rep, correct=True, tokens=(0, 0))
                for v in ["A", "B"] for case in ["one", "two"] for rep in [0, 1]]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")
            (directory / "suite.json").write_text(json.dumps(self.suite), encoding="utf-8")
            (directory / "records.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result = write_report(directory)
            self.assertEqual(result, json.loads((directory / "report.json").read_text(encoding="utf-8")))
            before = (directory / "accuracy-tokens.svg").read_bytes()
            for path in directory.glob("*.svg"):
                root = ET.fromstring(path.read_bytes())
                self.assertNotIn("{http://www.w3.org/2000/svg}script", [node.tag for node in root.iter()])
                self.assertIn("本地模拟", "".join(root.itertext()))
            write_report(directory)
            self.assertEqual(before, (directory / "accuracy-tokens.svg").read_bytes())

    def test_frozen_snapshot_and_raw_answer_are_checked_before_aggregation(self):
        suite = {"schemaVersion": 1, "id": "qa", "title": "QA", "instructions": "choose an option",
                 "choices": ["first", "second", "third"], "grading": "oneOf",
                 "variants": [{"id": "base", "title": "Base", "materials": []},
                              {"id": "extra", "title": "Extra", "materials": ["note"]}],
                 "cases": [{"id": "c", "question": "Choose", "expected": "second",
                            "accepted": ["first", "second"], "materials": {"note": "More"}}]}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "run"
            plan = run_experiment(suite, directory, repeats=1)
            rows = [json.loads(line) for line in (directory / "records.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertTrue(all(v["correct"] == 1 for v in build_report(plan, suite, rows)["variants"]))
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                build_report(plan, dict(suite, title="changed"), rows)
            with self.assertRaisesRegex(ValueError, "实际输入"):
                build_report(plan, suite, [dict(rows[0], prompt="altered")])
            with self.assertRaisesRegex(ValueError, "成绩"):
                build_report(plan, suite, [dict(rows[0], raw='{"answer":"third"}')])
