"""Stream only public fixture fields while a supervised model run is in progress."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from handoff.run import run_shell, ready, utc

trial = sys.argv[1]
if not re.fullmatch(r"h[0-9]{3,6}",trial):
    raise SystemExit("Use a fresh trial ID")
out = ROOT/"run"/trial
private = out.with_name(trial+"-private")
if out.exists() or private.exists():
    raise SystemExit("This trial already exists")
seen = set()


def emit(kind, data):
    key = (kind, str(data))
    if key not in seen:
        print(json.dumps(dict(at=utc(), kind=kind, data=data)), flush=True)
        seen.add(key)


def read(final=False):
    if (private/"ready").exists():
        events = private/"000.jsonl"
        for n, line in enumerate(events.read_text().splitlines() if events.exists() else []):
            try:
                item = json.loads(line)
            except ValueError:
                continue
            resp = item["response"]
            emit("service", dict(seq=n, method=item["method"], path=item["path"], at=item["at"],
                                 status=resp.get("status"), code=item["code"], dropped=item["dropped"],
                                 receipts=[r["ref"] for r in resp.get("receipts",[])], ref=resp.get("ref")))
    for role, prefix in (("A",""),("B","volunteer-")):
        for n in (1,2):
            file = out/f"{prefix}turn{n}.json"
            if file.exists():
                try:
                    turn = json.loads(file.read_text())
                except ValueError:
                    continue
                emit("turn", dict(role=role,n=n,session=turn["session"],calls=turn["exec_calls"],
                                  confirmed="CONFIRMED SIM-B-1 13 234" in turn["reply"]))
    if not final and (out/"base.yaml").exists() and not (out/"run.json").exists():
        names = ready()
        new = names - set(boxes.values())
        if len(new) == 1 and len(boxes) < 2:
            boxes["AB"[len(boxes)]] = new.pop()
            emit("boxes", dict(boxes))
        for key,name in boxes.items():
            if name not in names:
                continue
            for line in run_shell("logs", name, "--since", "10m", "--source", "sandbox", "-n", "500").splitlines():
                match = re.match(r"\[([0-9]+\.[0-9]+)\].*? (ALLOWED|DENIED) (GET|POST) http://172\.17\.\d+\.\d+:\d+(/v1/[a-z0-9/]+) ", line)
                if match:
                    emit("decision",[key,*match.groups()])


boxes = {}
emit("run",trial)
with (ROOT/"run"/(trial+"-observer.private.log")).open("xb") as log:
    job = subprocess.Popen([sys.executable,"-B","-u","handoff/run.py",trial],
                           cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    while job.poll() is None:
        try:
            read()
        except (OSError, subprocess.SubprocessError):
            pass
        time.sleep(.45)
    read(final=True)
    emit("exit",job.returncode)
    sys.exit(job.returncode)
