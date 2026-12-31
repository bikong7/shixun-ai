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
    assert len(rows) == 20
    assert [t["rank"] for t in rows] == list(range(1, 21))
    scores = [t["score"] for t in rows]
    assert scores == sorted(scores, reverse=True) and scores[0] <= 100
    saved, ignored = rows[0]["id"], rows[1]["id"]
    client.put(f"/api/topics/{saved}?mark=saved")
    client.put(f"/api/topics/{ignored}?mark=ignored")
    result = shortlist(client)
    assert len(result["rows"]) == 20 and ignored not in [t["id"] for t in result["rows"]]
    assert {t["id"] for t in result["marked"]} == {saved, ignored}
    # A repeated observation belongs to the new batch even when nothing is inserted.
    next_rows = ingest(client, monkeypatch, records[:1])
    assert [t["title"] for t in next_rows] == [records[0]["title"]]
    assert jobs.runs()["rows"][0]["result"][0]["added"] == 0
    assert len(ingest(client, monkeypatch, [], "Timeout")) == 1
    assert ingest(client, monkeypatch, []) == []
    assert len(shortlist(client)["marked"]) == 2


def test_shortlist_reserves_minimums_before_filling_by_score(client, monkeypatch):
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
    assert len(rows) == 20
    assert Counter(t["category"] for t in rows) == {
        "实用软件": 11,
        "AI 硬件": 2,
        "GitHub 项目": 2,
        "AI 资讯": 1,
        "免费 AI 资讯": 1,
        "免费 VPS": 1,
        "收费 VPS": 1,
        "免费资源": 1,
    }
    assert [t["score"] for t in rows] == sorted((t["score"] for t in rows), reverse=True)
    assert all(len(t["plan"]) == 3 for t in rows)


def test_shortlist_caps_and_shortages(client, monkeypatch):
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
    assert len(rows) == 15
    assert sum(t["items"][0]["source"] == "GitHub" for t in rows) == 5
    assert sum(t["category"] == "AI 资讯" for t in rows) == 5
    assert sum(t["category"] == "免费 AI 资讯" for t in rows) == 5
    paid = [
        sources.record("IT之家", f"VPS 套餐 {i} 月付 10元", f"https://example.org/vps/{i}")
        for i in range(3)
    ]
    rows = ingest(client, monkeypatch, paid)
    assert [t["category"] for t in rows] == ["收费 VPS"] * 3


def test_edit_quotas_reranks_the_same_batch_and_persists(client, monkeypatch):
    # A settings record from before quotas were configurable keeps the defaults.
    db.put("settings", {"scheduled": False})
    settings = client.get("/api/settings").json()
    cfg = settings["config"]
    assert cfg["pick_limit"] == 20 and cfg["pick_mode"] == "quota"
    assert len(cfg["quotas"]) == 6 and "实用软件" in settings["quota_groups"]
    items = [
        sources.record("IT之家", f"工具 {i} 批量转换文件", f"https://example.org/tool/{i}", heat=50000)
        for i in range(22)
    ] + [
        sources.record("IT之家", f"AI 资讯 {i} 新版本发布", f"https://example.org/news/{i}")
        for i in range(6)
    ]
    rows = ingest(client, monkeypatch, items)
    assert sum(t["category"] == "AI 资讯" for t in rows) == 1
    news = next(q for q in cfg["quotas"] if q["group"] == "AI 资讯")
    news.update(minimum=3, maximum=3)
    cfg["quotas"].append({"group": "实用软件", "minimum": 0, "maximum": 8})
    assert client.put("/api/settings", json=cfg).is_success
    assert client.get("/api/settings").json()["config"] == cfg
    assert Counter(t["category"] for t in shortlist(client)["rows"]) == {"AI 资讯": 3, "实用软件": 8}
    cfg["quotas"].pop()
    assert client.put("/api/settings", json=cfg).is_success
    assert Counter(t["category"] for t in shortlist(client)["rows"]) == {"AI 资讯": 3, "实用软件": 17}
    cfg["quotas"] = []
    assert client.put("/api/settings", json=cfg).is_success
    assert sources.config().quotas == []
    assert Counter(t["category"] for t in ingest(client, monkeypatch, items)) == {"实用软件": 20}


