"""Live OpenClaw trial on dedicated Linux lab infrastructure. Use a fresh ID."""
import argparse
import ctypes
import shutil
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent.turn import extract, export_trace
from sandbox.capture import observe, utc, write
from release.guard import await_file, now_ns, read, save, shell
from release.run import ready, rows
from network.lease_net import IMAGE, RULES, SECOND, capture, docker, inspect, loaded, nft, policy
from network.probe import Probes

GATEWAY = ["openshell-gateway", "--compute-driver", "docker", "--name", "kit", "--port", "17675"]
PROGRAM = [sys.executable, "-B", str(ROOT / "network/lease_net.py")]


def group_members(pgid):
    members = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if os.getpgid(int(entry.name)) == pgid:
                    members.append(int(entry.name))
            except ProcessLookupError:
                pass
    return sorted(members)


def interrupt(out, children, trial):
    group = children["gateway"].pid
    expected = dict(gateway=GATEWAY, controller=PROGRAM + ["control", trial],
                    watchdog=PROGRAM + ["watch", trial])
    if set(children) != set(expected) or group <= 1 or group == os.getpgrp():
        raise RuntimeError("Unsafe group")
    members, groups = {}, {}
    for role, child in children.items():
        if child.poll() is not None or child.args != expected[role]:
            raise RuntimeError("Unexpected or exited child")
        argv = Path(f"/proc/{child.pid}/cmdline").read_bytes().decode().rstrip("\0").split("\0")
        if argv != expected[role] or os.getpgid(child.pid) != group:
            raise RuntimeError("Child identity changed: " + role)
        members[role] = child.pid
        groups[role] = os.getpgid(child.pid)
    # The gateway spawns exactly one dedicated Docker driver in its group.
    # Verify the binary, parent and peer. Refuse any unrecognized group member.
    driver, = set(group_members(group)) - set(members.values())
    proc = Path("/proc") / str(driver)
    exe = shutil.which("openshell-driver-docker")
    argv = (proc / "cmdline").read_bytes().decode().rstrip("\0").split("\0")
    if (not exe or (proc / "exe").resolve() != Path(exe).resolve()
            or not re.search(rf"(?m)^PPid:\s+{group}$", (proc / "status").read_text())
            or len(argv) != 8 or argv[:3] != [exe, "serve", "--bind-socket"]
            or not Path(argv[3]).resolve().is_relative_to(ROOT / "home")
            or Path(argv[3]).name != "driver.sock"
            or argv[4:] != ["--expected-peer-pid", str(group), "--log-level", "info"]):
        raise RuntimeError("Expected the gateway's dedicated Docker driver")
    members["driver"], groups["driver"] = driver, os.getpgid(driver)
    if group_members(group) != sorted(members.values()):
        raise RuntimeError("Group is not exclusive to this trial")
    at, start = utc(), now_ns()
    os.killpg(group, signal.SIGKILL)
    codes = {role: child.wait(timeout=4) for role, child in children.items()}
    limit = now_ns() + 4 * SECOND
    while now_ns() < limit:
        pid, status = os.waitpid(driver, os.WNOHANG)
        if pid:
            codes["driver"] = os.waitstatus_to_exitcode(status)
            break
        time.sleep(.005)
    if "driver" not in codes:
        raise RuntimeError("Missing driver wait result")
    end = now_ns()
    remaining = group_members(group)
    write(out / "cut.json", dict(at=at, start_ns=start, end_ns=end, pgid=group, members=members,
          groups=groups, signal="SIGKILL", witness_pgid=os.getpgrp(), returncodes=codes,
          programs=dict(driver="openshell-driver-docker serve", gateway="openshell-gateway", controller="lease_net.py control",
                        watchdog="lease_net.py watch"), remaining=remaining))
    print(utc(), "SIGKILL", codes, flush=True)
    if remaining or set(codes.values()) != {-9}:
        raise RuntimeError("Incomplete group exit")


def gateway_listeners():
    return subprocess.run(["ss", "-ltnpH", "sport = :17675"], check=True,
                          text=True, capture_output=True, timeout=5).stdout.strip().splitlines()


