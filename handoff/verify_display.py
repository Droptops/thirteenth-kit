"""Compare the recorded display feed to its own verified run without playing or contacting anything."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drive.verify import equal, parse, require, stamp
from handoff.verify_live import verify_live


def projections(folder, run):
    """Rebuild the public display fields from the saved service, agent and sandbox evidence."""
    def load(name):
        return parse((folder / name).read_text(encoding="utf-8"))

    expected = {}
    for i, entry in enumerate(load("service.json")):
        payload = entry["response"]
        record = {k: entry[k] for k in ("at", "method", "path", "code", "dropped")}
        record.update(seq=i, status=payload.get("status"), ref=payload.get("ref"),
                      receipts=[r["ref"] for r in payload.get("receipts", [])])
        expected["service", i] = record, stamp(entry["at"])
    for role, prefix in (("A", ""), ("B", "volunteer-")):
        for n in (1, 2):
            turn = load(f"{prefix}turn{n}.json")
            record = dict(role=role, n=n, session=turn["session"], calls=turn["exec_calls"],
                          confirmed="CONFIRMED SIM-B-1 13 234" in turn["reply"])
            require(record["confirmed"] == (n == 2), "unexpected receipt milestone")
            expected["turn", role, n] = record, stamp(turn["end"])
        for line in (folder / (prefix+"http.log")).read_text(encoding="utf-8").splitlines():
            # A URL-less EOF record is checked by verify_live but has no display request.
            if "http://" not in line:
                continue
            m = re.match(r"\[(\d{10}\.\d{3})\].*? (ALLOWED|DENIED) (GET|POST) http://"
                         + re.escape(run["ip"]) + r":\d+(/v1/[a-z0-9/]+) ", line)
            require(m, "unrecognized sandbox display decision")
            key = ("decision", role, m[1])
            require(key not in expected, "ambiguous decision timestamp")
            expected[key] = [role, *m.groups()], int(m[1].replace(".", ""))
    return expected


def check(rows, folder, run, trial):
    equal(Counter(r["kind"] for r in rows), dict(run=1, boxes=2, service=8, decision=14, turn=4, exit=1),
          "incomplete or extra display records")
    require(rows[0]["kind"] == "run" and rows[-1]["kind"] == "exit", "missing recording endpoints")
    equal(rows[0]["data"], trial, "different recording ID")
    equal(rows[-1]["data"], 0, "runner did not finish successfully")
    require(stamp(rows[0]["at"]) <= stamp(run["start"]) < stamp(run["end"]) <= stamp(rows[-1]["at"]),
            "recording does not span the run")
    expected = projections(folder, run)
    boxes, service, turns = {}, 0, []
    last_at, last_display = 0, 0
    for row in rows:
        require(set(row) == {"at", "kind", "data", "display_s"}, "unexpected display fields")
        at, seconds = stamp(row["at"]), row["display_s"]
        require(type(seconds) in (int, float) and math.isfinite(seconds) and seconds >= last_display
                and at >= last_at, "display clocks out of order")
        last_at, last_display = at, seconds
        kind, data = row["kind"], row["data"]
        if kind in ("run", "exit"):
            continue
        if kind == "boxes":
            role = "AB"[len(boxes)]
            boxes[role] = run["boxes"][role]
            equal(data, boxes, "wrong sandbox identity")
            continue
        if kind == "service":
            key = (kind, service)
            service += 1
        elif kind == "turn":
            key = (kind, data["role"], data["n"])
            turns.append((data["role"], data["n"]))
        else:
            require(data[0] in boxes, "decision before sandbox was identified")
            key = (kind, data[0], data[1])
        require(key in expected, "duplicate or unexplained display item")
        record, occurred = expected.pop(key)
        equal(data, record, f"display mismatch for {key}")
        require(occurred <= at, "display announced an event before it occurred")
    require(not expected and turns == [("A", 1), ("B", 1), ("B", 2), ("A", 2)], "missing or reordered turns")
    return dict(passed=True, run=trial, records=len(rows), decisions=14, service_requests=8, turns=4,
                last_display_s=last_display)


def verify_display(folder):
    folder = Path(folder)
    result = verify_live(folder)
    run = parse((folder / "run.json").read_text(encoding="utf-8"))
    rows = [parse(line) for line in (folder / "display.jsonl").read_text(encoding="utf-8").splitlines()]
    try:
        return check(rows, folder, run, result["sessions"]["A"].removeprefix("kit-"))
    except (LookupError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("malformed display data") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify_display(args.folder), indent=2))
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(passed=False, error=str(exc))))
        raise SystemExit(1)
