"""Discover active OpenClaw sandboxes even after many stopped sessions."""
import re
import subprocess


def ready(page_size=500):
    names, tokens = set(), set()
    args = ["openshell", "sandbox", "list", "--page-size", str(page_size)]
    cursor = []
    while True:
        result = subprocess.run(args+cursor, check=True, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=32)
        names.update(row.split()[0] for row in result.stdout.splitlines()
                     if row.startswith("oc-") and row.rstrip().endswith("Ready"))
        match = re.search(r"(?m)^Next page token:\s*(\S+)\s*$",result.stderr)
        if not match:
            if "Next page token:" in result.stderr:
                raise ValueError("Invalid sandbox listing cursor")
            return names
        if match[1] in tokens:
            raise ValueError("Repeated sandbox listing cursor")
        tokens.add(match[1])
        cursor = ["--page-token",match[1]]
