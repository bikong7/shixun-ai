import os
import secrets
from types import SimpleNamespace

import httpx
import pytest

from publisher import model_setup, writing
from publisher.main import app


def test_local_only(client, monkeypatch):
    assert client.get("/api/model/setup").json() == {"available": False}
    assert client.post("/api/model/save", json={}).status_code == 403
    monkeypatch.setattr(app.state, "save_models", lambda data: None, raising=False)
    req = SimpleNamespace(
        app=app, client=SimpleNamespace(host="192.168.1.2"), url=SimpleNamespace(host="localhost")
    )
    assert not model_setup.local(req)
    req.client.host = "127.0.0.1"
    req.url.hostname = "workstation"
    assert not model_setup.local(req)
    for base in (
        "http://example.org/v1",
        "https://example.org/v1?x=y",
        "https://bad host/v1",
        "https://example.org:99999/v1",
        "file:///tmp",
        "http://localhost/v1",
    ):
        assert client.post("/api/model/list", json={"base": base}).status_code == 400
    assert client.post("/api/model/list", json={"base": "https://example.org/v1"}).status_code == 400


def test_manual_configuration_and_failure(client, monkeypatch):
    monkeypatch.setattr(os, "environ", os.environ.copy())
    stored = {}
    monkeypatch.setattr(app, "state", SimpleNamespace(save_models=stored.update))
    values = {
        "base": "https://example.org/v1/chat/completions/",
        "model": "draft",
        "key": secrets.token_hex(16),
        "others": ["draft", "alt", "alt", "", "invalid,id"],
    }
    assert client.post("/api/model/save", json=values).json() == {"model": "draft"}
    assert writing.models() == ["draft", "alt"]
    setup = client.get("/api/model/setup")
    assert setup.json() == {"available": True, "base": "https://example.org/v1", "has_key": True}
    assert values["key"] not in setup.text and values["key"] not in client.get("/api/connection").text

    def fail(data):
        raise OSError

    app.state.save_models = fail
    assert client.post("/api/model/save", json=dict(values, model="bad")).status_code == 500
    assert writing.models() == ["draft", "alt"]


@pytest.mark.parametrize("status,body", [(200, {"data": []}), (200, {"wrong": []}), (302, {}), (401, {})])
def test_discovery_failure(client, monkeypatch, status, body):
    monkeypatch.setattr(app.state, "save_models", lambda data: None, raising=False)

    async def reply(self, url, **kwargs):
        assert url == "https://example.org/v1/models" and not self.follow_redirects
        return httpx.Response(status, request=httpx.Request("GET", url), json=body)

    monkeypatch.setattr(httpx.AsyncClient, "get", reply)
    values = {"base": "https://example.org/v1/models", "key": secrets.token_hex(16)}
    result = client.post("/api/model/list", json=values)
    assert result.status_code == 502 and "手动" in result.text and values["key"] not in result.text
    assert not writing.models()
