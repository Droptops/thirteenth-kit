"""Exercise controller and watchdog failures offline with a simulated clock and CLI."""

from contextlib import ExitStack
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


with ExitStack() as imports:
    # guard imports Linux flock and sets its own script search path.
    imports.enter_context(patch.object(sys, "path", sys.path.copy()))
    try:
        import fcntl
    except ImportError:
        fcntl = SimpleNamespace(LOCK_EX=2, LOCK_NB=4, flock=Mock())
        imports.enter_context(patch.dict(sys.modules, {"fcntl": fcntl}))
    if __package__:
        from . import guard
    else:
        import guard


NAME = "oc-fixture"
UNIT = "kit-guard-test.service"
ROUTE = "/v1/commit/0123456789abcdef"
BASE = (guard.ROOT / "evidence/drive/effective.yaml").read_text(encoding="utf-8")


class GuardTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.now = 10 * guard.SECOND
        self.end = self.now + 32 * guard.SECOND
        self.policy, self.revision, self.status = BASE, 3, "Loaded"
        self.writes = []
        self.shell = Mock(side_effect=self.command)
        self.manager = Mock()
        self.manager.run.side_effect = self.acknowledge
        self.manager.check_output.return_value = b"777\n"
        fake = dict(shell=self.shell, subprocess=self.manager, now_ns=lambda: self.now,
                    time=SimpleNamespace(sleep=self.advance), arm=Mock(return_value=dict(
                        path=ROUTE, issued_ns=self.now, expires_ns=self.end)))
        stack.enter_context(patch.multiple(guard, **fake))

    def advance(self, seconds):
        self.now += max(1, round(seconds * guard.SECOND))

    def acknowledge(self, cmd, **kwargs):
        self.assertEqual(cmd[0], "systemd-run")
        guard.save(self.folder / "armed.json", watchdog_pid=777, sandbox=NAME,
                   expires_ns=self.end, unit=UNIT)

    def command(self, *args, fds=()):
        if args[:3] == ("policy", "set", NAME):
            self.assertEqual(len(fds), 1)
            self.assertTrue(os.path.samestat(os.fstat(fds[0]), (self.folder / "lease.json").stat()))
            self.writes.append(Path(args[args.index("--policy") + 1]))
            return ""
        if args == ("sandbox", "stop", NAME):
            return ""
        if args == ("sandbox", "get", NAME, "--policy-only"):
            return self.policy
        if args == ("policy", "list", NAME):
            history = "VERSION HASH STATUS CREATED ERROR\n"
            for rev in range(self.revision, 0, -1):
                state = self.status if rev == self.revision else "Superseded"
                history += f"{rev} 0123456789ab {state} 1797485600863\n"
            return history
        self.fail(f"Unexpected CLI call {args}")

    def control(self):
        guard.controller(self.folder, NAME, ROUTE, 32, UNIT)

    def watch(self, *, early=False):
        guard.save(self.folder / "lease.json", path=ROUTE)
        if early:
            (self.folder / "receipt.ready").touch()
        else:
            self.now = self.end
        guard.watchdog(self.folder, NAME, self.end, UNIT)
        self.assertEqual(self.writes, [guard.BASE])

    def stopped(self):
        self.shell.assert_any_call("sandbox", "stop", NAME)
        for marker in ("restored", "closed"):
            self.assertFalse((self.folder / f"{marker}.json").exists())

    def test_no_grant_if_guard_pid_changed(self):
        self.manager.check_output.return_value = b"778\n"
        with self.assertRaises(RuntimeError):
            self.control()
        self.shell.assert_not_called()
        self.assertFalse((self.folder / "opening.json").exists())

    def test_suspended_during_grant_stops_on_late_return(self):
        def delayed(*args, **kwargs):
            self.now = self.end
            return self.command(*args, **kwargs)

        self.shell.side_effect = delayed
        with patch.object(guard, "snapshot") as snapshot, self.assertRaises(TimeoutError):
            self.control()
        self.assertEqual(self.writes, [self.folder / "grant.yaml"])
        snapshot.assert_not_called()
        self.stopped()
        self.assertFalse((self.folder / "opened.json").exists())

    def test_revoked_while_reading_snapshot_never_announces_open(self):
        def revoked(*args):
            (self.folder / "revoke.json").touch()

        with patch.object(guard, "snapshot", side_effect=revoked), self.assertRaises(TimeoutError):
            self.control()
        self.assertEqual(self.writes, [self.folder / "grant.yaml"])
        self.stopped()
        self.assertFalse((self.folder / "opened.json").exists())

    def test_death_before_open_leaves_verified_base(self):
        self.revision = 1
        self.watch()
        closed = guard.read(self.folder / "closed.json")
        self.assertEqual(closed["reason"], "base_already_loaded")
        self.assertFalse((self.folder / "restored.json").exists())

    def test_no_grant_base_rewrite_is_not_a_three_revision_run(self):
        self.revision = 2
        self.watch()
        self.assertTrue((self.folder / "closed.json").exists())
        self.assertFalse((self.folder / "restored.json").exists())

    def test_opened_marker_disallows_short_history(self):
        self.revision = 2
        (self.folder / "opened.json").touch()
        with self.assertRaises(ValueError):
            self.watch()
        self.stopped()

    def test_pending_revision_with_base_visible_stops(self):
        self.revision, self.status = 2, "Pending"
        with self.assertRaises(ValueError):
            self.watch()
        self.stopped()

    def test_wider_policy_after_restore_stops(self):
        self.revision = 2
        self.policy = BASE.replace("/v1/proposals", ROUTE)
        with self.assertRaises(ValueError):
            self.watch()
        self.stopped()

    def test_suspended_writer_during_expiry_stops_after_lock_timeout(self):
        with patch.object(guard.fcntl, "flock", side_effect=BlockingIOError), self.assertRaises(TimeoutError):
            self.watch()
        self.assertGreaterEqual(self.now, self.end + 4 * guard.SECOND)
        self.shell.assert_called_once_with("sandbox", "stop", NAME)
        self.stopped()

    def test_grant_landed_before_controller_published_opened(self):
        self.watch()
        self.assertEqual(guard.read(self.folder / "revoke.json")["reason"], "deadline")
        self.assertTrue((self.folder / "restored.json").exists())
        self.assertEqual((self.folder / "policy-3.yaml").read_text(encoding="utf-8"), BASE)

    def test_early_receipt_triggers_restore_before_expiry(self):
        self.watch(early=True)
        self.assertEqual(guard.read(self.folder / "revoke.json")["reason"], "receipt")
        self.assertLess(guard.read(self.folder / "restored.json")["ns"], self.end)


if __name__ == "__main__":
    unittest.main()
