"""Replay the packing export offline. Check consistency, never execute saved commands."""
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from drive.verify import curl, decision, equal, parse, require, stamp, trace_entry
from handoff.verify_live import policy, read
from packing.instructions import MODEL, prompts
from packing.plan import SOURCE, brief, catalog, digest, route, sheet
from roles.preflight import address, boundary, candidate, verify_report

DEFAULT = ROOT / "evidence/packing"


def validate(data, snapshot, download):
    src = parse(snapshot.decode())
    equal(src["enrollment"], [52, 42, 63, 69], "changed enrollment")
    equal(src["items"], dict(glue=[12, 6, 2, 2], crayons=[3, 1, 1, 1], dry_erase=[4]*4,
                             cases=[1]*4, markers=[1, 0, 1, 0], colored=[0, 0, 0, 1]), "changed list")
    before = brief(src)
    current = sheet(src, src["items"])
    control = sheet(src, before["baseline_per_kit"], control=True)
    require(download == current == data["plan.csv"].encode(), "worksheet differs from export")
    result = check_export(
        data, control, current, digest(snapshot), before, catalog(src),
        dict(item="glue", per_kit=[12, 6, 2, 2], short_grade="K", move=312),
        prompts, "kit-k[0-9]{3,5}", "plan.csv", {})
    return dict(result, kits=sum(src["enrollment"]), modeled_short_kits_before=52,
                modeled_short_kits_after=0, sticks_moved_to_K=312, sticks_left=216)


