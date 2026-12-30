from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from . import db

router = APIRouter(prefix="/api")


class Entry(BaseModel):
    article: int
    account: str = Field("手动", max_length=100)
    reads: int = Field(ge=0, le=10**10)
    likes: int = Field(ge=0, le=10**10)
    shares: int = Field(ge=0, le=10**10)
    saves: int = Field(ge=0, le=10**10)


@router.get("/metrics")
def metrics():
    with db.db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM metrics ORDER BY reads DESC")]


@router.post("/metrics")
def record(entries: list[Entry]):
    with db.db() as c:
        for entry in entries:
            if not c.execute("SELECT id FROM articles WHERE id=?", (entry.article,)).fetchone():
                raise HTTPException(400, f"文章 {entry.article} 不存在")
            c.execute(
                "INSERT OR REPLACE INTO metrics VALUES(:article,:account,:reads,:likes,:shares,:saves,:updated)",
                dict(entry.model_dump(), updated=db.now()),
            )
    return {"count": len(entries)}
