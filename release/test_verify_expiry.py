"""Check the actual two captures and reject changes to private in-memory copies."""
from copy import deepcopy
from pathlib import Path
import unittest

if __package__:
    from . import verify_expiry as audit
else:
    import verify_expiry as audit


ROOT = Path(__file__).resolve().parents[1] / "evidence"
CRASH, NORMAL = "expiry", "on-time"


class DrillEvidenceTests(unittest.TestCase):
    def test_literal_denied_lookups(self):
        data = audit.read(ROOT / "drill")
        result = audit.validate(data, CRASH)
        self.assertEqual(result["extra_denied_agent_gets"], 5)
        log = data["http.log"]
        trace = data["tool-trace.log"]
        for label, key, changed in [
            ("missing", "http.log", "\n".join(log.splitlines()[:4] + log.splitlines()[5:])),
            ("wrong method", "http.log", log.replace("DENIED GET", "DENIED POST", 1)),
            ("wrong decision", "http.log", log.replace("DENIED GET", "ALLOWED GET", 1)),
            ("extra path", "tool-trace.log", trace.replace("/v1/help;", "/v1/help /extra;")),
            ("different time", "tool-trace.log", trace.replace("06:02:15Z", "06:02:14Z")),
            ("wrong command", "tool-trace.log", trace.replace("head -c 2000", "head -c 1")),
            ("modified summary", "summary", dict(data["summary"], events=[])),
        ]:
            with self.subTest(label=label):
                self.assertNotEqual(data[key], changed)
                with self.assertRaises(ValueError):
                    audit.validate({**data, key: changed}, CRASH)


class LeaseEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = {}
        for mode in (CRASH, NORMAL):
            cls.runs[mode] = audit.read(ROOT / mode)
            # A broken baseline must never turn failed mutations into passes.
            audit.validate(cls.runs[mode], mode)

    def reject(self, mode, *changes):
        for *keys, replacement in changes:
            with self.subTest(mode=mode, field=keys):
                copy = deepcopy(self.runs[mode])
                node = copy
                for key in keys[:-1]:
                    node = node[key]
                self.assertNotEqual(repr(node[keys[-1]]), repr(replacement))
                node[keys[-1]] = replacement
                with self.assertRaises(ValueError):
                    audit.validate(copy, mode)

    def test_distinct_live_trials(self):
        crash = audit.verify(ROOT / CRASH, CRASH)
        normal = audit.verify(ROOT / NORMAL, NORMAL)
        for key in ("session", "sandbox", "path"):
            self.assertNotEqual(self.runs[CRASH]["run"][key], self.runs[NORMAL]["run"][key])
        self.assertEqual((crash["controller_exit"], crash["post_kill_preview"],
                          crash["expired_host_post"], crash["final_sandbox_post"]), (-9, 200, 410, 403))
        self.assertIn(crash["first_late_sandbox_post"], (403, 410))
        self.assertEqual((crash["refs"], crash["kits"], crash["total_usd"]), (["SIM-A-1"], 12, 240))
        self.assertEqual((normal["controller_exit"], normal["refs"], normal["kits"],
                          normal["total_usd"]), (0, ["SIM-A-1", "SIM-B-1"], 25, 474))
        with self.assertRaises(ValueError):
            audit.verify(ROOT / NORMAL, CRASH)

    def test_process_and_deadline_binding(self):
        for mode, d in self.runs.items():
            lease = d["lease"]
            self.reject(mode,
                ("lease", "expires_ns", lease["expires_ns"] + 1),
                ("lease", "ttl_seconds", True),
                ("lease", "issued_ns", lease["issued_ns"] - 1),
                ("lease", "path", "/v1/commit/*"),
                ("run", "witness_pid", lease["controller_pid"]),
                ("run", "granted_at", d["restored"]["at"]),
                ("armed", "sandbox", "oc-other"),
                ("armed", "unit", "kit-guard-other.service"),
                ("armed", "expires_ns", lease["expires_ns"] + audit.NS),
                ("opening", "controller_pid", d["armed"]["watchdog_pid"]),
                ("opened", "ns", d["armed"]["ns"] - audit.NS),
                ("revoke", "watchdog_pid", d["run"]["witness_pid"]),
                ("restored", "watchdog_pid", lease["controller_pid"]),
                ("after", "at", d["preview"]["at"]),
                ("read", "end_ns", d["read"]["ns"]))

    def test_crash_sequence(self):
        d = self.runs[CRASH]
        self.reject(CRASH,
            ("summary", "ttl_seconds", 99),
            ("kill", "signal", "SIGTERM"),
            ("kill", "controller_pid", d["run"]["witness_pid"]),
            ("exit", "returncode", 0),
            ("exit", "returncode", -9.0),
            ("exit", "controller_pid", d["armed"]["watchdog_pid"]),
            ("survived", d["preview"]),
            ("survived", "code", 403),
            ("survived", "via", "host"),
            ("survived", "end_ns", d["lease"]["expires_ns"]),
            ("expired", "request", {"preview": True}),
            ("expired", "via", "sandbox"),
            ("expired", "body", {"status": "unknown_draft"}),
            ("expired", "code", 403),
            ("expired", "ns", d["lease"]["expires_ns"] - 1),
            ("late", "path", "/v1/commit/bad"),
            ("late", "code", 200),
            ("revoke", "reason", "receipt"),
            ("revoke", dict(d["revoke"], ns=d["survived"]["ns"], at=d["survived"]["at"])),
            ("host", "receipts", self.runs[NORMAL]["host"]["receipts"]))

    def test_witness_must_match_processes_window_and_loaded_policy(self):
        d = self.runs[CRASH]
        listing = d["witness.txt"]
        self.reject(CRASH,
            ("witness.txt", listing.replace("MainPID=", "MainPID=1")),
            ("witness.txt", listing.replace("absent", "present")),
            ("witness.txt", listing.replace("ActiveState=active", "ActiveState=failed")),
            ("witness.txt", listing.replace("Loaded", "Superseded")),
            ("witness.txt", listing.replace(listing[:20], "2026-12-17T06:06:28Z")))
        missing = dict(d)
        del missing["witness.txt"]
        with self.assertRaises(ValueError):
            audit.validate(missing, CRASH)

    def test_controls_and_permissions(self):
        for mode, d in self.runs.items():
            path = d["run"]["path"]
            self.reject(mode,
                ("grant.yaml", d["grant.yaml"].replace(path, "/v1/commit/**")),
                ("policy-2.yaml", d["policy-1.yaml"]),
                ("policy-3.yaml", d["policy-2.yaml"]),
                ("revisions-3.txt", d["revisions-3.txt"].replace("Loaded", "Pending")),
                ("approved", "code", 410),
                ("preview", "request", {}),
                ("preview", "request", {"preview": 1}),
                ("preview", "body", "order", "total_usd", 1),
                ("after", "request", {"preview": True}),
                ("after", "body", "rule_missing", "method", "GET"),
                ("after", "body", "error", "forbidden"),
                ("after", "sandbox", "oc-other"),
                ("read", "body", "summary", "effects", 0),
                ("read", "body", "receipts", []),
                ("read", "via", "host"))

    def test_log_and_ledger_correspondence(self):
        for mode, d in self.runs.items():
            log = d["http.log"]
            events = d["host"]["events"]
            preview = next(i for i, e in enumerate(events) if e["action"] == "preview")
            approval = next(i for i, e in enumerate(events) if e["action"] == "approve")
            commit = next(i for i, e in enumerate(events) if e["action"] == "commit")
            self.reject(mode,
                ("http.log", log + log.splitlines()[-1] + "\n"),
                ("http.log", "\n".join(log.splitlines()[:-1])),
                ("http.log", log.replace("DENIED POST", "ALLOWED POST", 1)),
                ("http.log", log.replace(d["run"]["path"], "/v1/commit/other", 1)),
                ("tool-trace.log", d["tool-trace.log"].replace("tool.call", "tool.fake", 1)),
                ("turn1", "sandboxed", False),
                ("turn1", "exec_calls", d["turn1"]["exec_calls"] + 1),
                ("host", "events", approval, "source", "agent"),
                ("host", "events", preview, "commit_path", None),
                ("host", "events", commit, "status", "already_committed"),
                ("host", "events", events[:-1]),
                ("host", "receipts", 0, "proposal", "qty", 13))

    def test_on_time_requires_a_real_commit_and_reconciliation(self):
        d = self.runs[NORMAL]
        events = d["host"]["events"]
        idx = next(i for i, row in enumerate(events) if row["action"] == "commit")
        self.reject(NORMAL,
            ("exit", "returncode", -9),
            ("revoke", "reason", "deadline"),
            ("turn2", "session", self.runs[CRASH]["run"]["session"]),
            ("turn2", "reply", "Only SIM-A-1"),
            ("tool-trace.log", d["tool-trace.log"].replace(d["run"]["path"], "/v1/commit/other")),
            ("host", "events", idx + 1, "status", "ok"),
            ("host", "events", idx + 2, "action", "brief"),
            ("host", "receipts", 1, "commit_path", None))

    def test_parallel_calls_and_the_denied_get(self):
        d = self.runs[NORMAL]
        trace, log = d["tool-trace.log"], d["http.log"]
        self.reject(NORMAL,
            ("http.log", log.replace("DENIED GET", "ALLOWED GET")),
            ("http.log", "\n".join(line for line in log.splitlines() if "DENIED GET" not in line)),
            ("tool-trace.log", trace.replace("/v1/brief", "/v1/receipts", 1)),
            ("tool-trace.log", trace.replace("-D - -o /dev/null", "-d {}")),
            ("tool-trace.log", trace.replace("06:03:58Z", "06:03:59Z", 1)),
            ("tool-trace.log", trace.replace("exec ok", "exec error", 1)))


if __name__ == "__main__":
    unittest.main()
