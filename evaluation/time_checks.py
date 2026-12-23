"""Compare one and four workers in alternating paired offline check runs."""

import argparse
from hashlib import sha256
import importlib.util
from pathlib import Path
import statistics
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("offline_check", ROOT / "check.py")
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)
EXPECTED = [f"> python -B {' '.join(args)}" for args in checks.CHECKS]

# Lock the exact command list in commit 6c44ad7, including order.
if sha256("\n".join(EXPECTED).encode()).hexdigest() != "9ebe99260b1e7b3bc0b07501f53ec004df9f915fcff3445a5b313b6ab1b5f611":
    raise RuntimeError("Command set changed. Establish a new baseline before comparing.")


def run(jobs):
    start = time.perf_counter()
    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "check.py"), "--jobs", str(jobs)],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    elapsed = time.perf_counter() - start
    lines = result.stdout.decode("utf-8", errors="replace").splitlines()
    actual = [line for line in lines if line.startswith("> python -B ")]
    if len(EXPECTED) != 19 or actual != EXPECTED:
        raise RuntimeError(f"jobs={jobs}: expected all 19 commands exactly once in order")
    # Refuse a comparison if an expected suite disappeared.
    totals = [int(n) for n in re.findall(rb"Ran (\d+) tests? in", result.stderr)]
    if result.returncode == 0 and totals != [33, 23, 29, 5, 20, 4]:
        raise RuntimeError(f"Unexpected test suite counts {totals}")
    return elapsed, result.returncode, result.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=6)
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("--pairs must be at least 1")
    ratios = []
    for pair in range(args.pairs):
        order = (1, 4) if pair % 2 == 0 else (4, 1)
        results = {jobs: run(jobs) for jobs in order}
        one, four = results[1], results[4]
        if one[1] != four[1] or one[1] != 0:
            print(f"pair {pair + 1}: exits one={one[1]}, four={four[1]}", file=sys.stderr)
            for jobs, result in results.items():
                if result[2]:
                    print(f"jobs={jobs}: {result[2].decode('utf-8', errors='replace')}", file=sys.stderr)
            return 1
        ratios.append(one[0] / four[0])
        print(f"pair {pair + 1}: order={order}, one={one[0]:.3f}s, four={four[0]:.3f}s, speedup={ratios[-1]:.3f}x", flush=True)
    print(f"median paired speedup: {statistics.median(ratios):.3f}x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
