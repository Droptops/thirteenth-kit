"""Exercise the static planner in a disposable, sandboxed headless Chrome."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
from queue import Queue, Empty
from secrets import token_hex
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread


ROOT = Path(__file__).resolve().parents[1]
FILES = ("dispatch/index.html", "dispatch/dispatch.css", "dispatch/dispatch.js", "dispatch/film.mp4",
         "dispatch/poster.png", "dispatch/film.vtt", "dispatch/cart-1.csv",
         "evidence/dispatch/d14154.json", "evidence/dispatch/d14155.json",
         "carts/results.json", "carts/effort.js", "handoff/agents/index.html", "handoff/agents/shift.mp4",
         "handoff/agents/shift.png", "handoff/agents/shift.vtt", "handoff/agents/shifts.js",
         "handoff/agents/cases.js", "handoff/agents/shifts.css",
         "carts/field/index.html", "carts/field/field.css", "carts/field/field.js", "carts/field/cases.js",
         ".github/browser.html", "planner/index.html", "planner/core.js", "planner/app.js",
         "planner/planner.css", "web/winter.svg", "web/gift.svg",
         "closeout/index.html", "closeout/board.js", "closeout/count.js", "closeout/shifts.js", "closeout/style.css",
         "evidence/intake/shift-A.txt", "evidence/intake/shift-B.txt", "closeout/poster.png", "closeout/demo.vtt", "closeout/demo.mp4",
         "carts/index.html", "carts/style.css", "carts/plan.js", "carts/manifest.js", "carts/board.js",
         "carts/sample.js", "carts/demo.mp4", "carts/poster.png", "carts/demo.vtt", "evidence/carts/review.csv")


def smoke(tmp):
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if os.name == "nt":
        chrome = shutil.which("chrome") or r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    if not chrome:
        raise SystemExit("Install Chrome or Chromium to run the browser check.")
    site = tmp / "site"
    for name in FILES:
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, site / name)
    # A virtual-time DOM dump can race asynchronous FileReader and Blob work.
    # Wait for the final assertion in real time, using only this temporary origin.
    reports = Queue()
    token = token_hex(16)

    class CheckHandler(SimpleHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != "/"+token or not 0 < size <= 4096:
                self.send_error(400)
                return
            status = self.rfile.read(size).decode("utf-8", errors="replace")
            self.send_response(204)
            self.end_headers()
            reports.put(status)

    handler = partial(CheckHandler, directory=str(site))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with subprocess.Popen([
                chrome, "--headless", f"--user-data-dir={tmp / 'profile'}",
                "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
                f"http://127.0.0.1:{server.server_port}/.github/browser.html#{token}",
            ], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as browser:
                try:
                    status = reports.get(timeout=40)
                    if browser.poll() is not None:
                        raise SystemExit(f"Unexpected early browser exit {browser.returncode}")
                except Empty:
                    raise SystemExit("Browser timed out before completing the checks.")
                finally:
                    if browser.poll() is None:
                        browser.terminate()
                    try:
                        browser.wait(timeout=6)
                    except subprocess.TimeoutExpired:
                        browser.kill()
        finally:
            server.shutdown()
    if status != "PASS":
        raise SystemExit("Browser check failed. " + status)
    print("Chrome passed both dispatch receipts, the slip viewer, cart allocation and CSV, closeout comparison, invalid input, reset, CSV import, review, undo, hold changes, draft export and recovery.")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        smoke(Path(folder))
