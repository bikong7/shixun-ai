"""Test the actual extracted artifact with isolated, disposable data."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import httpx
import win32crypt

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="shixun-") as tmp:
    target = Path(tmp) / "独立运行测试"
    with zipfile.ZipFile(root / "dist/v1.1/Shixun-Windows-x64.zip") as archive:
        assert archive.testzip() is None
        for entry in archive.namelist():
            parts = entry.replace("\\", "/").lower().split("/")
            assert "data" not in parts
            assert not parts[-1].endswith(
                (".env", "local.dat", "running.lock", ".db", ".db-wal", ".db-shm")
            )
        archive.extractall(target)
    exe = target / "Shixun/Shixun.exe"
    assert exe.exists()
    print("archive OK", flush=True)
    subprocess.run([sys.executable, "tests/browser.py", str(exe)], check=True, cwd=root, timeout=135)
    runtime = exe.parent / "data"
    runtime.mkdir(exist_ok=True)
    # Ignore any data directory and real connections inherited from the developer's shell.
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("WX_", "WX2_", "LLM_", "PUBLISHER_"))
    }
    env["PUBLISHER_DATA"] = str(runtime)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    pw = os.urandom(18).hex()
    cfg = {"port": port, "PUBLISHER_PASSWORD": pw}
    (runtime / "local.dat").write_bytes(
        win32crypt.CryptProtectData(json.dumps(cfg).encode(), "test", None, None, None, 1)
    )
    opts = subprocess.STARTUPINFO()
    opts.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    opts.wShowWindow = 0
    proc = subprocess.Popen([str(exe), "--self-test"], cwd=exe.parent, startupinfo=opts, env=env)
    try:
        url = f"http://127.0.0.1:{port}"
        with httpx.Client(trust_env=False, timeout=1) as client:
            authenticated = False
            for _ in range(120):
                if proc.poll() is not None:
                    break
                time.sleep(0.15)
                try:
                    assert client.get(url + "/api/health").status_code == 401
                    assert client.get(url + "/api/health", auth=("editor", pw)).status_code == 200
                    authenticated = True
                    break
                except httpx.HTTPError:
                    pass
            assert authenticated, "启动器退出前未完成口令验证"
            print("password OK", flush=True)
            assert proc.wait(timeout=15) == 0
            assert (runtime / "ready.txt").exists()
            print("native startup OK", flush=True)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
