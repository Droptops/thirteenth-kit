"""Rebuild both matched cohorts from the pinned UCI CSV, using the browser's planner."""
import argparse
from collections import Counter
import hashlib
import csv
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from carts.audit import check
from carts.source import waves, SHA, SPLITS


def bagged(orders):
    return {f"B{i+1:02}": o for i, o in enumerate(orders)}


def generate(inputs):
    payload = "".join(json.dumps(w, separators=(",", ":")) + "\n" for w in inputs)
    p = subprocess.run(["node", str(HERE/"batch.cjs")], input=payload.encode(),
                       stdout=subprocess.PIPE, check=True)
    return [json.loads(line) for line in p.stdout.splitlines()]


def independent(orders, contents):
    """Reconstruct SKU to bag transfers from the actual CSV, without the planner."""
    counts = Counter()
    r = list(csv.reader(contents.splitlines()))[1:]
    lines = set()
    seats = {}
    for row in r:
        cart, sku, qty = row[:3]
        lines.add((cart, sku))
        for bag, count in zip(row[3::2], row[4::2]):
            if bag:
                seats[bag] = int(cart)
                if int(count):
                    counts[bag, sku] += int(count)
    if len(lines) != len(r) or counts != {(k, sku): n for k, order in orders.items()
                                         for sku, n in order.items()}:
        raise ValueError("Incorrect packing list")
    return sum(1 for b, c in seats.items() if (int(b[1:])-1)//4+1 != c)


def fault(orders, text):
    """Try a conserved-total error on the first cart of every eligible wave."""
    if len(orders) < 2:
        return 0
    # Our emitted format contains only unquoted integers and alphanumeric IDs.
    rows = text.splitlines()
    row = rows[1].split(",")
    origin = next(i for i in (4, 6, 8, 10) if int(row[i]))
    dest = 6 if origin == 4 else 4
    row[origin] = str(int(row[origin])-1)
    row[dest] = str(int(row[dest])+1)
    if not row[dest-1] or sum(map(int, row[4::2])) != int(row[2]):
        raise ValueError("Injection did not produce an equal-total allocation")
    rows[1] = ",".join(row)
    try:
        check(orders, "\n".join(rows)+"\n")
    except ValueError as error:
        if str(error) != "incorrect bag quantities":
            raise
        return 1
    raise ValueError("Wrong-bag assignment accepted")


def measure(path, split, cap):
    inputs = list(waves(path, split, cap))
    results = generate([x[2] for x in inputs])
    records = []
    digests = {m:hashlib.sha256() for m in ("fifo","greedy","exact")}
    for (day, wave, orders), files in zip(inputs, results, strict=True):
        source = bagged(orders)
        record = dict(day=day, wave=wave, orders=len(orders),
                      carts=(len(orders)+3)//4, units=sum(sum(o.values()) for o in orders),
                      placements=sum(map(len, orders)),
                      distinct=len(set().union(*orders)),
                      rejected=fault(source, files["exact"]))
        if set(files) != set(digests):
            raise ValueError("Different comparison arms")
        for method, text in files.items():
            stats = check(source, text)
            if stats["units"] != record["units"] or stats["orders"] != record["orders"]:
                raise ValueError("Order count changed")
            moves = independent(source, text)
            if method == "fifo" and moves:
                raise ValueError("Changed FIFO groups")
            if method == "exact":
                record["moved"] = moves
            record[method] = stats["rows"]
            digests[method].update(text.encode())
        if record["exact"] > min(record["fifo"],record["greedy"]):
            raise ValueError("Planner lost to a baseline")
        if len(orders) < 12 and len(set(files.values())) != 1:
            raise ValueError("Short wave changed")
        records.append(record)
    return dict(waves=records, sha256={k:h.hexdigest() for k,h in digests.items()})


def total(records):
    if not records:
        raise ValueError("Empty study")
    stats = {k: sum(r[k] for r in records) for k in
             ("orders","carts","units","placements","distinct","rejected","fifo","greedy","exact","moved")}
    stats["days"] = len({r["day"] for r in records})
    stats["waves"] = len(records)
    stats["full"] = sum(r["orders"] == 12 for r in records)
    for m in ("fifo","greedy"):
        stats["beat_"+m] = sum(r["exact"] < r[m] for r in records)
    return stats


def run(path, split):
    result = dict(source_sha256=SHA, split=split)
    for label, cap in (("all",None),("small",24)):
        job = measure(path,split,cap)
        job["summary"] = total(job["waves"])
        print(label, job["summary"], flush=True)
        result[label] = job
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--split", choices=list(SPLITS), default="test")
    parser.add_argument("--save",type=Path,help="Write a new report, refusing to overwrite")
    args = parser.parse_args()
    result = run(args.csv, args.split)
    if args.save:
        with args.save.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(result,out,indent=1)
            out.write("\n")
    elif args.split == "test":
        if result != json.loads((HERE/"results.json").read_text(encoding="utf-8")):
            raise ValueError("Results differ from the published run")
        print("Both cohorts match every wave and all six manifest digests.")
