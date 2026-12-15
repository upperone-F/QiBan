"""回信 Agent：自己决定什么时候回、回哪一篇、交给谁写，用户不用点任何按钮。

它是一个常驻后台循环（每分钟醒一次），到点就干活：
  1. 何时回 —— 读 letter_settings 里的频率和钟点，算 nextDue；错过就补发，不会漏
  2. 回哪篇 —— 给候选日记打分：够旧、情绪词多、可引用句多的排前面
  3. 交给谁 —— 按那篇的主导情绪选角色（确定性映射，不让模型挑人）
  4. 写完存好 —— 只负责写；引用那句仍由代码原样填回，模型只写自己的话

限制：这是本地服务，电脑关机或后端没启动时不会触发。补发逻辑覆盖了这一点——
下次启动发现已经过期，就立刻补一封。
"""
from __future__ import annotations

import asyncio
import datetime as dt
import re

import storage
from agent import character_engine, letter_engine
from agent.tools import scan_emotions
from integrations import tongye_client as tc

CST = dt.timezone(dt.timedelta(hours=8))
TICK_SECONDS = 60            # 调度器醒来的间隔
RETRY_GAP_MINUTES = 30       # 失败后隔多久再试，免得空转烧模型额度
MAX_DAYS_AGO = 21            # 太久远的日记不回，避免翻旧账

DEFAULT_SETTINGS = {
    "id": "me",
    "enabled": True,
    "everyDays": 3,          # 1 / 2 / 3 / 7
    "hour": 20,              # 钟点（CST，0-23）
    "lastSentAt": None,
    "lastTriedAt": None,
    "lastNote": "",
    "updatedAt": None,
}

_busy = False                # 防重入：同一时刻只写一封


def now() -> dt.datetime:
    return dt.datetime.now(CST)


def today() -> dt.date:
    return now().date()


# ---- 设置 ------------------------------------------------------------------
async def get_settings() -> dict:
    doc = await tc.kv_get("letter_settings", "me")
    base = dict(DEFAULT_SETTINGS)
    if isinstance(doc, dict):
        base.update({k: doc[k] for k in base if k in doc})
    base["everyDays"] = _clean_days(base.get("everyDays"))
    base["hour"] = max(0, min(23, int(base.get("hour") or 20)))
    base["enabled"] = bool(base.get("enabled"))
    return base


def _clean_days(value) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return 3
    return n if n in (1, 2, 3, 7) else 3


async def save_settings(patch: dict) -> dict:
    current = await get_settings()
    if "enabled" in patch:
        current["enabled"] = bool(patch["enabled"])
    if "everyDays" in patch:
        current["everyDays"] = _clean_days(patch["everyDays"])
    if "hour" in patch:
        current["hour"] = max(0, min(23, int(patch["hour"] or 20)))
    current["updatedAt"] = storage.now_iso()
    await tc.kv_put("letter_settings", "me", current)
    return current


async def _put_settings(settings: dict) -> None:
    settings["updatedAt"] = storage.now_iso()
    await tc.kv_put("letter_settings", "me", settings)


# ---- 何时回 ----------------------------------------------------------------
def next_due(settings: dict, at: dt.datetime | None = None) -> dt.datetime | None:
    """下一封该什么时候写。没开启就返回 None。"""
    if not settings.get("enabled"):
        return None
    at = at or now()
    hour = int(settings.get("hour") or 20)
    last = settings.get("lastSentAt")
    if not last:
        return at  # 从没发过：现在就是最早的时候
    try:
        last_dt = dt.datetime.fromisoformat(str(last))
    except ValueError:
        return at
    if last_dt.tzinfo is None:
        last_dt = last_dt.replace(tzinfo=CST)
    due = (last_dt + dt.timedelta(days=int(settings.get("everyDays") or 3))).replace(
        hour=hour, minute=0, second=0, microsecond=0,
    )
    return due


def is_due(settings: dict, at: dt.datetime | None = None) -> bool:
    due = next_due(settings, at)
    return bool(due and (at or now()) >= due)


def _recently_tried(settings: dict, at: dt.datetime) -> bool:
    raw = settings.get("lastTriedAt")
    if not raw:
        return False
    try:
        tried = dt.datetime.fromisoformat(str(raw))
    except ValueError:
        return False
    if tried.tzinfo is None:
        tried = tried.replace(tzinfo=CST)
    return (at - tried).total_seconds() < RETRY_GAP_MINUTES * 60


