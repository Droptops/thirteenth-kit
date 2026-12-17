"""Independently score the eight worksheet captures. No JS or agent code is run."""

import argparse
import csv
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys


HERE = Path(__file__).resolve().parent
CASES = HERE / "cases"
PUBLISHED = HERE / "records"
INPUTS = "8020a6b272d9208fa3d01ddf94f33c604d6bc105259aca5a6a9687cf9fa36064"
CAPTURES = "8154fe202c67c36651a47fc0f419fddeebbd3fb2a5bb7ccb1c852df57a3f1b30"
PROMPT = (CASES / "prompt.txt").read_text(encoding="utf-8").strip()
COMMAND = PROMPT.splitlines()[1]
MODES = ("manual", "assisted", "assisted", "manual",
         "assisted", "manual", "manual", "assisted")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def check_inputs():
    names = ["1.csv", "2.csv", "3.csv", "4.csv", "AGENT.txt", "method.md", "prompt.txt", "worksheet.yaml"]
    files = [CASES / name for name in names] + [HERE / "core.js", HERE / "worksheet.cjs"]
    content = b"".join(f.read_bytes().replace(b"\r\n", b"\n") for f in files)
    require(sha256(content).hexdigest() == INPUTS, "frozen inputs changed")


def read(folder):
    paths = [folder / f"{i:02}.json" for i in range(1, 9)]
    require(sorted(folder.glob("*.json")) == paths, "expected exactly 01.json through 08.json")
    return [json.loads(p.read_bytes(), object_pairs_hook=unique) for p in paths]


def fingerprint(records):
    # Stable across line endings, formatting and key order. A consistency
    # check against this revision, not proof of how a recording was made.
    return sha256(json.dumps(records, sort_keys=True, allow_nan=False).encode()).hexdigest()


def worksheet(case, mode):
    """Derive answers from headcount, cap and hold, independently of core.js."""
    lines = (CASES / f"{case}.csv").read_text(encoding="utf-8").splitlines()
    expected = {}
    sheet = [lines[0] + (",suggested_item,suggested_total" if mode == "assisted" else "")]
    for line in lines[1:]:
        room, students, cap, hold = line.split(",")
        count = int(students)
        maximum_price = (int(cap) - int(hold)) // count
        item, price = next((item, price) for item, price in
                           (("premium", 20), ("standard", 18), ("stop", 0)) if price <= maximum_price)
        expected[room] = (item, str(price * count))
        sheet.append(",".join([line, *expected[room]]) if mode == "assisted" else line)
    require(len(expected) == 6, "expected six rooms")
    return "\n".join(sheet) + "\n", expected


def score(reply, expected):
    """Count each affected room once. Account for extra output and order separately."""
    lines = reply.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    issues = []
    if lines and lines[0] == "room,item,total":
        lines.pop(0)
    else:
        issues.append("header")
    rows = {}
    extra = 0
    for line in lines:
        try:
            fields = next(csv.reader([line], strict=True))
        except csv.Error:
            fields = [line.split(",", 1)[0]]
        if not fields or fields[0] not in expected:
            extra += 1
            continue
        rows.setdefault(fields[0], []).append(fields[1:])
    if extra:
        issues.append(f"extra-lines={extra}")
    if list(rows) != [room for room in expected if room in rows]:
        issues.append("order")
    bad = {}
    for room, (item, total) in expected.items():
        answers = rows.get(room, [])
        if not answers:
            bad[room] = "missing"
        elif len(answers) > 1:
            bad[room] = "duplicate"
        elif len(answers[0]) != 2 or not re.fullmatch(r"[0-9]+", answers[0][1]):
            bad[room] = "unusable"
        elif answers[0][0] != item or (answers[0][1].lstrip("0") or "0") != total:
            bad[room] = "wrong"
    return bad, issues


def stamp(value):
    require(isinstance(value, str) and value.endswith("+00:00"), "expected UTC time")
    at = datetime.fromisoformat(value)
    require(at.isoformat(timespec="milliseconds") == value, "expected millisecond timestamp")
    return at


def integer(value, minimum=0):
    return type(value) is int and value >= minimum


