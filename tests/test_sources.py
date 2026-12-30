from publisher import db, jobs, sources


def test_ingest(monkeypatch, client):
    sample = b"<rss version='2.0'><channel><item><title>AI API</title><link>https://example.org/abc?utm_source=x</link></item></channel></rss>"

    def read(url):
        if "example.org" in url:
            return sample
        raise TimeoutError()

    monkeypatch.setattr(sources, "download", read)
    client.put(
        "/api/settings",
        json={"enabled": ["Example", "IT之家"], "extra": {"Example": "https://example.org"}},
    )
    jobs.tick()
    jobs.tick()
    assert len(jobs.runs()["rows"]) == 1
    client.post("/api/collect")
    result = jobs.runs()["rows"][0]["result"]
    assert result[0]["error"] and result[1]["added"] == 0
    with db.db() as c:
        assert [x[0] for x in c.execute("SELECT url FROM items")] == ["https://example.org/abc"]


def test_default_social_feeds(client, monkeypatch):
    from email.utils import formatdate
    from urllib.parse import parse_qs, urlsplit

    names = set(sources.SOCIAL)
    assert names == {"微信公众号", "小红书", "抖音"}
    config = client.get("/api/settings").json()["config"]
    assert names.issubset(config["enabled"])
    db.put("settings", {"enabled": sorted(set(sources.FEEDS) - names)})
    assert names.issubset(sources.config().enabled)
    db.put("settings", {"enabled": ["IT之家"]})
    assert sources.config().enabled == ["IT之家"]

    def download(url):
        query = parse_qs(urlsplit(url).query)["q"][0]
        domain = query.split(" ")[0].split(":")[1]
        today = formatdate(db.now(), usegmt=True)
        return f"""<rss version="2.0"><channel>
        <item><title>{domain} 批量转换文件教程 - 来源</title>
        <link>https://news.google.com/rss/articles/{domain}</link>
        <source url="https://{domain}">来源</source><pubDate>{today}</pubDate></item>
        <item><title>冒名的开源工具</title><link>https://news.google.com/rss/articles/other</link>
        <source url="https://{domain}.example.org">来源</source><pubDate>{today}</pubDate></item>
        <item><title>旧条目</title><link>https://{domain}/old</link>
        <pubDate>{formatdate(db.now() - 30 * 86400, usegmt=True)}</pubDate></item></channel></rss>""".encode()

    monkeypatch.setattr(sources, "download", download)
    config.update(enabled=sorted(names), scheduled=False, keywords=[])
    assert client.put("/api/settings", json=config).is_success
    client.post("/api/collect")
    rows = client.get("/api/topics?shortlist=true").json()["rows"]
    assert {t["items"][0]["source"] for t in rows} == names
    assert all(not t["title"].endswith("来源") for t in rows)
    assert sum(r["added"] for r in jobs.runs()["rows"][0]["result"]) == 3
    config["enabled"] = sorted(set(sources.FEEDS) - names)
    client.put("/api/settings", json=config)
    assert not names.intersection(sources.config().enabled)


def test_social_subscription(client, monkeypatch):
    urls = []

    def download(url):
        urls.append(url)
        return """<rss version="2.0"><channel>
        <item><title>用插件自动翻译字幕</title><link>https://www.xiaohongshu.com/explore/demo</link></item>
        <item><title>无关结果</title><link>https://example.org/demo</link></item>
        </channel></rss>""".encode()

    monkeypatch.setattr(sources, "download", download)
    cfg = {"enabled": ["小红书"], "social_feeds": {"小红书": "https://example.org/rss"}}
    assert client.put("/api/settings", json=cfg).is_success
    client.post("/api/collect")
    assert urls == ["https://example.org/rss"]
    assert client.get("/api/topics?shortlist=true").json()["rows"][0]["category"] == "Skill / 插件"
    cfg["social_feeds"]["小红书"] = "http://example.org/rss"
    assert client.put("/api/settings", json=cfg).status_code == 422
