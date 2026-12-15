"""日记 / 留言 / 角色记忆都放进 Tongye 原生 JSON KV。

集合：
  entries             一篇日记一份文档（只有用户正文块）
  companion_replies   一条角色留言一份文档，reply_to_block_id 指向用户段落
  mention_requests    request_id 去重
  diary              镜像给用户写手账的原料（只含用户正文，不含 AI 留言）
  character_memories  角色 learn / 账本 / 查询记忆（按角色隔离）
  character_timers    角色定时提醒
  thread_messages     角色独立线程里的用户追问与回应（不进日记正文）
  characters_custom   用户自建角色
  subscriptions       已订阅角色
  user_profile        用户画像（只读给角色，不进日记正文）
  letters             角色主动写来的回信（引用某天日记的原话）
"""
from __future__ import annotations

import datetime as dt
import re
import uuid

from integrations import tongye_client as tc

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def valid_date(date: str) -> bool:
    if not DATE_RE.match(str(date)):
        return False
    try:
        dt.date.fromisoformat(date)
        return True
    except ValueError:
        return False


def now_iso() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")


def blank_diary(date: str) -> dict:
    return {"id": date, "date": date, "title": "", "blocks": [], "createdAt": None, "updatedAt": None}


async def get_diary(date: str) -> dict:
    doc = await tc.kv_get("entries", date)
    if not isinstance(doc, dict):
        return blank_diary(date)
    doc.setdefault("id", date)
    doc.setdefault("date", date)
    doc.setdefault("title", "")
    if not isinstance(doc.get("blocks"), list):
        doc["blocks"] = []
    return doc


async def save_diary(date: str, title: str, blocks: list[dict]) -> dict:
    old = await get_diary(date)
    stamp = now_iso()
    clean = []
    for i, b in enumerate(blocks or []):
        if not isinstance(b, dict) or b.get("type") != "user":
            continue  # AI 留言不写进用户正文
        content = str(b.get("content") or b.get("text") or "")
        clean.append({
            "id": str(b.get("id") or f"u-{i + 1:03d}"),
            "type": "user",
            "content": content,
            "at": b.get("at"),
        })
    doc = {
        "id": date,
        "date": date,
        "title": str(title or "").strip(),
        "blocks": clean,
        "createdAt": old.get("createdAt") or stamp,
        "updatedAt": stamp,
    }
    await tc.kv_put("entries", date, doc)
    return doc


async def delete_diary(date: str) -> None:
    """真正删掉日记文档，侧边栏计数才不会留下空白行。"""
    await tc.kv_delete("entries", date)


async def list_diaries() -> list[dict]:
    rows = await tc.kv_list("entries")
    counts: dict[str, int] = {}
    for row in await tc.kv_list("companion_replies"):
        d = row.get("data") or {}
        if isinstance(d, dict) and d.get("diary_date"):
            counts[d["diary_date"]] = counts.get(d["diary_date"], 0) + 1
    items = []
    for row in rows:
        d = row.get("data") or {}
        if not isinstance(d, dict):
            continue
        blocks = d.get("blocks") or []
        items.append({
            "date": d.get("date") or row.get("id"),
            "title": d.get("title") or "",
            "preview": next((str(b.get("content") or "")[:40] for b in blocks if isinstance(b, dict)), ""),
            "replyCount": counts.get(d.get("date"), 0),
            "updatedAt": d.get("updatedAt"),
        })
    return sorted(items, key=lambda x: str(x.get("date") or ""), reverse=True)


async def get_reply(reply_id: str):
    return await tc.kv_get("companion_replies", reply_id)


async def get_replies(date: str) -> list[dict]:
    rows = await tc.kv_list("companion_replies")
    found = [row["data"] for row in rows if isinstance(row.get("data"), dict)
             and row["data"].get("diary_date") == date]
    return sorted(found, key=lambda x: str(x.get("created_at") or ""))


async def save_reply(reply: dict) -> dict:
    await tc.kv_put("companion_replies", reply["id"], reply)
    return reply


async def delete_reply(reply_id: str) -> bool:
    if not await get_reply(reply_id):
        return False
    await tc.kv_delete("companion_replies", reply_id)
    return True


async def get_mention(request_id: str):
    return await tc.kv_get("mention_requests", request_id)


async def save_mention(record: dict) -> None:
    await tc.kv_put("mention_requests", record["request_id"], record)


async def mirror_for_scrapbook(date: str, doc: dict) -> list[str]:
    """把用户正文镜像成 Tongye 手账读的 diary/<日期>，AI 留言绝不进入手账。"""
    lines = []
    blocks = []
    for i, b in enumerate(doc.get("blocks") or []):
        if not isinstance(b, dict) or b.get("type") != "user":
            continue
        text = re.sub(r"@[^\s@]+", "", str(b.get("content") or "")).strip()
        if text:
            lines.append(text)
        blocks.append({"id": b.get("id") or f"u-{i + 1:03d}", "type": "user", "text": text, "at": b.get("at")})
    await tc.kv_put("diary", date, {
        "id": date, "date": date, "title": doc.get("title") or "", "blocks": blocks,
        "createdAt": doc.get("createdAt"), "updatedAt": doc.get("updatedAt"),
    })
    return lines


