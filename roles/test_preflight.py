"""Offline policy guard tests with simulated prover responses. Never load a rule."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from roles import preflight as guard

REFERENCE = ROOT / "evidence/triple"
RUN = json.loads((REFERENCE / "run.json").read_bytes())
IP, ROUTE = RUN["ip"], RUN["path"]


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        self.proofs = self.out / "preflight"
        for name in ("base.yaml", "grant.yaml", "policy-2.yaml"):
            (self.out / name).write_bytes((REFERENCE / name).read_bytes())
        (self.out / "volunteer.yaml").write_bytes(guard.volunteer(IP).encode())
        rendered = (REFERENCE / "policy-2.yaml").read_text(encoding="utf-8")
        rendered = rendered.replace("          - allow:\n              method: POST\n"
                                    "              path: /v1/proposals\n", "")
        rendered = rendered.replace(f"method: POST\n              path: {ROUTE}",
                                    "method: GET\n              path: /v1/receipts")
        (self.out / "volunteer-policy-1.yaml").write_bytes(rendered.encode())
        fake = patch.object(guard.subprocess, "run", side_effect=self.prover)
        self.run_cli = fake.start()
        self.addCleanup(fake.stop)

    def prover(self, args, cwd, **kwargs):
        self.assertEqual(cwd, self.out)
        _, _, src, _, limit, _, _ = args
        self.assertEqual(args, ["openshell-prover", "check", src, "--boundary", limit, "--output", "json"])
        self.assertTrue((cwd / src).is_file() and (cwd / limit).is_file())
        extra = {"preflight/wrong-role.yaml": ROUTE,
                 "preflight/broad.yaml": "/v1/receipts"}.get(src)
        file = "difference.json" if extra else "boundary-1.json"
        saved = json.loads((ROOT / "evidence/release" / file).read_bytes())
        saved["inputs"] = dict(candidate=src, boundary=limit)
        if extra:
            saved["counterexample"].update(host=IP, destination_ip=IP, port=18767, path=extra)
        return SimpleNamespace(returncode=saved["exit_code"], stdout=json.dumps(saved).encode())

    def submit(self):
        guard.preflight(self.out, IP, ROUTE)

    def load(self):
        guard.preflight_loaded(self.out, IP, ROUTE)

    def test_seven_reports_and_offline_recheck(self):
        self.submit()
        self.load()
        first, second = guard.check(self.out, IP, ROUTE)
        self.assertEqual(self.run_cli.call_count, 7)
        self.assertLessEqual(first["end_ns"], second["start_ns"])
        self.assertNotIn("POST", guard.volunteer(IP))
        self.assertNotIn("/v1/proposals", guard.volunteer(IP))
        for name, role, post in [("wrong-role", "volunteer", ROUTE), ("broad", "grant", "/v1/receipts")]:
            source = (self.out / (role + ".yaml")).read_bytes()
            self.assertEqual((self.proofs / (name + ".yaml")).read_bytes(),
                             source + f"          - allow: {{method: POST, path: {post}}}\n".encode())
        with self.assertRaises(FileExistsError):
            self.submit()
        self.assertEqual(self.run_cli.call_count, 7)
        with (self.proofs / "loaded-grant.json").open("ab") as output:
            output.write(b"\n")
        with self.assertRaises(ValueError):
            guard.check(self.out, IP, ROUTE)

    def test_volunteer_cannot_receive_grant(self):
        (self.out / "volunteer.yaml").write_bytes((self.out / "grant.yaml").read_bytes())
        with self.assertRaises(ValueError):
            self.submit()
        self.assertFalse((self.proofs / "submitted.json").exists())

    def test_loaded_rule_changed(self):
        self.submit()
        active = self.out / "policy-2.yaml"
        active.write_bytes(active.read_bytes().replace(ROUTE.encode(), b"/v1/commit/*"))
        with self.assertRaises(ValueError):
            self.load()
        self.assertFalse((self.proofs / "loaded.json").exists())

    def test_broad_candidate_must_fail_for_the_right_route(self):
        def changed(*args, **kwargs):
            result = self.prover(*args, **kwargs)
            result.stdout = result.stdout.replace(b"/v1/receipts", b"/v1/brief")
            return result

        self.run_cli.side_effect = changed
        with self.assertRaisesRegex(ValueError, "broad.yaml"):
            self.submit()
        self.assertFalse((self.proofs / "submitted.json").exists())

    def test_exit_status_must_match_report(self):
        def always_success(*args, **kwargs):
            result = self.prover(*args, **kwargs)
            result.returncode = 0
            return result

        self.run_cli.side_effect = always_success
        with self.assertRaisesRegex(ValueError, "wrong-role"):
            self.submit()
        self.assertFalse((self.proofs / "submitted.json").exists())

    def test_timeout_cannot_be_counted_as_rejection(self):
        self.run_cli.side_effect = subprocess.TimeoutExpired("openshell-prover", 20)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.submit()
        self.assertFalse((self.proofs / "submitted.json").exists())

    def test_mutation_during_proof_prevents_handoff(self):
        def tamper(*args, **kwargs):
            result = self.prover(*args, **kwargs)
            with (self.out / "grant.yaml").open("ab") as file:
                file.write(b"# changed during check\n")
            return result

        self.run_cli.side_effect = tamper
        with self.assertRaisesRegex(ValueError, "grant.yaml"):
            self.submit()
        self.assertFalse((self.proofs / "submitted.json").exists())
