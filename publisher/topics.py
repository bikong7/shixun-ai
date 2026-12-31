import hashlib
import json
import math
import re
import threading
from typing import Literal

from bs4 import BeautifulSoup
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from rapidfuzz import fuzz, process

from . import db, picks, sources

router = APIRouter(prefix="/api")


def key(s):
    return re.sub(r"[\W_]+", "", s.casefold().split(" - ")[0])


def group(c, x):
    row = c.execute(
        "SELECT topic FROM items WHERE url=? OR title=? LIMIT 1", (x["url"], x["title"])
    ).fetchone()
    if row:
        return row
    title = key(x["title"])
    if len(title) < 12:
        return None
    choices = {
        r["id"]: key(r["title"])
        for r in c.execute(
            "SELECT id,title FROM topics WHERE abs(newest-?)<259200 ORDER BY id DESC LIMIT 1200",
            (x["published"],),
        )
    }
    close = process.extractOne(title, choices, scorer=fuzz.ratio, score_cutoff=87)
    if close and re.findall(r"\d+", title) == re.findall(r"\d+", close[0]):
        return (close[2],)


def category(x):
    name = x["title"]
    if sources.FREE.search(name):
        return (
            "限时福利" if re.search("试用|限时|trial|限免|领取|活动", name, re.IGNORECASE) else "免费资源"
        )
    if x["source"] == "GitHub" or re.search("开源|open.source|github", name, re.IGNORECASE):
        return "开源项目"
    if re.search("教程|部署|how to|指南|实践|搭建|实战|tutorial|入门", name, re.IGNORECASE):
        return "实战教程"
    if re.search("工具|助手|插件|应用|agent|tool|编程|CLI", name, re.IGNORECASE):
        return "AI 工具"
    return "AI 资讯"


def rate(items, cat):
    n = len({i["source"] for i in items})
    age = (db.now() - max(x["published"] for x in items)) / 3600
    popularity = 0
    for x in items:
        scale = {"GitHub": 2000, "V2EX": 120}.get(x["source"], 250)
        daily = (x["heat"] - x["first_heat"]) * 86400 / max(db.now() - x["seen"], 3600)
        popularity = max(
            popularity,
            round(17 * math.log1p(x["heat"]) / math.log1p(scale)) + min(4, max(0, int(daily / 10))),
        )
    official = any(x["source"] in sources.OFFICIAL for x in items)
    practical = {"实战教程": 25, "开源项目": 20, "免费资源": 22, "限时福利": 20, "AI 工具": 20}.get(cat, 13)
    return {
        "讨论": min(25, 4 + popularity + 6 * (n - 1)),
        "实用": practical,
        "免费线索": 15
        if cat in ("免费资源", "限时福利")
        else (7 if any(sources.FREE.search(x["excerpt"]) for x in items) else 0),
        "时效": max(0, 15 - int(max(age, 0) / 12)),
        "稀缺": max(1, 11 - n * 2),
        "来源": 10 if official else min(9, 4 + 2 * (n - 1)),
    }


@router.get("/topics")
def topics(shortlist: bool = False):
    with db.db() as c:
        batch = None
        activity = {}
        if shortlist:
            state = {
                k: json.loads(v)
                for k, v in c.execute(
                    "SELECT key,value FROM kv WHERE key IN ('last_batch','github_activity')"
                )
            }
            batch = state.get("last_batch")
            activity = state.get("github_activity", {})
        # The latest batch can include older repositories and previously marked topics.
        where = (
            "WHERE mark != '' OR id IN (SELECT value FROM json_each(?))"
            if batch is not None
            else "ORDER BY mark='saved' DESC,newest DESC"
        )
        params = (db.dump(batch),) if batch is not None else ()
        groups = {
            r["id"]: dict(dict(r), items=[]) for r in c.execute("SELECT * FROM topics " + where, params)
        }
        for row in c.execute(
            "SELECT * FROM items WHERE topic IN (SELECT id FROM topics "
            + where
            + ") ORDER BY published DESC",
            params,
        ):
            groups[row["topic"]]["items"].append(dict(row))
        total = c.execute("SELECT count(*) FROM items").fetchone()[0]
    groups = {
        i: t
        for i, t in groups.items()
        if t["items"] and (t["mark"] or not sources.NOISE.search(t["title"]))
    }
    current = set(batch) if batch is not None else None
    if shortlist:
        ids = picks.select(groups.values(), current, activity)
    remaining = []
    for t in groups.values():
        if "rank" in t:
            continue
        cat = category(next((i for i in t["items"] if i["title"] == t["title"]), t["items"][0]))
        detail = rate(t["items"], cat)
        t.update(category=cat, score=sum(detail.values()), detail=detail)
        if shortlist and t["mark"] != "ignored" and (current is None or t["id"] in current):
            remaining.append(t)
    if shortlist:
        return {
            "total": total,
            "rows": [groups[i] for i in ids],
            "remaining": remaining,
            "marked": [t for t in groups.values() if t["mark"]],
        }
    return {
        "total": total,
        "rows": sorted(groups.values(), key=lambda t: (t["score"], t["newest"]), reverse=True),
    }


