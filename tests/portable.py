"""Optional network smoke test for the packaged Windows application."""

import os
import socket
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

import httpx

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as path:
    folder = Path(path) / "交付复测"
    with zipfile.ZipFile(root / "dist/v1.1/Shixun-Windows-x64.zip") as z:
        z.extractall(folder)
    work = folder / "Shixun"
    exe = work / "Shixun.exe"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        "PATH": os.environ["SystemRoot"] + r"\System32;" + os.environ["SystemRoot"],
        "TEMP": path,
        "TMP": path,
        "SYSTEMROOT": os.environ["SystemRoot"],
        "WINDIR": os.environ["WINDIR"],
    }
    for key in ["LOCALAPPDATA", "APPDATA", "USERPROFILE", "PROGRAMDATA", "COMSPEC", "SYSTEMDRIVE"]:
        if key in os.environ:
            env[key] = os.environ[key]
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}/api/", trust_env=False, timeout=15, headers={"X-Publisher": "1"}
    ) as c:
        for i in range(2):
            proc = subprocess.Popen([str(exe), "--headless", str(port)], cwd=work, env=env)
            try:
                for _ in range(90):
                    time.sleep(0.35)
                    if proc.poll() is not None:
                        raise RuntimeError("application stopped")
                    try:
                        if c.get("health").is_success:
                            break
                    except httpx.HTTPError:
                        pass
                assert c.get("health").is_success
                if not i:
                    cfg = c.get("settings").json()["config"]
                    cfg["scheduled"] = False
                    c.put("settings", json=cfg).raise_for_status()
                    c.post("collect", json={}).raise_for_status()
                    for _ in range(85):
                        time.sleep(1)
                        result = c.get("runs").json()
                        if not result["running"]:
                            break
                    stats = result["rows"][0]["result"]
                    print(
                        "sources",
                        len({s["source"] for s in stats if not s["error"]}),
                        "failed",
                        [(s["source"], s["error"]) for s in stats if s["error"]],
                        flush=True,
                    )
                    data = c.get("topics").json()
                    print("collected", data["total"], "topics", len(data["rows"]), flush=True)
                    assert data["total"] and data["rows"]
                    short = c.get("topics?shortlist=true").json()["rows"]
                    assert 0 < len(short) <= cfg["pick_limit"] and all(len(t["plan"]) == 3 for t in short)
                    print("selected", len(short), flush=True)
                    a = {"title": "持久化验证", "text": "一篇测试文章"}
                    assert c.post("articles", json=a).json()["version"] == 1
                    assert c.post("cover", json=a).content[:2] == b"\xff\xd8"
                    assert not c.get("connection").json()["accounts"]
                else:
                    assert c.get("articles/1").json()["article"]["title"] == "持久化验证"
                    assert c.get("topics").json()["total"] == data["total"]
                    assert not c.get("settings").json()["config"]["scheduled"]
                    print("restart, persisted data and cover OK", flush=True)
            finally:
                proc.terminate()
                proc.wait(timeout=10)