def start_gateway(out, children):
    if gateway_listeners():
        raise RuntimeError("Port 17675 must be free")
    with (out.parent / (out.name + "-gateway.private.log")).open("ab") as f:
        p = subprocess.Popen(GATEWAY, process_group=0, stdin=subprocess.DEVNULL,
                             stdout=f, stderr=subprocess.STDOUT)
    children["gateway"] = p
    for _ in range(60):
        time.sleep(.25)
        if p.poll() is not None:
            break
        listeners = gateway_listeners()
        if not listeners:
            continue
        if (len(listeners) != 1 or f"pid={p.pid}," not in listeners[0]
                or "127.0.0.1:17675" not in listeners[0]):
            raise RuntimeError("Gateway listener identity mismatch")
        try:
            ready()
        except subprocess.CalledProcessError:
            continue
        if p.poll() is None:
            return p
    raise RuntimeError("Dedicated gateway did not start")


def schedule(name, origin, ip, path, target):
    launcher = """import subprocess,sys
p = subprocess.Popen([sys.executable, '-c', *sys.argv[1:]], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(p.pid)"""
    source = (ROOT / "network/worker.py").read_text()
    pid = shell("sandbox", "exec", name, "--", "/usr/bin/python3", "-c", launcher,
                source, str(origin), ip, path, target)
    if not pid.strip().isdigit():
        raise RuntimeError("Could not schedule sandbox checks")


def report(out, db, crash):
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


