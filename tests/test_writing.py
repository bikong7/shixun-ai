import json
import httpx
from publisher import writing


def test_writing(client, monkeypatch):
    article = {
        "title": "测试",
        "note": "关注费用",
        "refs": [{"title": "来源", "url": "https://example.com"}],
    }
    assert "待补充" in client.post("/api/generate", json={"article": article}).json()["text"]
    monkeypatch.setenv("LLM_MODEL", "test")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1")

    def post(url, **kw):
        assert url.endswith("/v1/chat/completions") and kw["json"]["model"] == "test"
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": json.dumps({"text": "内容", "titles": ["标题"]})}}]},
        )

    monkeypatch.setattr(writing.httpx, "post", post)
    draft = client.post("/api/generate", json={"article": article, "model": "test"}).json()
    assert draft["titles"] == ["标题"] and draft["assisted"]
    s = client.post("/api/articles", json=article).json()
    assert s["version"] == 1
    article["text"] = "编辑"
    assert client.post("/api/articles?num=1&version=1", json=article).json()["version"] == 2
    assert client.post("/api/articles?num=1&version=1", json=article).status_code == 409
    assert not client.get("/api/articles/1?version=1").json()["article"]["text"]
