"""Network controls for the disposable split-port order service, never the host."""
from contextlib import closing
import ipaddress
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
from release.guard import await_file, read, save, shell
from sandbox.capture import write, utc
from service.lease import arm, now_ns

SECOND = 1_000_000_000
IMAGE = "localhost/thirteenth-kit:0.1.0"
TOOL = "localhost/kit-rule-tool:1"
RULES = ROOT / "network/rules.nft"


def docker(*args, data=None):
    result = subprocess.run(["docker", *map(str, args)], input=data or "", timeout=20,
                            text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError("Docker command failed: " + result.stderr[:400])
    return result.stdout.strip()


def netns(cid):
    return docker("exec", cid, "readlink", "/proc/self/ns/net")


def inspect(cid):
    if not re.fullmatch("[a-f0-9]{64}", cid):
        raise ValueError("An immutable container ID is required")
    # Only a namespace created for this synthetic fixture is eligible.
    info = json.loads(docker("inspect", "--type", "container", cid))[0]
    mode = info["HostConfig"]["NetworkMode"]
    if (mode != "bridge" or info["Config"]["Labels"].get("kit.role") != "isolated-order"
            or info["HostConfig"]["Privileged"] or info["NetworkSettings"]["Ports"]
            or info["HostConfig"]["PortBindings"]):
        raise ValueError("Expected a private unpublished container on the exercise bridge")
    host, inside = os.readlink("/proc/self/ns/net"), netns(cid)
    addr = info["NetworkSettings"]["Networks"]["bridge"]["IPAddress"]
    if (not re.fullmatch(r"net:\[\d+\]", inside) or inside == host
            or ipaddress.ip_address(addr) not in ipaddress.ip_network("172.17.0.0/16")
            or addr == "172.17.0.1"):
        raise ValueError("Network namespace or address mismatch")
    return dict(netns=inside, host_netns=host, container=cid, ip=addr,
                network_mode=mode, published_ports=info["NetworkSettings"]["Ports"])


def nft(cid, *, action="inspect", ttl=None):
    inspect(cid)
    # No privileged container, socket mount, host networking or persistent
    # NET_ADMIN process. Only this transient utility joins the order netns.
    cmd = ["run", "--rm", "-i", "--network", "container:" + cid, "--cap-drop", "ALL",
           "--cap-add", "NET_ADMIN", "--read-only", TOOL]
    if action == "inspect":
        return json.loads(docker(*cmd, "-j", "list", "table", "inet", "kit"))
    if action == "setup":
        data = RULES.read_text()
    elif action == "open" and ttl in (32, 60):
        data = f"add element inet kit leases {{ 18767 timeout {ttl}s }}\n"
    elif action == "close":
        data = "flush set inet kit leases\n"
    else:
        raise ValueError("Unsupported fixture operation")
    docker(*cmd, "-f", "-", data=data)


def capture(out, cid, label):
    ns = now_ns()
    rules = nft(cid)
    write(out / f"nft-{label}.json", dict(ns=ns, end_ns=now_ns(), rules=rules))
    return rules


def policy(ip, path=None):
    base = (ROOT / "sandbox/policy.yaml").read_text().replace("172.17.0.1", ip)
    if not path:
        return base
    if not re.fullmatch(r"/v1/commit/[a-f0-9]{16}", path):
        raise ValueError("Not a draft path")
    return base.rstrip() + f"""
      - host: "{ip}"
        port: 18767
        allowed_ips: ["{ip}/32"]
        protocol: rest
        enforcement: enforce
        rules:
          - allow: {{method: POST, path: {path}}}
"""


def loaded(out, name, n, path):
    policy_file = shell("sandbox", "get", name, "--policy-only")
    history = shell("policy", "list", name)
    write(out / f"policy-{n}.yaml", policy_file)
    write(out / f"revisions-{n}.txt", history)
    if (path in policy_file) != (n == 2) or not re.search(rf"(?m)^{n}\s+\S+\s+Loaded\b", history):
        raise RuntimeError("Unexpected OpenShell policy or revision")


def control(out, private, info, *, before_open=None):
    name, cid, ttl = info["sandbox"], info["container"], info["ttl_seconds"]
    if inspect(cid)["netns"] != info["netns"]:
        raise ValueError("Namespace changed")
    lease = arm(private / "lease", info["path"], info["service_ttl_seconds"])
    write(out / "lease.json", dict(**lease, controller_pid=os.getpid()))
    # Use an atomic handoff between the two real release processes.
    save(private / "assigned.json", expires_ns=lease["expires_ns"])
    ack = await_file(private / "ready.json", 8)
    if ack["expires_ns"] != lease["expires_ns"] or ack["watchdog_pid"] != info["watchdog_pid"]:
        raise ValueError("Watchdog did not acknowledge this deadline")
    shell("policy", "set", name, "--policy", str(out / "grant.yaml"), "--wait", "--timeout", "25")
    loaded(out, name, 2, info["path"])
    if before_open is not None:
        before_open(out, info["ip"], info["path"])
    if now_ns() + (ttl + 1) * SECOND >= lease["expires_ns"]:
        raise TimeoutError("Insufficient service lease remaining")
    at, start = utc(), now_ns()
    nft(cid, action="open", ttl=ttl)
    end = now_ns()
    write(out / "timer.json", dict(at=at, start_ns=start, end_ns=end, ttl_seconds=ttl))
    save(private / "opened.json", controller_pid=os.getpid())
    with closing(sqlite3.connect((private / "ledger.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        while now_ns() < lease["expires_ns"]:
            if db.execute("SELECT 1 FROM receipts WHERE classroom='B' AND commit_path=?",
                          (info["path"],)).fetchone():
                save(private / "receipt.json", controller_pid=os.getpid())
                break
            time.sleep(.04)
    await_file(private / "restored.json", 50)


def watch(out, private):
    deadline = await_file(private / "assigned.json", 15)["expires_ns"]
    info = read(out / "run.json")
    if os.getpid() != info["watchdog_pid"]:
        raise ValueError("Wrong watchdog")
    record = dict(ns=now_ns(), watchdog_pid=os.getpid(), expires_ns=deadline)
    write(out / "armed.json", record)
    save(private / "ready.json", watchdog_pid=os.getpid(), expires_ns=deadline)
    while now_ns() < deadline and not (private / "receipt.json").exists():
        time.sleep(.04)
    # Close early on a confirmed order. After a crash the kernel has the
    # deadline already. No process has to touch the timed element again.
    name = info["sandbox"]
    try:
        nft(info["container"], action="close")
        shell("policy", "set", name, "--policy", str(out / "base.yaml"), "--wait", "--timeout", "25")
        loaded(out, name, 3, info["path"])
        save(private / "restored.json", watchdog_pid=os.getpid())
    except BaseException:
        shell("sandbox", "stop", name)
        raise


if __name__ == "__main__":
    os.umask(0o077)
    role, trial = sys.argv[1:]
    if Path(os.environ["KIT"]).resolve() != ROOT or not re.fullmatch("n[0-9]{2,5}", trial):
        raise ValueError("Unexpected trial or installation")
    out = ROOT / "run" / trial
    private = ROOT / "run" / (trial + "-private")
    if role == "watch":
        watch(out, private)
    elif role == "control":
        control(out, private, read(out / "run.json"))
    else:
        raise ValueError("Invalid role")
