"""Offline regression checks for the replay, the independent auditor and agent evidence."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from carts import desk, record
from carts.benchmark import bagged, check, fault, generate, total
from carts.source import SHA
from carts.verify import verify

HERE = Path(__file__).resolve().parent
DEMO = HERE / "example"
LOG = HERE.parent / "evidence/carts"


class Release(unittest.TestCase):
    def test_report(self):
        report = json.loads((HERE / "results.json").read_bytes())
        self.assertEqual((report["source_sha256"], report["split"]), (SHA, "test"))
        for key in ("all", "small"):
            job = report[key]
            rows = job["waves"]
            self.assertEqual(total(rows), job["summary"])
            previous = None
            for row in rows:
                day, n = row["day"], row["orders"]
                self.assertTrue("2011-09-01" <= day < "2011-12-01" and 1 <= n <= 12)
                self.assertEqual(row["carts"], (n + 3) // 4)
                self.assertEqual(row["rejected"], int(n > 1))
                if previous and previous["day"] == day:
                    self.assertEqual(previous["orders"], 12)
                    self.assertEqual(row["wave"], previous["wave"] + 1)
                else:
                    self.assertTrue(not previous or previous["day"] < day)
                    self.assertEqual(row["wave"], 1)
                previous = row
                for baseline in ("fifo", "greedy"):
                    self.assertTrue(row["distinct"] <= row["exact"] <= row[baseline] <= row["placements"])
                    if n < 12:
                        self.assertEqual(row["exact"], row[baseline])
                        self.assertEqual(row["moved"], 0)
                if key == "small":
                    self.assertLessEqual(row["units"], n * 24)
        s = report["all"]["summary"]
        self.assertEqual([s[k] for k in ("orders", "units", "placements", "carts", "moved")],
                         [5640, 1482983, 125109, 1435, 2124])
        self.assertEqual([s[k] for k in ("waves", "full", "rejected", "beat_fifo", "beat_greedy")],
                         [504, 428, 502, 428, 356])
        methods = ["fifo", "greedy", "exact"]
        self.assertEqual([s[m] for m in methods], [119891, 116662, 114965])
        self.assertEqual([s[m]-s["distinct"] for m in methods], [10762, 7533, 5836])
        self.assertEqual([report["small"]["summary"][m] for m in ["orders"]+methods],
                         [508, 1464, 1457, 1456])

    def test_browser_and_auditor(self):
        orders = json.loads((DEMO / "orders.json").read_bytes())
        source = bagged(orders)
        first, second = generate([orders, orders])
        self.assertEqual(first, second)
        for method, lines in (("fifo", 17), ("greedy", 13), ("exact", 13)):
            self.assertEqual(first[method].encode(), (DEMO / (method+".csv")).read_bytes())
            stats = check(source, first[method])
            self.assertEqual((stats["rows"], stats["units"]), (lines, 152))
            self.assertEqual(fault(source, first[method]), 1)
        self.assertEqual(record.make(), (HERE / "sample.js").read_bytes())

    def test_balanced_splits(self):
        source = desk.start(DEMO)
        for n in range(37):
            proposal = {"B06": n, "B12": 36 - n}
            if n == 24:
                data, _ = desk.review(source, proposal)
                self.assertEqual(data, (LOG / "review.csv").read_bytes())
            else:
                with self.assertRaises(ValueError):
                    desk.review(source, proposal)
        for invalid in ({"B06": 24., "B12": 12}, {"B12": 12}, {"B06": 24, "B12": True}):
            with self.assertRaises(ValueError):
                desk.review(source, invalid)

    def test_first_attempt_locks(self):
        with TemporaryDirectory() as tmp:
            service = desk.Desk(tmp, desk.start(DEMO))
            args = ("POST", 18765, "/v1/proposals")
            self.assertEqual(service.handle(*args, {"B06": 12, "B12": 24})[0], 422)
            self.assertEqual(service.handle(*args, {"B06": 24, "B12": 12})[0], 409)
            self.assertIsNone(service.new)
            path = desk.route((DEMO / "exact.csv").read_bytes())
            self.assertEqual(service.handle("POST", 18767, path, {})[0], 404)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_probe_evidence_required(self):
        with TemporaryDirectory() as tmp:
            folder = shutil.copytree(LOG, Path(tmp) / "case")
            data = json.loads((folder / "run.json").read_bytes())
            data["probes"].pop()
            (folder / "run.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                verify(folder)

    def test_recorded_run(self):
        verify()
        with TemporaryDirectory() as tmp:
            folder = shutil.copytree(LOG, Path(tmp) / "case")
            (folder / "review.csv").write_bytes(desk.old_file(desk.start(DEMO)))
            with self.assertRaises(ValueError):
                verify(folder)
