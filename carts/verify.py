"""Reconcile the proposed quantities, exported CSV, model turns, controls and HTTP evidence."""
from pathlib import Path
import argparse
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from drive.verify import require
from handoff.verify_live import read
from carts import desk
from carts.prompts import prompts
from packing.verify import check_export


def verify(folder=ROOT/"evidence/carts"):
    data = read(folder)
    src = desk.start(HERE / "example")
    proposal = data["service.json"][2]["body"]
    draft, _ = desk.review(src, proposal)
    require((folder/"review.csv").read_bytes() == draft, "different export")
    require((HERE/"example/exact.csv").read_bytes() == draft, "not the intact manifest")
    return check_export(data, desk.old_file(src), draft, src["sheet"], desk.brief(src),
                        desk.catalog(src), proposal, prompts, "kit-c[0-9]{3,5}",
                        "review.csv", dict(scenario="carts"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=ROOT/"evidence/carts")
    print(verify(parser.parse_args().folder))
