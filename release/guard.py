"""Trusted Linux host only. Controller opens. Independent user service restores."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sandbox.capture import utc
from service.lease import arm, now_ns

BASE = ROOT / "sandbox/policy.yaml"
SECOND = 1_000_000_000


def read(path):
    return json.loads(path.read_bytes())


def save(path, /, **values):
    """Publish a complete, single-writer marker without overwriting prior evidence."""
    data = dict(at=utc(), ns=now_ns(), **values)
    tmp = path.with_suffix(".writing")
    with tmp.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.link(tmp, path)
    tmp.unlink()
    return data


def await_file(target, seconds, child=None):
    end = now_ns() + seconds * SECOND
    while not target.exists():
        if child and child.poll() is not None:
            raise RuntimeError(f"Process exited before {target.name} ({child.returncode})")
        if now_ns() >= end:
            raise TimeoutError(target.name)
        time.sleep(.03)
    return read(target)


def shell(*args, fds=()):
    return subprocess.run(["openshell", *args], check=True, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=32, pass_fds=fds).stdout


def snapshot(folder, name, number):
    policy = shell("sandbox", "get", name, "--policy-only")
    history = shell("policy", "list", name)
    initial = (ROOT / "evidence/drive/effective.yaml").read_text()
    if number == 2:
        path = read(folder / "lease.json")["path"]
        line = f"          - allow:\n              method: POST\n              path: {path}\n"
        expected = initial.replace("        allowed_ips:", line + "        allowed_ips:")
    else:
        expected = initial
    if policy != expected or not re.search(rf"(?m)^{number}\s+\S+\s+Loaded\b", history):
        raise ValueError("Unexpected effective policy or revision")
    for key, value in ((f"policy-{number}.yaml", policy), (f"revisions-{number}.txt", history)):
        with (folder / key).open("x") as f:
            f.write(value)


@contextmanager
def exclusive(folder):
    # The policy CLI inherits this lock. A controller killed while opening
    # cannot leave a delayed grant racing a completed restore.
    with (folder / "lease.json").open("rb") as lock:
        end = now_ns() + 4 * SECOND
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if now_ns() >= end:
                    raise TimeoutError("Policy writer stuck")
                time.sleep(.02)
        yield (lock.fileno(),)


def set_policy(name, file, fds):
    shell("policy", "set", name, "--policy", str(file), "--wait", "--timeout", "25", fds=fds)


def watchdog(folder, name, end, unit):
    """Own no grant mechanism. The deadline is an absolute argument, never refreshed."""
    pid = os.getpid()
    restore = False
    try:
        save(folder / "armed.json", watchdog_pid=pid, expires_ns=end, sandbox=name, unit=unit)
        early = folder / "receipt.ready"
        while now_ns() < end and not early.exists():
            time.sleep(min(.05, max(0, (end - now_ns()) / SECOND)))
        reason = "deadline" if now_ns() >= end else "receipt"
        save(folder / "revoke.json", watchdog_pid=pid, reason=reason)
        with exclusive(folder) as fds:
            set_policy(name, BASE, fds)
        try:
            snapshot(folder, name, 3)
        except ValueError:
            # Death before opening may leave the base unchanged. Never turn
            # a pending update or failed load into a successful demonstration.
            if (folder / "opened.json").exists():
                raise
            history = shell("policy", "list", name).splitlines()
            initial = (ROOT / "evidence/drive/effective.yaml").read_text()
            if (len(history) not in (2, 3)
                    or not re.match(r"^[12]\s+\S+\s+Loaded\b", history[1])
                    or shell("sandbox", "get", name, "--policy-only") != initial):
                raise
            save(folder / "closed.json", watchdog_pid=pid, reason="base_already_loaded")
        else:
            save(folder / "restored.json", watchdog_pid=pid)
        restore = True
    finally:
        if not restore:
            # A stop is a last resort, never a successful 403 demonstration.
            shell("sandbox", "stop", name)


def require_window(folder, end, name):
    # Never announce an open route after a delayed policy RPC or read.
    if now_ns() >= end or (folder / "revoke.json").exists():
        shell("sandbox", "stop", name)
        raise TimeoutError("Late grant refused")


def controller(folder, name, path, ttl, unit):
    """The only process allowed by this program to add the temporary POST."""
    pid = os.getpid()
    db = folder.with_suffix(".sqlite")
    lease = arm(folder.with_name(folder.name + "-lease"), path, ttl_seconds=ttl)
    end = lease["expires_ns"]
    save(folder / "lease.json", **lease, ttl_seconds=ttl, controller_pid=pid)
    subprocess.run([
        "systemd-run", "--user", "--quiet", "--collect", "--property=Type=exec",
        "--unit", unit, "--working-directory", str(ROOT), "/bin/bash", "-ec",
        'source agent/env.sh; exec /usr/bin/python3 -B release/guard.py watch "$@"',
        "watch", folder.name, name, str(end),
    ], check=True, timeout=10)
    ack = await_file(folder / "armed.json", 8)
    if (ack["expires_ns"], ack["sandbox"], ack["unit"]) != (end, name, unit):
        raise ValueError("Wrong guard acknowledgement")
    with exclusive(folder) as fds:
        main_pid = subprocess.check_output(["systemctl", "--user", "show", unit,
                                            "--property=MainPID", "--value"], timeout=3)
        if int(main_pid) != ack["watchdog_pid"] or end - now_ns() < 10 * SECOND:
            raise RuntimeError("Guard missing or too little time left")
        base = BASE.read_text().rstrip()
        grant = folder / "grant.yaml"
        with grant.open("x") as f:
            f.write(base + "\n          - allow: {method: POST, path: " + path + "}\n")
        save(folder / "opening.json", controller_pid=pid)
        if now_ns() >= end or (folder / "revoke.json").exists():
            raise TimeoutError("Late grant refused")
        set_policy(name, grant, fds)
    require_window(folder, end, name)
    snapshot(folder, name, 2)
    require_window(folder, end, name)
    save(folder / "opened.json", controller_pid=pid)
    # In the ordinary path, close early as soon as B has a receipt.
    # In the crash trial this process receives SIGKILL in this loop.
    conn = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=2)
    try:
        while now_ns() < end:
            if conn.execute("SELECT 1 FROM receipts WHERE classroom='B' AND commit_path=?", (path,)).fetchone():
                (folder / "receipt.ready").touch(exist_ok=False)
                break
            time.sleep(.05)
    finally:
        conn.close()
    await_file(folder / "restored.json", 60)


if __name__ == "__main__":
    os.umask(0o077)
    role, trial, sandbox, arg, *rest = sys.argv[1:]
    if (Path(os.environ["KIT"]).resolve() != ROOT or not re.fullmatch("[a-z][a-z0-9]{1,10}", trial)
            or not re.fullmatch("oc-[a-z0-9]+", sandbox)):
        raise ValueError("Expected isolated KIT, trial ID and OpenClaw sandbox")
    out = ROOT / "run" / trial
    unit = f"kit-guard-{trial}.service"
    if role == "control":
        controller(out, sandbox, arg, int(rest[0]), unit)
    elif role == "watch":
        watchdog(out, sandbox, int(arg), unit)
    else:
        raise ValueError("Unknown role")
