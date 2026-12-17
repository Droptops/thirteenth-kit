"""Time raw and prefilled synthetic worksheets on the dedicated OpenShell lab."""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Thread
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT, CASES = HERE.parent, HERE / "cases"
sys.path.insert(0, str(ROOT))
from agent.turn import extract, export_trace
from network.run import start_gateway
from release.guard import shell
from release.run import ready
from sandbox.capture import utc, write


def digest():
    names = [f"{n}.csv" for n in range(1, 5)] + ["AGENT.txt", "method.md", "prompt.txt", "worksheet.yaml"]
    files = [CASES / name for name in names] + [HERE / "core.js", HERE / "worksheet.cjs"]
    return hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()


class Sheet(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/v1/worksheet":
            self.send_error(404)
            return
        mode, case, events = self.server.dataset
        t = perf_counter_ns()
        content = subprocess.run(["node", str(HERE / "worksheet.cjs"), mode],
                                 input=(CASES / f"{case}.csv").read_bytes(),
                                 timeout=4, capture_output=True, check=True).stdout
        events.append(dict(at=utc(), time_ms=(perf_counter_ns()-t)//1_000_000,
                           csv=content.decode("ascii")))
        self.send_response(200)
        self.send_header("Content-Type", "text/csv")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)


def run(out, server, index, case, mode, fingerprint):
    if ready() or digest() != fingerprint:
        raise RuntimeError("Expected an empty dedicated gateway and unchanged worksheets")
    trial = f"{out.name}-{index}"
    desk = out.parent / (trial + "-desk")
    desk.mkdir()
    write(desk / "AGENTS.md", (CASES / "AGENT.txt").read_text())
    profile = json.loads(Path(os.environ["OPENCLAW_CONFIG_PATH"]).read_text())
    profile["agents"]["defaults"]["workspace"] = str(desk)
    profile["plugins"]["entries"]["openshell"]["config"]["policy"] = str(out / "worksheet.yaml")
    private = out.parent / (trial + "-profile.private.json")
    write(private, profile)
    session = "kit-" + trial
    prompt = (CASES / "prompt.txt").read_text().strip()
    raw = out.parent / (trial + "-output.private.json")
    events = []
    server.dataset = (mode, case, events)
    print(utc(), session, case, mode, flush=True)
    with raw.open("xb") as f:
        start, t = utc(), perf_counter_ns()
        try:
            result = subprocess.run(["openclaw", "agent", "--local", "--session-id", session,
                                     "--timeout", "180", "--json", "--message", prompt],
                                    stdin=subprocess.DEVNULL, stdout=f, timeout=225,
                                    env=dict(os.environ, OPENCLAW_CONFIG_PATH=str(private)))
        finally:
            elapsed = (perf_counter_ns() - t) // 1_000_000
            end = utc()
            write(out.parent / (trial + "-timing.private.json"),
                  dict(start=start, end=end, elapsed_ms=elapsed, sheet=events))
    result.check_returncode()
    box, = ready()
    response = extract(raw.read_bytes(), prompt)
    if response["session"] != session:
        raise RuntimeError("Session mismatch")
    export_trace(ROOT, trial, "sheet")
    trace = (out.parent / (trial + "-sheet.private.log")).read_text()
    write(out / f"{index:02}.json", dict(index=index, case=case, mode=mode, start=start, end=end,
          elapsed_ms=elapsed, sheet=events, sandbox=box, agent=response, trace=trace,
          inputs_sha256=fingerprint))
    print(end, session, elapsed, "ms", len(events), "fetches", flush=True)


def main(name):
    os.umask(0o077)
    if Path(os.environ["KIT"]).resolve() != ROOT or not re.fullmatch(r"p[0-9]{2,4}", name):
        raise ValueError("Use the dedicated kit lab and a fresh series ID")
    out = ROOT / "run" / name
    out.mkdir()
    # A checkout may be world-readable. OpenClaw requires a private operator copy.
    write(out / "worksheet.yaml", (CASES / "worksheet.yaml").read_text())
    fingerprint = digest()
    print("Frozen inputs", fingerprint, flush=True)
    children = {}
    with HTTPServer(("172.17.0.1", 18765), Sheet) as server:
        server.dataset = ("manual", 1, [])
        try:
            start_gateway(out, children)
            if ready():
                raise RuntimeError("Dedicated gateway must be empty")
            Thread(target=server.serve_forever, daemon=True).start()
            for i, mode in enumerate(("manual", "assisted", "assisted", "manual",
                                      "assisted", "manual", "manual", "assisted"), 1):
                if ready():
                    raise RuntimeError("Unexpected existing sandbox")
                try:
                    run(out, server, i, (i+1)//2, mode, fingerprint)
                finally:
                    boxes = ready()
                    if len(boxes) == 1:
                        shell("sandbox", "stop", boxes.pop())
                    elif boxes:
                        raise RuntimeError("Check unexpected concurrent sandboxes")
        finally:
            for child in children.values():
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=15)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("series")
    main(cli.parse_args().series)
