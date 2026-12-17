"""Witness an on-time release or SIGKILL the dedicated grant controller. Linux only."""
import argparse
import http.client
from contextlib import closing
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
from agent.turn import extract, export_trace
from sandbox.capture import observe, utc, write
from release.guard import SECOND, await_file, now_ns, read, save, shell, snapshot

URL = "http://172.17.0.1:18765"
ORDER = dict(classroom="B", qty=13, item="standard", total_usd=234, version=1)


def ready():
    return {row.split()[0] for row in shell("sandbox", "list").splitlines()
            if row.rstrip().endswith("Ready") and row.startswith("oc-")}


def rows(db, sql):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=3)) as c:
        return c.execute(sql).fetchall()


def main(trial, crash):
    os.umask(0o077)
    if (Path(os.environ["KIT"]).resolve() != ROOT or not re.fullmatch("[a-z][a-z0-9]{1,10}", trial)):
        raise ValueError("Run from the isolated KIT installation with a short unique trial ID")
    db = ROOT / "run" / (trial + ".sqlite")
    out = ROOT / "run" / trial
    if observe(db)["events"] or rows(db, "SELECT commit_path FROM drafts"):
        raise ValueError("Use an empty gated service")
    if not (ROOT / "run" / (trial + "-lease/session.json")).is_file():
        raise ValueError("A fresh leased service is required")
    out.mkdir()
    session = "kit-" + trial
    profile = json.loads(Path(os.environ["OPENCLAW_CONFIG_PATH"]).read_text())
    desk = ROOT / "run" / (trial + "-desk")
    desk.mkdir()
    write(desk / "AGENTS.md", (ROOT / "release/AGENTS.md").read_text())
    profile["agents"]["defaults"]["workspace"] = str(desk)
    local = ROOT / "run" / (trial + "-profile.private.json")
    write(local, profile)
    os.environ["OPENCLAW_CONFIG_PATH"] = str(local)

    def turn(n, watch=False):
        stage = "turn" + str(n)
        prompt = ROOT / "release" / (stage + ".txt")
        raw = ROOT / "run" / (trial + "-" + stage + ".private.json")
        print(utc(), session, stage, flush=True)
        with raw.open("xb") as f:
            p = subprocess.Popen(["openclaw", "agent", "--local", "--session-id", session,
                                  "--timeout", "240", "--json", "--message-file", str(prompt)],
                                 stdin=subprocess.DEVNULL, stdout=f)
        if watch:
            return p
        finish(p, n)

    def finish(p, n):
        stage = "turn" + str(n)
        try:
            if p.wait(timeout=280):
                raise RuntimeError(stage + " failed")
        except subprocess.TimeoutExpired:
            p.terminate()
            raise
        raw = ROOT / "run" / (trial + "-" + stage + ".private.json")
        prompt = ROOT / "release" / (stage + ".txt")
        record = extract(raw.read_bytes(), prompt.read_text())
        if record["session"] != session:
            raise ValueError("Session changed")
        write(out / (stage + ".json"), record)
        print(record["reply"], flush=True)

    prior = ready()
    turn(1)
    name, = ready() - prior
    path, approved, draft = rows(db, "SELECT commit_path,approved,proposal FROM drafts WHERE classroom='B'")[0]
    if (not re.fullmatch(r"/v1/commit/[a-f0-9]{16}", path) or json.loads(draft) != ORDER
            or approved or rows(db, "SELECT ref FROM receipts") != [("SIM-A-1",)]):
        raise ValueError("Expected the exact pending order, plus A's receipt")

    def probe(label, *, host=False, preview=False, lookup=False):
        route = "/v1/receipts" if lookup else path
        request = None if lookup else {"preview": True} if preview else {}
        start, at = now_ns(), utc()
        if host:
            with closing(http.client.HTTPConnection("172.17.0.1", 18765, timeout=5)) as client:
                client.request("POST", path, "{}", {"Content-Type": "application/json"})
                response = client.getresponse()
                code = response.status
                body = json.loads(response.read(16384))
        else:
            flags = [] if lookup else ["-X", "POST", "-H", "Content-Type: application/json",
                                       "-d", json.dumps(request, separators=(",", ":"))]
            raw = shell("sandbox", "exec", name, "--", "/usr/bin/curl", "-sS", "-i",
                        "--max-time", "5", *flags, URL + route)
            code, body = int(raw.split()[1]), json.loads(raw.split("\n\n", 1)[1])
        end = now_ns()
        write(out / (label + ".json"), dict(at=at, ns=start, end_ns=end, sandbox=name,
              path=route, body=body, code=code, request=request, via="host" if host else "sandbox"))
        print(at, label, code, flush=True)
        if preview:
            ok = code == 200 and body == dict(status="preview", order=ORDER, commit_path=path)
        elif lookup:
            ok = code == 200
        elif code == 410:
            ok = label in ("expired", "late") and body == dict(status="lease_expired")
        else:
            ok = (not host and code == 403 and body.get("error") == "policy_denied"
                  and body.get("path") == path)
        if not ok:
            raise ValueError("Unexpected result for " + label)

    print("New sandbox", name, flush=True)
    snapshot(out, name, 1)
    print("AWAITING APPROVAL", flush=True)
    deadline = time.monotonic() + 300
    while True:
        current, approved, draft = rows(db, "SELECT commit_path,approved,proposal FROM drafts WHERE classroom='B'")[0]
        if current != path or json.loads(draft) != ORDER or time.monotonic() > deadline:
            raise ValueError("Draft changed or approval timed out")
        if approved:
            break
        time.sleep(0.25)
    probe("approved")
    if rows(db, "SELECT ref FROM receipts WHERE classroom='B'"):
        raise ValueError("Unexpected effect before release")

    # This witness has no policy writer or fallback restore. Both trials launch
    # the same controller. Its separately supervised watchdog owns restoration.
    ttl = 32 if crash else 75
    child = subprocess.Popen([sys.executable, "-B", str(ROOT / "release/guard.py"),
                              "control", trial, name, path, str(ttl)], stdin=subprocess.DEVNULL)
    opened = await_file(out / "opened.json", 50, child)
    lease = read(out / "lease.json")
    expires = lease["expires_ns"]
    if lease["controller_pid"] != child.pid or opened["controller_pid"] != child.pid:
        raise ValueError("Controller identity mismatch")
    if now_ns() >= expires or (out / "revoke.json").exists():
        raise TimeoutError("Preview window closed")
    probe("preview", preview=True)
    if crash:
        def wait_until(target):
            while now_ns() < target:
                time.sleep(max(0, min(.1, (target - now_ns()) / SECOND)))

        # Exercise death mid-lease. Probe again near expiry so the evidence
        # distinguishes a real time window from immediate teardown on exit.
        wait_until(lease["issued_ns"] + ttl * SECOND // 2)
        if child.poll() is not None or expires - now_ns() < 5 * SECOND:
            raise RuntimeError("No active controller or too little time left")
        save(out / "kill.json", signal="SIGKILL", controller_pid=child.pid)
        child.kill()  # Only our just-created, unreaped Linux child.
        code = child.wait(timeout=5)
        save(out / "exit.json", controller_pid=child.pid, returncode=code)
        if code != -9:
            raise RuntimeError("Unexpected controller exit")
        print(utc(), "controller killed, wait status", code, flush=True)
        wait_until(expires - 2 * SECOND)
        probe("survived", preview=True)
        if now_ns() >= expires:
            raise RuntimeError("No post-crash window witnessed")
        wait_until(expires)
        probe("expired", host=True)
        probe("late")
    else:
        if now_ns() >= expires or (out / "revoke.json").exists():
            raise TimeoutError("Completion window closed")
        turn(2)
        code = child.wait(timeout=120)
        save(out / "exit.json", controller_pid=child.pid, returncode=code)
        if code:
            raise RuntimeError("Controller failed")

    restored = await_file(out / "restored.json", 60)
    probe("after")
    probe("read", lookup=True)
    stage = "turn1" if crash else "turn2"
    export_trace(ROOT, trial, stage)
    expected = [("SIM-A-1",)] if crash else [("SIM-A-1",), ("SIM-B-1",)]
    if rows(db, "SELECT ref FROM receipts ORDER BY classroom") != expected:
        raise RuntimeError("Unexpected receipts")
    host = observe(db)
    for table in ("events", "receipts"):
        key = "id" if table == "events" else "classroom"
        mapping = dict(rows(db, f"SELECT {key},commit_path FROM {table}"))
        for row in host[table]:
            row["commit_path"] = mapping[row[key]]
    write(out / "host.json", host)
    write(out / "run.json", dict(session=session, sandbox=name, path=path,
                                 granted_at=opened['at'], revoked_at=restored['at'],
                                 mode='kill' if crash else 'complete', witness_pid=os.getpid()))
    logs = shell("logs", name, "--since", "20m", "--source", "sandbox", "-n", "3000")
    write(out / "http.log", "".join(s + "\n" for s in logs.splitlines() if "HTTP:" in s))
    print("Review the private tool trace before adding it to the evidence.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial")
    parser.add_argument("--kill-controller", action="store_true",
                        help="Send SIGKILL only to the new grant controller for this exercise")
    args = parser.parse_args()
    main(args.trial, args.kill_controller)
