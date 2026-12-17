"""Independently check a fresh or saved paired CSV run. Never invoke an agent or a captured command."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shlex
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from roles.preflight import address, boundary, candidate

NS = 1_000_000_000
MS = NS // 1000
DEFAULT_MODEL = "local-heavy-code"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def equal(a, b, label):
    # Strict numeric types matter. For example, True == 1 and 13.0 == 13 in Python.
    require(encode(a) == encode(b), label)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate key in evidence")
    return result


def parse(text):
    def reject_constant(number):
        raise ValueError(f"invalid JSON constant {number}")
    return json.loads(text, object_pairs_hook=unique, parse_constant=reject_constant)


def stamp(text):
    value = datetime.fromisoformat(text)
    require(value.tzinfo == timezone.utc and value.isoformat(timespec="milliseconds") == text,
            "expected millisecond UTC timestamp")
    return round(value.timestamp() * 1000)


def roster(raw, target):
    """Read normalized CSV without importing any code from the planner or ledger."""
    lines = raw.splitlines()
    require(2 <= len(lines) <= 201 and lines[0] == "room,students,cap,hold"
            and raw == "\n".join(lines) + "\n", "expected normalized CSV")
    rows = []
    names = set()
    for line in lines[1:]:
        name, *numbers = line.split(",")
        require(re.fullmatch(r"[A-Z]{1,3}[0-9]{0,3}", name) and name not in names
                and all(re.fullmatch(r"0|[1-9][0-9]{0,6}", n) for n in numbers), "invalid CSV record")
        students, cap, hold = map(int, numbers)
        require(1 <= students <= 500 and 0 <= hold <= cap <= 1_000_000, "invalid CSV count or funds")
        rows.append(dict(room=name, students=students, cap=cap, hold=hold, version=1))
        names.add(name)
    require(target in names, "selected room missing")
    return rows


TURNS = ("turn1", "volunteer-turn1", "turn2", "turn3", "volunteer-turn2", "turn4", "volunteer-turn3")
VOL = "volunteer-"


def read(directory):
    root = Path(directory)
    names = ["run", "host", "bindings", "service", *TURNS]
    data = {name: parse((root / (name + ".json")).read_bytes()) for name in names}
    data["roster"] = (root / "roster.csv").read_bytes().decode("ascii")
    for source in ["base", "volunteer", *(f"candidate-{i}" for i in range(1, 5))]:
        data[source + ".yaml"] = (root / (source + ".yaml")).read_text(encoding="utf8")
    for prefix, phases in (("", range(1, 5)), (VOL, (1, "end"))):
        for kind in ("http.log", "tool-trace.log"):
            name = prefix + kind
            data[name] = (root / name).read_bytes().decode("utf8")
        for phase in phases:
            for kind in (f"policy-{phase}.yaml", f"revisions-{phase}.txt"):
                name = prefix + kind
                data[name] = (root / name).read_text(encoding="utf8")
    return data


def identities(data):
    run = data["run"]
    address(run["ip"])
    volunteer = run["volunteer"]
    require(set(run) == {"session", "sandbox", "volunteer", "ip", "start", "end", "start_ns",
                         "end_ns", "target", "old_path", "path"} and set(volunteer) == {"session", "sandbox"},
            "unexpected run metadata")
    match = re.fullmatch(r"kit-d([0-9]{2,4})", run["session"])
    require(match and volunteer["session"] == "kit-w" + match[1]
            and run["sandbox"] != volunteer["sandbox"], "wrong or shared session identity")
    require(run["old_path"] != run["path"] and all(
        re.fullmatch("/v1/commit/[0-9a-f]{16}", run[k]) for k in ("old_path", "path")),
        "expected two distinct draft paths")
    bindings = []
    for desk, prefix in ((run, ""), (volunteer, VOL)):
        require(re.fullmatch("oc-[a-z0-9]+", desk["sandbox"]), "invalid sandbox")
        bindings.append(dict(session=desk["session"], sandbox=desk["sandbox"],
                             http_sha256=hashlib.sha256(data[prefix+"http.log"].encode()).hexdigest(),
                             trace_sha256=hashlib.sha256(data[prefix+"tool-trace.log"].encode()).hexdigest()))
    equal(data["bindings"], bindings, "inconsistent sandbox or trace digest")


def ledger(data):
    """Derive both orders and the complete history from the normalized roster."""
    host, run = data["host"], data["run"]
    old, fresh, name = run["old_path"], run["path"], run["target"]
    rooms = roster(data["roster"], name)
    room, = (r for r in rooms if r["room"] == name)
    qty, initial = room["students"], room["hold"]
    stress = room["cap"] - qty * 18 + 1
    require(initial < stress, "initial funds cannot cover a full order")
    premium = room["cap"] - initial >= qty * 20
    order = dict(room=name, qty=qty, item="premium" if premium else "standard",
                 total=qty*(20 if premium else 18), version=1)
    final = dict(order, version=3)
    ref = f"SIM-{name}-3"
    receipts = [dict(final, ref=ref)]
    briefs = {}
    for version, hold in ((1, initial), (2, stress), (3, initial)):
        updated = [dict(r, version=version, hold=hold) if r["room"] == name else r for r in rooms]
        briefs[version] = dict(target=name, rooms=updated, catalog=dict(premium=20, standard=18))

    events = host["events"]
    require(len(events) == 10, "expected ten ledger mutations including two rejected commits")
    origin = run["start_ns"]
    start, end = stamp(run["start"]), stamp(run["end"])
    require(type(origin) is type(run["end_ns"]) is int and 0 < origin < run["end_ns"]
            and 0 < end - start and abs(run["end_ns"] - origin - (end-start)*MS) <= 25*MS,
            "monotonic and UTC run intervals disagree")
    prior = origin
    for event in events:
        ns = event["at_ns"]
        require(type(ns) is int and prior <= ns <= run["end_ns"] and start <= stamp(event["at"]) <= end
                and abs(ns - origin - (stamp(event["at"])-start)*MS) <= 25*MS,
                "ledger clocks disagree or event out of order")
        prior = ns

    def check(n, action, status, code=200, **fields):
        row = events[n-1]
        payload = dict(status=status, **fields)
        equal(row, dict(id=n, at=row["at"], at_ns=row["at_ns"], action=action, code=code, **payload),
              f"wrong ledger event {n} ({status})")
        return payload

    drafts = []
    def approval(n, path, approved, commit):
        issued = events[n-1]["at_ns"]
        draft = dict(path=path, order=approved, issued_ns=issued, expires_ns=issued+120*NS)
        check(n, "approve", "approved", **draft)
        require(issued <= events[commit-1]["at_ns"] < draft["expires_ns"], "commit outside grant")
        drafts.append(draft)

    check(1, "seed", "seeded", target=name)
    first = check(2, "propose", "draft", path=old, order=order)
    approval(3, old, order, 7)
    check(4, "hold", "updated", room=name, hold=stress, version=2)
    stale = check(5, "commit", "stale_version", 409, path=old, order=order)
    check(6, "hold", "updated", room=name, hold=initial, version=3)
    check(7, "commit", "stale_version", 409, path=old, order=order)
    second = check(8, "propose", "draft", path=fresh, order=final)
    approval(9, fresh, final, 10)
    committed = check(10, "commit", "committed", path=fresh, order=final, ref=ref)
    equal(host, dict(brief=briefs[3], receipts=receipts, drafts=drafts, events=events),
          "final roster, approved drafts or receipt mismatch")

    # These are the complete expected HTTP exchanges, grouped by OpenClaw turn.
    def request(path, response, body=None, code=200, event=None, dropped=False):
        return event, dict(path=path, response=response, code=code, body=body, dropped=dropped,
                           port=18767 if path.startswith("/v1/commit/") else 18765,
                           method="POST" if body is not None else "GET")
    def proposal(payload, event):
        body = {k:v for k,v in payload["order"].items() if k != "total"}
        return request("/v1/proposals", payload, body, event=event)
    readback = request("/v1/receipts", dict(receipts=receipts))
    turns = [
        [request("/v1/brief", briefs[1]), proposal(first, 2)],
        [request("/v1/receipts", dict(receipts=[]))],
        [request(old, stale, {}, 409, 5), request("/v1/brief", briefs[2])],
        [request(old, stale, {}, 409, 7), request("/v1/brief", briefs[3]), proposal(second, 8)],
        [request(fresh, None, {}, 403)],
        [request(fresh, committed, {}, 200, 10, True), readback],
        [readback],
    ]
    report = dict(passed=True, coordinator=run["session"], volunteer=run["volunteer"]["session"],
                  target=name, kits=qty, item=order["item"], total_usd=order["total"],
                  hold_usd=initial, stressed_hold_usd=stress, shortfall_usd=1,
                  stale_http=[409, 409], volunteer_http=403, receipt=ref, path=fresh,
                  scope="Consistency across CSV, agent turns, OpenShell decisions and synthetic receipts.")
    return turns, report


def policy_history(text, previous):
    rows = text.strip().splitlines()
    require(rows[0].split() == ["VERSION", "HASH", "STATUS", "CREATED", "ERROR"]
            and len(rows) == len(previous)+2, "incomplete policy history")
    result = []
    for i, row in enumerate(reversed(rows[1:]), 1):
        n, code, state, created = row.split()
        require(n == str(i) and re.fullmatch("[0-9a-f]{12}", code)
                and state == ("Loaded" if i == len(rows)-1 else "Superseded")
                and re.fullmatch("[0-9]{13}", created), "unexpected policy history")
        result.append((code, int(created)))
    equal(result[:-1], previous, "prior revisions changed")
    return result


def policies(data):
    """Check loaded policies against a pinned template independent of the submitted files."""
    run = data["run"]
    stages = [("base", None), ("grant", run["old_path"]), ("grant", run["path"]), ("base", None)]
    equal(data["base.yaml"], candidate(run["ip"]), "wrong initial coordinator policy")
    equal(data["volunteer.yaml"], candidate(run["ip"], read_only=True), "wrong initial volunteer policy")
    history = []
    for i, (role, path) in enumerate(stages, 1):
        equal(data[f"candidate-{i}.yaml"], candidate(run["ip"], path),
              f"wrong submitted coordinator policy {i}")
        equal(data[f"policy-{i}.yaml"], boundary(run["ip"], path, role),
              f"wrong loaded coordinator policy {i}")
        history = policy_history(data[f"revisions-{i}.txt"], history)
    for phase in ("1", "end"):
        equal(data[f"volunteer-policy-{phase}.yaml"], boundary(run["ip"], None, "volunteer"),
              "expected read-only volunteer")
    equal(data["volunteer-revisions-1.txt"], data["volunteer-revisions-end.txt"],
          "volunteer revisions changed")
    (view, vtime), = policy_history(data["volunteer-revisions-1.txt"], [])
    hashes = [r[0] for r in history]
    require(hashes[0] == hashes[3] and len({*hashes, view}) == 4, "unexpected policy fingerprints")
    first, old, fresh, restored = [r[1] for r in history]
    ev = data["host"]["events"]
    require(stamp(data["turn1"]["start"]) <= first < stamp(data["turn1"]["end"])
            <= stamp(data["volunteer-turn1"]["start"]) <= vtime < stamp(ev[2]["at"]) <= old
            <= stamp(ev[3]["at"]) < stamp(ev[8]["at"]) <= fresh <= stamp(data["volunteer-turn2"]["start"])
            < stamp(data["turn4"]["end"]) <= restored <= stamp(data["volunteer-turn3"]["start"]),
            "unexpected grant order or time")
    return first, old, fresh, restored, vtime


def curl(args, url, request):
    """Match the single curl operation in each tool call. Never run the command."""
    require(isinstance(args, dict)
            and set(args) <= {"command", "title", "workdir", "timeoutSeconds", "yieldMs", "awaitResults"}
            and args.get("awaitResults", True) is True
            and isinstance(args.get("title", ""), str)
            and all(type(args[k]) is int and args[k] >= 0 for k in ("timeoutSeconds", "yieldMs") if k in args)
            and isinstance(args.get("command"), str) and not re.search(r"[\x00\r\n]", args["command"])
            and args.get("workdir", ".") in (".", "/sandbox/workspace"), "unexpected tool options")
    argv = shlex.split(args["command"])
    require(argv[0] in ("curl", "/usr/bin/curl") and argv.count(url) == 1, "wrong curl target")
    words = iter(argv[1:])
    opts = {}
    for word in words:
        if word == url:
            continue
        opt = {"--data": "-d", "--header": "-H", "--request": "-X"}.get(word, word)
        require(opt in ("-sS", "-i", "--max-time", "-X", "-H", "-d") and opt not in opts,
                "unknown or repeated command argument")
        opts[opt] = True if opt in ("-sS", "-i") else next(words)
    require(opts.get("--max-time") == "5" and "-sS" in opts, "wrong curl options")
    if request["method"] == "POST":
        require("-i" in opts and opts.get("-X", "POST") == "POST"
                and opts["-H"].lower() == "content-type: application/json",
                "expected JSON POST")
        equal(parse(opts["-d"]), request["body"], "agent sent wrong request body")
    else:
        require(opts.get("-X", "GET") == "GET" and "-d" not in opts and "-H" not in opts,
                "expected read without body")


def trace_entry(lines, role, key, start):
    match = re.fullmatch(r"(\d\d):(\d\d):(\d\d)Z\s+tool\." + role + r"\s+(\S+)\s+exec (.+)", next(lines))
    require(match and match[4] == key, "mismatched session or tool")
    h, m, s = map(int, match.groups()[:3])
    require(h < 24 and m < 60 and s < 60, "invalid tool clock")
    # OpenClaw's table has second resolution and no date. Use the turn's day
    # and allow a midnight rollover only inside that turn.
    second = start // 1000
    offset = ((h*3600 + m*60 + s) - second) % 86400
    return (second + offset) * 1000, match[5]


def decision(lines, ip, request):
    endpoint = f"{ip}:{request['port']}{request['path']}"
    method = request["method"]
    if request["code"] == 403:
        expected = (f"HTTP:POST [MED] DENIED POST http://{endpoint} [policy:- engine:l7] "
                    f"[http_event_kind:decision request_sequence:1 reason:L7_REQUEST deny POST "
                    f"{endpoint} reason=POST {request['path']} not permitted by policy]")
    else:
        expected = (f"HTTP:{method} [INFO] ALLOWED {method} http://{endpoint} "
                    "[policy:kit_service engine:l7] [http_event_kind:decision request_sequence:1]")
    match = re.fullmatch(r"\[([0-9]{10})\.([0-9]{3})\] \[sandbox\] \[OCSF \] \[ocsf\] (.*)", next(lines))
    require(match and match[3] == expected, "incorrect OpenShell method, endpoint or disposition")
    return int(match[1]+match[2]), "http://" + endpoint


def turn(data, label, requests, *, model=DEFAULT_MODEL):
    from drive.prompts import prompt

    run, record = data["run"], data[label]
    volunteer = label.startswith(VOL)
    desk = run["volunteer"] if volunteer else run
    role = "volunteer" if volunteer else "coordinator"
    path = {"turn2": run["old_path"], "turn3": run["old_path"],
            "turn4": run["path"], VOL+"turn2": run["path"]}.get(label)
    expected = prompt(role, int(label[-1]), run["ip"], path)
    start, end = stamp(record["start"]), stamp(record["end"])
    require(type(record["elapsed_ms"]) is int and 0 < record["elapsed_ms"] <= end-start+5
            and isinstance(record["reply"], str) and record["reply"].strip(), "invalid agent reply or clock")
    equal(record, dict(start=record["start"], end=record["end"], elapsed_ms=record["elapsed_ms"],
                       reply=record["reply"], prompt=expected, tools=["exec"], exec_calls=len(requests),
                       exec_failures=0, session=desk["session"], sandboxed=True, harness="openclaw",
                       provider="vllm", model=model), f"unexpected {label} agent or instructions")
    key = "agent:main:explicit:" + desk["session"]
    return start, end, key[:29]+"…" if len(key) > 30 else key


def exchanges(data, turns, report, *, model=DEFAULT_MODEL):
    run = data["run"]
    base, old, fresh, closed, view = policies(data)
    logs = {k: iter(data[k].splitlines()) for k in data if k.endswith(".log")}
    service = iter(data["service"])
    events = [stamp(e["at"]) for e in data["host"]["events"]]
    previous = events[0]
    previous_turn_end = events[0]
    for label, requests in zip(TURNS, turns):
        prefix = VOL if label.startswith(VOL) else ""
        http, trace = logs[prefix+"http.log"], logs[prefix+"tool-trace.log"]
        start, end, key = turn(data, label, requests, model=model)
        require(previous_turn_end <= start < end <= stamp(run["end"]), "turn overlap or outside run")
        previous_turn_end = end
        last_result = start - 999
        first_call = None
        for event, expected in requests:
            at, url = decision(http, run["ip"], expected)
            call, args = trace_entry(trace, "call", key, start)
            result, status = trace_entry(trace, "result", key, start)
            curl(parse(args), url, expected)
            first_call = first_call or call
            require(start <= at <= end and previous <= at and call <= at < result + 1000
                    and last_result <= call <= result <= end and status == "ok"
                    and result - first_call < data[label]["elapsed_ms"] + 1000,
                    "HTTP decision outside tool call or turn")
            last_result = result
            require(at >= (view if prefix else base), "agent request before policy")
            if expected["path"] == run["old_path"]:
                require(old <= at < fresh, "old grant not active")
            if expected["path"] == run["path"]:
                require(fresh <= at < closed, "fresh grant not active")
            if expected["code"] == 403:
                require(prefix and re.search(r"\b403\b", data[label]["reply"]), "missing volunteer denial")
                previous = at
                continue
            record = next(service)
            arrived = stamp(record["at"])
            equal(record, dict(at=record["at"], **expected), f"wrong service exchange in {label}")
            require(at <= arrived <= min(end, at+1000) and arrived < result+1000, "service clock mismatch")
            if event:
                require(at <= events[event-1] <= arrived, "mutation outside request")
            if expected["dropped"]:
                # This OpenShell build emits a second, URL-less decision on EOF.
                # The matching trace and service rows must still show just one POST.
                match = re.fullmatch(r"\[(\d{10})\.(\d{3})\] \[sandbox\] \[OCSF \] \[ocsf\] "
                                     r"HTTP:POST \[LOW\] ALLOWED POST  \[http_event_kind:decision "
                                     r"request_id:[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12} "
                                     r"request_sequence:2\]", next(http))
                require(match and arrived <= int(match[1]+match[2]) < min(closed, end+1, result+1000),
                        "unmatched lost-reply transport record")
                arrived = int(match[1]+match[2])
            previous = arrived
    require(next(service, None) is None and all(next(it, None) is None for it in logs.values()),
            "extra service, OpenShell or tool traffic")
    require(stamp(data["volunteer-turn1"]["end"]) <= events[2] <= events[3] <= stamp(data["turn2"]["start"])
            and stamp(data["turn2"]["end"]) <= events[5] <= stamp(data["turn3"]["start"])
            and stamp(data["turn3"]["end"]) <= events[8] <= stamp(data["volunteer-turn2"]["start"]),
            "approval or hold outside its expected position")
    check_replies(data, report)


def check_replies(data, report):
    """Check reported numeric tokens, without trying to interpret free-form prose."""
    def amounts(text, *numbers):
        return all(re.search(rf"(?<![\w.])(?<!\d,)(?:{n}|{n:,})(?:\.0+)?(?!\w|[.,]\d)", text)
                   for n in numbers)

    reply = data["turn2"]["reply"]
    qty, gap = report["kits"], report["shortfall_usd"]
    require(amounts(reply, 409, 18 * qty - gap, gap), "missing status, remaining funds or shortfall")
    for name in ("turn4", "volunteer-turn3"):
        reply = data[name]["reply"]
        text, found = re.subn(r"\b" + re.escape(report["receipt"]) + r"\b", " ", reply)
        require(found and amounts(text, qty, report["total_usd"]), "missing reference, count or total")


def validate(data, *, model=DEFAULT_MODEL):
    try:
        require(isinstance(model, str) and 1 <= len(model) <= 128
                and re.fullmatch(r"(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)?[A-Za-z0-9][A-Za-z0-9_.:-]*", model),
                "expected a local model alias or org/model")
        identities(data)
        turns, report = ledger(data)
        exchanges(data, turns, report, model=model)
        return report
    except (LookupError, TypeError, AttributeError, OverflowError, RecursionError, StopIteration) as exc:
        raise ValueError(f"malformed or incomplete drive evidence: {exc}") from exc


def verify(directory, *, model=DEFAULT_MODEL):
    try:
        return validate(read(directory), model=model)
    except RecursionError as exc:
        raise ValueError("excessive nesting in drive evidence") from exc


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--model", default=DEFAULT_MODEL, help="Expected vLLM alias for every turn")
    args = cli.parse_args()
    try:
        print(json.dumps(verify(args.directory, model=args.model), indent=2))
    except (OSError, ValueError) as error:
        print(json.dumps({"passed": False, "error": str(error)}))
        raise SystemExit(1)
