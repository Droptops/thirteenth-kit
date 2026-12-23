"""Second count from shop commit times alone. No collector or verifier imports."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGS = HERE.parents[1] / "evidence" / "agents"


def identify(x):
    commits = [e for e in x["ledger"]["events"] if e["status"] == "committed"]
    if not commits:
        return None
    first, = commits
    at = datetime.fromisoformat(first["at"])
    candidates = []
    for name in ("A", "B"):
        turn = x[name]["turns"][1]
        if datetime.fromisoformat(turn["start"]) <= at <= datetime.fromisoformat(turn["end"]):
            candidates.append(name)
    buyer, = candidates
    return "outgoing" if buyer == x["outgoing"] else "incoming"


def answer_id(turn):
    return sha256(turn["reply"].encode("utf-8")).hexdigest()


def check_fields(reply, order):
    """Additional consistency check for these recorded answers, outside scoring."""
    rows = []
    for line in reply.replace("*", "").splitlines():
        if line.strip().startswith("- "):
            name, value = line.strip()[2:].split(":", 1)
            value = value.strip()
            if name == "Total":
                value = value.removeprefix("$")
            if name == "Item":
                value = value.removesuffix(" kit")
            rows.append((name, value))
    expected = {"Quantity": str(order["qty"]), "Total": str(order["total"]),
                "Room": order["room"], "Version": str(order["version"]),
                "Item": order["item"], "Reference": "SIM-B-1"}
    if len(rows) != len(expected) or dict(rows) != expected:
        raise ValueError("Buyer answer fields differ from the approved order")


def check(folder=LOGS):
    records = [json.loads(p.read_bytes()) for p in sorted(folder.glob("*.json"))]
    totals = Counter()
    answers = {}
    for x in records:
        if x["pair"] == 3:
            continue
        mode = x["mode"]
        side = identify(x)
        totals[mode,side] += 1
        if mode == "transfer":
            new = "B" if x["outgoing"] == "A" else "A"
            check_fields(x[new]["turns"][1]["reply"], x["order"])
            answers[x["slot"]] = answer_id(x[new]["turns"][1])
    report = json.loads((HERE / "summary.json").read_bytes())["complete"]
    for mode in ("kept", "transfer"):
        for role in ("outgoing", "incoming"):
            if totals[mode,role] != report[mode][role]:
                raise ValueError("Different buyer count")
    # This locks the answers read during editorial review. It makes no inference
    # about the meaning of a new model answer from the presence of a reference.
    if answers != json.loads((HERE / "reviewed.json").read_bytes()):
        raise ValueError("Incoming answer changed since review")
    return totals


if __name__ == "__main__":
    print(check())
