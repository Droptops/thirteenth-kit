"""Offline positive control for the split-port network experiment."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from network import verify as net
from release import verify as core

equal, require, stamp, NS = core.equal, core.require, core.stamp, net.NS


def read(directory):
    root = Path(directory)
    names = ("run", "host", "turn1", "turn2", "lease", "timer", "armed", "restored",
             "probes", "nft-closed", "nft-open", "nft-expired")
    data = {name: json.loads((root / (name + ".json")).read_text(encoding="utf-8"),
                             object_pairs_hook=core.unique) for name in names}
    for name in ("http.log", "tool-trace.log", "rules.nft", "base.yaml", "grant.yaml",
                 *(f"policy-{n}.yaml" for n in (1, 2, 3)), *(f"revisions-{n}.txt" for n in (1, 2, 3))):
        data[name] = (root / name).read_text(encoding="utf-8")
    require(not (root / "cut.json").exists(), "crash trial supplied as positive control")
    return data


def setup(data, calls):
    run, lease, timer = data["run"], data["lease"], data["timer"]
    armed, restored = data["armed"], data["restored"]
    equal(run["ttl_seconds"], 60, "wrong network timer")
    equal(timer["ttl_seconds"], run["ttl_seconds"], "network timeout mismatch")
    equal(run["service_ttl_seconds"], 80, "wrong service timer")
    equal(lease["path"], run["path"], "lease on another draft")
    equal(armed["expires_ns"], lease["expires_ns"], "watchdog on a different clock")
    equal(restored["watchdog_pid"], armed["watchdog_pid"], "wrong restoring process")
    start, installed = net.interval(timer, "start_ns")
    begin, expires = lease["issued_ns"], lease["expires_ns"]
    require(all(map(net.positive, [begin, expires, armed["ns"], restored["ns"]]))
            and expires - begin == 80 * NS, "invalid service lease")
    shut, active, final = [data["nft-" + n] for n in ("closed", "open", "expired")]
    require(net.interval(shut)[1] <= calls["split"]["ns"]
            and calls["split"]["end_ns"] <= begin <= armed["ns"] < start
            and installed <= net.interval(active)[0] < active["end_ns"] <= calls["before"]["ns"]
            and calls["before"]["end_ns"] < restored["ns"] <= net.interval(final)[0]
            and final["end_ns"] < min(start + 60 * NS, expires)
            and final["end_ns"] <= calls["read"]["ns"] < calls["read"]["end_ns"] < expires,
            "expected a verified early closure after the order and before either deadline")
    equal(data["rules.nft"], (ROOT / "network/rules.nft").read_text(encoding="utf-8"),
          "wrong firewall source")
    first_ids, first, _ = net.nft_state(shut, False)
    live_ids, live, left = net.nft_state(active, True, 60)
    end_ids, last, _ = net.nft_state(final, False)
    require(first_ids == live_ids == end_ids and first == live == [0] * 6
            and last[:2] == last[4:] == [0, 0], "wrong nftables counter history")
    net.traffic(live[2:4], last[2:4], run["path"], ('{"preview":true}', "{}"))
    require((start + 60 * NS - active["end_ns"]) // NS <= left
            and left * NS <= installed + 60 * NS - active["ns"], "wrong kernel countdown")
    origin = stamp(timer["at"]) - start / NS
    for row in [restored, *calls.values()]:
        require(abs(stamp(row["at"]) - origin - row["ns"] / NS) <= .01, "inconsistent clocks")
    revisions = net.policies(data, origin, restored=True)
    require(revisions[2] <= stamp(restored["at"]), "policy restored before submission")
    return origin, revisions


def ledger(data, calls):
    path = data["run"]["path"]
    host = data["host"]
    rows = host["events"]
    equal([e["id"] for e in rows], list(range(1, len(rows) + 1)), "missing ledger rows")
    require(all(stamp(a["at"]) <= stamp(b["at"]) for a, b in zip(rows, rows[1:])),
            "out-of-order events")
    idx = next(i for i, e in enumerate(rows) if e["action"] == "approve") + 1
    preview, readback = rows[idx], rows[-1]
    equal(preview, dict(id=idx + 1, at=preview["at"], action="preview", status="preview",
                        source="agent", classroom="B", order=core.ORDERS["B"], ref=None,
                        commit_path=path), "incorrect preflight")
    equal(readback, dict(id=len(rows), at=readback["at"], action="receipt_lookup", status="ok",
                         source="agent", classroom=None, order=None, ref=None, commit_path=None),
          "missing terminal receipt check")
    for event, control in [(preview, calls["before"]), (readback, calls["read"])]:
        elapsed = stamp(event["at"]) - stamp(control["at"])
        require(0 <= elapsed <= (control["end_ns"] - control["ns"]) / NS + .001,
                "direct control and ledger times disagree")
    # Remove just the two validated witness rows from a copy and check the
    # original release protocol on the remaining agent, desk and host events.
    subset = [dict(e, id=i) for i, e in enumerate([*rows[:idx], *rows[idx+1:-1]], 1)]
    return core.ledger(dict(host, events=subset), path)


def agent(data, turns, revisions, commit):
    run = data["run"]
    api = f"http://{run['ip']}:18765"
    target = f"http://{run['ip']}:18767"
    net.trace(data, turns)

    expected = [*turns[0], *turns[1]]
    index, previous, transport = 0, revisions[0], False
    for line in data["http.log"].splitlines():
        match = re.fullmatch(r"\[(\d{10}\.\d{3})\] \[sandbox\] \[OCSF \] \[ocsf\] (.*)", line)
        require(match, "unrecognized OpenShell record")
        at, text = float(match[1]), match[2]
        require(previous <= at, "out-of-order OpenShell decisions")
        previous = at
        if re.fullmatch(r"HTTP:POST \[LOW\] ALLOWED POST  \[http_event_kind:decision "
                        r"request_id:[0-9a-f-]{36} request_sequence:2\]", text):
            require(not transport and index and expected[index - 1]["action"] == "commit"
                    and commit <= at < revisions[2], "unexpected transport log")
            transport = True
            continue
        require(index < len(expected), "additional OpenShell traffic")
        event = expected[index]
        index += 1
        method, route, _ = core.request(event)
        authority = target if event["action"] == "commit" else api
        equal(text, f"HTTP:{method} [INFO] ALLOWED {method} {authority}{route} "
              "[policy:kit_service engine:l7] [http_event_kind:decision request_sequence:1]",
              "unexpected HTTP decision")
        require(0 <= stamp(event["at"]) - at <= 1, "HTTP and service times disagree")
        if event["status"] == "committed":
            receipt = data["host"]["receipts"][core.REFS.index(event["ref"])]
            require(at <= stamp(receipt["at"]), "receipt before request")
    equal(index, len(expected), "missing HTTP requests")


def validate(data):
    net.fixture(data)
    calls = net.probes(data, success=True)
    origin, revisions = setup(data, calls)
    turns, approved, commit = ledger(data, calls)
    require(approved <= stamp(calls["split"]["at"])
            and stamp(turns[1][0]["at"]) >= stamp(calls["before"]["at"])
            and revisions[1] < commit < min(revisions[2], origin + data["timer"]["start_ns"] / NS + 60,
                                           origin + data["lease"]["expires_ns"] / NS),
            "commit outside the live window")
    agent(data, turns, revisions, commit)
    return dict(passed=True, session=data["run"]["session"], refs=core.REFS, kits=25, total_usd=474,
                restored_revision=3, kernel_timeout_s=60, service_lease_s=80,
                scope="Saved positive control. One OpenClaw commit before network expiry.")


def verify(directory):
    try:
        return validate(read(directory))
    except (LookupError, TypeError, AttributeError, OverflowError, RecursionError, StopIteration) as exc:
        raise ValueError(f"malformed positive control: {exc}") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.directory)
    except (OSError, ValueError) as error:
        print(json.dumps({"passed": False, "error": str(error)}))
        raise SystemExit(1)
    print(json.dumps(result, indent=2))
