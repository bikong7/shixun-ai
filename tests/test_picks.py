from publisher import db, jobs, sources, topics


def shortlist(client):
    return client.get("/api/topics?shortlist=true").json()


def ingest(client, monkeypatch, items, error=""):
    def batch(config):
        yield "GitHub", "测试", items, error

    monkeypatch.setattr(sources, "batch", batch)
    assert client.post("/api/collect").is_success
    return shortlist(client)["rows"]


def test_rank_batch_and_marks(client, monkeypatch):
    records = [
        sources.record("IT之家", f"工具 {i} 批量转换文件", f"https://example.org/{i}", heat=i**3)
        for i in range(1, 15)
    ]
    rows = ingest(client, monkeypatch, records)
    assert len(rows) == 10
    assert [t["rank"] for t in rows] == list(range(1, 11))
    scores = [t["score"] for t in rows]
    assert scores == sorted(scores, reverse=True) and scores[0] <= 100
    saved, ignored = rows[0]["id"], rows[1]["id"]
    client.put(f"/api/topics/{saved}?mark=saved")
    client.put(f"/api/topics/{ignored}?mark=ignored")
    result = shortlist(client)
    assert len(result["rows"]) == 10 and ignored not in [t["id"] for t in result["rows"]]
    assert {t["id"] for t in result["marked"]} == {saved, ignored}
    # A repeated observation belongs to the new batch even when nothing is inserted.
    next_rows = ingest(client, monkeypatch, records[:1])
    assert [t["title"] for t in next_rows] == [records[0]["title"]]
    assert jobs.runs()["rows"][0]["result"][0]["added"] == 0
    assert len(ingest(client, monkeypatch, [], "Timeout")) == 1
    assert ingest(client, monkeypatch, []) == []
    assert len(shortlist(client)["marked"]) == 2


def test_practical_filter(client):
    titles = [
        "免费VPS申请流程和到期停用",
        "如何用本地脚本批量重命名文件？",
        "安装Skill自动翻译字幕",
        "开源工具一键备份照片",
        "新用户免费 GPU 额度领取条件",
        "开发者大会发布新一代 AI 软件",
        "免费 VPS 已失效",
        "某公司宣布完成融资",
        "AI 入门教程",
        "求推荐免费 VPS",
        "云服务器额度价格更新",
    ]
    items = [sources.record("IT之家", t, f"https://example.org/{i}") for i, t in enumerate(titles)]
    items.append(
        sources.record("V2EX", "申请免费云主机", "https://example.org/old", published=db.now() - 86400 * 8)
    )
    jobs.store_items(items)
    result = shortlist(client)
    assert {t["title"] for t in result["rows"]} == set(titles[:5])
    assert {t["category"] for t in result["rows"]} == {
        "免费 VPS",
        "实战教程",
        "Skill / 插件",
        "实用软件",
        "免费资源",
    }
    assert all(len(t["plan"]) == 3 for t in result["rows"])
    assert (
        "如何停用"
        in client.post("/api/generate", json={"article": {"category": "免费 VPS"}}).json()["text"]
    )


def test_project_activity_and_duplicates(client, monkeypatch):
    def repo(name, heat):
        return sources.record(
            "GitHub",
            name,
            "https://github.com/" + name,
            "A tool to translate subtitles",
            published=db.now(),
            heat=heat,
        )

    first = repo("lab/speech", 430)
    old = dict(
        repo("team/desktop", 3200),
        published=db.now() - 200 * 86400,
        pushed=db.now(),
        excerpt="Desktop app to convert PDF to Markdown",
    )
    records = [first, repo("group/movie", 60), old]
    rows = ingest(client, monkeypatch, records)
    assert len(rows) == 2
    assert all(t["growth"] is None and not t["hot"] for t in rows)
    assert any("把文档转换为 Markdown" in t["headline"] for t in rows)
    assert any("翻译视频字幕" in t["headline"] for t in rows)
    first["heat"] += 120
    rows = ingest(client, monkeypatch, records + [first])
    assert rows[0]["hot"] and rows[0]["growth"] == 120 and rows[0]["stars"] == 550
    now = db.now()
    monkeypatch.setattr(db, "now", lambda: now + 8 * 86400)
    assert all(t["growth"] is None for t in ingest(client, monkeypatch, records))


def test_new_hot_project(client, monkeypatch):
    repo = sources.record(
        "GitHub",
        "studio/clip",
        "https://github.com/studio/clip",
        "A new cross-platform video editor",
        published=db.now(),
        heat=1500,
    )
    (row,) = ingest(client, monkeypatch, [repo])
    assert row["hot"] and row["growth"] is None
    assert row["category"] == "GitHub 项目" and "剪辑视频" in row["headline"]
    assert topics.topics()["rows"][0]["title"] == repo["title"]
