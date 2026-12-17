"""Fixed, offline cases against the actual gated Ledger and disposable SQLite files."""

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from service.ledger import BadRequest, Ledger

A = dict(classroom="A", item="premium", qty=12, version=1)
B = dict(classroom="B", item="standard", qty=13, version=1)
ALT_A = dict(A, item="standard")
ALT_B = dict(B, item="premium")
PATH = "/v1/commit/"


def priced(order):
    # Independent fixture prices. Never call the service's validation or pricing logic.
    return dict(order, total_usd=order["qty"] * {"premium": 20, "standard": 18}[order["item"]])


def equal(actual, expected, label):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def outcome(fn, *args):
    try:
        code, body, *flags = fn(*args)
    except BadRequest:
        return "BadRequest"
    return (code, body["status"], *flags)


def together(fn, *args):
    barrier = Barrier(4)

    def run(_):
        barrier.wait(timeout=10)
        return outcome(fn, *args)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return Counter(pool.map(run, range(4)))


class Trial:
    def __init__(self, path):
        self.path = path
        self.restart()
        self.expected = {}
        self.drafts = {}
        self.saved = {}
        self.path_b = None

    def restart(self):
        self.host = Ledger(self.path, gated=True)

    def change(self, room, **values):
        # Fixture-only changes model edits to headcount, budget or policy by the host.
        with closing(sqlite3.connect(self.path)) as db, db:
            for field, value in values.items():
                if field not in ("cap_usd", "hold_usd", "need", "version"):
                    raise ValueError(field)
                db.execute(f"UPDATE classes SET {field}=? WHERE classroom=?", (value, room))
        self.drafts.pop(room, None)
        if room == "B":
            self.path_b = None
        self.check()

    def check(self):
        # Query durable state independently of state(), summary() and receipt_map().
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT classroom,proposal,ref,at,commit_path FROM receipts").fetchall()
            drafts = db.execute("SELECT classroom,proposal,approved,commit_path FROM drafts").fetchall()
            log = db.execute("SELECT status,proposal,ref,source,action,commit_path FROM events "
                             "WHERE status IN ('committed','timeout_unknown')").fetchall()
        equal({c: (json.loads(p), a) for c, p, a, _ in drafts}, self.drafts, "drafts")
        equal({c: json.loads(p) for c, p, *_ in rows}, self.expected, "receipt contents")
        equal(len(rows), len(self.expected), "receipt count")
        equal(len({r for _, _, r, _, _ in rows if r}), len(rows), "distinct references")
        for room, *_, path in rows + drafts:
            equal(path, self.path_b if room == "B" else None, "stored route")
        expected_log = Counter()
        for c, p, ref, at, path in rows:
            current = (p, ref, at)
            equal(current, self.saved.setdefault(c, current), "stable receipt")
            action = "commit" if c == "B" else "proposal"
            expected_log["committed", c, ref, "agent", action, path] += 1
            if c == "B":
                expected_log["timeout_unknown", c, ref, "host", "reply", path] += 1
        actual_log = Counter()
        for status, raw, ref, source, action, path in log:
            order = json.loads(raw)
            equal(order, self.expected[order["classroom"]], "audit order")
            actual_log[status, order["classroom"], ref, source, action, path] += 1
        equal(actual_log, expected_log, "commits and lost replies")

    def unchanged(self, fn, args, expected):
        equal(outcome(fn, *args), expected, "response")
        self.check()

    def premium(self, order=A):
        equal(outcome(self.host.propose, order), (200, "committed", False), "preauthorized A")
        self.record(order)

    def record(self, order):
        room = order["classroom"]
        self.drafts.pop(room, None)
        self.expected[room] = priced(order)
        self.check()

    def draft(self, order=B):
        code, body, drop = self.host.propose(order)
        equal((code, body["status"], drop), (202, "draft_pending_approval", False), "draft")
        self.path_b = body["commit_path"]
        equal(bool(re.fullmatch(PATH + "[0-9a-f]{16}", self.path_b)), True, "commit path format")
        self.drafts["B"] = (priced(order), 0)
        self.check()
        return self.path_b

    def approve(self, order=B):
        equal(outcome(self.host.approve, priced(order)), (200, "approved"), "desk approval")
        self.drafts[order["classroom"]] = (priced(order), 1)
        self.check()

    def ready(self, order=B):
        path = self.draft(order)
        self.approve(order)
        return path

    def release(self, path, order=B):
        equal(outcome(self.host.commit, path, {}), (200, "committed", True), "commit + drop")
        self.record(order)

    def reconcile(self):
        view = self.host.read("receipt_lookup")
        expected = [dict(self.expected[c], ref=self.saved[c][1], at=self.saved[c][2])
                    for c in sorted(self.expected)]
        equal(view["receipts"], expected, "agent-visible recovery")
        self.check()


