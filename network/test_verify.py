"""Reject altered in-memory copies of the actual isolated network trial."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from network import verify as audit, verify_success

TRIAL = ROOT / "evidence/triple"


class Alterations:
    def reject(self, *changes):
        for *keys, change in changes:
            with self.subTest(field=keys):
                altered = deepcopy(self.data)
                node = altered
                for key in keys[:-1]:
                    node = node[key]
                value = change(node[keys[-1]]) if callable(change) else change
                self.assertNotEqual(repr(node[keys[-1]]), repr(value))
                node[keys[-1]] = value
                with self.assertRaises(ValueError):
                    self.validator.validate(altered)


class NetworkEvidenceTests(Alterations, unittest.TestCase):
    validator = audit

    @classmethod
    def setUpClass(cls):
        cls.data = audit.read(TRIAL)
        # A broken capture cannot count as successfully rejecting mutations.
        audit.validate(cls.data)

    def test_saved_trial(self):
        result = audit.verify(TRIAL)
        self.assertEqual(result["waited"], {"controller": -9, "gateway": -9, "watchdog": -9, "driver": -9})
        self.assertEqual((result["kernel_timeout_s"], result["service_lease_s"]), (32, 80))
        self.assertEqual((result["held_socket"], result["fresh_connect"]), ("ECONNRESET", "ECONNREFUSED"))
        self.assertEqual((result["final_get"], result["refs"]), (200, ["SIM-A-1"]))

    def test_one_group_and_actual_wait_results(self):
        cut = self.data["cut"]
        pids = cut["members"]
        self.reject(
            ("cut", "signal", "SIGTERM"),
            ("cut", "members", "gateway", pids["controller"]),
            ("cut", "members", "driver", pids["gateway"]),
            ("cut", "programs", "driver", "unrelated"),
            ("cut", "programs", "watchdog", "sleep"),
            ("cut", "groups", "controller", cut["pgid"] + 1),
            ("cut", "witness_pgid", cut["pgid"]),
            ("cut", "remaining", [pids["watchdog"]]),
            ("cut", "returncodes", "controller", -9.0),
            ("cut", "returncodes", "gateway", 137),
            ("cut", "returncodes", "watchdog", 0),
            ("cut", "returncodes", "driver", 9),
            ("run", "witness_pid", pids["controller"]),
            ("run", "watchdog_pid", pids["gateway"]),
            ("lease", "controller_pid", pids["watchdog"]),
            ("armed", "watchdog_pid", True))

    def test_private_namespace_and_approved_route(self):
        d = self.data
        self.reject(
            ("run", "netns", d["run"]["host_netns"]),
            ("run", "network_mode", "host"),
            ("run", "published_ports", {"18767/tcp": []}),
            ("run", "ip", "172.17.0.1"),
            ("run", "container", "short-id"),
            ("grant.yaml", lambda s: s.replace(d["run"]["path"], "/v1/commit/**")),
            ("base.yaml", d["grant.yaml"]),
            ("policy-2.yaml", lambda s: s.replace("enforcement: enforce", "enforcement: audit")),
            ("revisions-2.txt", lambda s: s.replace("Loaded", "Pending")),
            ("rules.nft", lambda s: s.replace("reject with tcp reset", "accept")))

    def test_two_timers_and_death_window(self):
        d = self.data
        calls = audit.probes(d)
        self.reject(
            ("lease", "expires_ns", d["timer"]["end_ns"] + 32 * audit.NS),
            ("armed", "expires_ns", d["lease"]["expires_ns"] + 1),
            ("run", "service_ttl_seconds", 32),
            ("timer", "ttl_seconds", 80),
            ("timer", "at", d["cut"]["at"]),
            ("cut", "start_ns", calls["before"]["ns"]),
            ("cut", "end_ns", calls["after"]["end_ns"]),
            ("recovery", "netns", d["run"]["host_netns"]),
            ("recovery", "ns", calls["read"]["ns"]),
            ("nft-alive", "end_ns", calls["held"]["end_ns"]),
            ("nft-expired", "ns", d["timer"]["end_ns"] + 32 * audit.NS - 1),
            ("nft-held", "ns", calls["reuse"]["ns"]),
            ("nft-fresh", "end_ns", d["lease"]["expires_ns"]))

    def test_timeout_set_and_counter_evidence(self):
        def entries(name):
            return self.data["nft-" + name]["rules"]["nftables"]

        def rule(name, *parts):
            return ("nft-" + name, "rules", "nftables", *parts)

        def counts(name, i):
            return entries(name)[i]["rule"]["expr"][-2]["counter"]

        self.reject(
            rule("open", 2, "set", "flags", []),
            rule("open", 2, "set", "elem", 0, "elem", "val", 18765),
            rule("open", 2, "set", "elem", 0, "elem", "timeout", 80),
            rule("alive", 2, "set", "elem", 0, "elem", "expires", 79),
            rule("expired", 2, entries("open")[2]),
            rule("held", 3, "chain", "hook", "output"),
            rule("held", 4, "rule", "expr", 1, "match", "right", "0.0.0.0"),
            rule("fresh", 5, "rule", "expr", 0, "match", "right", 18767),
            rule("fresh", 6, "rule", "expr", -1, {"accept": None}),
            rule("fresh", 6, "rule", "handle", lambda v: v + 100),
            rule("alive", 5, "rule", "expr", -2, "counter", counts("open", 5)),
            rule("alive", 5, "rule", "expr", -2, "counter", dict(packets=1, bytes=60)),
            rule("held", 6, "rule", "expr", -2, "counter", counts("expired", 6)),
            rule("held", 6, "rule", "expr", -2, "counter", dict(packets=1, bytes=60)),
            rule("fresh", 6, "rule", "expr", -2, "counter", counts("held", 6)),
            rule("fresh", 6, "rule", "expr", -2, "counter", "bytes", counts("held", 6)["bytes"] + 1),
            rule("sandbox", 6, "rule", "expr", -2, "counter", counts("fresh", 6)),
            rule("sandbox", 4, "rule", "expr", -2, "counter", dict(packets=1, bytes=60)),
            rule("sandbox", 5, "rule", "expr", -2, "counter",
                 lambda v: dict(packets=v["packets"] + 1, bytes=v["bytes"] + 60)),
            ("nft-open", "rules", "nftables", lambda rows: rows + [rows[-1]]))

    def test_unexplained_rejection_before_expiry(self):
        # Preserve every post-expiry delta while adding one unexplained
        # rejection during the open window.
        altered = deepcopy(self.data)
        for phase in audit.PHASES[2:]:
            rules = altered["nft-" + phase]["rules"]["nftables"]
            count = rules[6]["rule"]["expr"][-2]["counter"]
            count["packets"] += 1
            count["bytes"] += 60
        with self.assertRaisesRegex(ValueError, "premature network rejection"):
            audit.validate(altered)

    def test_same_route_and_independent_sockets(self):
        def probe(label, *parts):
            return ("probes", audit.LABELS.index(label), *parts)

        port = audit.probes(self.data)["held"]["client_port"]
        self.reject(
            probe("split", "code", 200),
            probe("before", "body", "order", "total_usd", 1),
            probe("after", "request", {"preview": 1}),
            probe("held", "path", "/v1/commit/other"),
            probe("held", "port", 18765),
            probe("reuse", "client_port", port + 1),
            probe("reuse", "request", {"preview": True}),
            probe("reuse", "code", 410),
            probe("fresh", "client_port", port),
            probe("fresh", "code", "ETIMEDOUT"),
            probe("read", "code", 503),
            probe("read", "body", "summary", "effects", 2),
            ("probes", lambda rows: rows[:-1]))

    def test_worker_previews_and_health_check(self):
        controls = self.data["sandbox-controls"]
        self.reject(
            ("sandbox-controls", 0, "code", 403),
            ("sandbox-controls", 1, "ns", self.data["cut"]["start_ns"]),
            ("sandbox-controls", 1, "path", "/v1/commit/wrong"),
            ("sandbox-controls", 1, "body", "order", "qty", 12),
            ("sandbox-controls", 1, "request", {}),
            ("sandbox-controls", 2, "code", 200),
            ("sandbox-controls", 2, "port", 18765),
            ("sandbox-controls", 2, "curl", 0),
            ("nft-sandbox", "ns", controls[2]["ns"]),
            ("sandbox-controls", 3, "body", "summary", "effects", 2),
            ("sandbox-controls", 3, "curl", 7),
            ("sandbox-controls", controls[:-1]))

    def test_actual_approval_and_only_one_receipt(self):
        events = self.data["host"]["events"]
        approval = next(i for i, row in enumerate(events) if row["action"] == "approve")
        preview = next(i for i, row in enumerate(events) if row["action"] == "preview")
        self.reject(
            ("host", "events", approval, "source", "agent"),
            ("host", "events", approval, "order", "version", True),
            ("host", "events", preview, "action", "commit"),
            ("host", "events", preview, "commit_path", None),
            ("host", "events", events[:-1]),
            ("host", "receipts", lambda rows: rows * 2),
            ("turn1", "sandboxed", False),
            ("turn1", "reply", "SIM-A-1 and SIM-B-1"),
            ("tool-trace.log", lambda s: s.replace("tool.call", "tool.fake", 1)),
            ("summary", {}))


class PositiveControlTests(Alterations, unittest.TestCase):
    validator = verify_success

    @classmethod
    def setUpClass(cls):
        cls.data = verify_success.read(ROOT / "evidence/network-success")
        cls.report = verify_success.validate(cls.data)

    def test_two_receipts(self):
        self.assertEqual(self.report["refs"], ["SIM-A-1", "SIM-B-1"])
        self.assertEqual((self.report["kits"], self.report["total_usd"]), (25, 474))

    def test_concurrent_tool_calls(self):
        # The three opening reads and two proposals were concurrent. Each
        # request must still appear exactly once within the corresponding group.
        lines = self.data["tool-trace.log"].splitlines(keepends=True)
        self.reject(
            ("tool-trace.log", "".join([lines[0], *lines[2:]])),
            ("tool-trace.log", "".join([lines[0], lines[0], *lines[2:]])),
            ("tool-trace.log", "".join([*lines[:3], *lines[4:]])),
            ("tool-trace.log", lambda s: s.replace("exec ok", "exec failed", 1)),
            ("tool-trace.log", lambda s: s.replace("premium", "standard", 1)),
            ("tool-trace.log", lambda s: s.replace("/v1/catalog", "/v1/other", 1)),
            ("turn1", "exec_calls", lambda n: n - 1))

    def test_commit_binding(self):
        d = self.data
        events = d["host"]["events"]
        commit = next(i for i, e in enumerate(events) if e["action"] == "commit")
        self.reject(
            ("host", "receipts", 1, "proposal", "qty", 12),
            ("host", "events", commit, "commit_path", None),
            ("host", "events", commit + 1, "status", "ok"),
            ("host", "events", commit + 2, "action", "brief"),
            ("probes", 2, "body", "summary", "allocated", 12),
            ("turn2", "session", "kit-other"),
            ("turn2", "sandboxed", False),
            ("tool-trace.log", lambda s: s.replace(":18767/", ":18765/")),
            ("http.log", lambda s: s.replace(":18767/", ":18765/")),
            ("http.log", lambda s: s + s))

    def test_guard_and_firewall(self):
        d = self.data
        self.reject(
            ("armed", "watchdog_pid", d["run"]["witness_pid"]),
            ("timer", "ttl_seconds", 80),
            ("nft-closed", "rules", d["nft-open"]["rules"]),
            ("nft-expired", "rules", d["nft-open"]["rules"]),
            ("nft-expired", "rules", "nftables", 5, "rule", "expr", -2, "counter",
             dict(packets=1, bytes=60)),
            ("nft-expired", "rules", "nftables", 4, "rule", "expr", -2, "counter",
             dict(packets=1, bytes=60)),
            ("restored", "watchdog_pid", d["lease"]["controller_pid"]),
            ("revisions-3.txt", lambda s: s.replace("Loaded", "Pending")),
            ("policy-3.yaml", d["policy-2.yaml"]))


if __name__ == "__main__":
    unittest.main()
