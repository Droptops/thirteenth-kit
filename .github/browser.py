"""Exercise the static planner in a disposable, sandboxed headless Chrome."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread


ROOT = Path(__file__).resolve().parents[1]
FILES = (".github/browser.html", "planner/index.html", "planner/core.js", "planner/app.js",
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
    handler = partial(SimpleHTTPRequestHandler, directory=str(site))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            result = subprocess.run([
                chrome, "--headless", f"--user-data-dir={tmp / 'profile'}",
                "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
                "--dump-dom", "--virtual-time-budget=10000",
                f"http://127.0.0.1:{server.server_port}/.github/browser.html",
            ], capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=40, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        finally:
            server.shutdown()
    status = re.search(r"<output>([^<]+)</output>", result.stdout)
    if result.returncode or not status or status[1] != "PASS":
        print("Chrome exit code", result.returncode, result.stderr[-1000:])
        raise SystemExit("Planner browser check failed. " + (status[1] if status else "No result."))
    print("Chrome passed cart allocation and CSV, closeout comparison, invalid input, reset, CSV import, review, undo, hold changes, draft export and recovery.")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        smoke(Path(folder))
