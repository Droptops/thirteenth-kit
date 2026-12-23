"""Check saved records only. Does not start the lab or run logged commands."""
import argparse
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from closeout.instructions import prompts
from closeout.manifest import case, old_file, report, SHEET
from drive.verify import equal, require
from handoff.verify_live import read
from packing.verify import check_export

# Transcribed answer keys. Recount the individual grades below without calling the desk.
ANSWERS = {
    "morning": dict(grade="K", a=[1, 26], b=[14, 39], duplicate=[14, 26], missing=[40, 52]),
    "evening": dict(grade="3", a=[35, 62], b=[1, 41], duplicate=[35, 41], missing=[63, 69]),
}


def validate(data, name, captured):
    plan = (ROOT / "packing/plan.csv").read_bytes()
    require(plan == (ROOT / "evidence/packing/plan.csv").read_bytes(), "wrong predecessor")
    src, key = case(name, plan), ANSWERS[name]
    file = report(src, key)
    require(captured == file == data["hold.csv"].encode(), "different exception export")
    result = check_export(
        data, old_file(src), file, SHEET,
        dict(bags={"K": 52, "1": 42, "2": 63, "3": 69}, shift_A=src["notes"][0]),
        dict(shift_B=src["notes"][1]), key, prompts,
        "kit-r[0-9]{3,5}", "hold.csv", dict(scenario=name))
    rows = list(csv.reader(captured.decode().splitlines()))
    equal(rows[0], ["Status", "Bag", "Marks", "Action", "Planning exercise", "Plan SHA256"], "wrong columns")
    expected, marks = set(), []
    for grade, count in src["counts"].items():
        expected.update(f"{grade}-{i:03d}" for i in range(1, count+1))
        spans = [key["a"], key["b"]] if grade == key["grade"] else [(1, count)]
        for lo, hi in spans:
            marks.extend(f"{grade}-{i:03d}" for i in range(lo, hi+1))
    require(len(marks) == len(expected) == 226 and set(marks) <= expected, "incorrect totals")
    twice = sorted(i for i in expected if marks.count(i) == 2)
    never = sorted(expected - set(marks))
    equal(rows[1:], [["HOLD", i, "2", "Compare both checklists", name, SHEET] for i in twice] +
          [["HOLD", i, "0", "Locate and verify bag", name, SHEET] for i in never], "wrong bag or action")
    return dict(result, scenario=name, marks=len(marks), distinct=len(set(marks)), double=len(twice),
                unmarked=len(never), review=len(rows)-1)


def verify(folder, name):
    try:
        return validate(read(folder), name, (folder/"hold.csv").read_bytes())
    except (LookupError, TypeError, AttributeError, OverflowError, RecursionError, StopIteration) as e:
        raise ValueError("malformed closeout evidence") from e


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=ANSWERS)
    parser.add_argument("folder", nargs="?", type=Path)
    args = parser.parse_args()
    folder = args.folder or ROOT/"evidence"/("closeout-"+args.scenario)
    print(json.dumps(verify(folder, args.scenario), indent=2))
