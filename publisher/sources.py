"""Public feeds, search and bounded downloads. No login cookies or scripts."""

import calendar
import ipaddress
import re
import socket
from collections import Counter
from concurrent import futures
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import feedparser
import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field, field_validator

from . import db

SOURCE_LIMIT = 10
HEAT_METRICS = {"GitHub": "星标数", "Hacker News": "积分 + 评论数 × 2", "V2EX": "回复数"}

SOCIAL = {
    "微信公众号": ("mp.weixin.qq.com",),
    "小红书": ("www.xiaohongshu.com", "xiaohongshu.com", "xhslink.com"),
    "抖音": ("www.douyin.com", "douyin.com", "m.douyin.com", "v.douyin.com"),
}
FEEDS = {
    "IT之家": "https://www.ithome.com/rss/",
    "V2EX": "https://www.v2ex.com/api/topics/hot.json",
    "InfoQ": "https://www.infoq.cn/feed",
    "GitHub": "https://api.github.com/search/repositories",
    "Hacker News": "https://hn.algolia.com/api/v1/search",
    "Hugging Face": "https://huggingface.co/blog/feed.xml",
    "OpenAI": "https://openai.com/news/rss.xml",
    "Google AI": "https://blog.google/innovation-and-ai/technology/ai/rss/",
    "Google 资讯": "https://news.google.com/rss/search",
    **{name: f"https://{hosts[0]}/" for name, hosts in SOCIAL.items()},
}
OFFICIAL = {"Hugging Face", "OpenAI", "Google AI"}
FAKE_IP_RANGE = ipaddress.ip_network("198.18.0.0/15")
AI_TOPIC = re.compile(
    r"(?<![a-z])(?:ai|agents?|llms?|rag|mcp|gpt|chatgpt|claude|gemini|deepseek|codex|qwen|copilot|openai|cursor|inference|transformers?|anthropic)(?![a-z])|人工智能|智能体|大模型|多模态|推理模型|文生|开源模型|机器学习|深度学习|豆包|通义|元宝|智谱|千问|硅基流动",
    re.IGNORECASE,
)
AI = re.compile(
    AI_TOPIC.pattern
    + r"|(?<![a-z])(?:gpus?|npu|tpu|api|nvidia|cuda|tokens?|jetson)(?![a-z])|云服务器|算力|人形机器人|智能眼镜|英伟达",
    re.IGNORECASE,
)
FREE = re.compile(
    r"免费|限免|试用|赠送|福利|代金券|额度|(?<![a-z-])free\b(?!\s+(your|the|my|our)\b)|trial\b|credits?\b",
    re.IGNORECASE,
)
NOISE = re.compile(r"英超直播|体育直播|在线赌场|博彩|无插件观看|(?:ai|llm)-free\b", re.IGNORECASE)
RESOURCE = re.compile(
    r"API|接口|额度|算力|云存储|GPU|网盘|云盘|课程|素材|模板|电子书|字体|资源包|数据库|域名|数据集|免费(?:软件|工具|资源)|应用限免|工具包|credits?|storage|courses?",
    re.IGNORECASE,
)
VPS_QUERY = "VPS OR 云服务器 OR 轻量应用服务器"


