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
        data = data_dir()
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


def data_dir():
    return Path(os.getenv("RE_DATA_DIR") or ROOT / "data")


def command_line(pid):
    try:
        if os.name == "nt":
            query = f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"
            return subprocess.run(["powershell", "-NoProfile", "-Command", query], capture_output=True, text=True, timeout=30).stdout
        return subprocess.run(["ps", "-p", str(pid), "-o", "args="], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def stop(port):
    if not health(port):
        print("Research Everything is not running.")
        return
    # the id comes from our own data folder, never from the network, and must belong to this app
    try:
        pid = int((data_dir() / "server.pid").read_text())
    except (OSError, ValueError):
        pid = 0
    if pid <= 1 or "re_app.main:app" not in command_line(pid):
        sys.exit("Could not identify the server process. Close it from Task Manager or your process list.")
    os.kill(pid, signal.SIGTERM)
    print("Stopped.")


if __name__ == "__main__":
    load_env()
    port = int(os.getenv("RE_PORT") or 8790)
    if "stop" in sys.argv:
        stop(port)
    else:
        start(port, "--no-browser" not in sys.argv)
