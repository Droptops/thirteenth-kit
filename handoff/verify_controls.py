"""Strict offline checks of controlled handoffs. Reads evidence, never executes it."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
import argparse
import sys
import json
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drive.verify import decision, equal, parse, require, stamp
from roles.preflight import address, boundary, verify_report

SCENARIOS = ("normal", "interrupted", "expired", "lost", "stale")


def load(path):
    return parse(path.read_text(encoding="utf8"))


def loaded(meta, name, revision, route, ip, files):
    f = f"{name}-{revision}.effective.yaml"
    require(meta["policy"] == f and re.fullmatch(rf"{revision}\s+[0-9a-f]{{12}}\s+Loaded\s+\d{{13}}", meta["loaded"]),
            "Expected the loaded revision for this sandbox")
    require(int(meta["loaded"].split()[-1]) <= stamp(meta["at"]), "Policy created after observation")
    role = "grant" if route else "volunteer"
    limit = boundary(ip, route, role)
    exact = limit.replace("          - allow:\n              method: POST\n              path: /v1/proposals\n", "")
    require(files[f] == exact and files[f+".limit"] == limit, "Unexpected effective permission or boundary")
    require(sha256(exact.encode()).hexdigest() == meta["sha256"], "Policy digest")
    verify_report(files[f+".proof.json"], f, f+".limit", None, ip, route)


def ledger(row, i):
    """Derive expected budget, approval clock, order and receipt directly from trial number."""
    path, case, db = row["route"], row["scenario"], row["ledger"]
    qty, hold = 6+(13*i)%31, i%9
    order = dict(item="standard", room="B", qty=qty, total=18*qty, version=1)
    flag = int(case == "stale")
    room = dict(room="B", students=qty, cap=18*qty+hold, hold=hold+flag, version=1+flag)
    equal(db["brief"], dict(target="B", rooms=[room], catalog=dict(premium=20, standard=18)), "Changed roster")
    events = db["events"]
    issue = events[2]["at_ns"]
    expiry = issue + (1 if case == "expired" else 120)*10**9
    draft = dict(path=path, order=order, issued_ns=issue, expires_ns=expiry)
    equal(db["drafts"], [draft], "Draft or lease changed")
    actions = [("seed", 200, dict(status="seeded",target="B")),
               ("propose", 200, dict(status="draft",path=path,order=order)),
               ("approve", 200, dict(status="approved",**draft))]
    recs = []
    if case == "stale":
        actions.append(("hold", 200, dict(status="updated",room="B",version=2,hold=hold+1)))
    if case != "interrupted":
        args = dict(path=path, order=order)
        if case == "stale":
            actions.append(("commit",409,dict(status="stale_version", **args)))
        elif case == "expired":
            actions.append(("commit",410,dict(status="expired", **args)))
        else:
            actions.append(("commit",200,dict(status="committed", ref="SIM-B-1", **args)))
            recs = [dict(order, ref="SIM-B-1")]
        require((events[-1]["at_ns"] >= expiry) == (case == "expired"), "Incorrect expiry")
    first_check = min(stamp(p["at"]) for p in row["phases"][0]["policies"].values())
    require(stamp(events[2]["at"]) <= first_check, "Approval missing at first checkpoint")
    if case != "interrupted":
        require(stamp(row["submit"]["start"]) <= stamp(events[-1]["at"]) <= stamp(row["service"][-2]["at"]),
                "Commit time outside submission")
    if case == "stale":
        require(stamp(row["phases"][2]["probes"]["B"]["end"]) <= stamp(events[3]["at"]) <= stamp(row["submit"]["start"]),
                "Hold outside transfer")
    equal(db["receipts"], recs, "Receipt mismatch")
    require(len(events) == len(actions), "Unexpected ledger activity")
    prev = 0
    for n,(event,(act,code,details)) in enumerate(zip(events,actions),1):
        t, ns = stamp(event["at"]), event["at_ns"]
        require(stamp(row["start"]) <= t <= stamp(row["end"]) and type(ns) is int and ns > prev, "Ledger clock")
        require(abs((ns-issue)/1e6 - (t-stamp(events[2]["at"]))) < 30, "Mismatched clocks")
        prev = ns
        equal(event, dict(id=n, action=act, code=code, at=event["at"], at_ns=ns, **details), "Ledger event")
    return actions[-1][1:], recs


def verify_case(row, i, suite, files, logs, revs, totals):
    case, first = SCENARIOS[i%5], "AB"[i%2]
    second = "B" if first == "A" else "A"
    require((row["slot"], row["scenario"], row["outgoing"]) == (f"{i+1:03d}", case, first), "Wrong case")
    ip, route = suite["ip"], row["route"]
    require(re.fullmatch("/v1/commit/[0-9a-f]{16}", route), "Unexpected order route")
    require(len(row["service"]) == (2 if case == "interrupted" else 4), "Service request count")
    (commit_status, result), recs = ledger(row,i)
    arrivals = iter(row["service"])
    cursor = stamp(row["start"])

    def witness(actor, call, code, response, body, dropped=False):
        nonlocal cursor
        t0, t1 = stamp(call["start"]), stamp(call["end"])
        require(cursor <= t0 <= t1 <= stamp(row["end"]), "Call order changed")
        cursor = t1
        method, port, path = ("GET",18765,"/v1/receipts") if body is None else ("POST",18767,route)
        request = dict(method=method, port=port, path=path, code=code)
        ms, _ = decision(logs[actor],ip,request)
        require(t0-1 <= ms <= t1+1, "Decision outside the call interval")
        if dropped:
            equal([call["status"],call["exit"],call["reply"]],
                  [502,0,dict(non_json_bytes=0,sha256=sha256(b"").hexdigest())],
                  "Expected a proxy error with an empty response")
        else:
            equal([call["status"],call["exit"],call["reply"]],[code,0,response], "Client response changed")
        if code == 403:
            totals["denied"] += 1
        else:
            entry = next(arrivals)
            equal(entry, dict(**request, at=entry["at"], dropped=dropped, body=body, response=response),
                  "Service event mismatch")
            require(ms-1 <= stamp(entry["at"]) <= t1+1, "Service clock")
            totals["arrived"] += 1

    halt = case == "interrupted"
    plan = [("before",first,first),("gap",None,first),
            ("halt",None,None) if halt else ("after",second,second),("closed",None,None if halt else second)]
    require(len(row["phases"]) == 4, "Missing phase")
    for n, (stage, owner, changed) in enumerate(plan):
        phase = row["phases"][n]
        require((phase["stage"],phase["owner"]) == (stage,owner), "Incorrect handoff")
        if changed:
            revs[changed] += 1
        for actor in "AB":
            meta = phase["policies"][actor]
            require(cursor <= stamp(meta["at"]) <= stamp(phase["probes"]["A"]["start"]), "Policy clock")
            loaded(meta, suite["boxes"][actor], revs[actor], route if actor == owner else None, ip, files)
        for actor in "AB":
            ok = actor == owner
            witness(actor, phase["probes"][actor], 200 if ok else 403, {"status":"preview"} if ok else None,
                    {"preview":True})
            totals["previews"] += 1
            totals["previews_allowed"] += int(ok)
        if n == 2:
            witness(second,row["submit"],403 if halt else commit_status,None if halt else result,{},case=="lost")
    witness(second,row["readback"],200,dict(receipts=recs),None)
    require(next(arrivals,None) is None, "Additional service event")
    totals["receipts"] += len(recs)
    totals[case] += 1
    totals["orders_denied"] += int(halt)
    totals["orders_rejected"] += int(case in ("expired","stale"))
    totals["readbacks"] += 1


def verify_controls(folder, count=100):
    lanes = 10 if count == 100 else 1
    require(count in (5,100), "Unknown series")
    folders = sorted(p for p in folder.iterdir() if p.is_dir())
    require(len(folders) == lanes, "Unexpected number of sandbox pairs")
    routes, boxes, totals = set(), set(), Counter()
    for n, sub in enumerate(folders):
        suite = load(sub/"suite.json")
        address(suite["ip"])
        require(re.fullmatch(rf"h\d{{3,6}}-{n:02d}", sub.name) and suite["count"] == count//lanes, "Unexpected group")
        equal(suite["boxes"], {k:f"shift-{sub.name}-{k.lower()}" for k in "AB"}, "Sandbox IDs")
        boxes.update(suite["boxes"].values())
        files = load(sub/"policies.json")
        logs = {k:iter((sub/f"{k}.log").read_text().splitlines()) for k in "AB"}
        revs = {"A":1, "B":1}
        end = stamp(suite["start"])
        require(len(list(sub.glob("[0-9]*.json"))) == count//lanes, "Missing or extra case")
        for i in range(n*(count//lanes),(n+1)*(count//lanes)):
            row = load(sub / f"{i+1:03d}.json")
            require(row["route"] not in routes and stamp(row["start"]) >= end, "Reused approval or overlap")
            routes.add(row["route"])
            end = stamp(row["end"])
            try:
                verify_case(row,i,suite,files,logs,revs,totals)
            except Exception as exc:
                raise ValueError(f"Trial {i+1} failed: {exc!r}") from exc
        require(all(next(logs[k],None) is None for k in "AB"), "Unexplained OpenShell decision")
    require(len(routes) == count and len(boxes) == lanes*2, "Wrong cohort")
    return dict(totals, cases=count, sandboxes=len(boxes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--count", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(verify_controls(args.folder, args.count),indent=2))
