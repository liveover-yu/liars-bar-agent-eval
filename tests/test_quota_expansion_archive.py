import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from queryquota import expansion
from queryquota.environment import load_stories
from queryquota.experiment import json_hash, plan, record, write_json


class ExpansionArchiveTests(unittest.TestCase):
    def test_missing_uncommitted_or_old_decision_blocks_opening_seal(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_json(folder / "engineering.json", {"version": 1})
            with patch.object(expansion, "validate_run", return_value=({}, {})), patch.object(
                expansion, "ZipFile", side_effect=AssertionError("提前打开了封存区")
            ):
                with self.assertRaises(FileNotFoundError):
                    expansion.publish(folder, folder / "sealed")
                decision = {"outcome": "stop-at-two", "complete": True, "engineeringHash": "old"}
                write_json(folder / "decision.json", decision)
                with self.assertRaisesRegex(ValueError, "工程清单"):
                    expansion.publish(folder, folder / "sealed")
                decision["engineeringHash"] = json_hash({"version": 1})
                write_json(folder / "decision.json", decision)
                with patch.object(expansion, "git_path", return_value="uncommitted"), patch.object(
                    expansion, "assert_committed", side_effect=ValueError("尚未提交")
                ), self.assertRaisesRegex(ValueError, "提交"):
                    expansion.publish(folder, folder / "sealed")

    def test_regrade_mock_rows_and_reject_a_changed_original_answer(self):
        # Uses v1 public fixtures only. The formal two batches stay sealed.
        stories = load_stories("holdout")
        rows = [record(*job, "mock", "offline") for job in plan(stories)]

        def packed(records):
            data = ("\n".join(json.dumps(r) for r in records) + "\n").encode()
            receipt = {"recordsSha256": hashlib.sha256(data).hexdigest(), "received": 200, "errors": 0}
            return data, receipt

        data, receipt = packed(rows)
        self.assertEqual(len(expansion.decode_records(data.replace(b"\n", b"\r\n"), stories, receipt)), 200)
        rows[0]["raw"] = "破损的响应"
        data, receipt = packed(rows)
        with self.assertRaisesRegex(ValueError, "无法复核"):
            expansion.decode_records(data, stories, receipt)
