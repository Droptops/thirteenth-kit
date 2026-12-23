"""Interleave the two suites and send the lab only the inputs."""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def cases():
    a, b = (json.loads((HERE/f"{key}.json").read_bytes()) for key in ("orchard","lantern"))
    return [r for pair in zip(a,b,strict=True) for r in pair]


def blind(rows):
    return [{k:r[k] for k in ("id","draft","total","note")} for r in rows]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    with args.output.open("x",encoding="utf8") as f:
        f.write(json.dumps(blind(cases())))
