"""Start and stop the app. Used by start.bat and stop.bat."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip())


def health(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            data = json.load(r)
        return data if data.get("app") == "research-everything" else None
    except (OSError, ValueError):
        return None


def port_busy(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def start(port, open_browser):
    url = f"http://localhost:{port}"
    if health(port):
        print(f"Already running at {url}")
    else:
        if port_busy(port):
            sys.exit(f"Port {port} is used by another program. Set RE_PORT=8791 (or another number) in the .env file.")
        data = Path(os.getenv("RE_DATA_DIR") or ROOT / "data")
        data.mkdir(parents=True, exist_ok=True)
        log = open(data / "server.log", "a", encoding="utf-8")
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "re_app.main:app", "--app-dir", str(ROOT / "backend"),
                                 "--host", "127.0.0.1", "--port", str(port)], stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                creationflags=flags, start_new_session=os.name != "nt")
        for _ in range(120):
            if health(port):
                break
            if proc.poll() is not None:
                sys.exit(f"The server stopped during startup. See {data / 'server.log'}")
            time.sleep(0.5)
        else:
            sys.exit(f"The server did not answer within 60 seconds. See {data / 'server.log'}")
        print(f"Research Everything is running at {url}")
    if open_browser:
        webbrowser.open(url)


def stop(port):
    info = health(port)
    if not info:
        print("Research Everything is not running.")
        return
    os.kill(info["pid"], signal.SIGTERM)  # only the process that identified itself as this app
    print("Stopped.")


if __name__ == "__main__":
    load_env()
    port = int(os.getenv("RE_PORT") or 8790)
    if "stop" in sys.argv:
        stop(port)
    else:
        start(port, "--no-browser" not in sys.argv)
