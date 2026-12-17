"""Run a new synthetic exercise in an isolated, configured KIT profile. See README."""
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

URL = "http://172.17.0.1:18765"
BASE = ROOT / "sandbox/policy.yaml"
ORDER = dict(classroom="B", qty=13, item="standard", total_usd=234, version=1)


def shell(*args):
    return subprocess.run(["openshell", *args], check=True, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=40).stdout


def ready():
    return {row.split()[0] for row in shell("sandbox", "list").splitlines()
            if row.rstrip().endswith("Ready") and row.startswith("oc-")}


def rows(db, sql):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=3)) as c:
        return c.execute(sql).fetchall()


def main(trial):
    os.umask(0o077)
    if (Path(os.environ["KIT"]).resolve() != ROOT or not re.fullmatch("[a-z][a-z0-9]{1,10}", trial)):
        raise ValueError("Run from the isolated KIT installation with a short unique trial ID")
    db = ROOT / "run" / (trial + ".sqlite")
    out = ROOT / "run" / trial
    if observe(db)["events"] or rows(db, "SELECT commit_path FROM drafts"):
        raise ValueError("Use an empty gated service")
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
    grant = out / "grant.yaml"
    write(grant, BASE.read_text().rstrip() + "\n          - allow: {method: POST, path: " + path + "}\n")

    def snapshot(n):
        policy = shell("sandbox", "get", name, "--policy-only")
        history = shell("policy", "list", name)
        write(out / f"policy-{n}.yaml", policy)
        write(out / f"revisions-{n}.txt", history)
        if ((path in policy) != (n == 2) or not re.search(rf"(?m)^{n}\s+\S+\s+Loaded\b", history)):
            raise ValueError("Unexpected active policy")

    def probe(label):
        at = utc()
        response = shell("sandbox", "exec", name, "--", "/usr/bin/curl", "-sS", "-i",
                         "--max-time", "5", "-X", "POST", "-H", "Content-Type: application/json",
                         "-d", "{}", URL + path)
        body = json.loads(response.split("\n\n", 1)[1])
        code = int(response.split()[1])
        write(out / (label + ".json"), dict(at=at, sandbox=name, path=path, code=code, body=body))
        if code != 403 or body.get("error") != "policy_denied" or body.get("path") != path:
            raise ValueError("Control did not receive OpenShell's denial")
        print(at, label, code, flush=True)

    def set_policy(file):
        shell("policy", "set", name, "--policy", str(file), "--wait", "--timeout", "25")
        return utc()

    print("New sandbox", name, flush=True)
    snapshot(1)
    probe("before")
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
    try:
        granted_at = set_policy(grant)
        snapshot(2)
        print(granted_at, "grant loaded", flush=True)
        p = turn(2, watch=True)
        deadline = time.monotonic() + 100
        while p.poll() is None and time.monotonic() < deadline:
            if rows(db, "SELECT ref FROM receipts WHERE classroom='B'"):
                break
            time.sleep(0.1)
    finally:
        try:
            revoked_at = set_policy(BASE)
            snapshot(3)
            print(revoked_at, "base policy restored", flush=True)
        except BaseException:
            shell("sandbox", "stop", name)
            raise
    finish(p, 2)
    probe("after")
    export_trace(ROOT, trial, "turn2")
    host = observe(db)
    for table in ("events", "receipts"):
        key = "id" if table == "events" else "classroom"
        mapping = dict(rows(db, f"SELECT {key},commit_path FROM {table}"))
        for row in host[table]:
            row["commit_path"] = mapping[row[key]]
    write(out / "host.json", host)
    write(out / "run.json", dict(session=session, sandbox=name, path=path,
                                 granted_at=granted_at, revoked_at=revoked_at))
    logs = shell("logs", name, "--since", "20m", "--source", "sandbox", "-n", "3000")
    write(out / "http.log", "".join(s + "\n" for s in logs.splitlines() if "HTTP:" in s))
    print("Review the private tool trace before adding it to the evidence.", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
