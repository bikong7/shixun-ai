from publisher import db, sources, topics, jobs


def test_topic(client):
    name = "开发者可用的免费 AI 大模型接口 2026 年 12 月更新"
    items = [
        sources.record("IT之家", name, "https://one.org", published=db.now()),
        sources.record("InfoQ", name + "！", "https://two.org", published=db.now()),
    ]
    jobs.store_items(items)
    row = topics.topics()["rows"][0]
    assert row["category"] == "免费资源" and len(row["items"]) == 2 and 0 < row["score"] <= 100
    client.put("/api/topics/1?mark=saved")
    assert topics.topics()["rows"][0]["mark"] == "saved"
    items[1].update(url="https://three.org", title=name.replace("12", "11"))
    jobs.store_items(items)
    assert len(topics.topics()["rows"]) == 2


def test_resource(client, monkeypatch):
    client.post("/api/resources", json={"name": "test", "url": "https://example.com", "verified": True})
    for s in ["A", "B"]:
        monkeypatch.setattr(topics, "extract", lambda url: s)
        assert client.post("/api/resources/1/check").status_code == 200
    r = topics.resources()[0]
    assert not r["verified"] and len(r["history"]) == 2 and "变化" in r["status"]
