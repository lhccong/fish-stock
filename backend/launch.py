"""Local desktop launcher using the project's own Python runtime."""

import argparse
import json
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

BACKEND = Path(__file__).resolve().parent


def running(url):
    try:
        with urlopen(url + "/api/v1/calendar", timeout=1.5) as response:
            calendar = json.load(response)
            return isinstance(calendar, dict) and isinstance(calendar.get("dates"), list)
    except (OSError, ValueError):
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    url = f"http://127.0.0.1:{args.port}"
    if not running(url):
        data = BACKEND.parent / "data"
        data.mkdir(exist_ok=True)
        with (data / "server.log").open("ab") as log:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(args.port),
                    "--no-access-log",
                ],
                cwd=BACKEND,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        for _ in range(100):
            if running(url):
                break
            if proc.poll() is not None:
                raise SystemExit("Server failed. Check data/server.log")
            time.sleep(0.4)
        else:
            raise SystemExit("Server startup timeout. Check data/server.log")
    print("Xingpan", url)
    if not args.no_browser:
        webbrowser.open(url)


if __name__ == "__main__":
    main()
