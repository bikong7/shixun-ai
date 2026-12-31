from collections import Counter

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
        for i in range(1, 25)
    ]
    rows = ingest(client, monkeypatch, records)
    assert len(rows) == 24
    assert [t["rank"] for t in rows] == list(range(1, 25))
    scores = [t["score"] for t in rows]
    assert scores == sorted(scores, reverse=True) and scores[0] <= 100
    saved, ignored = rows[0]["id"], rows[1]["id"]
    client.put(f"/api/topics/{saved}?mark=saved")
    client.put(f"/api/topics/{ignored}?mark=ignored")
    result = shortlist(client)
    assert len(result["rows"]) == 23 and ignored not in [t["id"] for t in result["rows"]]
    assert {t["id"] for t in result["marked"]} == {saved, ignored}
    # A repeated observation belongs to the new batch even when nothing is inserted.
    next_rows = ingest(client, monkeypatch, records[:1])
    assert [t["title"] for t in next_rows] == [records[0]["title"]]
    assert jobs.runs()["rows"][0]["result"][0]["added"] == 0
    assert len(ingest(client, monkeypatch, [], "Timeout")) == 1
    assert ingest(client, monkeypatch, []) == []
    assert len(shortlist(client)["marked"]) == 2


def test_shortlist_keeps_all_eligible_topics_by_score(client, monkeypatch):
    records = [
        sources.record("IT之家", f"实用工具 {i} 批量转换图片", f"https://example.org/tool/{i}", heat=50000)
        for i in range(22)
    ]
    records.extend(
        sources.record("GitHub", f"lab/tool{i}", f"https://github.com/lab/tool{i}", "CLI to organize files")
        for i in range(3)
    )
    titles = [
        "新一代 AI 大模型发布",
        "免费 AI 接口额度领取指南",
        "免费 VPS 申请流程",
        "年付 100 元 VPS 服务器套餐",
        "免费领取设计素材包",
        "端侧 AI 芯片性能实测",
        "新一代 AI 眼镜发布",
    ]
    records.extend(
        sources.record("IT之家", t, f"https://example.org/news/{i}") for i, t in enumerate(titles)
    )
    rows = ingest(client, monkeypatch, records)
    assert len(rows) == 32
    assert Counter(t["category"] for t in rows) == {
        "实用软件": 22,
        "AI 硬件": 2,
        "GitHub 项目": 3,
        "AI 资讯": 1,
        "免费 AI 资讯": 1,
        "免费 VPS": 1,
        "收费 VPS": 1,
        "免费资源": 1,
    }
    assert [t["score"] for t in rows] == sorted((t["score"] for t in rows), reverse=True)
    assert all(len(t["plan"]) == 3 for t in rows)


def test_shortlist_has_no_category_caps(client, monkeypatch):
    records = []
    for i in range(8):
        name = "Skill" if i % 2 else "CLI"
        records.extend(
            [
                sources.record(
                    "GitHub",
                    f"lab/repo{i}",
                    f"https://github.com/lab/repo{i}",
                    f"{name} to organize files",
                    heat=1000 + i,
                ),
                sources.record(
                    "IT之家", f"AI 资讯 {i} 新版本发布", f"https://example.org/news/{i}", heat=i
                ),
                sources.record(
                    "IT之家", f"免费 AI 模型 {i} 开放试用", f"https://example.org/free/{i}", heat=i
                ),
            ]
        )
    rows = ingest(client, monkeypatch, records)
    assert len(rows) == 24
    assert sum(t["items"][0]["source"] == "GitHub" for t in rows) == 8
    assert sum(t["category"] == "AI 资讯" for t in rows) == 8
    assert sum(t["category"] == "免费 AI 资讯" for t in rows) == 8
    paid = [
        sources.record("IT之家", f"VPS 套餐 {i} 月付 10元", f"https://example.org/vps/{i}")
        for i in range(3)
    ]
    rows = ingest(client, monkeypatch, paid)
    assert [t["category"] for t in rows] == ["收费 VPS"] * 3


def test_legacy_limits_ignored_and_heat_order_preserved(client, monkeypatch):
    db.put(
        "settings",
        {
            "pick_mode": "quota",
            "pick_limit": 1,
            "quotas": [{"group": "AI 资讯", "minimum": 0, "maximum": 0}],
            "scheduled": False,
        },
    )
    cfg = client.get("/api/settings").json()["config"]
    assert "pick_limit" not in cfg and "quotas" not in cfg
    assert cfg["pick_mode"] == "score" and not cfg["scheduled"]
    items = [
        sources.record("IT之家", f"AI 资讯 {i} 发布", f"https://example.org/{i}", heat=10**i)
        for i in range(1, 4)
    ]
    assert len(ingest(client, monkeypatch, items)) == 3
    assert client.put("/api/settings", json=dict(cfg, pick_mode="heat")).is_success
    assert [t["detail"]["热度"] for t in shortlist(client)["rows"]] == [15, 10, 5]
    assert client.put("/api/settings", json=dict(cfg, pick_mode="other")).status_code == 422
    assert sources.config().pick_mode == "heat"


def test_complete_batch_includes_non_recommended_and_groups_sources(client, monkeypatch):
    records = [
        sources.record("V2EX", "社区讨论", "https://example.org/same"),
        sources.record("IT之家", "另一条来源", "https://example.org/same"),
        sources.record("IT之家", "AI 芯片上市", "https://example.org/chip"),
    ]
    ingest(client, monkeypatch, records)
    result = shortlist(client)
    assert len(result["rows"]) == 1
    [other] = result["remaining"]
    assert len(other["items"]) == 2 and "score" in other
    assert {x["source"] for x in other["items"]} == {"IT之家", "V2EX"}
    assert not ingest(client, monkeypatch, records[:1])
    assert [r["id"] for r in shortlist(client)["remaining"]] == [other["id"]]
    assert shortlist(client)["total"] == 3


def test_hardware_is_separate_from_news_and_free_offers(client, monkeypatch):
    titles = ["AI 硬件新品发布", "英伟达发布大模型推理加速卡", "人形机器人搭载全新 NPU", "端侧 AI PC 上市"]
    records = [sources.record("IT之家", t, f"https://example.org/device/{i}") for i, t in enumerate(titles)]
    records.append(sources.record("IT之家", "免费 AI 推理额度已过期", "https://example.org/old"))
    rows = ingest(client, monkeypatch, records)
    assert [t["category"] for t in rows] == ["AI 硬件"] * 4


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
        "赠送免费学习机？原是骗取课程费",
        "汽车厂商宣布车载软件终身免费",
    ]
    items = [sources.record("IT之家", t, f"https://example.org/{i}") for i, t in enumerate(titles)]
    items.append(
        sources.record("V2EX", "申请免费云主机", "https://example.org/old", published=db.now() - 86400 * 8)
    )
    jobs.store_items(items)
    result = shortlist(client)
    assert {t["title"] for t in result["rows"]} == set(titles[:5])
    assert len(result["remaining"]) + len(result["rows"]) == len(items)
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
    assert len(rows) == 3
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
