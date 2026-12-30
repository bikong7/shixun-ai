"""Only draft and material APIs. Never retry a write with an uncertain result."""

import hashlib
import re
import threading
from html import escape

import httpx
from fastapi import APIRouter, HTTPException

from . import db, render, writing

router = APIRouter(prefix="/api")
lock = threading.Lock()
host = "https://api.weixin.qq.com/cgi-bin/"
reasons = {
    40164: "请把当前公网出口 IP 加入微信白名单",
    40013: "请核对 AppID",
    40125: "请核对 AppSecret",
    48001: "该公众号未获得接口权限",
    40007: "素材或草稿 ID 已失效",
    45009: "调用次数已达上限",
    40001: "凭据已过期或无效",
    42001: "凭据已过期",
    45003: "标题过长",
    45004: "摘要过长",
    45002: "正文过长",
}


def wx(path, token="", payload=None, image=None, field=""):
    kwargs = {"params": {"access_token": token}} if token else {}
    if image:
        kwargs["files"] = {"media": ("picture.jpg", image, "image/jpeg")}
        if field == "media_id":
            kwargs["params"]["type"] = "image"
    else:
        kwargs.update(
            content=db.dump(payload).encode(), headers={"Content-Type": "application/json; charset=UTF-8"}
        )
    try:
        r = httpx.post(host + path, timeout=30, **kwargs)
        r.raise_for_status()
        body = r.json()
        code = int(body.get("errcode", 0))
        if code:
            raise HTTPException(502, f"微信 {code} · " + reasons.get(code, "请按错误码核对微信接口和内容"))
        if field and body.get(field):
            return body[field]
        if not field and "errcode" in body:
            return True
        raise ValueError()
    except (ValueError, AttributeError, httpx.HTTPError, TypeError):
        raise ConnectionError("未收到微信有效响应") from None


def get_token(account):
    if account not in writing.accounts():
        raise HTTPException(400, "请先在 Windows 启动器配置公众号")
    return wx(
        "stable_token",
        payload={
            "grant_type": "client_credential",
            "appid": account,
            "secret": writing.accounts()[account],
            "force_refresh": False,
        },
        field="access_token",
    )


@router.post("/wechat/check")
def check(account: str):
    try:
        get_token(account)
    except ConnectionError:
        raise HTTPException(502, "微信连接失败，请检查网络")
    return {"message": "已获取调用凭据。素材和草稿权限需实际同步验证"}


def upload(token, account, data, cover=False):
    key = "asset:" + account + ":" + str(cover) + ":" + hashlib.sha256(data).hexdigest()
    cached = db.get(key)
    if cached:
        return cached
    result = wx(
        "material/add_material" if cover else "media/uploadimg",
        token,
        image=data,
        field="media_id" if cover else "url",
    )
    db.put(key, result)
    return result


def status(num, account, state):
    with db.db() as c:
        c.execute(
            """INSERT INTO syncs(article,account,status,updated) VALUES(?,?,?,?)
         ON CONFLICT(article,account) DO UPDATE SET status=excluded.status,updated=excluded.updated""",
            (num, account, state, db.now()),
        )


@router.post("/articles/{num}/sync")
def sync(num: int, account: str, version: int, confirmed_absent: bool = False):
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "有其他草稿正在同步")
    try:
        row = writing.read(num)
        if row["version"] != version:
            raise HTTPException(409, "版本已变化，请重新审核后同步")
        a = writing.Article(**row["article"])
        result = render.layout(a)
        if result["errors"]:
            raise HTTPException(400, "；".join(result["errors"]))
        with db.db() as c:
            old = c.execute("SELECT * FROM syncs WHERE article=? AND account=?", (num, account)).fetchone()
        media = old["media"] if old else ""
        if old and old["status"] == "done" and old["version"] == version:
            return {"media_id": media, "message": "该版本已同步，无需重复提交"}
        if old and old["status"] in ("sending", "unknown") and not media and not confirmed_absent:
            raise HTTPException(409, "上次结果未知，请先去微信草稿箱确认是否已存在")
        token = get_token(account)
        content = result["html"]

        def rewrite(match):
            data = render.image_path(match[1]).read_bytes()
            url = upload(token, account, data)
            return 'src="' + escape(url, quote=True) + '"'

        content = re.sub('src="' + render.IMG + '"', rewrite, content)
        if len(content) >= 20000 or len(content.encode()) >= 1000000:
            raise HTTPException(400, "替换图片后正文过长")
        thumb = upload(token, account, render.cover(a), True)
        article = {
            "article_type": "news",
            "title": a.title.strip(),
            "author": a.author,
            "digest": a.digest,
            "content": content,
            "thumb_media_id": thumb,
        }
        if a.refs and len(a.refs[0].url.encode()) < 1024:
            article["content_source_url"] = a.refs[0].url
        status(num, account, "sending")
        try:
            if media:
                wx("draft/update", token, {"media_id": media, "index": 0, "articles": article})
            else:
                media = wx("draft/add", token, {"articles": [article]}, field="media_id")
        except ConnectionError:
            status(num, account, "unknown")
            raise HTTPException(502, "草稿写入结果未知，请先去微信后台核对，系统不会自动重发")
        except HTTPException:
            status(num, account, "failed")
            raise
        with db.db() as c:
            c.execute(
                "UPDATE syncs SET version=?,status='done',media=?,updated=? WHERE article=? AND account=?",
                (version, media, db.now(), num, account),
            )
        return {"media_id": media, "message": "已保存到微信草稿箱"}
    except ConnectionError:
        raise HTTPException(502, "微信凭据或素材上传失败，尚未写入草稿")
    finally:
        lock.release()