# ---- 角色能力：记忆 / 定时 / 独立线程 / 订阅 / 自建角色 --------------------

def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


async def save_memory(record: dict) -> dict:
    record.setdefault("id", new_id("m"))
    record.setdefault("created_at", now_iso())
    await tc.kv_put("character_memories", record["id"], record)
    return record


async def list_memories(character_id: str = "") -> list[dict]:
    rows = await tc.kv_list("character_memories")
    items = [r["data"] for r in rows if isinstance(r.get("data"), dict)]
    if character_id:
        items = [m for m in items if m.get("character_id") == character_id]
    return sorted(items, key=lambda x: str(x.get("created_at") or ""))


async def get_memory(memory_id: str):
    return await tc.kv_get("character_memories", memory_id)


async def update_memory(memory_id: str, patch: dict):
    old = await get_memory(memory_id)
    if not old:
        return None
    old.update(patch)
    old["updated_at"] = now_iso()
    await tc.kv_put("character_memories", memory_id, old)
    return old


async def delete_memory(memory_id: str) -> bool:
    if not await get_memory(memory_id):
        return False
    await tc.kv_delete("character_memories", memory_id)
    return True


async def save_timer(record: dict) -> dict:
    record.setdefault("id", new_id("t"))
    record.setdefault("created_at", now_iso())
    await tc.kv_put("character_timers", record["id"], record)
    return record


async def list_timers(character_id: str = "") -> list[dict]:
    rows = await tc.kv_list("character_timers")
    items = [r["data"] for r in rows if isinstance(r.get("data"), dict)]
    if character_id:
        items = [t for t in items if t.get("character_id") == character_id]
    return sorted(items, key=lambda x: str(x.get("due_date") or ""))


async def delete_timer(timer_id: str) -> bool:
    if not await tc.kv_get("character_timers", timer_id):
        return False
    await tc.kv_delete("character_timers", timer_id)
    return True


async def save_thread_message(record: dict) -> dict:
    record.setdefault("id", new_id("th"))
    record.setdefault("created_at", now_iso())
    await tc.kv_put("thread_messages", record["id"], record)
    return record


async def list_thread_messages(date: str = "", character_id: str = "") -> list[dict]:
    rows = await tc.kv_list("thread_messages")
    items = [r["data"] for r in rows if isinstance(r.get("data"), dict)]
    if date:
        items = [m for m in items if m.get("diary_date") == date]
    if character_id:
        items = [m for m in items if m.get("character_id") == character_id]
    return sorted(items, key=lambda x: str(x.get("created_at") or ""))


async def delete_thread_message(message_id: str) -> bool:
    if not await tc.kv_get("thread_messages", message_id):
        return False
    await tc.kv_delete("thread_messages", message_id)
    return True


async def custom_characters() -> list[dict]:
    rows = await tc.kv_list("characters_custom")
    return [r["data"] for r in rows if isinstance(r.get("data"), dict)]


async def save_character(record: dict) -> dict:
    await tc.kv_put("characters_custom", record["id"], record)
    return record


async def delete_character(character_id: str) -> bool:
    if not await tc.kv_get("characters_custom", character_id):
        return False
    await tc.kv_delete("characters_custom", character_id)
    return True


async def subscriptions() -> list[str]:
    doc = await tc.kv_get("subscriptions", "me") or {}
    ids = doc.get("ids") or []
    return [str(x) for x in ids]


async def set_subscription(character_id: str, on: bool) -> list[str]:
    ids = set(await subscriptions())
    if on:
        ids.add(character_id)
    else:
        ids.discard(character_id)
    result = sorted(ids)
    await tc.kv_put("subscriptions", "me", {"ids": result, "updatedAt": now_iso()})
    return result


def blank_profile() -> dict:
    return {"id": "me", "gender": "", "age": "", "city": "", "notes": "", "updatedAt": None}


async def get_profile() -> dict:
    doc = await tc.kv_get("user_profile", "me")
    if not isinstance(doc, dict):
        return blank_profile()
    base = blank_profile()
    base.update({k: doc[k] for k in base if k in doc})
    return base


async def save_profile(patch: dict) -> dict:
    current = await get_profile()
    for key in ("gender", "age", "city", "notes"):
        if key in patch:
            current[key] = str(patch.get(key) or "")[:120]
    current["updatedAt"] = now_iso()
    await tc.kv_put("user_profile", "me", current)
    return current


# ---- 角色回信 ------------------------------------------------------------
async def list_letters() -> list[dict]:
    rows = await tc.kv_list("letters")
    items = [r["data"] for r in rows if isinstance(r.get("data"), dict)]
    return sorted(items, key=lambda x: str(x.get("created_at") or ""), reverse=True)


async def get_letter(letter_id: str):
    return await tc.kv_get("letters", letter_id)


async def save_letter(record: dict) -> dict:
    await tc.kv_put("letters", record["id"], record)
    return record


async def delete_letter(letter_id: str) -> None:
    await tc.kv_delete("letters", letter_id)
