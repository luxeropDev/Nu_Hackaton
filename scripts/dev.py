#!/usr/bin/env python3
"""Local SQLite startup. Keep all subprocesses under one foreground supervisor."""

import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
env = dict(os.environ)
if not (ROOT / ".env").exists():
    subprocess.run(["bash", str(ROOT / "scripts/init-env.sh")], check=True)
for line in (ROOT / ".env").read_text().splitlines():
    if line.strip() and not line.startswith("#") and "=" in line:
        key, value = line.split("=", 1)
        env.setdefault(key.strip(), value.strip())
node = env.get("NODE_BINARY") or shutil.which("node")
if not node or not (ROOT / "frontend/node_modules").exists():
    sys.exit("Установите Node.js 22+ и выполните npm ci в frontend.")
subprocess.run(
    [sys.executable, "-m", "alembic", "upgrade", "head"],
    cwd=ROOT / "backend",
    env=env,
    check=True,
)
subprocess.run(
    [sys.executable, "-m", "app.seed"], cwd=ROOT / "backend", env=env, check=True
)
commands = [
    (
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        ROOT / "backend",
    ),
    ([sys.executable, "-m", "app.workers.worker"], ROOT / "backend"),
    (
        [
            node,
            str(ROOT / "frontend/node_modules/vite/bin/vite.js"),
            "--host",
            "127.0.0.1",
            "--port",
            "5173",
        ],
        ROOT / "frontend",
    ),
]
children = []


def stop(signum, frame):
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
try:
    for command, directory in commands:
        children.append(subprocess.Popen(command, cwd=directory, env=env))
    print(
        "Аудиопротокол: http://localhost:5173 · API: http://localhost:8000/api/docs",
        flush=True,
    )
    while True:
        for child in children:
            if child.poll() is not None:
                sys.exit(f"Один из процессов завершился: {child.returncode}")
        import time

        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for child in children:
        if child.poll() is None:
            child.terminate()
    for child in children:
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
