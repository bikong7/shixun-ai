import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("PUBLISHER_DATA", ROOT / "data")).resolve()


def now():
    return int(time.time())


def dump(value):
    return json.dumps(value, ensure_ascii=False)


@contextmanager
def db():
    conn = sqlite3.connect(DATA / "publisher.db", timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "images").mkdir(exist_ok=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS runs(
            id INTEGER PRIMARY KEY, started INTEGER, finished INTEGER, result TEXT DEFAULT '[]');
        CREATE TABLE IF NOT EXISTS topics(
            id INTEGER PRIMARY KEY, title TEXT, category TEXT, mark TEXT DEFAULT '',
            created INTEGER, newest INTEGER, checked INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS items(
            id INTEGER PRIMARY KEY, topic INTEGER REFERENCES topics(id), source TEXT,
            url TEXT, title TEXT, excerpt TEXT, published INTEGER, heat INTEGER,
            first_heat INTEGER, seen INTEGER, UNIQUE(source,url));
        CREATE INDEX IF NOT EXISTS item_topic ON items(topic);
        CREATE INDEX IF NOT EXISTS item_url ON items(url);
        CREATE TABLE IF NOT EXISTS resources(
            id INTEGER PRIMARY KEY, url TEXT UNIQUE, name TEXT, info TEXT DEFAULT '{}',
            updated INTEGER, checked INTEGER DEFAULT 0, fingerprint TEXT DEFAULT '',
            status TEXT DEFAULT '尚未检查', history TEXT DEFAULT '[]');
        CREATE TABLE IF NOT EXISTS articles(
            id INTEGER PRIMARY KEY, created INTEGER, updated INTEGER, version INTEGER, body TEXT);
        CREATE TABLE IF NOT EXISTS versions(
            article INTEGER REFERENCES articles(id), version INTEGER, updated INTEGER,
            body TEXT, PRIMARY KEY(article,version));
        CREATE TABLE IF NOT EXISTS syncs(
            article INTEGER REFERENCES articles(id), account TEXT, media TEXT DEFAULT '',
            version INTEGER DEFAULT 0, status TEXT, updated INTEGER, PRIMARY KEY(article,account));
        CREATE TABLE IF NOT EXISTS metrics(
            article INTEGER REFERENCES articles(id), account TEXT, reads INTEGER, likes INTEGER,
            shares INTEGER, saves INTEGER, updated INTEGER, PRIMARY KEY(article,account));
        """)
        c.execute(
            "UPDATE runs SET finished=?,result=? WHERE finished IS NULL",
            (now(), dump([{"source": "系统", "error": "上次采集意外中断"}])),
        )
        c.execute("UPDATE syncs SET status='unknown' WHERE status='sending'")


def get(key, default=None):
    with db() as c:
        row = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default


def put(key, value):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (key, dump(value)))
