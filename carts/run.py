"""Run the packing slip exercise on a dedicated, preconfigured Linux host."""
import argparse
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from carts import desk, prompts
from intake.run import lab, run

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial")
    trial = parser.parse_args().trial
    if not re.fullmatch("c[0-9]{3,5}", trial) or Path(os.environ["KIT"]).resolve() != ROOT:
        raise ValueError("Use a fresh cNNN in the dedicated lab")
    os.umask(0o077)
    source = desk.start(HERE / "example")
    out, private = ROOT/"run"/trial, ROOT/"run"/(trial+"-private")
    out.mkdir()
    private.mkdir()
    with lab(out, private, source, service=HERE/"desk.py", mounts=[(HERE/"audit.py","audit.py")]) as (ip, boxes):
        run(out, private, ip, boxes, source, old_file=desk.old_file, prompts=prompts.prompts,
            review=desk.review, instructions=prompts.NOTES, scenario="carts")
