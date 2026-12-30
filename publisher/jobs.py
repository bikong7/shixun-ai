import json
import threading

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import APIRouter, BackgroundTasks, HTTPException

from . import db, sources, topics

router = APIRouter(prefix="/api")
busy = threading.Lock()


def store_items(items, batch=None):
    inserted = 0
    with db.db() as c:
        for x in items:
            row = c.execute(
                "SELECT topic FROM items WHERE source=? AND url=?", (x["source"], x["url"])
            ).fetchone()
            if row:
                if batch is not None:
                    batch.add(row["topic"])
                c.execute(
                    "UPDATE items SET heat=:heat,excerpt=:excerpt WHERE source=:source AND url=:url", x
                )
                continue
            related = topics.group(c, x)
            if related:
                topic = related[0]
                c.execute("UPDATE topics SET newest=max(newest,?) WHERE id=?", (x["published"], topic))
            else:
                topic = c.execute(
                    "INSERT INTO topics(title,category,created,newest) VALUES(?,?,?,?)",
                    (x["title"], "AI 资讯", db.now(), x["published"]),
                ).lastrowid
            c.execute(
                """INSERT INTO items(topic,source,url,title,excerpt,published,heat,first_heat,seen)
                         VALUES(:topic,:source,:url,:title,:excerpt,:published,:heat,:heat,:seen)""",
                dict(x, topic=topic, seen=db.now()),
            )
            if batch is not None:
                batch.add(topic)
            inserted += 1
    return inserted


def finish_batch(batch, repos):
    """Publish the completed selection and comparable star counts together."""
    now = db.now()
    history = {
        url: entry for url, entry in db.get("github_activity", {}).items() if now - entry["at"] <= 7 * 86400
    }
    for url, repo in repos.items():
        previous = history.get(url)
        history[url] = {
            "at": now,
            "stars": repo["heat"],
            "pushed": repo.get("pushed", 0),
            "change": repo["heat"] - previous["stars"] if previous else None,
            "since": previous["at"] if previous else None,
        }
    with db.db() as c:
        c.executemany(
            "INSERT OR REPLACE INTO kv VALUES(?,?)",
            [("last_batch", db.dump(sorted(batch))), ("github_activity", db.dump(history))],
        )


def run():
    result = []
    batch = set()
    repos = {}
    try:
        with db.db() as c:
            num = c.execute("INSERT INTO runs(started) VALUES(?)", (db.now(),)).lastrowid
        try:
            for name, k, items, error in sources.batch(sources.config()):
                added = store_items(items, batch)
                if name == "GitHub":
                    repos.update((item["url"], item) for item in items)
                result.append(
                    {"source": name, "keyword": k, "added": added, "count": len(items), "error": error}
                )
                with db.db() as c:
                    c.execute("UPDATE runs SET result=? WHERE id=?", (db.dump(result), num))
            if any(not entry["error"] for entry in result):
                finish_batch(batch, repos)
        except Exception as exc:  # noqa: BLE001 - finish the run even if a source fails unexpectedly
            result.append({"source": "采集服务", "error": type(exc).__name__})
        finally:
            with db.db() as c:
                c.execute(
                    "UPDATE runs SET finished=?,result=? WHERE id=?", (db.now(), db.dump(result), num)
                )
    finally:
        busy.release()


@router.post("/collect")
def collect(tasks: BackgroundTasks):
    if not sources.config().enabled:
        raise HTTPException(400, "请先启用信息源")
    if not busy.acquire(blocking=False):
        raise HTTPException(409, "已有采集任务在运行")
    tasks.add_task(run)
    return {"running": True}


@router.get("/runs")
def runs():
    with db.db() as c:
        rows = c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 15")
        return {
            "running": busy.locked(),
            "rows": [dict(dict(r), result=json.loads(r["result"])) for r in rows],
        }


@router.get("/settings")
def settings():
    return {"config": sources.config(), "feeds": sources.FEEDS, "social": list(sources.SOCIAL)}


@router.put("/settings")
def save(settings: sources.Settings):
    settings.enabled = list(
        dict.fromkeys(k for k in settings.enabled if k in sources.FEEDS or k in settings.extra)
    )
    db.put("settings", settings.model_dump())
    return settings


def tick():
    cfg = sources.config()
    if not cfg.scheduled or not cfg.enabled:
        return
    with db.db() as c:
        last = c.execute("SELECT max(started) FROM runs").fetchone()[0] or 0
    if db.now() - last >= cfg.hours * 3600 and busy.acquire(blocking=False):
        run()


def start():
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(tick, "interval", seconds=60, coalesce=True, max_instances=1)
    scheduler.add_job(topics.monitor, "interval", minutes=15, coalesce=True, max_instances=1)
    scheduler.start()
    return scheduler
