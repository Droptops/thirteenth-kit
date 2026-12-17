"""Import the same planner roster on the operator side before starting any sessions."""
import csv
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def roster(path, target):
    with path.open("rb") as f:
        raw = f.read(65537)
    require(len(raw) <= 65536, "Roster limit is 64 KiB")
    data = subprocess.run(["node", str(ROOT / "planner/worksheet.cjs"), "manual"],
                          input=raw, stdout=subprocess.PIPE, check=True, timeout=10).stdout.decode("ascii")
    rows = [dict(room=r["room"], **{k:int(r[k]) for k in ("students", "cap", "hold")})
            for r in csv.DictReader(data.splitlines())]
    row = next((r for r in rows if r["room"] == target), None)
    require(row is not None, "Select one room in the roster with --room")
    qty, funds = row["students"], row["cap"] - row["hold"]
    require(funds >= qty*18, "No full order is possible for the selected room. No session started.")
    item, price = ("premium", 20) if funds >= qty*20 else ("standard", 18)
    return data, rows, row, dict(room=target, qty=qty, item=item, version=1, total=qty*price)
