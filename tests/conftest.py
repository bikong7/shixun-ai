import pytest
from fastapi.testclient import TestClient
from publisher import db
from publisher.main import app


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    for name in [
        "PUBLISHER_PASSWORD",
        "WX_APP_ID",
        "WX_APP_SECRET",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "WX2_APP_ID",
        "WX2_APP_SECRET",
        "LLM_MODELS",
    ]:
        monkeypatch.delenv(name, raising=False)
    db.init()


@pytest.fixture
def client():
    with TestClient(app, headers={"X-Publisher": "1"}) as c:
        yield c
