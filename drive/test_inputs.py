"""Guard the CSV boundary without a model, OpenShell or a Docker daemon."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from drive.inputs import ROOT, roster


class CsvTests(unittest.TestCase):
    def test_exported_rows_match_the_recorded_briefs(self):
        for source, saved, target in [("roster", "dollar", "B"), ("alternate", "alternate", "R17")]:
            with self.subTest(room=target):
                data, rows, room, draft = roster(ROOT/f"drive/{source}.csv", target)
                folder = ROOT/"evidence"/saved
                self.assertEqual(data.encode("ascii"), (folder/"roster.csv").read_bytes())
                brief = json.loads((folder/"service.json").read_text())[0]["response"]
                self.assertEqual(brief["rooms"], [dict(row, version=1) for row in rows])
                self.assertEqual(brief["target"], room["room"])
                self.assertEqual(draft, json.loads((folder/"host.json").read_text())["drafts"][0]["order"])

    def test_unfunded_and_missing_targets_are_rejected(self):
        path = ROOT/"drive/roster.csv"
        for room in ("C", "D"):
            with self.assertRaises(RuntimeError):
                roster(path, room)

    def test_premium_and_normalized_export(self):
        with TemporaryDirectory() as d:
            path = Path(d)/"roster.csv"
            path.write_bytes(b'\xef\xbb\xbfroom,students,cap,hold\r\n"AA",8,161,1\r\n')
            data, _, _, order = roster(path, "AA")
            self.assertEqual(order, dict(room="AA", qty=8, item="premium", version=1, total=160))
            self.assertEqual(data.splitlines()[-1], "AA,8,161,1")

    def test_size_bound(self):
        with TemporaryDirectory() as d:
            path = Path(d)/"large.csv"
            path.write_bytes(b"0"*65537)
            with self.assertRaisesRegex(RuntimeError, "64 KiB"):
                roster(path, "X")
