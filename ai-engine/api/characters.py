"""角色市集、召唤、独立线程、记忆与自建角色。人格和提示词只留在服务端。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import storage
from agent import character_engine, script_engine

router = APIRouter(prefix="/api", tags=["characters"])


@router.get("/characters")
async def list_characters():
    return {"items": [character_engine.public(c) for c in character_engine.all_characters()]}


@router.get("/characters/{character_id}")
async def get_character(character_id: str):
    item = character_engine.get_character(character_id)
    if not item:
        raise HTTPException(404, "没有这个角色")
    return character_engine.public(item)


class CharacterIn(BaseModel):
    name: str
    avatar: str = ""
    color: str = "#8b7a6b"
    intro: str = ""
    tag: str = ""
    category: str = "陪伴聊天"
    style: str = ""
    persona: str = ""
    interaction: str = ""
    tools: list[str] = []
    memory: dict = {}
    recall: bool = False
    script: dict | None = None
    temperature: float = 0.8
    fallbacks: dict = {}


def _clean_character(body: CharacterIn, character_id: str) -> dict:
    own_tools = [t for t in body.tools if t in script_engine.tools.ROLE_TOOLS]
    item = {
        "id": character_id, "name": body.name.strip()[:20] or "新角色",
        "avatar": (body.avatar or body.name.strip()[:1] or "伴")[:2],
        "color": body.color, "intro": body.intro[:200], "tag": body.tag[:30],
        "category": body.category or "陪伴聊天", "style": body.style[:500],
        "persona": body.persona[:1200], "interaction": body.interaction[:500],
        "tools": own_tools, "memory": body.memory, "recall": bool(body.recall),
        "script": body.script or {},
        "temperature": max(0.0, min(1.2, body.temperature)),
        "fallbacks": body.fallbacks or {}, "custom": True,
    }
    errors = script_engine.validate_script(body.script, item)
    if errors:
        raise HTTPException(400, "脚本有问题：" + "；".join(errors[:4]))
    return item


@router.post("/characters")
async def create_character(body: CharacterIn):
    slug = "".join(ch for ch in body.name.strip().lower() if ch.isascii() and ch.isalnum())[:12] or "role"
    character_id = "custom-" + slug + "-" + storage.new_id("")[-6:]
    item = _clean_character(body, character_id)
    await storage.save_character(item)
    character_engine.set_custom(await storage.custom_characters())
    return {"item": character_engine.public(item)}


@router.put("/characters/{character_id}")
async def update_character(character_id: str, body: CharacterIn):
    if not character_engine.get_character(character_id):
        raise HTTPException(404, "没有这个角色")
    item = _clean_character(body, character_id)
    item["custom"] = True
    await storage.save_character(item)
    character_engine.set_custom(await storage.custom_characters())
    return {"item": character_engine.public(item)}


@router.delete("/characters/{character_id}")
async def remove_character(character_id: str):
    if not await storage.delete_character(character_id):
        raise HTTPException(404, "自建角色不存在")
    character_engine.set_custom(await storage.custom_characters())
    return {"ok": 1}


class SummonIn(BaseModel):
    date: str
    city: str = ""
    memory: bool = False
    previous: str = ""


@router.post("/characters/{character_id}/summon")
async def summon(character_id: str, body: SummonIn):
    """召唤：角色按自己的脚本出场，不需要先写日记。"""
    if not storage.valid_date(body.date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    character = character_engine.get_character(character_id)
    if not character:
        raise HTTPException(404, "没有这个角色")

    opening = str(character.get("summonText") or f"今天想见见{character.get('name', '伙伴')}。")
    scripted = await script_engine.run(
        character, "onSummon", date=body.date, text=opening,
        previous=body.previous, memory_enabled=body.memory, city=body.city,
    )
    if scripted is None:
        result = await character_engine.respond(
            character, opening, date=body.date, memory_enabled=body.memory,
        )
        scripted = {"beats": [{"content": result["content"], "mode": result["mode"],
                               "kind": result.get("responseType", "companion")}], "mode": result["mode"]}

    replies = []
    for index, beat in enumerate(scripted["beats"]):
        reply = {
            "id": storage.new_id("r"), "diary_date": body.date, "reply_to_block_id": "",
            "character_id": character_id, "character": character_engine.public(character),
            "content": beat.get("content", ""), "mode": beat.get("mode", "script"),
            "responseType": beat.get("kind") or "summon", "kind": beat.get("kind") or "text",
            "source": "summon", "quoted": "", "created_at": storage.now_iso(),
        }
        if beat.get("card"):
            reply["card"] = beat["card"]
        await storage.save_reply(reply)
        replies.append(reply)
    return {"replies": replies}


class MemoryIn(BaseModel):
    text: str
    kind: str = "fact"
    date: str = ""


@router.get("/characters/{character_id}/memories")
async def memories(character_id: str):
    if not character_engine.get_character(character_id):
        raise HTTPException(404, "没有这个角色")
    return {"items": await storage.list_memories(character_id)}


@router.post("/characters/{character_id}/memories")
async def add_memory(character_id: str, body: MemoryIn):
    if not character_engine.get_character(character_id):
        raise HTTPException(404, "没有这个角色")
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "记忆内容不能为空")
    return {"item": await storage.save_memory({
        "character_id": character_id, "kind": body.kind or "fact",
        "date": body.date, "text": text,
    })}


@router.put("/characters/{character_id}/memories/{memory_id}")
async def edit_memory(character_id: str, memory_id: str, body: MemoryIn):
    item = await storage.get_memory(memory_id)
    if not item or item.get("character_id") != character_id:
        raise HTTPException(404, "这条记忆不存在")
    return {"item": await storage.update_memory(memory_id, {"text": body.text.strip(), "kind": body.kind})}


@router.delete("/characters/{character_id}/memories/{memory_id}")
async def remove_memory(character_id: str, memory_id: str):
    item = await storage.get_memory(memory_id)
    if not item or item.get("character_id") != character_id:
        raise HTTPException(404, "这条记忆不存在")
    await storage.delete_memory(memory_id)
    return {"ok": 1}


class TimerIn(BaseModel):
    text: str
    due_date: str


@router.get("/characters/{character_id}/timers")
async def timers(character_id: str):
    return {"items": await storage.list_timers(character_id)}


@router.post("/characters/{character_id}/timers")
async def add_timer(character_id: str, body: TimerIn):
    if not storage.valid_date(body.due_date):
        raise HTTPException(400, "提醒日期要写成 YYYY-MM-DD")
    return {"item": await storage.save_timer({
        "character_id": character_id, "text": body.text.strip()[:120], "due_date": body.due_date,
    })}


@router.delete("/characters/{character_id}/timers/{timer_id}")
async def remove_timer(character_id: str, timer_id: str):
    if not await storage.delete_timer(timer_id):
        raise HTTPException(404, "提醒不存在")
    return {"ok": 1}


class ProfileIn(BaseModel):
    gender: str = ""
    age: str = ""
    city: str = ""
    notes: str = ""


@router.get("/profile")
async def profile():
    """用户画像：角色只读，用来个性化建议；不属于任何日记正文。"""
    return {"item": await storage.get_profile()}


@router.put("/profile")
async def update_profile(body: ProfileIn):
    return {"item": await storage.save_profile(body.model_dump())}


@router.get("/subscriptions")
async def subscriptions():
    return {"items": await storage.subscriptions()}


@router.post("/subscriptions/{character_id}")
async def toggle_subscription(character_id: str):
    if not character_engine.get_character(character_id):
        raise HTTPException(404, "没有这个角色")
    current = await storage.subscriptions()
    ids = await storage.set_subscription(character_id, character_id not in current)
    return {"items": ids, "on": character_id in ids}


class ThreadIn(BaseModel):
    text: str
    memory: bool = False
    city: str = ""


@router.get("/threads/{date}")
async def threads(date: str):
    """同一天多个角色的线程各自独立，按角色分组返回。"""
    if not storage.valid_date(date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    grouped: dict[str, dict] = {}
    for reply in await storage.get_replies(date):
        cid = str(reply.get("character_id") or "")
        if not cid:
            continue
        grouped.setdefault(cid, {"character": reply.get("character") or {}, "items": []})
        grouped[cid]["items"].append({
            "id": reply.get("id"), "role": "character", "content": reply.get("content", ""),
            "kind": reply.get("kind", "text"), "card": reply.get("card"),
            "mode": reply.get("mode"), "source": reply.get("source", "mention"),
            "quoted": reply.get("quoted", ""), "created_at": reply.get("created_at", ""),
        })
    for message in await storage.list_thread_messages(date=date):
        cid = str(message.get("character_id") or "")
        if not cid:
            continue
        character = character_engine.get_character(cid)
        grouped.setdefault(cid, {"character": character_engine.public(character) if character else {}, "items": []})
        grouped[cid]["items"].append({
            "id": message.get("id"), "role": message.get("role", "user"),
            "content": message.get("content", ""), "kind": message.get("kind", "text"),
            "card": message.get("card"), "mode": message.get("mode"),
            "source": "thread", "quoted": "", "created_at": message.get("created_at", ""),
        })
    result = []
    for cid, group in grouped.items():
        group["character"].setdefault("id", cid)
        group["items"].sort(key=lambda x: str(x.get("created_at") or ""))
        result.append({"character_id": cid, **group})
    result.sort(key=lambda g: str(g["items"][-1].get("created_at") or ""), reverse=True)
    return {"threads": result}


@router.post("/threads/{date}/{character_id}")
async def send_thread(date: str, character_id: str, body: ThreadIn):
    """显式追问：留在角色线程里，不写进日记正文，也不去手账。"""
    if not storage.valid_date(date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    character = character_engine.get_character(character_id)
    if not character:
        raise HTTPException(404, "没有这个角色")
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "先写一句再邀请角色")

    history = await storage.list_thread_messages(date=date, character_id=character_id)
    name = str(character.get("name") or "伙伴")
    context = "\n".join(
        ("你：" if m.get("role") == "user" else name + "：") + str(m.get("content") or "")
        for m in history[-8:]
    )
    await storage.save_thread_message({
        "diary_date": date, "character_id": character_id, "role": "user",
        "kind": "text", "content": text,
    })

    guard = await script_engine.response_guard(text)
    if guard:
        result = {"content": guard, "mode": "safety", "kind": "text"}
    else:
        scripted = await script_engine.run(
            character, "onMention", date=date, text=text, previous=context,
            memory_enabled=body.memory, city=body.city,
        )
        if scripted and scripted["beats"]:
            beat = scripted["beats"][0]
            result = {"content": beat.get("content", ""), "mode": beat.get("mode", "script"),
                      "kind": beat.get("kind", "text"), "card": beat.get("card")}
        else:
            reply = await character_engine.respond(
                character, text, date=date, previous=context,
                memory_enabled=body.memory, context=context,
            )
            result = {"content": reply["content"], "mode": reply["mode"],
                      "kind": reply.get("responseType", "companion")}
    saved = await storage.save_thread_message({
        "diary_date": date, "character_id": character_id, "role": "character",
        "content": result["content"], "kind": result["kind"], "mode": result["mode"],
        "card": result.get("card"), "character": character_engine.public(character),
    })
    return {"reply": saved}
