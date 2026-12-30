"""Local Windows model setup. Credentials only travel from the editor to its selected provider."""

import os
import threading
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, ValidationError

router = APIRouter(prefix="/api/model")
lock = threading.RLock()


def endpoint(raw):
    base = raw.strip().rstrip("/").removesuffix("/chat/completions").removesuffix("/models").rstrip("/")
    try:
        url = urlsplit(base)
        if url.port == 0 or any(ch.isspace() for ch in base) or not base.isprintable():
            raise ValueError
        allowed = url.scheme == "https" or (
            url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1") and url.port
        )
        if (
            not allowed
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or "\\" in base
        ):
            raise ValueError
        httpx.URL(base)
    except (ValueError, httpx.InvalidURL):
        raise HTTPException(
            400, "请填写不含密钥的 HTTPS 接口根地址，本机可用 http://127.0.0.1:端口/v1"
        ) from None
    return base


class Setup(BaseModel):
    base: str = Field(min_length=1, max_length=2048)
    key: SecretStr = Field(default=SecretStr(""), max_length=8192)
    model: str = Field("", max_length=256)
    others: list[str] = Field(default_factory=list, max_length=500)


def local(request):
    return (
        request.client is not None
        and request.client.host in ("127.0.0.1", "::1", "testclient")
        and request.url.hostname in ("127.0.0.1", "localhost", "::1", "testserver")
        and hasattr(request.app.state, "save_models")
    )


def check(request):
    if not local(request):
        raise HTTPException(403, "请在运行拾讯的电脑上通过 127.0.0.1 配置模型")


@router.get("/setup")
def setup(request: Request):
    if not local(request):
        return {"available": False}
    return {
        "available": True,
        "base": os.getenv("LLM_BASE_URL", ""),
        "has_key": bool(os.getenv("LLM_API_KEY")),
    }


def names(values):
    return list(
        dict.fromkeys(
            x.strip()
            for x in values
            if isinstance(x, str) and x.strip() and len(x) <= 256 and x.isprintable() and "," not in x
        )
    )[:500]


async def parse(request):
    check(request)
    try:
        cfg = Setup.model_validate(await request.json())
    except (ValidationError, ValueError):
        raise HTTPException(400, "请检查接口地址、密钥和模型名") from None
    base = endpoint(cfg.base)
    key = cfg.key.get_secret_value().strip()
    if key and (not key.isascii() or not key.isprintable()):
        raise HTTPException(400, "密钥格式不正确")
    if not key and urlsplit(base).scheme == "https":
        raise HTTPException(400, "请填写服务商提供的密钥")
    return cfg, base, key


@router.post("/list")
async def discover(request: Request):
    _, base, key = await parse(request)
    headers = {"Authorization": "Bearer " + key} if key else {}
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            res = await client.get(base + "/models", headers=headers)
            res.raise_for_status()
            ids = names(row.get("id") for row in res.json()["data"] if isinstance(row, dict))
            if not ids:
                raise ValueError
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            502, f"获取列表失败（HTTP {exc.response.status_code}），请核对地址和密钥，或手动输入模型名"
        ) from None
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        raise HTTPException(502, "无法读取模型列表，请检查网络和接口地址，也可手动输入模型名") from None
    return {"models": ids}


@router.post("/save")
async def save(request: Request):
    cfg, base, key = await parse(request)
    model = cfg.model.strip()
    if not names([model]):
        raise HTTPException(400, "请选择或填写有效的模型名")
    values = {
        "LLM_BASE_URL": base,
        "LLM_API_KEY": key,
        "LLM_MODEL": model,
        "LLM_MODELS": ",".join(m for m in names(cfg.others) if m != model),
    }
    if len(values["LLM_MODELS"].encode("utf-16-le")) > 64000:
        raise HTTPException(400, "模型列表过长，请重新填写地址并手动指定模型")
    with lock:
        try:
            request.app.state.save_models(values)
        except Exception:  # noqa: BLE001 - the platform callback must not expose configuration details
            raise HTTPException(500, "无法加密保存，请检查本机配置和目录写入权限") from None
        os.environ.update(values)
    return {"model": model}
