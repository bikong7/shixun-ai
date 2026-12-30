from publisher import db


def test_storage(client):
    assert client.get("/api/health").json()["ok"]
    db.put("test", {"写入": 1})
    db.init()
    assert db.get("test") == {"写入": 1}
    assert client.post("/api/test", headers={"origin": "https://example.com"}).status_code == 403
