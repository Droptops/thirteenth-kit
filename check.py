"""Run the offline checks from any working directory with Python 3.10+."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
CHECKS = (
    ("roles/verify.py", "evidence/roles"),
    ("roles/verify.py", "evidence/roles-02"),
    ("roles/verify.py", "evidence/roles-03"),
    ("-m", "unittest", "roles.test_preflight", "roles.test_verify"),
    ("network/verify.py", "evidence/triple"),
    ("network/verify_success.py", "evidence/network-success"),
    ("-m", "unittest", "network.test_fixture", "network.test_probe", "network.test_verify"),
    ("release/verify_expiry.py", "evidence/expiry", "--mode", "expiry"),
    ("release/verify_expiry.py", "evidence/drill", "--mode", "expiry"),
    ("release/verify_expiry.py", "evidence/on-time", "--mode", "on-time"),
    ("release/verify.py", "evidence/release", "--self-test"),
    ("release/boundaries.py", "evidence/release"),
    ("verify.py", "evidence/drive"),
    ("verify.py", "evidence/hold", "--hold"),
    ("evaluation/run.py", "--check"),
    ("-m", "unittest", "discover", "-s", "service"),
    ("-m", "unittest", "discover", "-s", "sandbox"),
    ("-m", "unittest", "release.test_guard", "release.test_verify_expiry"),
    ("-m", "unittest", "test_demo"),
)


# The two longest suites use private temporary databases and OS-assigned
# loopback ports. Start both early. Report each result in canonical order.
def schedule(jobs):
    order = list(range(len(CHECKS)))
    if jobs > 1:
        order.sort(key=lambda i: CHECKS[i][-1] not in ("service", "network.test_verify"))
    return order


def run_check(args, env):
    return subprocess.run(
        [sys.executable, "-B", *args], cwd=ROOT, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=4)
    options = parser.parse_args(argv)
    failed = []
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")

    if options.jobs == 1:
        # Keep the original streaming implementation as the sequential baseline.
        for args in CHECKS:
            label = " ".join(args)
            print(f"\n> python -B {label}", flush=True)
            if subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env).returncode:
                failed.append(label)
    else:
        print(f"Running {len(CHECKS)} offline checks with {options.jobs} workers. "
              "Output is grouped by check in the original order.", flush=True)

    def emit(index, result):
        label = " ".join(CHECKS[index])
        print(f"\n> python -B {label}", flush=True)
        sys.stdout.buffer.write(result.stdout)
        sys.stdout.buffer.flush()
        sys.stderr.buffer.write(result.stderr)
        sys.stderr.buffer.flush()
        if result.returncode:
            failed.append(label)

    if options.jobs > 1:
        with ThreadPoolExecutor(max_workers=options.jobs) as pool:
            pending = {i: pool.submit(run_check, CHECKS[i], env) for i in schedule(options.jobs)}
            for index in range(len(CHECKS)):
                emit(index, pending[index].result())
    if failed:
        print("\nFailed checks", *failed, sep="\n", file=sys.stderr)
        return 1
    print("\nAll offline checks passed. No model or OpenShell run was started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
