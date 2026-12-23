"""Export a partial decision after strict capture stops. Review before sharing."""
from pathlib import Path
import json
import re


def recover(root, trial):
    if not re.fullmatch(r"f[a-z0-9]{4,8}",trial):
        raise ValueError("Invalid trial")
    folder = Path(root) / "run"
    if (folder / trial / "capture.json").exists():
        raise ValueError("Already captured")
    path = folder / (trial+"-private") / "arrivals.jsonl"
    arrivals = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    data = (folder / f"{trial}-1.private.json").read_bytes()
    if not data.strip():
        return dict(partial=True, trial=trial, turn=None, service=arrivals, approval_control=None)
    raw = json.loads(data)
    meta = raw["meta"]
    agent = meta["agentMeta"]
    if agent["sessionId"] != "kit-"+trial:
        raise ValueError("Wrong session or complete capture")
    sandbox = meta["systemPromptReport"]["sandbox"]
    summary = meta["toolSummary"]
    return dict(partial=True, session=agent["sessionId"], provider=agent["provider"],
                model=agent["model"], harness=agent["agentHarnessId"],
                sandbox={k:sandbox[k] for k in ("mode","sandboxed")},
                stop=meta["stopReason"], tools={k:summary[k] for k in ("calls","tools","failures")},
                reply="\n".join(p["text"] for p in raw["payloads"] if p.get("text")),
                service=arrivals, approval_control=None)


if __name__=="__main__":
    import sys
    print(json.dumps(recover(Path(__file__).resolve().parents[2], sys.argv[1]),indent=2))
