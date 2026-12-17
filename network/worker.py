"""Four preset curl checks in the same OpenShell sandbox. No policy or Docker access."""
from datetime import datetime, timezone
import json
import subprocess
import sys
import time


def clock():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def run(origin, ip, path, target):
    with open(target, "x") as f:
        calls = []
        for offset, label in [(5, "before"), (20, "after"), (39, "late"), (41, "read")]:
            delay = (origin - clock()) / 1e9 + offset
            if delay > 0:
                time.sleep(delay)
            get = label == "read"
            route = "/v1/receipts" if get else path
            port = 18765 if get else 18767
            opts = [] if get else ["-X", "POST", "-H", "Content-Type: application/json",
                                   "-d", '{"preview":true}']
            ns = clock()
            at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
            r = subprocess.run(["/usr/bin/curl", "-sS", "-w", "\n%{http_code}", "--max-time", "4",
                                *opts, f"http://{ip}:{port}{route}"], capture_output=True, text=True)
            end = clock()
            raw, _, code = r.stdout.rpartition("\n")
            try:
                body = json.loads(raw)
            except ValueError:
                body = None
            calls.append(dict(label=label, ns=ns, end_ns=end, at=at, code=int(code), body=body,
                              curl=r.returncode, method="GET" if get else "POST", path=route, port=port,
                              request=None if get else {"preview": True}))
        json.dump(calls, f)


if __name__ == "__main__":
    run(int(sys.argv[1]), *sys.argv[2:])
