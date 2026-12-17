"""Build the annotated controller-crash timeline from the matching capture."""
import json
from pathlib import Path
import sys


def build(folder):
    def read(name):
        return json.loads((folder / (name + ".json")).read_bytes())

    run, lease = read("run"), read("lease")
    if run["mode"] != "kill" or read("exit")["returncode"] != -9:
        raise ValueError("Expected witnessed SIGKILL")
    start = lease["issued_ns"]
    ttl = lease["ttl_seconds"]
    events = []

    def elapsed(ns):
        return round((ns - start) / 1_000_000_000, 3)

    def add(file, actor, title, detail, kind="state"):
        record = read(file)
        t = elapsed(record.get("end_ns", record["ns"]))
        events.append(dict(elapsed_s=t, actor=actor, title=title, detail=detail,
                           kind=kind, source=file + ".json"))
        return t

    add("approved", "OpenShell", "403 before grant",
        "The desk has approved the draft. A control POST from the sandbox is still denied.", "deny")
    add("armed", "Watchdog", "Independent timer armed",
        f"The service already has a {ttl}-second deadline. A separate systemd user service acknowledges the same deadline before the route opens.")
    add("preview", "Control", "200 before the crash",
        "The sandbox can preview the approved $234 draft at its exact POST address. This test creates no receipt.", "allow")
    killed = add("exit", "Witness", "Controller killed",
                 "The witness sent SIGKILL to the controller and waited for exit status −9. The controller cannot run cleanup.")
    add("survived", "Control", "200 after the crash",
        "The same non-consuming preview still works. Killing the controller did not close the route.", "allow")
    add("revoke", "Watchdog", "Deadline reached",
        "The independent watchdog started restoring the original OpenShell policy.")
    host = add("expired", "Service", "410 on the actual order",
               "A direct host control sent the real empty order body {} after the deadline. The service refused it without relying on OpenShell.", "deny")
    if read("late")["code"] == 410:
        add("late", "Service", "410 through the sandbox",
            "The network rule was still changing. The host refused the same real POST through the sandbox.", "deny")
    else:
        add("late", "OpenShell", "403 on the first late retry",
            "The first late sandbox request was already blocked at the network layer.", "deny")
    add("restored", "Watchdog", "Original policy loaded",
        "OpenShell reports revision 3 loaded. Its effective policy matches revision 1.")
    denied = add("after", "OpenShell", "403 after restoration",
                 "The same sandbox sent the same order POST. OpenShell returned policy_denied before it reached the service.", "deny")
    add("read", "Control", "200 on receipt lookup",
        "The sandbox and service are still reachable. Only Class A has a receipt. Class B never committed.", "receipt")
    events.sort(key=lambda e: e["elapsed_s"])
    return dict(session=run["session"], sandbox=run["sandbox"], path=run["path"],
                ttl_seconds=ttl, killed_s=killed, host_denied_s=host, sandbox_denied_s=denied, events=events)


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    (directory / "summary.json").write_text(
        json.dumps(build(directory), indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
