"""角色回信接口。

回信由后台的回信 Agent（agent/letter_agent.py）自动写：到点自己挑一篇够旧的日记、
选好角色写好存起来，你打开页面只负责看。这里管的是读、标记已读、删，
以及用户可调的频率设置（回信页右侧那个面板）。
也可以手动指定某天、指定某个角色当场写一封。
"""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import storage
from agent import character_engine, letter_agent, letter_engine

router = APIRouter(prefix="/api", tags=["letters"])

CST = dt.timezone(dt.timedelta(hours=8))


def _today() -> dt.date:
    return dt.datetime.now(CST).date()


def _enrich(item: dict) -> dict:
    ch = character_engine.get_character(str(item.get("character_id") or ""))
    return {
        **item,
        "character": {"name": ch.get("name"), "avatar": ch.get("avatar"),
                      "color": ch.get("color")} if ch else None,
    }


async def _make(date: str, character_id: str = "") -> dict:
    try:
        when = dt.date.fromisoformat(date)
    except ValueError:
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    doc = await storage.get_diary(date)
    text = letter_engine.day_text(doc)
    if not text:
        raise HTTPException(400, "这天没有可以回信的正文")

    cid = character_id or letter_engine.writer_for(text)
    character = character_engine.get_character(cid)
    if not character:
        raise HTTPException(404, f"没有这个角色：{cid}")

    result = await letter_engine.write(date, doc, character, days_ago=max(0, (_today() - when).days))
    record = {
        "id": storage.new_id("lt"),
        "kind": "letter",
        "character_id": cid,
        "date": date,
        "quote": result["quote"],
        "body": result["body"],
        "title": result["title"],
        "mode": result["mode"],
        "read": False,
        "created_at": storage.now_iso(),
    }
    return _enrich(await storage.save_letter(record))


@router.get("/letters")
async def read_letters():
    """只读，不触发任何写作——写信是后台 Agent 的事。"""
    items = await storage.list_letters()
    return {
        "items": [_enrich(x) for x in items],
        "unread": sum(1 for x in items if not x.get("read")),
    }


class SettingsIn(BaseModel):
    enabled: bool | None = None
    everyDays: int | None = None
    hour: int | None = None


@router.get("/letters/settings")
async def read_settings():
    return await letter_agent.status()


@router.put("/letters/settings")
async def update_settings(body: SettingsIn):
    await letter_agent.save_settings({k: v for k, v in body.model_dump().items() if v is not None})
    return await letter_agent.status()


class LetterIn(BaseModel):
    date: str
    character_id: str = ""


@router.post("/letters")
async def create_letter(body: LetterIn):
    return await _make(body.date, body.character_id)


@router.post("/letters/{letter_id}/read")
async def mark_read(letter_id: str):
    doc = await storage.get_letter(letter_id)
    if not isinstance(doc, dict):
        raise HTTPException(404, "没有这封回信")
    doc["read"] = True
    return _enrich(await storage.save_letter(doc))


@router.delete("/letters/{letter_id}")
async def remove_letter(letter_id: str):
    await storage.delete_letter(letter_id)
    return {"ok": 1}
