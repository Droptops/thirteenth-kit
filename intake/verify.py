"""Check an intake capture against its own tool responses. No model, service or saved commands run."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drive.verify import equal, require
from handoff.verify_live import read
from intake.desk import brief, catalog, old_file, review, start
from intake.prompts import prompts
from packing.verify import check_export

DEFAULT = ROOT / "evidence/intake"


def verify(folder=DEFAULT):
    captured = read(folder)
    source = start((ROOT/"packing/plan.csv").read_bytes(), captured["notes.json"])
    body = captured["service.json"][2]["body"]
    draft, shifts = review(source, body)
    require((folder/"review.csv").read_bytes() == draft, "changed register")
    info = check_export(
        captured, old_file(source), draft, source["sheet"], brief(source), catalog(source), body,
        prompts, "kit-i[0-9]{3,5}", "review.csv", dict(scenario="intake"))
    for shift in ("A", "B"):
        require((folder/f"shift-{shift}.txt").read_bytes() == shifts[shift], "different shift file")
    data = list(csv.DictReader(draft.decode().splitlines()))
    equal(len(data), sum(source["counts"].values()), "wrong register size")
    tally = Counter(int(r["Marks"]) for r in data)
    return dict(info, marks=sum(n*k for k,n in tally.items()), marked_once=tally[1],
                unmarked=tally[0], repeated=sum(n for k,n in tally.items() if k > 1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=DEFAULT)
    print(json.dumps(verify(parser.parse_args().folder), indent=2))
