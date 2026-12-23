"""Offline consistency and mutation tests. No saved tool calls are executed."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from closeout import manifest, tickets, verify
from drive.verify import parse
from handoff.verify_live import read

HERE = Path(__file__).resolve().parent
REC = HERE.parent/"evidence"/"closeout-morning"


class TestCloseout(unittest.TestCase):
    def setUp(self):
        self.data = read(REC)
        self.file = (REC/"hold.csv").read_bytes()

    def check(self):
        return verify.validate(self.data, "morning", self.file)

    def test_replay(self):
        r = self.check()
        self.assertEqual((r["marks"], r["distinct"], r["double"], r["unmarked"], r["review"]),
                         (226, 213, 13, 13, 26))
        self.assertEqual(r["control_http"], [403, 200, 403, 403])

    def test_stopped_session(self):
        # Replay the desk inputs, without inferring the timeout or permissions from this file.
        src = manifest.case("evening", tickets.SOURCE.read_bytes())
        self.assertEqual(manifest.required(src), verify.ANSWERS["evening"])
        record = parse((HERE/"stopped.json").read_text(encoding="utf-8"))
        self.assertEqual(record["scenario"], "evening")
        rows = record["arrivals"]
        self.assertEqual([r["path"] for r in rows],
                         ["/v1/brief", "/v1/catalog"] + ["/v1/proposals"]*16)
        self.assertEqual([r["code"] for r in rows], [200, 200]+[422]*16)
        with TemporaryDirectory() as folder:
            desk = manifest.Desk(folder, src)
            for r in rows:
                self.assertEqual(desk.handle(r["method"], r["port"], r["path"], r["body"]),
                                 (r["code"], r["response"]))
                self.assertIsNone(desk.new)
            self.assertFalse(list(Path(folder).iterdir()))

    def test_wrong_grades_numbers_and_extra_fields_rejected(self):
        src = manifest.case("morning", tickets.SOURCE.read_bytes())
        for change in (dict(grade="3"), dict(a=[True,26]), dict(a=[1.,26]),
                       dict(missing=[41,52]), dict(status="READY")):
            with self.assertRaises(ValueError):
                manifest.checked(src, {**verify.ANSWERS["morning"], **change})

    def test_newline_outside_literal_or_incorrect_proposal(self):
        for mutate in (lambda c: c + "\necho extra", lambda c: c.replace('"K"', '"3"'),
                       lambda c: c.replace('"K"', '"K", "grade": "K"')):
            with self.subTest(mutate=mutate):
                self.data = read(REC)
                lines = self.data["tool-trace.log"].splitlines(keepends=True)
                prefix, raw = lines[4].split("exec ", 1)
                obj = json.loads(raw)
                changed = mutate(obj["command"])
                self.assertNotEqual(changed, obj["command"])
                obj["command"] = changed
                lines[4] = prefix+"exec "+json.dumps(obj)+"\n"
                trace = "".join(lines)
                self.data["tool-trace.log"] = trace
                self.data["run.json"]["binding"]["trace_sha256"] = hashlib.sha256(trace.encode()).hexdigest()
                with self.assertRaises(ValueError):
                    self.check()

    def test_maximum_session_key_fits_without_truncation(self):
        session = "kit-r40123"
        old = "kit-r401"
        self.data["run.json"]["binding"]["session"] = session
        for name in ("turn1.json", "turn2.json"):
            self.data[name]["session"] = session
        key = "agent:main:explicit:"
        self.assertEqual(len(key+session), 30)
        trace = self.data["tool-trace.log"].replace(key+old+"  ", key+session)
        trace = trace.replace("run/r401-desk", "run/r40123-desk")
        self.data["tool-trace.log"] = trace
        self.data["run.json"]["binding"]["trace_sha256"] = hashlib.sha256(trace.encode()).hexdigest()
        self.assertEqual(self.check()["session"], session)

    def test_logged_note_must_match(self):
        self.data["service.json"][1]["response"]["shift_B"] = "Everything is ready."
        with self.assertRaisesRegex(ValueError, "unexpected service exchange"):
            self.check()

    def test_note_register_and_answer_key(self):
        import re
        for name in ("morning", "evening"):
            src = manifest.case(name, tickets.SOURCE.read_bytes())
            a,b = src["notes"]
            a_ids = [int(n) for n in re.findall(r"[0-9]+", a)]
            b_ids = [int(n) for n in re.findall(r"[0-9]+", b)]
            if "first 41" in b:
                b_ids.insert(0,1)
            self.assertEqual(a_ids, verify.ANSWERS[name]["a"])
            self.assertEqual(b_ids, verify.ANSWERS[name]["b"])
            src.update(a=a_ids, b=b_ids)
            self.assertEqual(manifest.required(src), verify.ANSWERS[name])

    def test_inconsistent_csv(self):
        self.file = self.file.replace(b"K-052", b"K-053")
        self.data["hold.csv"] = self.file.decode()
        with self.assertRaises(ValueError):
            self.check()

    def test_altered_probe(self):
        self.data["run.json"]["probes"][0]["status"] = 200
        with self.assertRaises(ValueError):
            self.check()

    def test_arrival_order(self):
        self.data["service.json"].reverse()
        with self.assertRaises(ValueError):
            self.check()

    def test_published_sheets(self):
        self.assertEqual((HERE/"sheets.html").read_bytes(), tickets.render(tickets.SOURCE.read_bytes()).encode())


if __name__ == "__main__":
    unittest.main()
