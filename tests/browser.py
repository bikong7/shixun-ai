"""Run the browser tests with temporary data and a loopback-only writing service."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx


class LocalModel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != "/v1/models":
            self.send_error(404)
            return
        result = {
            "data": [{"id": "example-alt"}, {"id": "local-test"}, {"id": "local-test"}, {}, {"id": ""}]
        }
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())

    def do_POST(self):
        if self.path != "/v1/chat/completions" or "Authorization" in self.headers:
            self.send_error(400)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if request["model"] != "local-test":
            self.send_error(404)
            return
        prompt = json.loads(request["messages"][-1]["content"])
        self.server.prompts.append(prompt)
        if len(self.server.prompts) == 3:
            # The editor must keep the user's work when the model returns invalid JSON.
            content = "invalid response"
        else:
            stage = {"draft": "初稿", "polish": "润色稿"}[prompt["mode"]]
            content = json.dumps(
                {
                    "titles": ["隔离测试稿"],
                    "digest": stage + "摘要",
                    "text": "## " + stage + "\n\n本地示例 [1]",
                }
            )
        body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def running(cmd):
    proc = subprocess.Popen(cmd, cwd=root)
    try:
        with httpx.Client(base_url=os.environ["APP_URL"] + "/api/", trust_env=False, timeout=3) as client:
            for _ in range(50):
                time.sleep(0.35)
                if proc.poll() is not None:
                    raise RuntimeError("程序未能启动")
                try:
                    if client.get("health").is_success:
                        break
                except httpx.HTTPError:
                    pass
            else:
                raise RuntimeError("测试服务未在指定时间内就绪")
            yield client
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=15)


root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), LocalModel) as model:
    for key in (
        "PUBLISHER_PASSWORD",
        "WX_APP_ID",
        "WX_APP_SECRET",
        "WX2_APP_ID",
        "WX2_APP_SECRET",
        "LLM_API_KEY",
        "LLM_MODELS",
    ):
        os.environ.pop(key, None)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    os.environ.update(
        PUBLISHER_DATA=tmp,
        PYTHON_DOTENV_DISABLED="1",
        NO_PROXY="127.0.0.1,localhost",
        LLM_MODEL="",
        LLM_BASE_URL="",
        TEST_PROVIDER=f"http://127.0.0.1:{model.server_port}/v1",
        APP_URL=f"http://127.0.0.1:{port}",
    )
    from publisher import db, jobs, sources

    db.init()
    db.put("settings", {"scheduled": False})
    jobs.store_items(
        [
            sources.record(
                "IT之家",
                "免费 VPS 申请流程与试用限制",
                "https://example.com/",
                published=db.now(),
                heat=1000,
            ),
            sources.record(
                "GitHub", "demo/ocr", "https://github.com/demo/ocr", "OCR desktop app", db.now(), 1600
            ),
            sources.record("IT之家", "端侧 AI 芯片发布", "https://example.org/chip"),
            sources.record("IT之家", "新一代 AI 眼镜实测", "https://example.org/glasses"),
            *[
                sources.record("V2EX", f"社区讨论 {i}", f"https://example.org/community/{i}", published=1)
                for i in range(8)
            ],
            *[
                sources.record(
                    "IT之家", f"软件 {i} 批量转换文件", f"https://example.org/{i}", published=db.now()
                )
                for i in range(20)
            ],
        ]
    )
    model.prompts = []
    threading.Thread(target=model.serve_forever, daemon=True).start()
    cmd = (
        [sys.argv[1], "--headless", port]
        if len(sys.argv) > 1
        else [sys.executable, "launcher.py", "--headless", port]
    )
    try:
        with running(cmd) as client:
            assert client.get("connection").json() == {"models": [], "accounts": []}
            assert not client.get("settings").json()["config"]["scheduled"]
            subprocess.run(
                ["node", "web/tests/smoke.mjs", "--local-model"], cwd=root, check=True, timeout=90
            )
            rows = client.get("articles").json()
            article = next(r for r in rows if r["title"] == "隔离测试稿")
            path = f"articles/{article['id']}"
            saved = client.get(path).json()
            assert saved["version"] == 3 and not saved["article"]["verified"]
        with running(cmd) as client:
            assert client.get("connection").json()["models"] == ["local-test", "example-alt"]
            assert client.get("model/setup").json()["base"] == os.environ["TEST_PROVIDER"]
            assert (Path(tmp) / "local.dat").is_file()
            assert client.get(path).json() == saved
            original = client.get(path + "?version=1").json()["article"]
            edited = client.get(path + "?version=2").json()["article"]
            assert saved["article"]["text"] == original["text"]
            assert original["verified"] and "作者手动修改" in edited["text"]
            cfg = client.get("settings").json()["config"]
            assert not cfg["scheduled"] and "pick_limit" not in cfg and "quotas" not in cfg
            print("process restart, encrypted model config, settings and all three versions OK", flush=True)
        assert [p["mode"] for p in model.prompts] == ["draft", "polish", "polish"]
        draft, polish, failed = model.prompts
        assert draft["note"] == "仅使用示例资料" and draft["refs"][0]["url"] == "https://example.com/"
        assert "## 初稿" in polish["text"] and "## 润色稿" in failed["text"]
        print("local model request sequence OK", flush=True)
    finally:
        model.shutdown()
