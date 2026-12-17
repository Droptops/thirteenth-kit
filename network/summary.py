"""Rebuild the compact timeline from measured events, relative to timer command return."""
import json
from pathlib import Path
import sys


def build(directory):
    def load(name):
        return json.loads((Path(directory) / (name + ".json")).read_text(encoding="utf-8"))

    run, cut, timer = map(load, ["run", "cut", "timer"])
    direct = {r["label"]: r for r in load("probes")}
    sandbox = {r["label"]: r for r in load("sandbox-controls")}
    base = timer["end_ns"]
    events = []

    def event(record, title, actor, detail, source, kind="state"):
        elapsed = round((record["end_ns"] - base) / 1e9, 3)
        events.append(dict(elapsed_s=elapsed, title=title, actor=actor, detail=detail,
                           source=source + ".json", kind=kind))
        return elapsed

    event(timer, "32-second timer installed", "Linux", "The port opens during this command. "
          "Times below start at command return.", "timer")
    event(sandbox["before"], "Approved draft reachable", "Sandbox script",
          "The exact POST path accepts a preview. HTTP 200.", "sandbox-controls", "allow")
    killed = event(cut, "One SIGKILL to the group", "Witness",
                   "Controller, watchdog, OpenShell gateway and its Docker driver all exited with −9.", "cut")
    event(direct["after"], "The service still responds", "Host",
          "Preview succeeded after all four exits.", "probes", "allow")
    preview = event(sandbox["after"], "The sandbox can still reach the order", "Sandbox script",
                    "A second preview returns HTTP 200 with the same approved draft.", "sandbox-controls", "allow")
    held = direct["held"]["client_port"]
    event(direct["held"], "Keep this connection open", "Host",
          f"Preview on client port {held} succeeded. The socket stays open.", "probes", "allow")
    event(load("nft-expired"), "No timed entry left", "Linux",
          "The input rules remain. The set of open order ports is empty.", "nft-expired")
    denied = event(direct["reuse"], "Late order reset", "Host",
                   f"POST on the same socket, port {held}. ECONNRESET before any HTTP reply.", "probes", "deny")
    event(direct["fresh"], "Fresh connection refused", "Host",
          "ECONNREFUSED before any HTTP bytes could be sent. The service lease still had time left.",
          "probes", "deny")
    late = sandbox["late"]
    result = "HTTP " + str(late["code"]) if late["code"] else "curl exit " + str(late["curl"])
    event(late, "Sandbox preview fails", "Sandbox script",
          f"{result}. The order handler saw no late preview.", "sandbox-controls", "deny")
    event(sandbox["read"], "Receipt lookup still works", "Sandbox script",
          "HTTP 200 on the other port. Only SIM-A-1 exists.", "sandbox-controls", "receipt")
    return dict(session=run["session"], sandbox=run["sandbox"], path=run["path"],
                ttl_seconds=timer["ttl_seconds"], service_ttl_seconds=run["service_ttl_seconds"],
                killed_s=killed, preview_s=preview, denied_s=denied, events=events)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    with (path / "summary.json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(build(path), f, indent=2, ensure_ascii=False)
        f.write("\n")
