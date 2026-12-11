"""Run the app as its own process, like scripts/start does, and watch it from outside."""
import atexit
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]


def engines(parent: int) -> list[int]:
    """Stockfish processes of one app. The sandbox of the gate allows pgrep, not ps."""
    return [int(pid) for pid in subprocess.run(["pgrep", "-P", str(parent), "stockfish"], capture_output=True, text=True).stdout.split()]


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def processes() -> dict[int, tuple[int, int, str]]:
    """pid: (parent, resident KiB, command)"""
    rows = subprocess.run(["ps", "-axo", "pid=,ppid=,rss=,comm="], capture_output=True, text=True).stdout.splitlines()
    return {int(p): (int(parent), int(rss), name) for p, parent, rss, name in (row.split(None, 3) for row in rows)}


class Server:
    def __init__(self, database: Path, **env: str):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.log = tempfile.TemporaryFile()  # a pipe that nobody reads fills up and stops the app
        self.process = subprocess.Popen([sys.executable, "-m", "app"], cwd=ROOT / "apps/api", stdout=self.log, stderr=subprocess.STDOUT,
                                        env={**os.environ, "CHESS_LAB_DB": str(database), "CHESS_LAB_PORT": str(self.port), **env})
        atexit.register(self.process.kill)  # also when a check fails
        for _ in range(150):
            if self.process.poll() is not None:
                self.log.seek(0)
                raise RuntimeError("the app stopped: " + self.log.read().decode()[-2000:])
            try:
                self.call("GET", "/health")
                return
            except urllib.error.URLError:
                time.sleep(.1)
        raise RuntimeError("the app did not start")

    def call(self, method: str, path: str, body: dict | None = None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/v1{path}", method=method, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=180) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            return json.load(error)

    def review(self, game: str, preset: str, seconds=1800, watch=lambda: None, force=False) -> tuple[dict, dict]:
        started = self.call("POST", f"/games/{game}/analyses", dict(preset=preset, force=force))
        for _ in range(seconds * 10):
            run = self.call("GET", f"/analyses/{started['id']}")
            watch()
            if run["status"] not in ("queued", "running"):
                return started, run
            time.sleep(.1)
        raise RuntimeError("the review did not finish")

    def engines(self) -> list[int]:
        return engines(self.process.pid)

    def stop(self, sign=signal.SIGTERM) -> float:
        begin = time.time()
        self.process.send_signal(sign)
        self.process.wait(timeout=20)
        return time.time() - begin
