"""Isolated loopback verification of the production entry point."""

import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

URL = "http://127.0.0.1:8080"
latency = {}


def call(path, payload=None, expected=200):
    start = time.perf_counter()
    req = Request(
        URL + "/v1/" + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
    )
    try:
        response = urlopen(req, timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        value = json.load(response)
        assert response.status == expected, (response.status, value)
        latency.setdefault(path, []).append(time.perf_counter() - start)
        return value


@contextmanager
def server(folder):
    env = dict(
        os.environ,
        PORT="8080",
        VERA_LLM_PROVIDER="off",
        VERA_POSTGRES_URL="",
        VERA_DB=str(Path(folder) / "test.db"),
        PYTHONUTF8="1",
        BOT_URL=URL,
    )
    proc = subprocess.Popen(
        [sys.executable, "bot.py"], env=env, stdout=subprocess.DEVNULL
    )
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("Server failed to start")
            try:
                call("healthz")
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Startup timed out")
        time.sleep(0.15)
        assert proc.poll() is None
        if not latency.get("context"):
            latency.clear()
        yield env
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, server(folder) as env:
        code = subprocess.call(
            [sys.executable, "judge_simulator.py"], cwd="official", env=env
        )
        print("Official CLI exit", code)
        subprocess.run(
            [sys.executable, "simulate.py", "--replays"], env=env, check=True
        )
