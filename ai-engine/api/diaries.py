"""日记读写与历史：浏览器只和 FastAPI 说话。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import storage

router = APIRouter(prefix="/api", tags=["diaries"])


class BlockIn(BaseModel):
    id: str | None = None
    type: str = "user"
    content: str = ""


class DiaryIn(BaseModel):
    title: str = ""
    blocks: list[BlockIn] = []


@router.get("/diaries")
async def list_diaries():
    return {"items": await storage.list_diaries()}


@router.get("/diaries/{date}")
async def read_diary(date: str):
    if not storage.valid_date(date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    doc = await storage.get_diary(date)
    doc["replies"] = await storage.get_replies(date)
    return doc


@router.put("/diaries/{date}")
async def write_diary(date: str, body: DiaryIn):
    if not storage.valid_date(date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    doc = await storage.save_diary(date, body.title, [b.model_dump() for b in body.blocks])
    return {"ok": 1, "updatedAt": doc["updatedAt"]}


@router.delete("/diaries/{date}")
async def remove_diary(date: str):
    await storage.delete_diary(date)
    for reply in await storage.get_replies(date):
        if reply.get("id"):
            await storage.delete_reply(reply["id"])
    return {"ok": 1}


@router.get("/diaries/{date}/raw")
async def diary_source(date: str) -> dict[str, Any]:
    """给手账/调试用：只返回用户正文，不含 AI 留言。"""
    doc = await storage.get_diary(date)
    return {"date": date, "title": doc.get("title") or "",
            "lines": [str(b.get("content") or "").strip() for b in doc["blocks"] if str(b.get("content") or "").strip()]}