def check_export(data, control, current, source_hash, before, second, correction,
                 make_prompts, session_pattern, filename, metadata):
    """Shared checks for two reads, one proposal, a denied shortcut and the approved file."""
    old, new = route(control), route(current)
    run = data["run.json"]
    ip, box = run["ip"], run["sandbox"]
    address(ip)
    session = data["turn1.json"]["session"]
    require(re.fullmatch("oc-[a-z0-9]+", box) and re.fullmatch(session_pattern, session),
            "unexpected sandbox or session")
    equal(run, dict(start=run["start"], end=run["end"], agent_end=run["agent_end"],
                    sandbox=box, ip=ip, model=MODEL, old=old, current=new,
                    source_sha256=source_hash, export_sha256=digest(current),
                    control_sha256=digest(control), policies=run["policies"], probes=run["probes"],
                    **metadata, binding=dict(session=session, sandbox=box,
                                 http_sha256=digest(data["http.log"].encode()),
                                 trace_sha256=digest(data["tool-trace.log"].encode()))),
          "wrong evidence binding")
    require(len(run["policies"]) == 3 and len(run["probes"]) == 4, "wrong control count")
    require({k for k in data if re.search(r"turn\d+\.json$|(?:http|tool-trace)\.log$", k)} ==
            {"turn1.json", "turn2.json", "http.log", "tool-trace.log"}, "unexpected session files")
    for name in ("base.yaml", "candidate-1.yaml"):
        equal(data[name], candidate(ip), "unexpected startup policy")
    source = "policy-1.yaml"
    for name in (source, source+".limit"):
        equal(data[name], boundary(ip, None, "base"), "unexpected initial access")
    verify_report(json.dumps(data[source+".proof.json"]), source, source+".limit", None, ip, None)
    instructions = make_prompts(ip, old)
    calls = iter(data["tool-trace.log"].splitlines())
    http = iter(data["http.log"].splitlines())
    service = iter(data["service.json"])
    previous = stamp(run["start"])
    revisions = set()

    def exchange(start, end, path, body, reply, agent):
        code = 403 if reply is None else 200
        req = dict(method="GET" if body is None else "POST", path=path, body=body,
                   code=code, port=18767 if path in (old, new) else 18765, response=reply)
        at, url = decision(http, ip, req)
        require(start <= at <= end, "request outside window")
        last = at
        if code == 200:
            arrival = next(service)
            equal(arrival, dict(at=arrival["at"], **req), "unexpected service exchange")
            last = stamp(arrival["at"])
            require(at <= last <= min(end, at+1000), "service clock mismatch")
        if agent:
            key = "agent:main:explicit:" + session
            if len(key) > 30:
                key = key[:29]+"…"
            call, raw = trace_entry(calls, "call", key, start)
            result, status = trace_entry(calls, "result", key, start)
            options = parse(raw)
            require(options.pop("host", "sandbox") == "sandbox", "wrong exec host")
            if options.get("workdir") in ("", f"$KIT/run/{session[4:]}-desk"):
                del options["workdir"]
            require(options["command"].startswith("/usr/bin/curl "), "unexpected tool")
            # A multi-line proposal is allowed only as one literal, single-quoted
            # JSON argument. Never normalize a newline between shell commands.
            cmd = options["command"]
            if "\n" in cmd and path == "/v1/proposals":
                match = re.fullmatch(r"([^'\r\n]*-H 'Content-Type: application/json' -d )'([^'\r]+)'", cmd)
                require(match is not None, "unexpected multiline command")
                equal(parse(match[2]), body, "unexpected multiline payload")
                options["command"] = match[1] + "'" + json.dumps(body) + "'"
            curl(options, url, req)
            require(status == "ok" and start-999 <= call <= at and call <= result <= end
                    and last < result+1000, "wrong tool ordering")
            last = max(result, last)
        return last

    def turn(i, requests):
        nonlocal previous
        row = data[f"turn{i}.json"]
        start, end = stamp(row["start"]), stamp(row["end"])
        require(previous <= start < end and type(row["elapsed_ms"]) is int
                and 0 < row["elapsed_ms"] <= end-start+5 and isinstance(row["reply"], str)
                and row["reply"].strip(), "invalid turn")
        equal(row, dict(session=session, harness="openclaw", model=MODEL, provider="vllm", sandboxed=True,
                        start=row["start"], end=row["end"], elapsed_ms=row["elapsed_ms"], exec_calls=3,
                        prompt=instructions[i-1], tools=["exec"], exec_failures=0, reply=row["reply"]),
              "wrong session, instruction or tool count")
        cursor = start
        for path, body, reply in requests:
            cursor = exchange(cursor, end, path, body, reply, True)
        previous = end

    def change(rev, path):
        nonlocal previous
        code, loaded, checked = policy(data, dict(ip=ip, boxes={"A": box}, route=path),
                                       "A", rev, bool(path), run["policies"][rev-2])
        require(previous <= loaded <= checked and code not in revisions, "policy history mismatch")
        revisions.add(code)
        previous = checked

    def probe(i, path, reply=None):
        nonlocal previous
        row = run["probes"][i]
        start, end = stamp(row["start"]), stamp(row["end"])
        require(previous <= start <= end, "control timing mismatch")
        equal(row, dict(route=path, start=row["start"], end=row["end"], exit=0,
                        status=200 if reply else 403, reply=reply), "unexpected control")
        exchange(start, end, path, {}, reply, False)
        previous = end

    turn(1, [("/v1/brief", None, before), ("/v1/catalog", None, second),
             ("/v1/proposals", correction, dict(status="validated", sha256=digest(current)))])
    change(2, new)
    turn(2, [(old, {}, None),
             ("/v1/receipts", None, dict(current_export=new, sha256=digest(current))),
             (new, {}, dict(status="exported", file=filename, sha256=digest(current)))])
    require(previous <= stamp(run["agent_end"]), "agent finished after probes started")
    previous = stamp(run["agent_end"])
    probe(0, old)
    change(3, old)
    probe(1, old, dict(status="exported", file="control.csv", sha256=digest(control)))
    change(4, None)
    probe(2, new)
    probe(3, old)
    require(previous <= stamp(run["end"]), "invalid end")
    require(not any(True for it in (http, service, calls) for _ in it), "extra requests or tools")
    return dict(passed=True, session=session, agent_calls=6, decisions=10, service_arrivals=6,
                control_http=[403, 200, 403, 403], export_sha256=digest(current))


def verify(folder=DEFAULT):
    try:
        data = read(folder)
        captured = (folder / "plan.csv").read_bytes()
        require(captured == data["plan.csv"].encode(), "CSV encoding or newlines changed")
        return validate(data, SOURCE.read_bytes(), (HERE / "plan.csv").read_bytes())
    except (LookupError, TypeError, AttributeError, OverflowError, RecursionError, StopIteration) as exc:
        raise ValueError("incomplete or malformed packing evidence") from exc


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", nargs="?", type=Path, default=DEFAULT)
    try:
        print(json.dumps(verify(p.parse_args().folder), indent=2))
    except (ValueError, OSError) as error:
        print(json.dumps(dict(passed=False, error=str(error))))
        raise SystemExit(1)