def test_pick_limit_reranks_current_and_future_batches(client, monkeypatch):
    items = [
        sources.record("IT之家", f"AI 芯片 {i} 发布", f"https://example.org/chip/{i}") for i in range(26)
    ]
    assert len(ingest(client, monkeypatch, items)) == 20
    cfg = client.get("/api/settings").json()["config"]
    for limit in (12, 25):
        cfg["pick_limit"] = limit
        assert client.put("/api/settings", json=cfg).is_success
        assert client.get("/api/settings").json()["config"]["pick_limit"] == limit
        assert [t["rank"] for t in shortlist(client)["rows"]] == list(range(1, limit + 1))
        assert len(ingest(client, monkeypatch, items)) == limit
    cfg.update(pick_limit=1, quotas=[])
    assert client.put("/api/settings", json=cfg).is_success
    assert len(shortlist(client)["rows"]) == 1


def test_heat_mode_selects_from_whole_batch_and_keeps_quotas(client, monkeypatch):
    items = [
        sources.record("IT之家", "AI 资讯 1 发布", "https://example.org/1", heat=1000),
        sources.record("IT之家", "AI 资讯 2 发布", "https://example.org/2", heat=100),
        sources.record("IT之家", "免费 VPS 申请流程", "https://example.org/3", heat=10),
    ]
    cfg = client.get("/api/settings").json()["config"]
    cfg["pick_limit"] = 2
    cfg["quotas"] = [
        {"group": "VPS", "minimum": 1, "maximum": None},
        {"group": "AI 资讯", "minimum": 0, "maximum": 1},
    ]
    assert client.put("/api/settings", json=cfg).is_success
    original = ingest(client, monkeypatch, items)
    assert {t["category"] for t in original} == {"免费 VPS", "AI 资讯"}
    assert client.put("/api/settings", json=dict(cfg, pick_mode="heat")).is_success
    hot = shortlist(client)["rows"]
    assert [t["detail"]["热度"] for t in hot] == [15, 10]
    assert [t["category"] for t in hot] == ["AI 资讯", "AI 资讯"]
    assert [t["id"] for t in ingest(client, monkeypatch, items)] == [t["id"] for t in hot]
    saved = client.get("/api/settings").json()["config"]
    assert saved["pick_mode"] == "heat" and saved["quotas"] == cfg["quotas"]
    saved["pick_mode"] = "quota"
    assert client.put("/api/settings", json=saved).is_success
    assert [t["id"] for t in shortlist(client)["rows"]] == [t["id"] for t in original]


def test_invalid_quotas_do_not_replace_saved_rules(client):
    cfg = client.get("/api/settings").json()["config"]
    assert client.put("/api/settings", json=dict(cfg, pick_mode="other")).status_code == 422
    for limit in (0, -1, 1.5, True, "12", 8):
        assert client.put("/api/settings", json=dict(cfg, pick_limit=limit)).status_code == 422
    assert client.put("/api/settings", json={"pick_limit": 8}).status_code == 422
    rule = {"group": "GitHub", "minimum": 2, "maximum": 5}
    for invalid in (
        [rule, rule],
        [dict(rule, group="未知分类")],
        [dict(rule, minimum=-1)],
        [dict(rule, maximum=21)],
        [dict(rule, minimum=2.5)],
        [dict(rule, maximum=1)],
        [rule, {"group": "VPS", "minimum": 19, "maximum": 20}],
    ):
        assert client.put("/api/settings", json=dict(cfg, quotas=invalid)).status_code == 422
    assert client.get("/api/settings").json()["config"] == cfg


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