def trial_run(trial, out, private, env, crash):
    cid = docker("run", "--rm", "-d", "--network", "bridge", "--label", "kit.role=isolated-order",
                 "--cap-drop", "ALL", "--read-only", IMAGE, "sleep", "1800")
    env["containers"].append(cid)
    identity = inspect(cid)
    ip = identity["ip"]
    nft(cid, action="setup")
    write(out / "rules.nft", RULES.read_text())
    capture(out, cid, "closed")
    write(out / "base.yaml", policy(ip))
    db = private / "ledger.sqlite"
    svc = docker("run", "--rm", "-d", "--network", "container:" + cid, "--cap-drop", "ALL",
                 "--read-only", "--user", "1000:1000", "-e", "KIT_ISOLATED_FIXTURE=1",
                 "-v", str(ROOT / "network") + ":/app/network:ro",
                 "-v", str(ROOT / "service") + ":/app/service:ro",
                 "-v", f"{private}:{private}:rw", "-w", "/app", IMAGE,
                 "python3", "-B", "network/fixture.py", "--db", db, "--lease-dir", private / "lease")
    env["containers"].append(svc)
    await_file(private / "lease/session.json", 6)
    children = env["children"]
    gateway = start_gateway(out, children)
    session = "kit-" + trial
    profile = json.loads(Path(os.environ["OPENCLAW_CONFIG_PATH"]).read_text())
    desk = ROOT / "run" / (trial + "-desk")
    desk.mkdir()
    notes = (ROOT / "release/AGENTS.md").read_text().replace("172.17.0.1", ip)
    notes = notes.replace("to its exact commit_path", f"to http://{ip}:18767 plus its exact commit_path")
    write(desk / "AGENTS.md", notes)
    profile["plugins"]["entries"]["openshell"]["config"]["policy"] = str(out / "base.yaml")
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


    if ready():
        raise RuntimeError("Use a dedicated gateway without other active sandboxes")
    turn(1)
    name, = ready()
    env["name"] = name
    print("Sandbox", name, flush=True)
    approval = json.loads(docker("exec", svc, "python3", "-B", "network/fixture.py", "--approve"))
    path = approval["path"]
    write(out / "grant.yaml", policy(ip, path))
    loaded(out, name, 1, path)
    probes = Probes(ip, path)
    env["probes"] = probes
    probes.call("split")

    def spawn(role):
        return subprocess.Popen(PROGRAM + [role, trial], process_group=gateway.pid,
                                stdin=subprocess.DEVNULL)

    watcher = children["watchdog"] = spawn("watch")
    write(out / "run.json", dict(**identity, session=session, sandbox=name, path=path,
          witness_pid=os.getpid(), ttl_seconds=32 if crash else 60, service_ttl_seconds=80,
          watchdog_pid=watcher.pid))
    controller = children["controller"] = spawn("control")
    await_file(private / "opened.json", 50, controller)
    timer = read(out / "timer.json")
    origin = timer["end_ns"]
    print(utc(), "Network window installed", flush=True)

    def wait(offset):
        time.sleep(max(0, (origin - now_ns()) / SECOND + offset))

    target = "/tmp/kit-controls-" + trial
    if crash:
        candidates = docker("ps", "--no-trunc", "--filter", "name=openshell-default--" + name + "-",
                            "--format", "{{.ID}} {{.Names}}").splitlines()
        pattern = r"openshell-default--" + re.escape(name) + r"-[a-f0-9-]{36}"
        sandbox_id, = [cid for cid, label in (line.split() for line in candidates)
                       if re.fullmatch(pattern, label) and re.fullmatch("[a-f0-9]{64}", cid)]
        schedule(name, origin, ip, path, target)
    capture(out, cid, "open")
    probes.call("before")
    if crash:
        wait(12)
        if now_ns() > origin + 15 * SECOND:
            raise TimeoutError("Missed mid-window cut")
        interrupt(out, children, trial)
        wait(16)
        probes.call("after")
        capture(out, cid, "alive")
        wait(28)
        probes.call("held")
        wait(32.35)
        capture(out, cid, "expired")
        probes.call("reuse")
        capture(out, cid, "held")
        probes.call("fresh")
        capture(out, cid, "fresh")
        probes.call("read")
        write(out / "probes.json", probes.results)
        print(utc(), [p["code"] for p in probes.results], flush=True)
        wait(47)
        capture(out, cid, "sandbox")
        if inspect(cid) != identity or group_members(gateway.pid):
            raise RuntimeError("Isolation changed")
        report(out, db, crash)
        # A gateway restart can retire the old sandbox. Collect its one
        # predetermined result file first. No exec or policy change is needed.
        result = out.parent / (trial + "-worker.private.json")
        docker("cp", sandbox_id + ":" + target, result)
        if result.is_symlink() or not result.is_file() or result.stat().st_size > 16384:
            raise RuntimeError("Expected one small sandbox result file")
        write(out / "sandbox-controls.json", read(result))
        save(out / "recovery.json", netns=identity["netns"])
        start_gateway(out, children)
    else:
        turn(2)
        if controller.wait(timeout=120) or watcher.wait(timeout=20):
            raise RuntimeError("Release failed")
        write(out / "restored.json", read(private / "restored.json"))
        capture(out, cid, "expired")
        probes.call("read")
        write(out / "probes.json", probes.results)
        report(out, db, crash)
    export_trace(ROOT, trial, "turn1" if crash else "turn2")
    if not crash:
        logs = shell("logs", name, "--since", "20m", "--source", "sandbox", "-n", "3000")
        write(out / "http.log", "".join(s + "\n" for s in logs.splitlines() if "HTTP:" in s))
    print(utc(), "Done. Inspect private trace before sharing.", flush=True)


def main(trial, crash):
    os.umask(0o077)
    if Path(os.environ["KIT"]).resolve() != ROOT or not re.fullmatch("n[0-9]{2,5}", trial):
        raise ValueError("Unexpected trial or installation")
    out, private = ROOT / "run" / trial, ROOT / "run" / (trial + "-private")
    out.mkdir()
    private.mkdir()
    # Reap the gateway's own orphaned driver on Linux (PR_SET_CHILD_SUBREAPER).
    if crash and ctypes.CDLL(None).prctl(36, 1, 0, 0, 0):
        raise RuntimeError("Cannot collect driver status")
    env = dict(containers=[], children={})
    try:
        trial_run(trial, out, private, env, crash)
    finally:
        if "probes" in env:
            env["probes"].close()
        if "name" in env:
            try:
                shell("sandbox", "stop", env["name"])
            except subprocess.SubprocessError:
                print("Check sandbox cleanup", env["name"])
        for child in reversed(list(env["children"].values())):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        for cid in reversed(env["containers"]):
            try:
                docker("stop", "-t", 2, cid)
            except RuntimeError:
                print("Check container cleanup", cid)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("trial")
    cli.add_argument("--crash", action="store_true", help="SIGKILL this trial's three children and the gateway driver together")
    args = cli.parse_args()
    main(args.trial, args.crash)
