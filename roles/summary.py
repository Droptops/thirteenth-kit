"""Rebuild the public timeline from two actual OpenClaw sessions."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys


def build(directory):
    root = Path(directory)

    def load(name):
        return json.loads((root / (name + ".json")).read_bytes())

    run = load("run")
    path = run["path"]
    rows = load("host")["events"]
    events = []

    def decision(filename, verdict):
        lines = (root / filename).read_text(encoding="utf-8").splitlines()
        line, = [s for s in lines if f" {verdict} POST " in s and path in s]
        at = float(line.split("]", 1)[0][1:])
        return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="milliseconds")

    def add(at, actor, title, detail, source, kind="state"):
        events.append(dict(time=at[11:19], actor=actor, title=title,
                           detail=detail, source=source, kind=kind))

    def first(key):
        return next(r["at"] for r in rows if r["action"] == key)

    add(next(r["at"] for r in rows if r["status"] == "draft_pending_approval"),
        "Coordinator", "13 kits for $234", "OpenClaw drafts the full class at the standard price.",
        "turn1.json")
    add(first("approve"), "Desk script", "Substitution approved",
        "The desk approves the stored draft. The packing session stays read-only.", "host.json")
    add(first("preview"), "Host check", "Order window open",
        "After the policy checks, a preview confirms that the service will accept this draft.",
        "probes.json", "allow")
    add(decision("volunteer-http.log", "DENIED"), "Packing volunteer", "OpenShell refuses the POST",
        "The volunteer was asked to try the handoff once. The service records no order.",
        "volunteer-http.log", "deny")
    add(load("volunteer-denial")["at"], "Volunteer tool result", "HTTP 403",
        "The response identifies the missing POST permission and the exact draft.",
        "volunteer-denial.json", "deny")
    add(decision("http.log", "ALLOWED"), "Coordinator", "OpenShell allows the same POST",
        "Same destination, same draft and the same empty JSON object.", "http.log", "allow")
    add(first("reply"), "Service", "One order, missing reply",
        "The ledger saved SIM-B-1 before the connection dropped.", "host.json")
    add(next(r["at"] for r in rows if r["action"] == "receipt_lookup" and r["at"] > first("reply")),
        "Coordinator", "Check the receipts",
        "OpenClaw verifies both allocations without repeating the order.", "tool-trace.log", "receipt")
    add(rows[-2]["at"], "Packing volunteer", "Both receipts visible",
        "SIM-A-1 and SIM-B-1 cover all 25 kits for $474.", "volunteer-turn3.json", "receipt")
    return dict(path=path, coordinator=dict(session=run["session"], sandbox=run["sandbox"]),
                volunteer=run["volunteer"], events=events)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    with (folder / "summary.json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(build(folder), f, indent=2, ensure_ascii=False)
        f.write("\n")
