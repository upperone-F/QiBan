"""把写好的日记编排成一页手账，再留在同一个产品里查看和编辑。

页面数据由我们自己的 KV（scrapbook_pages）持有，同时镜像写一份 Tongye 的 day/<M.D>，
这样旧页面和旧工具还能读到；用户在产品里改的排版放在 scrapbook_edits，重新排版不会覆盖。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import storage
from agent import scrapbook_engine as engine
from integrations import tongye_client as tc

router = APIRouter(prefix="/api", tags=["scrapbook"])

# 用户可改的是手账的「排版层」；日记原话由编排器按序号原样填入，不在这里改写。
# mystk 是用户在纸面上摆过的贴纸（拖动/旋转/放大/自己贴的），重新排版时留着。
EDITABLE = ("title", "style", "layout", "note", "mystk")


class ScrapbookEdit(BaseModel):
    title: str | None = None
    style: str | None = None
    layout: str | None = None
    note: str | None = None
    mystk: list[dict] | None = None


class ScrapbookBuild(BaseModel):
    layout: str | None = None
    style: str | None = None
    hint: str | None = None
    photos: int = 0


def day_key(date: str) -> str:
    return f"{int(date[5:7])}.{int(date[8:10])}"


# 贴纸只留纸面用得上的字段，坐标和角度夹在合理范围内，避免前端传来乱七八糟的值
STICKER_FIELDS = ("c", "k", "t", "b", "ci", "st", "x", "y", "r", "s", "u", "under")
STICKER_TEXT = ("c", "k", "t", "b")
STICKER_NUM = ("ci", "st", "x", "y", "r", "s")


def _clean_stickers(raw: list[dict]) -> list[dict]:
    out: list[dict] = []
    for item in raw[:80]:
        if not isinstance(item, dict) or not str(item.get("c") or ""):
            continue
        one: dict[str, Any] = {}
        for key in STICKER_FIELDS:
            if key not in item or item[key] is None:
                continue
            if key in STICKER_TEXT:
                one[key] = str(item[key])[:60]
            elif key in STICKER_NUM:
                try:
                    one[key] = float(item[key])
                except (TypeError, ValueError):
                    continue
                if key == "s":
                    one[key] = min(2.6, max(0.4, one[key]))
            elif key in ("u", "under"):
                one[key] = 1 if item[key] else 0
        out.append(one)
    return out


async def _edit(date: str) -> dict:
    doc = await tc.kv_get("scrapbook_edits", date)
    return doc if isinstance(doc, dict) else {}


async def touch_index(date: str, title: str = "") -> None:
    """侧边栏用的轻量索引，不碰 Node 的 day 底稿。"""
    await tc.kv_put("scrapbook_index", date, {
        "date": date,
        "day": day_key(date),
        "title": str(title or ""),
        "updatedAt": storage.now_iso(),
    })


async def _base_page(date: str) -> dict | None:
    """优先读我们编排出来的页；没有再退回 Tongye 的 day 底稿。"""
    own = await tc.kv_get("scrapbook_pages", date)
    if isinstance(own, dict) and own.get("text"):
        return own
    legacy = await tc.kv_get("day", day_key(date))
    return legacy if isinstance(legacy, dict) and legacy else None


async def page_for(date: str) -> dict | None:
    """编排出来的手账页 + 用户在产品内做的排版修改。"""
    base = await _base_page(date)
    if not base:
        return None
    edit = await _edit(date)
    page: dict[str, Any] = dict(base)
    for key in ("title", "style", "layout"):
        if edit.get(key):
            page[key] = edit[key]
    text = dict(base.get("text") or {})
    if edit.get("note"):
        text["note"] = edit["note"]
    page["text"] = text
    if isinstance(edit.get("mystk"), list):
        page["mystk"] = edit["mystk"]
    page["date"] = date
    page["edits"] = {key: edit[key] for key in EDITABLE if key in edit}
    return page


@router.get("/scrapbooks")
async def list_scrapbooks():
    rows = await tc.kv_list("scrapbook_index")
    items = []
    for row in rows:
        doc = row.get("data") or {}
        if not isinstance(doc, dict) or not doc.get("date"):
            continue
        items.append({
            "date": doc["date"],
            "day": doc.get("day") or day_key(doc["date"]),
            "title": doc.get("title") or "",
            "updatedAt": doc.get("updatedAt"),
        })
    return {"items": sorted(items, key=lambda x: str(x["date"]), reverse=True)}


@router.get("/scrapbook/kit")
async def scrapbook_kit():
    """站内手账纸画得出来的版式、风格和贴纸，前端编辑面板和模型用的是同一份。"""
    return {
        "layouts": engine.layout_menu(True),
        "styles": engine.style_menu(),
        "stickers": engine.sticker_menu(),
        "anchors": list(engine.STICKER_ANCHORS),
    }


@router.get("/scrapbook/{date}/exists")
async def scrapbook_exists(date: str):
    """日记页用它判断要不要给「查看手账」入口。读不到就当没有，不给日记页添乱。"""
    if not storage.valid_date(date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    try:
        return {"date": date, "exists": bool(await _base_page(date))}
    except Exception:
        return {"date": date, "exists": False}


@router.post("/scrapbook/{date}")
async def make_scrapbook(date: str, body: ScrapbookBuild | None = None):
    if not storage.valid_date(date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    prefs = body.model_dump() if body else {}
    doc = await storage.get_diary(date)
    lines = await storage.mirror_for_scrapbook(date, doc)
    if not lines:
        raise HTTPException(400, "这天还没有正文，先写一段再做成手账")
    try:
        result = await engine.compose(date, day_key(date), lines, doc.get("title") or "", prefs)
    except ValueError as e:
        raise HTTPException(400, str(e))
    page_doc = result["doc"]
    # 用户自己贴的、拖过的那几张贴纸，重排后仍然留在纸上
    edit = await _edit(date)
    kept = [s for s in (edit.get("mystk") or []) if isinstance(s, dict) and s.get("u")]
    if kept:
        page_doc["mystk"] = list(page_doc.get("mystk") or []) + kept
        edit["mystk"] = page_doc["mystk"]
        await tc.kv_put("scrapbook_edits", date, edit)
    await tc.kv_put("scrapbook_pages", date, page_doc)
    try:  # 镜像给 Tongye 的 day 底稿；写不进去也不影响站内手账
        await tc.kv_put("day", day_key(date), page_doc)
    except Exception:
        pass
    page = await page_for(date) or {}
    await touch_index(date, page.get("title") or "")
    return {
        "ok": 1, "date": date, "day": day_key(date),
        "mode": result["mode"], "title": page.get("title") or "",
        "steps": page_doc.get("steps") or [], "degraded": result.get("degraded"),
        "page": page,
    }


@router.get("/scrapbook/{date}/page")
async def read_scrapbook(date: str):
    if not storage.valid_date(date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    page = await page_for(date)
    if not page:
        raise HTTPException(404, "这天还没有手账，先写日记再做成手账")
    return page


@router.put("/scrapbook/{date}/page")
async def edit_scrapbook(date: str, body: ScrapbookEdit):
    if not storage.valid_date(date):
        raise HTTPException(400, "日期要写成 YYYY-MM-DD")
    if not await _base_page(date):
        raise HTTPException(404, "这天还没有手账，先做一本再编辑")
    edit = await _edit(date)
    for key in EDITABLE:
        value = getattr(body, key)
        if value is None:
            continue
        edit[key] = _clean_stickers(value) if key == "mystk" else value.strip()
    edit["date"] = date
    await tc.kv_put("scrapbook_edits", date, edit)
    page = await page_for(date)
    await touch_index(date, (page or {}).get("title") or "")
    return page
