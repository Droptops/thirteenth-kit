"""Verify a complete CSV rehearsal, including its public timeline and loaded grants."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from drive.verify import verify, parse, stamp, equal, require, policy_history, DEFAULT_MODEL
from drive.board import make_event, STEPS
from roles.preflight import boundary, verify_report


def check(folder, *, model=DEFAULT_MODEL, timeline=None):
    def read(name):
        return parse((folder/name).read_text(encoding="utf8"))
    summary = verify(folder, model=model)
    equal(read("summary.json"), summary, "summary")
    host, run = read("host.json"), read("run.json")
    early = read("short.json")
    equal(early["events"], host["events"][:5], "short events")
    equal(early["receipts"], [], "premature receipts")
    equal(early["drafts"], host["drafts"][:1], "early drafts")
    equal(early["brief"], read("service.json")[4]["response"], "short terms")
    ip = run["ip"]
    for source, role, route in [
        ("policy-1.yaml","base",None), ("volunteer-policy-1.yaml","volunteer",None),
        ("policy-2.yaml","grant",run["old_path"]), ("policy-3.yaml","grant",run["path"]),
        ("policy-4.yaml","base",None),
    ]:
        limit = source + ".limit"
        require((folder/limit).read_text(encoding="utf8") == boundary(ip, route, role), "bad policy limit")
        verify_report((folder/(source+".proof.json")).read_bytes(), source, limit, None, ip, route)
    board = read("board.json") if timeline is None else timeline
    require(len(board) == len(STEPS), "timeline length")
    rooms = host["brief"]["rooms"]
    row, = [r for r in rooms if r["room"] == run["target"]]
    order = host["drafts"][0]["order"]
    previous = stamp(run["start"])
    events = [e["at"] for e in host["events"]]
    revisions = []
    for n in range(1, 5):
        revisions = policy_history((folder/f"revisions-{n}.txt").read_text(encoding="utf8"), revisions)
    lower = {2: revisions[1][1], 9: revisions[2][1], 12: revisions[3][1]}
    for index, name in [(1,"turn1"), (4,"turn2"), (7,"turn3"), (8,"turn3"), (11,"turn4")]:
        lower[index] = stamp(read(name+".json")["end"])
    before = [events[0], events[1], events[2], events[3], events[4], read("turn2.json")["end"],
              events[5], events[6], events[7], events[8], read("volunteer-turn2.json")["end"],
              events[9], read("turn4.json")["end"], read("volunteer-turn3.json")["end"], run["end"]]
    after = [read("turn1.json")["start"], read("volunteer-turn1.json")["start"], events[3],
             read("turn2.json")["start"], events[5], events[5], read("turn3.json")["start"],
             events[8], events[8], read("volunteer-turn2.json")["start"], read("turn4.json")["start"],
             read("volunteer-turn3.json")["start"], read("volunteer-turn3.json")["start"], run["end"]]
    for i, entry in enumerate(board):
        at = stamp(entry["at"])
        require(max(previous, stamp(before[i]), lower.get(i, 0)) <= at, "premature timeline event")
        if i < 14:
            require(at <= stamp(after[i]), "late timeline event")
        else:
            require(at <= stamp(run["end"]) + 30000, "verification time out of bounds")
        log = "volunteer-http.log" if i == 10 else "http.log"
        equal(entry, make_event(i+1, entry["at"], board[0]["at"], row, order, len(rooms), run,
                                host, (folder/log).read_text(encoding="utf8")), "timeline")
        previous = at
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args()
    print(json.dumps(check(args.folder, model=args.model), indent=2))
