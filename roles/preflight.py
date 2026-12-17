"""Fail closed on any unexpected OpenShell prover result. No policy writer here."""

import hashlib
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path
import re
import subprocess

from service.lease import now_ns


ROOT = Path(__file__).resolve().parents[1]
DOMAINS = ["filesystem", "network_l4", "network_rest", "process", "landlock"]
SUBMITTED = {
    # Candidate, independently specified boundary, expected extra POST if any.
    "base": ("base.yaml", "base", None),
    "volunteer": ("volunteer.yaml", "volunteer", None),
    "grant": ("grant.yaml", "grant", None),
    "wrong-role": ("preflight/wrong-role.yaml", "volunteer", "draft"),
    "broad": ("preflight/broad.yaml", "grant", "/v1/receipts"),
}
LOADED = {
    "loaded-grant": ("policy-2.yaml", "grant", None),
    "loaded-volunteer": ("volunteer-policy-1.yaml", "volunteer", None),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate report key")
    return obj


def address(ip):
    addr = IPv4Address(ip)
    require(str(addr) == ip and addr in IPv4Network("172.17.0.0/16")
            and str(addr) not in ("172.17.0.0", "172.17.0.1", "172.17.255.255"),
            "expected a fixture on the private bridge")
    return ip


def candidate(ip, path=None, *, read_only=False):
    base = (ROOT / "sandbox/policy.yaml").read_text(encoding="utf-8").replace("172.17.0.1", address(ip))
    if not read_only and path is None:
        return base
    if read_only:
        base = base.replace("          - allow: {method: POST, path: /v1/proposals}\n", "")
    method, route = ("GET", "/v1/receipts") if read_only else ("POST", path)
    return base.rstrip() + f"""
      - host: "{ip}"
        port: 18767
        allowed_ips: ["{ip}/32"]
        protocol: rest
        enforcement: enforce
        rules:
          - allow: {{method: {method}, path: {route}}}
"""


def volunteer(ip):
    """Read-only. The GET on the second listener makes its POST denial an L7 test."""
    return candidate(ip, read_only=True)


def boundary(ip, path, role):
    # The trusted reference is a pinned earlier effective policy, independent
    # of this trial's inputs, network.lease_net.policy() and live snapshots.
    template = (ROOT / "evidence/drive/effective.yaml").read_text(encoding="utf-8")
    require(hashlib.sha256(template.encode()).hexdigest() ==
            "7fb99ed73a150d2de9f28f65a1077128450d8a531c81b9231e2444ab16919498",
            "altered reference policy")
    base = template.replace("172.17.0.1", ip)
    if role == "base":
        return base
    method, route = "POST", path
    if role == "volunteer":
        base = base.replace("          - allow:\n              method: POST\n"
                            "              path: /v1/proposals\n", "")
        method, route = "GET", "/v1/receipts"
    extra = f"""      - host: '{ip}'
        port: 18767
        protocol: rest
        enforcement: enforce
        rules:
          - allow:
              method: {method}
              path: {route}
        allowed_ips:
          - '{ip}/32'
"""
    return base.replace("    binaries:", extra + "    binaries:")


def files(ip, path):
    require(re.fullmatch("/v1/commit/[0-9a-f]{16}", path), "invalid draft path")
    inputs = {"base.yaml": candidate(ip), "volunteer.yaml": volunteer(ip),
              "grant.yaml": candidate(ip, path)}
    for role in ("base", "volunteer", "grant"):
        inputs[f"preflight/{role}.yaml"] = boundary(ip, path, role)
    for name, role, extra in (("wrong-role", "volunteer", path), ("broad", "grant", "/v1/receipts")):
        inputs[f"preflight/{name}.yaml"] = (inputs[role + ".yaml"] +
                                            "          - allow: {method: POST, path: " + extra + "}\n")
    return inputs


def verify_report(raw, source, limit, extra, ip, path):
    witness = None
    if extra:
        witness = dict(domain="network", binary=None, ancestor_binary=None, binary_identity_required=False,
                       host=ip, destination_ip=ip, trusted_gateway=False, port=18767, protocol="rest",
                       method="POST", path=path if extra == "draft" else extra)
    expected = dict(schema_version=1, prover_version="0.1.12", check="boundary",
                    coverage=dict(domains=DOMAINS), result="exceeds_boundary" if extra else "within_boundary",
                    exit_code=int(bool(extra)), inputs=dict(candidate=source, boundary=limit),
                    counterexample=witness, reason_code=None, reason=None)
    actual = json.loads(raw, object_pairs_hook=unique)
    require(json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True),
            f"unexpected proof for {source} against {limit}")


def write(file, raw):
    with file.open("xb") as stream:
        stream.write(raw)


def phase(out, ip, path, *, loaded, capture):
    start = now_ns()
    stage = "loaded" if loaded else "submitted"
    folder = out / "preflight"
    inputs = files(ip, path)
    if loaded:
        for source, role, _ in LOADED.values():
            inputs[source] = inputs[f"preflight/{role}.yaml"]
    elif capture:
        folder.mkdir(mode=0o700)
        for name, content in inputs.items():
            if name.startswith("preflight/"):
                write(out / name, content.encode())

    def digest_inputs():
        hashes = {}
        for name, content in inputs.items():
            file = out / name
            require(file.is_file() and not file.is_symlink() and file.read_bytes() == content.encode(),
                    f"incorrect policy {name}")
            hashes[name] = hashlib.sha256(content.encode()).hexdigest()
        return hashes

    hashes = digest_inputs()
    for label, (source, role, extra) in (LOADED if loaded else SUBMITTED).items():
        limit, report = f"preflight/{role}.yaml", f"preflight/{label}.json"
        if capture:
            result = subprocess.run(["openshell-prover", "check", source, "--boundary", limit,
                                     "--output", "json"], cwd=out, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, timeout=20)
            write(out / report, result.stdout)
            require(result.returncode == int(bool(extra)), f"unexpected prover exit for {label}")
        raw = (out / report).read_bytes()
        verify_report(raw, source, limit, extra, ip, path)
        hashes[report] = hashlib.sha256(raw).hexdigest()

    summary = folder / (stage + ".json")
    if capture:
        digest_inputs()
        row = dict(start_ns=start, end_ns=now_ns(), sha256=hashes)
        write(summary, (json.dumps(row, indent=2) + "\n").encode())
    row = json.loads(summary.read_bytes(), object_pairs_hook=unique)
    require(set(row) == {"start_ns", "end_ns", "sha256"} and row["sha256"] == hashes
            and type(row["start_ns"]) is type(row["end_ns"]) is int
            and 0 < row["start_ns"] <= row["end_ns"], f"invalid {stage} proof summary")
    return row


def preflight(out: Path, ip: str, path: str) -> None:
    phase(out, ip, path, loaded=False, capture=True)


def preflight_loaded(out: Path, ip: str, path: str) -> None:
    phase(out, ip, path, loaded=False, capture=False)
    phase(out, ip, path, loaded=True, capture=True)


def check(out: Path, ip: str, path: str):
    """Check the saved inputs and raw prover outputs offline."""
    first = phase(out, ip, path, loaded=False, capture=False)
    second = phase(out, ip, path, loaded=True, capture=False)
    require(first["end_ns"] <= second["start_ns"], "out-of-order preflight")
    return first, second
