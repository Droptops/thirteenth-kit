"""Show the dispatcher's real events on a private, one-shot Playwright control panel."""
from pathlib import Path
import json
import queue
import re
import subprocess
import sys
import threading
import time
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent


def console(name, argv, *, executable=None, frames=None, automate=False, preview=False):
    if not re.fullmatch(r"d[0-9]{5}",name):
        raise ValueError("Use a new five-digit dispatch name")
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(executable_path=executable,headless=automate or preview)
        page = chrome.new_page(viewport={"width":1280,"height":720})
        page.goto((HERE/"desk.html").as_uri())
        page.evaluate("n=>armDesk(n)",name)
        times = []
        if frames:
            frames.mkdir()
        origin = time.monotonic()
        def capture():
            if frames:
                times.append(time.monotonic()-origin)
                page.screenshot(path=str(frames/f"frame{len(times):04}.png"))
        capture()
        if preview:
            return
        if automate:
            page.wait_for_timeout(1100)
            page.get_by_role("button").click()
        page.locator('body[data-requested="yes"]').wait_for(state="attached", timeout=180000)
        # This panel cannot supply a command or its arguments. Only the local
        # operator chooses them before opening the window. Exactly one run.
        stream = queue.Queue()
        def collect():
            try:
                with subprocess.Popen(argv,stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,
                                      encoding="utf8",errors="replace") as proc:
                    for line in proc.stdout:
                        if line.startswith("EVENT "):
                            stream.put(json.loads(line[6:]))
                    code = proc.wait()
            except Exception:
                stream.put(1)
                raise
            stream.put(code)
        thread = threading.Thread(target=collect)
        thread.start()
        code = None
        try:
            while code is None:
                try:
                    msg = stream.get(timeout=.35)
                    if isinstance(msg,int):
                        code = msg
                        break
                    print(json.dumps(msg),flush=True)
                    page.evaluate("e=>showEvent(e)",msg)
                except queue.Empty:
                    pass
                capture()
            if code:
                page.evaluate("e=>showEvent(e)",dict(title="Stopped",detail="Check the lab log",kind="stop"))
            capture()
            page.wait_for_timeout(2400)
            capture()
        finally:
            thread.join()
            if frames:
                (frames/"times.json").write_text(json.dumps(times))
            chrome.close()
        if code:
            raise SystemExit(code)


if __name__ == "__main__":
    name, = sys.argv[1:]
    console(name,[sys.executable,"-B",str(HERE/"run.py"),name,"demo","grouped"])
