"""Run the offline checks from any working directory with Python 3.10+."""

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


def main():
    failed = []
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    for args in CHECKS:
        label = " ".join(args)
        print(f"\n> python -B {label}", flush=True)
        if subprocess.run([sys.executable, "-B", *args], cwd=ROOT, env=env).returncode:
            failed.append(label)
    if failed:
        print("\nFailed checks", *failed, sep="\n", file=sys.stderr)
        return 1
    print("\nAll offline checks passed. No model or OpenShell run was started.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
