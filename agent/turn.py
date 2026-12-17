"""Run one real OpenClaw CLI turn. Only the filtered record is intended for review."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess


def extract(raw, prompt):
    data = json.loads(raw)
    meta = data["meta"]
    agent = meta["agentMeta"]
    summary = meta["toolSummary"]
    sandbox = meta["systemPromptReport"]["sandbox"]
    if (agent["agentHarnessId"] != "openclaw" or summary["tools"] != ["exec"]
            or sandbox.get("sandboxed") is not True or sandbox.get("mode") != "all"
            or meta.get("aborted") or meta["stopReason"] != "stop"):
        raise ValueError("Expected a completed sandboxed OpenClaw turn using exec")
    return dict(session=agent["sessionId"], harness=agent["agentHarnessId"],
                model=agent["model"], provider=agent["provider"], elapsed_ms=meta["durationMs"],
                sandboxed=True, prompt=prompt.strip(), tools=summary["tools"],
                exec_calls=summary["calls"], exec_failures=summary["failures"],
                reply="\n".join(p["text"] for p in data["payloads"] if p.get("text")))


def export_trace(root, trial, stage):
    session = f"kit-{trial}"
    key = f"agent:main:explicit:{session}"
    tail = subprocess.run(["openclaw", "sessions", "tail", "--session-key",
                           key, "--tail", "200"], capture_output=True, text=True, check=True)
    # --session-key filters the source. The human-readable table can elide the
    # final characters in the session column. Keep its text exactly as shown.
    lines = []
    for line in tail.stdout.splitlines():
        match = re.match(r"^\S+\s+tool\.(call|result)\s+(\S+)\s+exec\s", line)
        if not match:
            continue
        label = match[2]
        if label == key or (label.endswith("…") and label.startswith("agent:main:explicit:kit-")
                            and key.startswith(label[:-1])):
            lines.append(line)
    if not lines:
        raise ValueError("No tool events found. Inspect the session tail before sharing.")
    # Keep tool arguments private until they have been inspected.
    (root / "run" / f"{trial}-{stage}.private.log").write_text("\n".join(lines) + "\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("trial", help="New short trial ID, also the folder under run/")
    p.add_argument("number", type=int, choices=(1, 2))
    args = p.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,28}", args.trial):
        p.error("Expected a short lowercase trial ID")
    root = Path(os.environ["KIT"])
    folder = root / "run" / args.trial
    stage = f"turn{args.number}"
    path = folder / f"{stage}.json"
    session = f"kit-{args.trial}"
    prompt = root / "agent" / f"{stage}.txt"
    if not (folder / "control.json").is_file() or path.exists():
        p.error("Capture the control first. Keep completed trials intact.")
    if args.number == 2 and not (folder / "turn1.json").is_file():
        p.error("First run the first turn in this session.")
    cmd = ["openclaw", "agent", "--local", "--session-id", session, "--timeout", "420",
           "--json", "--message-file", str(prompt)]
    print(f"OpenClaw · {session} · turn {args.number}", flush=True)
    raw = root / "run" / f"{args.trial}-{stage}.private.json"
    with raw.open("xb") as f:
        subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=f, check=True)
    result = extract(raw.read_bytes(), prompt.read_text())
    if result["session"] != session:
        raise ValueError("OpenClaw session changed")
    with path.open("x") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(result["reply"])
    export_trace(root, args.trial, stage)


if __name__ == "__main__":
    main()
