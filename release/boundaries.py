"""Check saved OpenShell prover reports, or capture them for a fresh run."""

import argparse
import json
from pathlib import Path
import re
import subprocess

if __package__:
    from .verify import equal, policies, require, unique
else:
    from verify import equal, policies, require, unique


ROOT = Path(__file__).resolve().parents[1]
BASE = "sandbox/policy.yaml"
DOMAINS = ["filesystem", "network_l4", "network_rest", "process", "landlock"]


def check(folder, *, capture=False):
    run = json.loads((folder / "run.json").read_bytes(), object_pairs_hook=unique)
    path = run["path"]
    require(re.fullmatch(r"kit-[a-z][a-z0-9]{1,10}", run["session"])
            and re.fullmatch(r"/v1/commit/[a-f0-9]{16}", path), "invalid session or route")
    trial = "run/" + run["session"][4:]
    # The prover records input paths, not file hashes. Also check the actual
    # effective policies, revision history and one-rule grant independently.
    names = ["grant.yaml", *(f"policy-{i}.yaml" for i in (1, 2, 3)),
             *(f"revisions-{i}.txt" for i in (1, 2, 3))]
    policies({name: (folder / name).read_text(encoding="utf-8") for name in names}, path)
    extra = dict(domain="network", binary=None, ancestor_binary=None, binary_identity_required=False,
                 host="172.17.0.1", destination_ip="172.17.0.1", trusted_gateway=False,
                 port=18765, protocol="rest", method="POST", path=path)
    checks = {"boundary-1.json": (1, BASE, 0), "boundary-2.json": (2, trial + "/grant.yaml", 0),
              "boundary-3.json": (3, BASE, 0), "difference.json": (2, BASE, 1)}
    if capture:
        require(folder.resolve() == ROOT / trial, f"capture requires the original {trial} directory")
        require(not any((folder / name).exists() for name in checks), "report already exists")
    pending = {}
    for name, (revision, boundary, code) in checks.items():
        candidate = f"{trial}/policy-{revision}.yaml"
        if capture:
            result = subprocess.run(["openshell-prover", "check", candidate, "--boundary", boundary,
                                     "--output", "json"], cwd=ROOT, stdout=subprocess.PIPE, timeout=30)
            require(result.returncode == code, f"unexpected prover exit {result.returncode} for {name}")
            raw = pending[name] = result.stdout
        else:
            raw = (folder / name).read_bytes()
        expected = dict(schema_version=1, prover_version="0.1.12", check="boundary",
                        inputs=dict(candidate=candidate, boundary=boundary), coverage=dict(domains=DOMAINS),
                        result="exceeds_boundary" if code else "within_boundary", exit_code=code,
                        counterexample=extra if code else None, reason=None, reason_code=None)
        equal(json.loads(raw, object_pairs_hook=unique), expected, f"unexpected report in {name}")
    for name, raw in pending.items():
        with (folder / name).open("xb") as output:
            output.write(raw)
    print(f"Prover reports match all three boundaries. Revision 2 exceeds the base at POST {path}.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--capture", action="store_true", help="run openshell-prover and save new reports")
    args = cli.parse_args()
    try:
        check(args.directory, capture=args.capture)
    except (OSError, ValueError, LookupError, TypeError, subprocess.TimeoutExpired) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