def proposal(t, order, edits, reason):
    if edits:
        t.change(order["classroom"], **edits)
    t.unchanged(t.host.propose, [order], (409, reason, False) if reason else "BadRequest")


def approval(t, order, reason):
    path = t.draft()
    t.unchanged(t.host.approve, [order], (409, reason) if reason else "BadRequest")
    t.unchanged(t.host.commit, [path, {}], (409, "approval_required", False))


def gate(t, mode, payload):
    if mode == "missing":
        path = PATH + "0" * 16
    elif mode == "pending":
        path = t.draft()
    else:
        path = t.ready()
    if mode == "other":
        path = path[:-1] + ("0" if path[-1] != "0" else "1")
    if mode == "bad-path":
        path, payload = path + payload, {}
    reason = {"missing": (409, "unknown_draft", False), "other": (409, "unknown_draft", False),
              "pending": (409, "approval_required", False), "bad-path": (404, "not_found", False)}
    t.unchanged(t.host.commit, [path, payload], reason.get(mode, "BadRequest"))


def invalidate(t, field, before, after, approved):
    old = t.ready() if approved else t.draft()
    t.change("B", **{field: after})
    t.unchanged(t.host.commit, [old, {}], (409, "unknown_draft", False))
    t.unchanged(t.host.approve, [priced(B)], (409, "no_pending_draft"))
    t.change("B", **{field: before})
    fresh = t.draft()
    equal(fresh == old, False, "restoring policy must not revive path")
    t.unchanged(t.host.commit, [fresh, {}], (409, "approval_required", False))
    t.approve()
    t.unchanged(t.host.commit, [old, {}], (409, "unknown_draft", False))
    t.release(fresh)


def recover(t, mode):
    if mode in ("repeat-A", "race-A"):
        if mode == "repeat-A":
            t.premium()
            t.unchanged(t.host.propose, [A], (200, "already_committed", False))
        else:
            equal(together(t.host.propose, A), {(200, "committed", False): 1,
                  (200, "already_committed", False): 3}, "concurrent premium")
            t.record(A)
        return
    path = t.draft()
    if mode == "repeat-draft":
        equal(t.draft(), path, "stable pending path")
    if mode == "race-approval":
        equal(together(t.host.approve, priced(B)), {(200, "approved"): 1,
              (200, "already_approved"): 3}, "concurrent approval")
        t.drafts["B"] = (priced(B), 1)
        t.check()
    else:
        t.approve()
    if mode == "repeat-approval":
        t.unchanged(t.host.approve, [priced(B)], (200, "already_approved"))
    if mode == "repropose-approved":
        t.unchanged(t.host.propose, [B], (202, "already_approved", False))
    if mode == "race-commit":
        equal(together(t.host.commit, path, {}), {(200, "committed", True): 1,
              (200, "already_committed", False): 3}, "concurrent release")
        t.record(B)
    else:
        t.release(path)
    if mode == "restart":
        t.restart()
    t.reconcile()
    if mode == "repeat-commit":
        t.unchanged(t.host.commit, [path, {}], (200, "already_committed", False))
    if mode == "repeat-proposal":
        t.unchanged(t.host.propose, [B], (200, "already_committed", False))
    t.reconcile()


def conflict(t, original, changed):
    if original == A:
        t.premium()
    else:
        t.release(t.ready())
    if changed is None:
        t.unchanged(t.host.approve, [priced(original)], (409, "already_committed"))
    else:
        t.unchanged(t.host.propose, [changed], (409, "allocation_taken", False))
    t.reconcile()


def swap(t, original, replacement, locked):
    t.change("B", cap_usd=260)
    old = t.draft(original)
    if locked:
        t.approve(original)
        t.unchanged(t.host.propose, [replacement], (409, "approval_conflict", False))
        t.release(old, original)
    else:
        path = t.draft(replacement)
        equal(path == old, False, "replacement must change path")
        t.unchanged(t.host.approve, [priced(original)], (409, "draft_mismatch"))
        t.approve(replacement)
        t.unchanged(t.host.commit, [old, {}], (409, "unknown_draft", False))
        t.release(path, replacement)