def clean_url(url):
    try:
        parts = urlsplit(url.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or "\\" in url:
            return ""
        query = urlencode(
            [
                (k, v)
                for k, v in parse_qsl(parts.query, keep_blank_values=True)
                if not k.startswith("utm_") and k not in ("fbclid", "gclid")
            ]
        )
        return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", query, ""))
    except ValueError:
        return ""


PRACTICAL = re.compile(
    r"(?<![a-z])vps(?![a-z])|云主机|免费服务器|云服务器|云电脑|(?<![a-z])skills?(?![a-z])|技能包|浏览器插件|实战教程|一键部署|开源工具|开源软件|开源项目|效率工具|免费软件|how to |show hn:",
    re.IGNORECASE,
)


class Settings(BaseModel):
    feed_version: int = 2
    social_feeds: dict[str, str] = Field(default_factory=dict, max_length=3)
    enabled: list[str] = list(FEEDS)
    extra: dict[str, str] = Field(default_factory=dict, max_length=20)
    keywords: list[str] = Field(
        default=[
            "免费 VPS 申请",
            VPS_QUERY,
            '"免费课程" OR "免费素材" OR "免费软件" OR "免费工具"',
            "AI 芯片 OR AI 眼镜 OR AI 硬件",
            "开源软件 教程",
            "AI Skill 安装",
            "自动化 实战教程",
            "免费 AI 接口",
        ],
        max_length=12,
    )
    scheduled: bool = True
    pick_mode: Literal["score", "heat"] = "score"
    style: str = Field("", max_length=1600)
    footer: str = Field("", max_length=300)
    author: str = Field("", max_length=16)

    @field_validator("pick_mode", mode="before")
    @classmethod
    def migrate_pick_mode(cls, value):
        return "score" if value == "quota" else value

    @field_validator("social_feeds")
    @classmethod
    def social_urls(cls, feeds):
        result = {}
        for name, value in feeds.items():
            if not value.strip():
                continue
            url = clean_url(value)
            if name not in SOCIAL or not url.startswith("https://") or len(url) > 2048:
                raise ValueError("请输入公开的 HTTPS 订阅地址")
            result[name] = url
        return result

    @field_validator("extra")
    @classmethod
    def urls(cls, v):
        if any(
            k in FEEDS or not k.strip() or len(k) > 32 or not clean_url(u).startswith("https://")
            for k, u in v.items()
        ):
            raise ValueError("请为新增来源设置独立名称和 HTTPS 地址")
        return v

    @field_validator("keywords")
    @classmethod
    def words(cls, v):
        return list(dict.fromkeys(x.strip()[:80] for x in v if x.strip()))


def config():
    values = db.get("settings", {})
    if "feed_version" not in values:
        enabled = values.get("enabled", [])
        extra = values.get("extra", {})
        for name in SOCIAL:
            if name in extra:
                alias = name + "（自定义）"
                while alias in extra:
                    alias += "·"
                extra[alias] = extra.pop(name)
                enabled[:] = [alias if n == name else n for n in enabled]
        if set(FEEDS).difference(SOCIAL).issubset(enabled):
            enabled.extend(name for name in SOCIAL if name not in enabled)
    return Settings.model_validate(values)


def download(url, *, source=None):
    """Allow proxy Fake-IP only on the first request to an exact built-in feed endpoint."""
    builtin = FEEDS.get(source) == url.partition("?")[0]
    with httpx.Client(timeout=12, trust_env=builtin, headers={"User-Agent": "ShixunReader/1.0"}) as client:
        for hop in range(5):
            u = httpx.URL(url)
            if u.scheme != "https" or u.port not in (None, 443) or u.userinfo:
                raise ValueError("仅可读取公开 HTTPS 页面")
            addresses = socket.getaddrinfo(u.host, 443, type=socket.SOCK_STREAM)
            ips = [ipaddress.ip_address(a[4][0]) for a in addresses]
            trusted = builtin and hop == 0
            if not ips or not all(ip.is_global or (trusted and ip in FAKE_IP_RANGE) for ip in ips):
                raise ValueError("仅可读取公网地址")
            ip = next((i for i in ips if i.version == 4), ips[0])
            with client.stream(
                "GET",
                u if trusted else u.copy_with(host=str(ip)),
                headers={"Host": u.host},
                extensions={"sni_hostname": u.host},
            ) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                buf = bytearray()
                for chunk in r.iter_bytes(65536):
                    buf.extend(chunk)
                    if len(buf) > 5_000_000:
                        raise ValueError("页面大于 5 MB")
                return bytes(buf)
    raise ValueError("跳转次数过多")


def plain(html):
    return " ".join(BeautifulSoup(html or "", "html.parser").stripped_strings).strip()


def record(source, title, url, excerpt="", published=0, heat=0):
    return {
        "source": source,
        "title": " ".join((title or "").split())[:240],
        "url": clean_url(url or ""),
        "excerpt": plain(excerpt)[:480],
        "published": min(db.now(), int(published or 0)),
        "heat": max(0, int(heat or 0)),
    }


def feed_heat(entry):
    """Read numeric feed extensions only. RSS comments can also be a discussion URL."""

    def count(value):
        value = str(value).strip()
        return int(value) if re.fullmatch(r"[0-9]{1,15}", value) else 0

    comments = count(entry.get("slash_comments")) or count(entry.get("comments"))
    interactions = count(entry.get("likes")) + comments + count(entry.get("shares"))
    media = entry.get("media_statistics")
    views = count(entry.get("views")) or (count(media.get("views")) if isinstance(media, dict) else 0)
    return count(entry.get("heat")) or interactions or views


def read_social(source, url, keyword):
    """Use public, domain-restricted index results or a user-supplied feed."""
    hosts = SOCIAL[source]
    indexed = url == FEEDS[source]
    if indexed:
        query = f"site:{hosts[0]} {keyword} when:28d"
        url = (
            FEEDS["Google 资讯"]
            + "?"
            + urlencode({"q": query, "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans"})
        )
    feed = feedparser.parse(download(url, source="Google 资讯" if indexed else None))
    if not feed.version:
        raise ValueError("无法读取公开索引或订阅，请检查网络和订阅地址")
    for entry in feed.entries[:60]:
        link = clean_url(entry.get("link", ""))
        target = urlsplit(link)
        if target.scheme != "https":
            continue
        if target.hostname in hosts:
            if target.path in ("", "/"):
                continue
        elif indexed and target.hostname == "news.google.com" and target.path.startswith("/rss/articles/"):
            publisher = clean_url(entry.get("source", {}).get("href", ""))
            if urlsplit(publisher).hostname not in hosts:
                continue
        else:
            continue
        dt = entry.get("published_parsed") or entry.get("updated_parsed")
        timestamp = calendar.timegm(dt) if dt else 0
        if (indexed and not timestamp) or (timestamp and db.now() - timestamp > 28 * 86400):
            continue
        title = entry.get("title", "")
        if indexed and entry.get("source", {}).get("title"):
            title = title.removesuffix(" - " + entry.source.title)
        yield record(source, title, link, entry.get("summary", ""), timestamp, feed_heat(entry))


def read(source, url, keyword=""):
    import json

    if source in SOCIAL:
        yield from read_social(source, url, keyword)
        return
    params = {}
    if source == "GitHub":
        since = (datetime.now(UTC) - timedelta(days=28)).date()
        query = {
            "热门新项目": f"created:>={since} stars:>=100 fork:false archived:false",
            "实用软件": f"topic:desktop-app pushed:>={since} stars:>=100 archived:false",
            "Agent Skills": f"topic:agent-skills pushed:>={since} stars:>=30 archived:false",
            "自动化": f"topic:automation created:>={since} stars:>=20 archived:false",
        }
        params = {"q": query.get(keyword, f"topic:llm created:>={since}"), "sort": "stars", "per_page": 30}
    if source == "Hacker News":
        params = {
            "query": keyword or "AI",
            "tags": "story",
            "numericFilters": f"created_at_i>{db.now() - 7 * 86400}",
            "hitsPerPage": 100,
        }
    if source == "Google 资讯":
        days = 28 if keyword == VPS_QUERY else 7
        params = {"q": f"{keyword or 'AI'} when:{days}d", "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans"}
    raw = download(url + ("?" + urlencode(params) if params else ""), source=source)
    if source == "GitHub":
        for x in json.loads(raw)["items"]:
            repo = record(
                source,
                x["full_name"],
                x["html_url"],
                x["description"],
                datetime.fromisoformat(x["created_at"]).timestamp(),
                x["stargazers_count"],
            )
            if x.get("pushed_at"):
                repo["pushed"] = int(datetime.fromisoformat(x["pushed_at"]).timestamp())
            yield repo
    elif source == "Hacker News":
        for x in json.loads(raw)["hits"]:
            yield record(
                source,
                x["title"],
                x.get("url") or "https://news.ycombinator.com/item?id=" + x["objectID"],
                x.get("story_text"),
                x["created_at_i"],
                (x.get("points") or 0) + 2 * (x.get("num_comments") or 0),
            )
    elif source == "V2EX":
        for x in json.loads(raw):
            yield record(source, x["title"], x["url"], x.get("content"), x["created"], x.get("replies"))
    else:
        feed = feedparser.parse(raw)
        if not feed.version and not feed.entries:
            raise ValueError("未识别到 RSS 或 Atom")
        for x in feed.entries[:60]:
            dt = x.get("published_parsed") or x.get("updated_parsed")
            yield record(
                source,
                x.get("title"),
                urljoin(url, x.get("link", "")),
                x.get("summary"),
                calendar.timegm(dt) if dt else 0,
                feed_heat(x),
            )


def collect_source(name, url, keywords):
    try:
        found = []
        for x in read(name, url, keywords):
            material = x["title"] + " " + x["excerpt"][:150]
            if NOISE.search(x["title"]):
                continue
            if (
                x["url"]
                and x["title"]
                and (
                    name in OFFICIAL | {"GitHub", "V2EX"}
                    or name in SOCIAL
                    or AI.search(material)
                    or PRACTICAL.search(material)
                    or (FREE.search(material) and RESOURCE.search(material))
                    or name not in FEEDS
                )
            ):
                found.append(x)
        return found, ""
    except httpx.HTTPStatusError as e:
        return [], f"HTTP {e.response.status_code}"
    except Exception as e:  # noqa: BLE001 - an invalid external feed must not cancel other sources
        return [], str(e)[:100] if type(e) is ValueError else type(e).__name__


def top_items(searches):
    """Rank one source across all successful searches, without inventing engagement counts."""
    items = {}
    hits = Counter()
    best_position = {}
    for results in searches:
        hits.update({item["url"] for item in results})
        for position, item in enumerate(results):
            url = item["url"]
            best_position[url] = min(position, best_position.get(url, position))
            old = items.get(url)
            if old is None or (item["heat"], item["published"]) > (old["heat"], old["published"]):
                items[url] = item

    def rank(item):
        url = item["url"]
        if item["heat"] or item["source"] in HEAT_METRICS:
            return item["heat"], 0, 0, item["published"]
        return 0, hits[url], -best_position[url], item["published"]

    return sorted(items.values(), key=rank, reverse=True)[:SOURCE_LIMIT]


def ranking_label(name, items):
    if not items:
        return ""
    if name in HEAT_METRICS:
        return HEAT_METRICS[name]
    measured = sum(item["heat"] > 0 for item in items)
    if not measured:
        return "估算热度"
    return "订阅热度" if measured == len(items) else "订阅热度优先，其余估算"


def batch(settings):
    tasks = []
    day = date.fromtimestamp(db.now()).toordinal()
    for name, url in {**FEEDS, **settings.extra}.items():
        if name not in settings.enabled:
            continue
        words = [""]
        if name in SOCIAL:
            if name in settings.social_feeds:
                url = settings.social_feeds[name]
                words = ["指定订阅"]
            else:
                # Keep the number of public index requests bounded.
                words = ["开源", "AI 教程"]
                if settings.keywords:
                    words.append(settings.keywords[day % len(settings.keywords)])
        if name == "GitHub":
            words = ["热门新项目", "实用软件", "Agent Skills", "自动化", "近期大模型"]
        if name == "Google 资讯":
            words = settings.keywords or [""]
        if name == "Hacker News":
            words = ["AI"] + [x for x in settings.keywords if x.isascii()][:2]
        tasks.extend((name, url, k) for k in dict.fromkeys(words))
    with futures.ThreadPoolExecutor(max_workers=6) as pool:
        pending = {}
        for name, url, keyword in tasks:
            pending.setdefault(name, {})[keyword] = pool.submit(collect_source, name, url, keyword)
        for name, searches in pending.items():
            successful = {}
            for keyword, future in searches.items():
                items, error = future.result()
                if error:
                    yield name, keyword, [], error
                else:
                    successful[keyword] = items
            if successful:
                yield name, "、".join(successful), top_items(successful.values()), ""
