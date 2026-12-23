"""Score the saved run after the fact. Never imported by either live process."""
import csv
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from intake.verify import DEFAULT, ROOT, verify


class TestCapture(unittest.TestCase):
    def test_transcription_against_original_notes(self):
        # Independently transcribed for grading after the live session.
        notes = json.loads((DEFAULT/"notes.json").read_text(encoding="utf-8"))
        self.assertEqual(notes, {
            "A": "Kindergarten: 1–52; second grade: 1–32.",
            "B": "First grade: 1–42; second grade: 30–60; third grade: 1–69."
        })
        rows = json.loads((DEFAULT/"service.json").read_text(encoding="utf-8"))
        self.assertEqual(rows[2]["body"], {
            "A": [["K", 1, 52], ["2", 1, 32]],
            "B": [["1", 1, 42], ["2", 30, 60], ["3", 1, 69]]
        })
        expected = {}
        for grade, size in (("K", 52), ("1", 42), ("2", 63), ("3", 69)):
            for i in range(1, size + 1):
                n = int(i <= 32) + int(30 <= i <= 60) if grade == "2" else 1
                expected[f"Bag {grade}-{i:03d}"] = n
        with (DEFAULT/"review.csv").open(encoding="utf-8", newline="") as f:
            register = list(csv.DictReader(f))
        self.assertEqual(len(register), 226)
        self.assertEqual(expected, {r["Bag"]: int(r["Marks"]) for r in register})
        self.assertTrue(all(r["Report"] == "REVIEW" for r in register))
        self.assertEqual(verify()["control_http"], [403, 200, 403, 403])

    def test_replay_files(self):
        page = (ROOT/"closeout/index.html").read_text(encoding="utf-8")
        for grade in "AB":
            block = re.search(fr'<template id="record{grade}">(.*?)</template>', page, re.S)
            self.assertEqual(block[1].encode(), (DEFAULT/f"shift-{grade}.txt").read_bytes())

    def test_altered_data_stops_verification(self):
        for name, old, new in (("shift-A.txt", b"1-32", b"1-31"),
                               ("review.csv", b"2-030,2", b"2-030,1"),
                               ("notes.json", b"grade", b"room"),
                               ("http.log", b"DENIED", b"ALLOWED")):
            with self.subTest(name=name), TemporaryDirectory() as d:
                folder = Path(d)/"run"
                shutil.copytree(DEFAULT, folder)
                path = folder/name
                data = path.read_bytes()
                self.assertIn(old, data)
                path.write_bytes(data.replace(old, new, 1))
                with self.assertRaises(ValueError):
                    verify(folder)
