import json

import httpx

from publisher import db, wechat


def test_sync(client, monkeypatch):
    monkeypatch.setenv("WX_APP_ID", "example")
    monkeypatch.setenv("WX_APP_SECRET", "example-secret")
    calls = []

    def post(url, **opts):
        name = url.split("cgi-bin/")[1]
        calls.append(name)
        if name in ["draft/add", "draft/update"]:
            body = json.loads(opts["content"])
            x = body["articles"][0] if name.endswith("add") else body["articles"]
            assert "example.com/asset" in x["content"] and x["thumb_media_id"] == "cover"
        data = {
            "stable_token": {"access_token": "abc"},
            "media/uploadimg": {"url": "https://example.com/asset"},
            "material/add_material": {"media_id": "cover"},
            "draft/add": {"media_id": "draft"},
            "draft/update": {"errcode": 0},
        }
        return httpx.Response(200, json=data[name], request=httpx.Request("POST", url))

    monkeypatch.setattr(wechat.httpx, "post", post)
    a = {"title": "标题", "text": "内容"}
    data = client.post("/api/cover", json=a).content
    key = client.post("/api/images", files={"file": ("abc.jpg", data)}).json()["key"]
    a["text"] = f"![测试](/api/images/{key})"
    client.post("/api/articles", json=a)
    path = "/api/articles/1/sync?account=example&version="
    assert client.post(path + "1").status_code == 400 and not calls
    a["verified"] = True
    client.post("/api/articles?num=1&version=1", json=a)
    for _ in range(2):
        assert client.post(path + "2").json()["media_id"] == "draft"
    assert calls.count("draft/add") == 1
    a["digest"] = "内容摘要"
    client.post("/api/articles?num=1&version=2", json=a)
    assert client.post(path + "2").status_code == 409
    assert client.post(path + "3").status_code == 200
    assert calls.count("material/add_material") == 1 and calls[-1] == "draft/update"
    assert calls.count("media/uploadimg") == 1


def test_no_duplicate(client, monkeypatch):
    monkeypatch.setattr(wechat, "get_token", lambda account: "token")
    monkeypatch.setattr(wechat, "upload", lambda *args: "media")

    writes = []

    def timeout(url, **kw):
        writes.append(url.rsplit("/", 1)[-1])
        raise httpx.ReadTimeout("simulated timeout")

    monkeypatch.setattr(wechat.httpx, "post", timeout)
    client.post("/api/articles", json={"title": "文章", "text": "测试", "verified": True})
    path = "/api/articles/1/sync?account=test&version=1"
    assert client.post(path).status_code == 502
    assert client.post(path).status_code == 409
    db.init()
    assert client.post(path).status_code == 409
    assert writes == ["add"]


def test_interrupted_draft_recovery(client, monkeypatch):
    monkeypatch.setattr(wechat, "get_token", lambda account: account)
    monkeypatch.setattr(wechat, "upload", lambda *args: "cover")
    writes = []

    def write(path, account, payload, **kwargs):
        writes.append((path, account))
        return "draft-" + account

    monkeypatch.setattr(wechat, "wx", write)
    client.post("/api/articles", json={"title": "中断恢复", "text": "测试", "verified": True})
    # Simulate a process exit after the write started but before its response was saved.
    wechat.status(1, "first", "sending")
    db.init()
    assert client.get("/api/articles").json()[0]["syncs"][0]["status"] == "unknown"
    path = "/api/articles/1/sync?version=1&account="
    assert client.post(path + "first").status_code == 409
    assert not writes
    assert client.post(path + "second").json()["media_id"] == "draft-second"
    assert client.post(path + "first").status_code == 409
    assert client.post(path + "first&confirmed_absent=true").json()["media_id"] == "draft-first"
    assert client.post(path + "first").json()["media_id"] == "draft-first"
    assert writes == [("draft/add", "second"), ("draft/add", "first")]