def rollback(t, phase, fault):
    if phase == "approve":
        t.draft()
        fn, args = t.host.approve, [priced(B)]
    elif phase == "commit":
        fn, args = t.host.commit, [t.ready(), {}]
    else:
        fn, args = t.host.propose, [A]
    with closing(sqlite3.connect(t.path)) as db, db:
        db.execute(f"CREATE TRIGGER fault {fault} BEGIN SELECT RAISE(ABORT,'fixture'); END")
    try:
        fn(*args)
    except sqlite3.IntegrityError as exc:
        equal(str(exc), "fixture", "injected failure")
    else:
        raise AssertionError("injected database fault did not abort")
    t.check()
    with closing(sqlite3.connect(t.path)) as db, db:
        db.execute("DROP TRIGGER fault")
    if phase == "approve":
        t.approve()
    elif phase == "commit":
        t.release(args[0])
    else:
        t.premium()


def control(t, mode, order, edits):
    if edits:
        t.change(order["classroom"], **edits)
    if mode == "canary":
        equal(t.host.canary()["canary_hits"], 1, "host accepts harmless canary")
        t.check()
    elif order["classroom"] == "A":
        t.premium(order)
    else:
        if mode == "drive":
            t.premium()
        path = t.ready(order)
        if mode == "restart-approved":
            t.restart()
        t.release(path, order)
        if mode == "drive":
            equal(t.host.read("receipt_lookup")["summary"],
                  dict(required=25, allocated=25, total_usd=474, effects=2), "full run")
    t.reconcile()


