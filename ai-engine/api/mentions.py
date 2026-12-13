"""@ 邀请：同一段可以同时邀请多个角色，每个角色只回应一次，线程互不串味。"""
from __future__ import annotations

import hashlib
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import storage
from agent import character_engine, script_engine

router = APIRouter(prefix="/api", tags=["mentions"])


class MentionIn(BaseModel):
    diary_date: str
    block_id: str
    character_id: str | None = None
    character_ids: list[str] | None = None
    request_id: str
    block_text: str | None = None   # 前端刚打字还没落盘时的兜底
    memory: bool = False            # 用户显式授权后才读历史
    previous: str = ""
    city: str = ""


def _reply_id(request_id: str, index: int = 0) -> str:
    digest = hashlib.md5(f"{request_id}#{index}".encode("utf-8")).hexdigest()[:14]
    return "r-" + digest


def _make_reply(beat: dict, character: dict, *, date: str, block_id: str,
                text: str, reply_id: str, result: dict) -> dict:
    reply = {
        "id": reply_id,
        "diary_date": date,
        "reply_to_block_id": block_id,
        "character_id": character.get("id"),
        "character": character_engine.public(character),
        "content": str(beat.get("content") or ""),
        "mode": beat.get("mode") or result.get("mode") or "script",
        "responseType": beat.get("kind") or "companion",
        "kind": beat.get("kind") or "text",
        "quoted": text[:120],
        "created_at": storage.now_iso(),
    }
    if beat.get("card"):
        reply["card"] = beat["card"]
    if result.get("degraded"):
        reply["degraded"] = result["degraded"]
    return reply


@router.post("/mentions")
async def mention(body: MentionIn):
    if not storage.valid_date(body.diary_date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    ids = [x for x in (body.character_ids or ([body.character_id] if body.character_id else [])) if x]
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise HTTPException(400, "至少选一个角色")

    doc = await storage.get_diary(body.diary_date)
    block = next((b for b in doc["blocks"] if b.get("id") == body.block_id), None)
    text = str(block.get("content") if block else (body.block_text or ""))
    text = re.sub(r"@[^\s@]+", "", text).strip()
    if not text:
        raise HTTPException(400, "这一段还是空的，写点什么再邀请角色")

    replies: list[dict] = []
    all_duplicate = True
    for character_id in ids:
        character = character_engine.get_character(character_id)
        if not character:
            raise HTTPException(404, f"没有这个角色：{character_id}")
        request_key = body.request_id + "::" + character_id
        prior = await storage.get_mention(request_key)
        if isinstance(prior, dict) and prior.get("reply_id"):
            existing = await storage.get_reply(prior["reply_id"])
            if existing:
                replies.append(existing)
                continue
        all_duplicate = False

        scripted = await script_engine.run(
            character, "onMention", date=body.diary_date, text=text,
            previous=str(body.previous or ""), memory_enabled=body.memory, city=body.city,
        )
        if scripted is None:
            result = await character_engine.respond(
                character, text, date=body.diary_date,
                previous=str(body.previous or ""), memory_enabled=body.memory,
            )
            beats = [{"content": result["content"], "mode": result["mode"],
                      "kind": result.get("responseType", "companion")}]
        else:
            result = scripted
            beats = scripted["beats"]

        created = []
        for index, beat in enumerate(beats):
            reply = _make_reply(beat, character, date=body.diary_date, block_id=body.block_id,
                                text=text, reply_id=_reply_id(request_key, index), result=result)
            if beat.get("mode") == "safety":
                reply["mode"] = "safety"
            await storage.save_reply(reply)
            created.append(reply)
        await storage.save_mention({
            "request_id": request_key, "reply_id": created[0]["id"], "reply_ids": [r["id"] for r in created],
            "diary_date": body.diary_date, "block_id": body.block_id,
            "character_id": character_id, "created_at": created[0]["created_at"],
        })
        replies.extend(created)

    return {"replies": replies, "reply": replies[0] if replies else None, "duplicate": all_duplicate}


@router.delete("/replies/{reply_id}")
async def delete_reply(reply_id: str):
    if not await storage.delete_reply(reply_id):
        raise HTTPException(404, "这条留言不存在")
    return {"ok": 1}


@router.post("/replies/{reply_id}/regenerate")
async def regenerate(reply_id: str):
    old = await storage.get_reply(reply_id)
    if not old:
        raise HTTPException(404, "这条留言不存在")
    character = character_engine.get_character(str(old.get("character_id") or ""))
    if not character:
        raise HTTPException(404, "角色配置不存在")
    doc = await storage.get_diary(str(old.get("diary_date") or ""))
    block = next((b for b in doc["blocks"] if b.get("id") == old.get("reply_to_block_id")), None)
    text = re.sub(r"@[^\s@]+", "", str(block.get("content") if block else (old.get("quoted") or ""))).strip()
    if not text:
        raise HTTPException(400, "原段落已经删掉了，没法重新生成")

    scripted = await script_engine.run(character, "onMention", date=str(old["diary_date"]), text=text)
    if scripted and scripted["beats"]:
        result = scripted
        beat = scripted["beats"][0]
    else:
        result = await character_engine.respond(character, text, date=str(old["diary_date"]))
        beat = {"content": result["content"], "mode": result["mode"],
                "kind": result.get("responseType", "companion")}
    old.update({
        "content": beat.get("content") or "", "mode": beat.get("mode") or result.get("mode"),
        "responseType": beat.get("kind") or "companion", "kind": beat.get("kind") or "text",
        "quoted": text[:120], "created_at": storage.now_iso(),
    })
    if beat.get("card"):
        old["card"] = beat["card"]
    else:
        old.pop("card", None)
    await storage.save_reply(old)
    return {"reply": old}
