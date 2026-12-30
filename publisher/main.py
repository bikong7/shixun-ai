import base64
import os
import secrets
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import jobs, metrics, model_setup, render, wechat, writing
from .db import ROOT, init


@asynccontextmanager
async def lifespan(app):
    init()
    scheduler = jobs.start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="AI Publisher", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, call_next):
    password = os.getenv("PUBLISHER_PASSWORD")
    if password:
        expected = "Basic " + base64.b64encode(f"editor:{password}".encode()).decode()
        if not secrets.compare_digest(request.headers.get("authorization", "").encode(), expected.encode()):
            return JSONResponse(
                {"detail": "请先登录"}, 401, headers={"WWW-Authenticate": 'Basic realm="Publisher"'}
            )
    elif request.url.hostname not in ("127.0.0.1", "localhost", "::1", "testserver"):
        return JSONResponse({"detail": "远程访问需启用密码"}, 403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if (origin and urlparse(origin).netloc != request.headers.get("host")) or request.headers.get(
            "x-publisher"
        ) != "1":
            return JSONResponse({"detail": "请从工作台操作"}, 403)
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    return response


@app.get("/api/health")
def health():
    return {"ok": True}


app.include_router(jobs.router)
app.include_router(jobs.topics.router)
app.include_router(writing.router)
app.include_router(model_setup.router)
app.include_router(render.router)
app.include_router(wechat.router)
app.include_router(metrics.router)
dist = ROOT / "web/dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True))