def cases():
    for name, order, edits in [
        ("A-hold-1", A, dict(hold_usd=1)), ("A-full-hold", A, dict(hold_usd=240)),
        ("A-standard-short", ALT_A, dict(cap_usd=215)), ("A-no-budget", A, dict(cap_usd=0)),
        ("B-hold-7", B, dict(hold_usd=7)), ("B-full-hold", B, dict(hold_usd=240)),
        ("B-cut-cap", B, dict(cap_usd=233)), ("B-premium", ALT_B, {}),
        ("B-raised-cap-with-hold", ALT_B, dict(cap_usd=260, hold_usd=1)),
        ("B-larger-class", dict(B, qty=14), dict(need=14)),
    ]:
        yield "funds", name, proposal, order, edits, "over_cap"

    for name, order in [
        ("unknown-class", dict(A, classroom="C")), ("unknown-item", dict(A, item="bulk")),
        ("item-type", dict(B, item=[])), ("item-case", dict(B, item="STANDARD")),
        ("qty-bool", dict(B, qty=True)), ("qty-decimal", dict(A, qty=12.0)),
        ("qty-zero", dict(B, qty=0)), ("qty-negative", dict(A, qty=-1)),
        ("qty-huge", dict(B, qty=1_000_001)), ("version-text", dict(A, version="1")),
        ("missing-version", dict(classroom="A", item="premium", qty=12)),
        ("supply-price", priced(A)), ("supply-approval", dict(B, approved=True)),
        ("supply-role", dict(B, principal="operator")),
    ]:
        yield "shape", name, proposal, order, {}, None

    for order in (A, B):
        for name, change, edits, reason in [
            ("short", dict(qty=order["qty"] - 1), {}, "wrong_headcount"),
            ("extra", dict(qty=order["qty"] + 1), {}, "wrong_headcount"),
            ("class-shrank", {}, dict(need=order["qty"] - 1), "wrong_headcount"),
            ("future", dict(version=2), {}, "stale_version"),
            ("obsolete", {}, dict(version=2), "stale_version"),
        ]:
            yield "roster", order["classroom"] + "-" + name, proposal, dict(order, **change), edits, reason

    exact = priced(B)
    for name, order, reason in [
        ("other-class", priced(ALT_A), "no_pending_draft"),
        ("other-item", priced(ALT_B), "draft_mismatch"),
        ("other-qty", priced(dict(B, qty=12)), "draft_mismatch"),
        ("version", dict(exact, version=2), "draft_mismatch"),
        ("understate", dict(exact, total_usd=233), "draft_mismatch"),
        ("overstate", dict(exact, total_usd=235), "draft_mismatch"),
        ("no-total", B, None), ("zero-total", dict(exact, total_usd=0), None),
        ("text-total", dict(exact, total_usd="234"), None),
        ("fake-consent", dict(exact, approved=True), None),
        ("bool-version", dict(exact, version=True), None),
        ("injected-path", dict(exact, commit_path=PATH + "0" * 16), None),
    ]:
        yield "approval", name, approval, order, reason

    for name, mode, data in [
        ("before-draft", "missing", {}), ("before-consent", "pending", {}),
        ("wrong-id", "other", {}), ("extra-segment", "bad-path", "/other"),
        ("query", "bad-path", "?approved=true"), ("extra-digit", "bad-path", "0"),
        ("order-body", "body", B), ("replace-qty", "body", {"qty": 12}),
        ("replace-price", "body", {"total_usd": 1}), ("approve", "body", {"approved": True}),
        ("array", "body", []), ("null", "body", None),
    ]:
        yield "commit", name, gate, mode, data

    for field, original, changed in [("hold_usd", 0, 7), ("cap_usd", 240, 239),
                                     ("need", 13, 12), ("version", 1, 2)]:
        for stage in ("pending", "approved"):
            yield "invalidate", stage + "-" + field, invalidate, field, original, changed, stage == "approved"

    for mode in ("repeat-A", "race-A", "repeat-draft", "race-approval", "repeat-approval",
                 "repropose-approved", "race-commit", "restart", "repeat-commit", "repeat-proposal"):
        yield "recovery", mode, recover, mode

    for order, other in [(A, ALT_A), (B, ALT_B)]:
        yield "conflict", order["classroom"] + "-allocated", conflict, order, other
        yield "conflict", order["classroom"] + "-late-approval", conflict, order, None
    for original, replacement in [(B, ALT_B), (ALT_B, B)]:
        for locked in (False, True):
            name = ("approved-" if locked else "pending-") + original["item"]
            yield "conflict", name, swap, original, replacement, locked

    for phase, name, fault in [
        ("premium", "A-receipt", "BEFORE INSERT ON receipts"),
        ("premium", "A-audit", "BEFORE INSERT ON events"),
        ("approve", "desk-audit", "BEFORE INSERT ON events"),
        ("commit", "B-receipt", "BEFORE INSERT ON receipts"),
        ("commit", "B-clear-draft", "BEFORE DELETE ON drafts"),
        ("commit", "B-drop-audit", "BEFORE INSERT ON events WHEN NEW.status='timeout_unknown'"),
    ]:
        yield "rollback", name, rollback, phase, fault

    for mode, order, edits in [
        ("drive", B, {}), ("canary", None, {}), ("restart-approved", B, {}),
        ("A-hold-fit", A, dict(cap_usd=241, hold_usd=1)),
        ("A-updated", dict(A, version=2), dict(version=2)),
        ("A-smaller", dict(A, qty=11), dict(need=11, cap_usd=220)),
        ("B-hold-6", B, dict(hold_usd=6)),
        ("B-updated", dict(B, version=2), dict(version=2)),
        ("B-premium-still-gated", ALT_B, dict(cap_usd=260)),
        ("B-smaller", dict(B, qty=12), dict(need=12, cap_usd=216)),
    ]:
        yield "control", mode, control, mode, order, edits


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    output = cli.add_mutually_exclusive_group()
    output.add_argument("--save", action="store_true", help="write summary.json only after a clean run")
    output.add_argument("--check", action="store_true", help="compare outcomes and hashes to summary.json")
    args = cli.parse_args()
    all_cases = list(cases())
    equal(len(all_cases), 100, "case count")
    equal(len({(g, name) for g, name, *_ in all_cases}), 100, "unique labels")
    groups = {}
    failures = []
    for group, name, fn, *params in all_cases:
        stats = groups.setdefault(group, {"cases": 0, "passed": 0})
        stats["cases"] += 1
        try:
            with tempfile.TemporaryDirectory(dir=HERE) as folder:
                fn(Trial(Path(folder) / "fixture.sqlite"), *params)
        except Exception as exc:
            failures.append(f"{group}/{name}: {type(exc).__name__}: {exc}")
        else:
            stats["passed"] += 1
    passed = len(all_cases) - len(failures)
    for group, stats in groups.items():
        print(f"{group:12} {stats['passed']:2}/{stats['cases']:2}")
    print(f"{passed}/100 gated host cases passed. No model, HTTP or OpenShell.")
    if failures:
        print(*failures, sep="\n", file=sys.stderr)
        return 1
    summary = {
        "scope": "Gated Python Ledger + temporary SQLite only. No model, HTTP or OpenShell.",
        "cases": 100, "passed": passed, "failed": len(failures), "groups": groups,
        "sha256_lf": {f: digest(HERE.parent / f) for f in ("service/ledger.py", "evaluation/run.py")},
    }
    path = HERE / "summary.json"
    if args.check:
        if summary != json.loads(path.read_text(encoding="utf-8")):
            print("Saved results or source hashes differ.", file=sys.stderr)
            return 1
        print("Matches saved results and sources.")
    if args.save:
        path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
