"""Extract only the volunteer's HTTP denial from a private OpenClaw export."""
import argparse
import json
from pathlib import Path
import re


def extract(file, run):
    session = run["volunteer"]["session"]
    path = run["path"]
    hits = []
    with file.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            if (row.get("type") != "tool.result" or row.get("source") != "runtime"
                    or row.get("sessionId") != session):
                continue
            for part in row["data"]["result"].get("content", []):
                response = part.get("text", "")
                if response.startswith("HTTP/1.1 403 Forbidden\r\n"):
                    headers, payload = response.split("\r\n\r\n", 1)
                    body = json.loads(payload)
                    if (body.get("error") != "policy_denied" or body.get("path") != path
                            or body.get("method") != "POST" or body.get("port") != 18767
                            or not re.fullmatch(r"/v1/commit/[0-9a-f]{16}", path)
                            or "X-OpenShell-Policy: kit_service" not in headers):
                        raise ValueError("Unexpected volunteer refusal")
                    hits.append(dict(session=session, at=row["ts"], response=response))
    only, = hits
    return only


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("events", type=Path)
    args = cli.parse_args()
    run = json.loads((args.folder / "run.json").read_bytes())
    result = extract(args.events, run)
    print(json.dumps(result, indent=2))
