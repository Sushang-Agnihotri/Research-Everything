"""Regenerate README screenshots from a throwaway data folder, so no real research is ever captured."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PORT = 8797
BASE = f"http://127.0.0.1:{PORT}"


def call(path, body=None):
    req = urllib.request.Request(BASE + "/api" + path, data=json.dumps(body).encode() if body else None,
                                 headers={"x-re": "1", "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


env = {**os.environ, "RE_DATA_DIR": tempfile.mkdtemp()}
server = subprocess.Popen([sys.executable, "-m", "uvicorn", "re_app.main:app", "--app-dir", str(ROOT / "backend"), "--port", str(PORT)],
                          env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            call("/health")
            break
        except OSError:
            time.sleep(0.5)
    job = call("/jobs", {"kind": "research", "params": {"query": "benefits and limits of heat pumps in cold climates", "limit": 8}})["id"]
    for _ in range(120):
        if call(f"/jobs/{job}")["status"] not in ("queued", "running"):
            break
        time.sleep(1)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge" if os.name == "nt" else None)
        page = browser.new_page(viewport={"width": 1280, "height": 860}, color_scheme="light")
        for name, route in (("dashboard", ""), ("research", f"job/{job}"), ("company", "company")):
            page.goto(f"{BASE}/#/{route}")
            page.wait_for_timeout(1500)
            page.screenshot(path=str(ROOT / "docs" / "screenshots" / f"{name}.png"))
        browser.close()
finally:
    server.terminate()