@router.put("/topics/{num}")
def mark(num: int, mark: Literal["saved", "ignored", ""]):
    with db.db() as c:
        c.execute("UPDATE topics SET mark=? WHERE id=?", (mark, num))
    return {"ok": True}


class Resource(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: str = Field(max_length=2000)
    kind: str = "待确认"
    card: str = "待确认"
    end: str = ""
    note: str = Field("", max_length=2000)
    verified: bool = False


@router.get("/resources")
def resources():
    with db.db() as c:
        return [
            dict(dict(r), history=json.loads(r["history"]), **json.loads(r["info"]))
            for r in c.execute("SELECT * FROM resources ORDER BY updated DESC")
        ]


@router.post("/resources")
def save_resource(resource: Resource):
    url = sources.clean_url(resource.url)
    if not url.startswith("https://"):
        raise HTTPException(400, "请输入官方 HTTPS 详情页")
    with db.db() as c:
        prev = c.execute("SELECT * FROM resources WHERE url=?", (url,)).fetchone()
        data = resource.model_dump(exclude={"name", "url"})
        history = json.loads(prev["history"]) if prev else []
        if prev:
            history.insert(0, {"at": db.now(), "note": "编辑前记录", "info": json.loads(prev["info"])})
        c.execute(
            """INSERT INTO resources(name,url,info,updated,history) VALUES(?,?,?,?,?)
          ON CONFLICT(url) DO UPDATE SET name=excluded.name,info=excluded.info,
          updated=excluded.updated,history=excluded.history""",
            (resource.name, url, db.dump(data), db.now(), db.dump(history[:30])),
        )
    return {"ok": True}


@router.delete("/resources/{num}")
def remove(num: int):
    with db.db() as c:
        c.execute("DELETE FROM resources WHERE id=?", (num,))
    return {"ok": True}


def extract(url):
    page = BeautifulSoup(sources.download(url), "html.parser")
    for tag in page.select("nav,script,style,footer,header,aside,noscript"):
        tag.decompose()
    content = " ".join((page.select_one("article,main") or page).stripped_strings)
    if len(content) < 60:
        raise ValueError("内容不足")
    return content[:50000]


@router.post("/resources/{num}/check")
def check(num: int):
    with db.db() as c:
        r = c.execute("SELECT * FROM resources WHERE id=?", (num,)).fetchone()
    if not r:
        raise HTTPException(404, "资源不存在")
    fp = r["fingerprint"]
    try:
        new = hashlib.sha256(extract(r["url"]).encode()).hexdigest()
        changed = bool(fp and new != fp)
        status = "页面有变化，请复核" if changed else ("已建立基准" if not fp else "页面未变")
        fp = new
    except Exception:  # noqa: BLE001 - keep the previous fingerprint on any fetch or parsing failure
        changed = False
        status = "读取失败，请人工检查"
    with db.db() as c:
        current = c.execute("SELECT history,info FROM resources WHERE id=?", (num,)).fetchone()
        if current:
            info = json.loads(current["info"])
            if changed:
                info["verified"] = False
            log = [{"at": db.now(), "note": status}] + json.loads(current["history"])
            c.execute(
                "UPDATE resources SET fingerprint=?,checked=?,status=?,history=?,info=? WHERE id=?",
                (fp, db.now(), status, db.dump(log[:30]), db.dump(info), num),
            )
    return {"status": status}


resource_lock = threading.Lock()


def monitor():
    if not sources.config().scheduled or not resource_lock.acquire(blocking=False):
        return
    try:
        for r in resources():
            if db.now() - r["checked"] > 86400:
                try:
                    check(r["id"])
                except HTTPException:
                    pass
    finally:
        resource_lock.release()
