import json
import tempfile
import unittest
from pathlib import Path

from queryquota.experiment import CALLS, collect, verify


class ArchiveTest(unittest.TestCase):
    def test_mock_and_tampered_raw_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "mock")
            with self.assertRaises(ValueError):
                collect(folder, max_calls=CALLS - 1)
            self.assertFalse(folder.exists())
            collect(folder)
            self.assertEqual(verify(folder)["verified"], 200)
            with self.assertRaises(FileExistsError):
                collect(folder)
            archive = folder / "records.jsonl"
            lines = archive.read_text(encoding="utf-8").splitlines()
            row = json.loads(lines[0])
            row["messages"][1]["content"] = "意外附带前一单资料"
            lines[0] = json.dumps(row)
            archive.write_text("\n".join(lines), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "无法复算"):
                verify(folder)