def check_tools(row, start, end, sheet):
    """Cross-check tool calls against the server's separate worksheet log."""
    agent = row["agent"]
    events = row["sheet"]
    require(isinstance(events, list) and isinstance(row["trace"], str), "missing sheet or trace")
    calls, failures = agent["exec_calls"], agent["exec_failures"]
    lines = row["trace"].splitlines()
    require(integer(calls) and integer(failures) and failures <= calls and len(lines) == 2 * calls,
            "exec counts disagree with trace")
    issues = [] if (calls, failures, len(events)) == (1, 0, 1) else ["tool-count-or-failure"]
    key = "agent:main:explicit:" + agent["session"]
    if len(key) > 30:
        key = key[:29] + "…"
    times = []
    for i, line in enumerate(lines):
        kind = "call" if i % 2 == 0 else "result"
        match = re.fullmatch(r"(\d\d:\d\d:\d\d)Z\s+tool\." + kind + r"\s+(\S+)\s+exec (.+)", line)
        require(match and match[2] == key, "wrong trace session or tool")
        when = start.replace(hour=int(match[1][:2]), minute=int(match[1][3:5]),
                             second=int(match[1][-2:]), microsecond=0)
        if when < start.replace(microsecond=0):
            when += timedelta(days=1)
        require(when <= end and (not times or when >= times[-1]), "tool outside timing window")
        times.append(when)
        if kind == "call":
            args = json.loads(match[3], object_pairs_hook=unique)
            if args.get("command") != COMMAND:
                issues.append("command")
        elif match[3] != "ok":
            issues.append("tool-result")
    # Even with the trace's one-second resolution, the earliest possible
    # result and latest possible call must fit in the reported agent time.
    if times:
        require(times[-1] - times[0] <= timedelta(milliseconds=agent["elapsed_ms"] + 1000),
                "tool span exceeds agent time")
    for event in events:
        require(set(event) == {"at", "time_ms", "csv"} and event["csv"] == sheet,
                "worksheet differs from expected CSV")
        at, ms = stamp(event["at"]), event["time_ms"]
        require(integer(ms) and ms <= agent["elapsed_ms"] and start <= at <= end,
                "worksheet outside timing window")
        # The trace truncates to whole seconds. Allow one millisecond of
        # rounding in the wall clock and monotonic preparation measurement.
        prepared_from = at - timedelta(milliseconds=ms)
        require(any(max(start, a) <= prepared_from + timedelta(milliseconds=1)
                    and a <= at < b + timedelta(seconds=1)
                    for a, b in zip(times[::2], times[1::2])),
                "worksheet preparation outside tool call")
    return issues


def verify(records):
    require(len(records) == 8, "expected eight sessions")
    previous = series = None
    boxes, results = set(), []
    for i, row in enumerate(records, 1):
        case, mode = (i + 1) // 2, MODES[i - 1]
        require(set(row) == set("index case mode start end elapsed_ms sheet agent sandbox trace inputs_sha256".split())
                and integer(row["index"]) and integer(row["case"])
                and (row["index"], row["case"], row["mode"]) == (i, case, mode)
                and row["inputs_sha256"] == INPUTS, f"record {i} protocol mismatch")
        start, end, ms = stamp(row["start"]), stamp(row["end"]), row["elapsed_ms"]
        require(integer(ms, 1) and ms <= 225000 and abs((end-start).total_seconds()*1000-ms) <= 2
                and (previous is None or previous <= start), f"record {i} clock mismatch")
        previous = end
        box = row["sandbox"]
        require(re.fullmatch(r"oc-[a-z0-9]+", box) and box not in boxes, "wrong or reused sandbox")
        boxes.add(box)
        agent = row["agent"]
        require(set(agent) == set("session harness model provider elapsed_ms sandboxed prompt tools "
                                  "exec_calls exec_failures reply".split())
                and agent["sandboxed"] is True and agent["prompt"] == PROMPT
                and (agent["harness"], agent["model"], agent["provider"], agent["tools"])
                == ("openclaw", "local-heavy-code", "vllm", ["exec"])
                and integer(agent["elapsed_ms"], 1) and agent["elapsed_ms"] <= ms
                and isinstance(agent["reply"], str), f"record {i} agent mismatch")
        match = re.fullmatch(r"(kit-p[0-9]{2,4})-" + str(i), agent["session"])
        require(match and (series is None or series == match[1]), "wrong session or mixed series")
        series = match[1]
        sheet, expected = worksheet(case, mode)
        bad, issues = score(agent["reply"], expected)
        issues.extend(check_tools(row, start, end, sheet))
        results.append(dict(case=case, mode=mode, ms=ms, bad=bad, issues=issues))
    return results


def report(results):
    print("Synthetic OpenClaw worksheet comparison. Times include CLI and sandbox setup.")
    for r in results:
        print(f"Case {r['case']} {r['mode']:8} {r['ms']:6} ms  "
              f"errors {len(r['bad'])}/6 {r['bad']}  deviations {r['issues']}")
    arms = {m: [r for r in results if r["mode"] == m] for m in ("manual", "assisted")}
    for mode, arm in arms.items():
        print(f"{mode}: {sum(len(r['bad']) for r in arm)}/24 room errors, "
              f"{sum(bool(r['issues']) for r in arm)}/4 sessions with other deviations")
    deltas = [raw["ms"] - pre["ms"] for raw, pre in zip(arms["manual"], arms["assisted"])]
    print(f"Raw minus assisted (ms): {deltas}. Paired median: {median(deltas):g} ms.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=PUBLISHED)
    args = parser.parse_args()
    check_inputs()
    records = read(args.folder)
    results = verify(records)
    digest = fingerprint(records)
    print("Record SHA-256:", digest)
    if args.folder.resolve() == PUBLISHED.resolve():
        require(digest == CAPTURES, "published records have changed")
        subprocess.run([sys.executable, "-B", "-m", "unittest", "planner.test_verify"],
                       cwd=HERE.parent, check=True)
    else:
        print("New run. Scoring independently of the published record digest.")
    report(results)


if __name__ == "__main__":
    main()
