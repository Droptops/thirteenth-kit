"""Build a compact judge view and row-level results from verified captures."""
import argparse
import csv
import io
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from handoff.verify_live import verify_live
from handoff.verify_controls import SCENARIOS, verify_controls, load

BASE = "https://github.com/Droptops/thirteenth-kit"
RECORDS = BASE + "/blob/main/evidence/handoff/"
LIVE = ROOT/"evidence/handoff"
CONTROLS = ROOT/"evidence/shifts"
SITE = ROOT/"handoff"


def board(summary, stats):
    captures = load(LIVE/"run.json")
    phases = []
    for n, (name, pair) in enumerate(summary["preview_http"].items()):
        phase = {}
        for i, key in enumerate(("a","b")):
            log = ("volunteer-" if i else "")+"http.log"
            lines = (LIVE/log).read_text().splitlines()
            call = captures["phases"][n]["probes"][key.upper()]
            from drive.verify import stamp
            matches = [j for j,line in enumerate(lines,1) if summary["route"] in line and
                       stamp(call["start"])-1 <= int(line[1:15].replace(".","")) <= stamp(call["end"])+1]
            line, = matches
            phase[key] = dict(status=pair[i],href=f"{RECORDS}{log}#L{line}")
        phases.append(phase)
    rows = [dict(scenario=case, total=20, passed=stats[case]) for case in SCENARIOS]
    return dict(run=summary["sessions"]["A"].removeprefix("kit-"),
                source=BASE+"/tree/main/evidence/handoff", phases=phases,
                commit=dict(href=RECORDS+"service.json"),
                receipts=dict(a=RECORDS+"turn2.json", b=RECORDS+"volunteer-turn2.json",id=summary["receipt"]),
                trials=dict(href=BASE+"/blob/main/handoff/results.csv", rows=rows))


def results():
    dst = io.StringIO()
    out = csv.writer(dst,lineterminator="\n")
    out.writerow(["Trial","Scenario","From","To","Kits","USD","Before A/B","Gap A/B","Transfer A/B",
                  "Closed A/B","Client HTTP","Order reached service","Ledger status","Receipts","Evidence"])
    for p in sorted(CONTROLS.glob("*/[0-9]*.json")):
        row = load(p)
        phases = [" / ".join(str(s["probes"][a]["status"]) for a in "AB") for s in row["phases"]]
        db = row["ledger"]
        order = db["drafts"][0]["order"]
        commit = [e for e in db["events"] if e["action"]=="commit"]
        out.writerow([int(row["slot"]),row["scenario"],row["outgoing"],
                      row["phases"][2]["owner"] or "none",order["qty"],order["total"],*phases,
                      row["submit"]["status"],"yes" if commit else "no",commit[0]["status"] if commit else "no write",
                      len(db["receipts"]), BASE+"/blob/main/"+p.relative_to(ROOT).as_posix()])
    return dst.getvalue()


def skill_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer,"w") as z:
        for name in ("SKILL.md","README.md","handoff.py","test_handoff.py"):
            member = zipfile.ZipInfo("shift-handoff/"+name)
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            z.writestr(member,(ROOT/"skills"/member.filename).read_bytes())
    return buffer.getvalue()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build", action="store_true")
    args = p.parse_args()
    live, stats = verify_live(LIVE), verify_controls(CONTROLS)
    print(json.dumps(dict(live=live, controls=stats), indent=2))
    for path, content in [(SITE/"evidence.json",json.dumps(board(live,stats),indent=2)+"\n"),
                          (SITE/"results.csv",results())]:
        if args.build:
            path.write_text(content, encoding="utf8", newline="\n")
        elif content != path.read_text(encoding="utf8"):
            raise SystemExit(f"Rebuild {path.name} from the verified records")
    artifact = SITE/"shift-handoff.zip"
    if args.build:
        artifact.write_bytes(skill_zip())
    elif artifact.read_bytes() != skill_zip():
        raise SystemExit("Rebuild the skill zip")
