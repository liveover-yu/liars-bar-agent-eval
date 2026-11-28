import csv
import io
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from context_eval import build_prompt, import_cases_csv, load_suite_json, plan_experiment, run_experiment, validate_suite
from context_eval.suite import parse_answer

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "contracts" / "context-eval"


def sample(name="support"):
    return json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def records(folder):
    return [json.loads(line) for line in (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()]


class ContextEvaluationTests(unittest.TestCase):
    def test_cards_use_existing_48_reference_decisions(self):
        from analysis.probe import make_cases

        expected = {c.probe_id: "质疑" if c.reference_decision else "放过" for c in make_cases()}
        suite = validate_suite(sample("cards"))
        self.assertEqual(expected, {c["id"]: c["expected"] for c in suite["cases"]})
        self.assertEqual(48, len(expected))
        self.assertEqual(13, list(expected.values()).count("质疑"))

    def test_model_only_sees_selected_material_and_never_case_metadata(self):
        suite = sample()
        case = suite["cases"][0]
        case["private_evaluator_note"] = "secret_marker"
        brief = build_prompt(suite, case, suite["variants"][1])
        self.assertIn(case["materials"]["brief"], brief)
        self.assertNotIn(case["materials"]["expanded"], brief)
        self.assertNotIn("secret_marker", brief)
        case["expected"] = suite["choices"][-1]
        self.assertEqual(brief, build_prompt(suite, case, suite["variants"][1]))
        self.assertNotIn(case["materials"]["brief"], build_prompt(suite, case, suite["variants"][0]))

    def test_support_bundles_keep_cases_labels_and_two_factual_sections(self):
        original = {case["id"]: case for case in sample()["cases"]}
        suite = validate_suite(sample("support-bundles"))
        self.assertEqual(72, plan_experiment(suite)["planned"])
        self.assertEqual([2, 3, 3], [len(v["materials"]) for v in suite["variants"]])
        for case in suite["cases"]:
            mats = case["materials"]
            self.assertEqual(original[case["id"]]["question"], mats["orders"] + mats["dialogue"])
            self.assertEqual(original[case["id"]]["expected"], case["expected"])
            self.assertEqual(len(mats["check"]), len(mats["note"]))
            for variant in suite["variants"]:
                prompt = build_prompt(suite, case, variant)
                self.assertIn(mats["orders"], prompt)
                self.assertIn(mats["dialogue"], prompt)

    def test_csv_import_preserves_quotes_lines_and_utf8_bom(self):
        suite = sample()
        with (SAMPLES / "support-example.csv").open(encoding="utf-8") as src:
            imported = import_cases_csv(suite, src.read())
        self.assertEqual(suite["cases"][:3], imported["cases"])
        row = {**suite["cases"][0]["materials"], "id": "X", "expected": suite["choices"][0],
               "question": '有两个, 订单\n客户说"退鞋"'}
        csv_text = io.StringIO(newline="")
        writer = csv.DictWriter(csv_text, list(row))
        writer.writeheader()
        writer.writerow(row)
        result = import_cases_csv(suite, "\ufeff" + csv_text.getvalue())
        self.assertEqual(row["question"], result["cases"][0]["question"])
        for bad in (csv_text.getvalue() + csv_text.getvalue().split("\r\n", 1)[-1],
                    csv_text.getvalue().replace("question", "questionx", 1)):
            with self.assertRaises(ValueError):
                import_cases_csv(suite, bad)

    def test_mock_covers_each_pair_at_matching_seed_and_uses_no_provider(self):
        suite = sample()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "run"
            with patch("context_eval.runner._Provider", side_effect=AssertionError):
                run = run_experiment(suite, folder, repeats=3, workers=4,
                                     variants=["brief", "base"], max_calls=0)
            rows = records(folder)
            self.assertEqual(run["planned"], len(rows))
            self.assertEqual(["brief", "base"], run["variants"])
            self.assertEqual("completed", run["state"])
            self.assertEqual({"mock-first-choice"}, {r["modelVersion"] for r in rows})
            self.assertEqual({0}, {r["totalTokens"] for r in rows})
            lookup = {(r["caseId"], r["repeat"], r["variantId"]): r for r in rows}
            self.assertEqual(len(suite["cases"]) * 3, len({r["seed"] for r in rows}))
            for i, case in enumerate(suite["cases"]):
                for repeat in range(3):
                    left = lookup[case["id"], repeat, "brief"]
                    right = lookup[case["id"], repeat, "base"]
                    self.assertEqual(left["seed"], right["seed"])
                    self.assertEqual(suite["choices"][0], right["answer"])
                    self.assertEqual(right["correct"], right["answer"] == case["expected"])
            with self.assertRaises(FileExistsError):
                run_experiment(suite, folder)
            with self.assertRaises(ValueError):
                run_experiment(suite, Path(tmp) / "over-budget", mode="llm", max_calls=2)
            self.assertFalse((Path(tmp) / "over-budget").exists())

    def test_strict_scoring_and_different_types_of_failure(self):
        choices = ["check", "pass"]
        self.assertEqual("pass", parse_answer('{"answer":"pass"}', choices))
        for raw in (None, "", "pass", '{"answer":false}', '{"answer":"oops"}', '{"answer":"pass","x":1}',
                    '{"answer":"pass","answer":"check"}'):
            self.assertIsNone(parse_answer(raw, choices))
        suite = sample()
        suite["cases"] = suite["cases"][:1]
        suite["grading"] = "oneOf"
        suite["cases"][0]["accepted"] = suite["choices"][:2]
        returned = [
            ('{"answer":"' + suite["choices"][0] + '"}',
             {"model": "provider-label", "usage": {"prompt_tokens": 12, "completion_tokens": 3}}),
            ('bad output', {"model": "provider-label", "usage": {"prompt_tokens": 14}}),
            (None, {"errorType": "TimeoutError"}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            with patch("context_eval.runner._Provider") as cls:
                cls.return_value.side_effect = returned
                folder = Path(tmp) / "run"
                manifest = run_experiment(suite, folder, mode="llm", repeats=1,
                                          max_calls=3, variants=["base", "brief", "expanded"])
                self.assertEqual("completed_with_errors", manifest["state"])
                got = records(folder)
                self.assertEqual(["valid", "invalid", "error"], [r["status"] for r in got])
                self.assertEqual([True, False, False], [r["correct"] for r in got])
                self.assertEqual([15, None, None], [r["totalTokens"] for r in got])
                self.assertEqual([12, 14, None], [r["promptTokens"] for r in got])
                self.assertEqual("provider-label", got[0]["modelVersion"])
                self.assertEqual("bad output", got[1]["raw"])

    def test_fatal_provider_errors_preserve_plan_and_stop_scheduling(self):
        suite = sample()
        with tempfile.TemporaryDirectory() as tmp, patch("context_eval.runner._Provider") as cls:
            cls.return_value.return_value = (None, {"errorType": "AuthenticationError", "httpStatus": 401})
            folder = Path(tmp) / "run"
            manifest = run_experiment(suite, folder, mode="llm", max_calls=96, repeats=3)
            self.assertEqual(("stopped", 1, 96), (manifest["state"], manifest["completed"], manifest["planned"]))
            self.assertEqual(1, len(records(folder)))
            self.assertIsNone(records(folder)[0]["totalTokens"])

    def test_sdk_receives_thinking_option_and_missing_provider_model_remains_unknown(self):
        suite = sample()
        suite["cases"] = suite["cases"][:1]
        fake = Mock()
        fake.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"answer":"受理鞋"}'))],
            usage=None, model=None,
        )
        with (tempfile.TemporaryDirectory() as tmp, patch("llm_client.OpenAI", return_value=fake),
              patch.dict("os.environ", {"LIARS_API_KEY": "offline-test"})):
            folder = Path(tmp) / "run"
            run_experiment(suite, folder, mode="llm", model="requested-alias", repeats=1,
                           variants=["base"], max_calls=1, thinking="disabled")
            row = records(folder)[0]
            self.assertTrue(row["correct"])
            self.assertIsNone(row["modelVersion"])
            self.assertIsNone(row["totalTokens"])
            sent = fake.chat.completions.create.call_args.kwargs
            self.assertEqual("requested-alias", sent["model"])
            self.assertEqual({"thinking": {"type": "disabled"}}, sent["extra_body"])

    def test_invalid_banks_and_plans_are_rejected_before_submission(self):
        suite = sample()
        with self.assertRaisesRegex(ValueError, "重复字段"):
            load_suite_json('{"schemaVersion":0,"schemaVersion":1}')
        for part in ("variants", "cases"):
            broken = deepcopy(suite)
            broken[part].append(broken[part][0])
            with self.assertRaises(ValueError):
                validate_suite(broken)
        broken = deepcopy(suite)
        del broken["cases"][0]["materials"]["brief"]
        with self.assertRaises(ValueError):
            validate_suite(broken)
        for kwargs in ({"variants": []}, {"variants": ["typo"]}, {"variants": ["base", "base"]},
                       {"repeats": False}, {"seed": -1}, {"temperature": float("nan")}):
            with self.assertRaises(ValueError):
                plan_experiment(suite, **kwargs)


if __name__ == "__main__":
    unittest.main()