# ---- 回哪篇 ----------------------------------------------------------------
async def candidates(today_: dt.date | None = None) -> list[dict]:
    """够旧、还没被回过的日记，带上打分所需的线索。

    先用摘要（日期）粗筛，再逐篇取全文打分——list_diaries 只给摘要，没有正文。
    """
    today_ = today_ or today()
    done = {str(x.get("date")) for x in await storage.list_letters()}
    out = []
    for row in await storage.list_diaries():
        date = str(row.get("date") or "")
        if not date or date in done or not row.get("preview"):
            continue
        try:
            when = dt.date.fromisoformat(date)
        except ValueError:
            continue
        days_ago = (today_ - when).days
        if days_ago < letter_engine.MIN_GAP_DAYS or days_ago > MAX_DAYS_AGO:
            continue
        text = letter_engine.day_text(await storage.get_diary(date))
        if not text:
            continue
        cands = letter_engine.candidates(text)
        if not cands:
            continue  # 没有可引用的句子，回了也没法落原话
        hits = scan_emotions(text)
        out.append({
            "date": date,
            "days_ago": days_ago,
            "cands": len(cands),
            "emotion": hits[0][1] if hits else "",
            "emotion_hits": len(hits),
            # 够旧优先，但封顶；情绪词多的更值得回；可引用句多的更容易写好
            "score": min(days_ago, 14) + 3 * len(hits) + 0.5 * len(cands),
        })
    return sorted(out, key=lambda x: (-x["score"], x["date"]))


def choose_writer(item: dict) -> str:
    """交给谁写：有情绪词按情绪映射，没有就交给拾遗。"""
    if item.get("emotion"):
        return letter_engine.BY_EMOTION.get(item["emotion"], letter_engine.DEFAULT_WRITER)
    return letter_engine.DEFAULT_WRITER


# ---- 写一封 ----------------------------------------------------------------
async def send_one(item: dict) -> dict:
    """真正动手写。返回存好的回信记录。"""
    date = item["date"]
    doc = await storage.get_diary(date)
    cid = choose_writer(item)
    character = character_engine.get_character(cid) or character_engine.get_character(
        letter_engine.DEFAULT_WRITER)
    if not character:
        raise RuntimeError("没有可用的角色")

    result = await letter_engine.write(date, doc, character, days_ago=int(item.get("days_ago") or 0))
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
        "auto": True,                      # 标明是 Agent 主动写的，不是你申请的
        "created_at": storage.now_iso(),
    }
    return await storage.save_letter(record)


# ---- 调度 ------------------------------------------------------------------
async def tick(at: dt.datetime | None = None) -> dict:
    """调度器每分钟调一次。返回 {sent, reason}，sent 是刚写好的那封（没有就 None）。"""
    global _busy
    at = at or now()
    if _busy:
        return {"sent": None, "reason": "busy"}

    settings = await get_settings()
    if not settings.get("enabled"):
        return {"sent": None, "reason": "disabled"}
    if len(await storage.list_letters()) >= letter_engine.MAX_LETTERS:
        return {"sent": None, "reason": "full"}
    if not is_due(settings, at):
        return {"sent": None, "reason": "not-due"}
    if _recently_tried(settings, at):
        return {"sent": None, "reason": "cooling"}

    _busy = True
    settings["lastTriedAt"] = at.isoformat()
    await _put_settings(settings)
    try:
        items = await candidates(at.date())
        if not items:
            settings["lastNote"] = "还没有够旧、可以回信的日记"
            await _put_settings(settings)
            return {"sent": None, "reason": "no-diary"}
        record = await send_one(items[0])
        settings["lastSentAt"] = at.isoformat()
        settings["lastNote"] = f"回信已写好：{items[0]['date']}"
        await _put_settings(settings)
        return {"sent": record, "reason": "sent"}
    except Exception as e:  # 失败只记账，不让循环崩
        settings["lastNote"] = f"写回信失败：{e}"
        await _put_settings(settings)
        return {"sent": None, "reason": "error", "error": str(e)}
    finally:
        _busy = False


async def run_forever() -> None:
    """常驻循环。异常一律吞掉——它不该把整个服务带走。"""
    while True:
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(TICK_SECONDS)


async def status() -> dict:
    """给前端看的调度状态：开没开、下次什么时候、还剩几篇可回。"""
    settings = await get_settings()
    due = next_due(settings)
    items = await candidates()
    letters = await storage.list_letters()
    return {
        **settings,
        "lastNote": _live_note(settings.get("lastNote"), {str(x.get("date")) for x in letters}),
        "nextDueAt": due.isoformat() if due else None,
        "due": is_due(settings),
        "waiting": len(items),
        "waitingDates": [x["date"] for x in items[:5]],
        "letters": len(letters),
        "maxLetters": letter_engine.MAX_LETTERS,
    }


def _live_note(note: str, written_dates: set[str]) -> str:
    """「回信已写好：某天」这类备注——那封信要是被收起来了，就别再显示。"""
    m = re.match(r"回信已写好：(\d{4}-\d{2}-\d{2})", str(note or ""))
    if m and m.group(1) not in written_dates:
        return ""
    return str(note or "")
