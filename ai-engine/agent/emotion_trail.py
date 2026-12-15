"""情绪轨迹：把知微那套情绪词库用在时间轴上，按天攒出一个月的心情分布。

只做统计，不做诊断，也不调用模型——每一格都来自用户原话里真实出现过的情绪词，
词库、否定和歧义规则与 emotion.scan 完全共用（见 tools.scan_emotions）。
"""
from __future__ import annotations

import calendar
import datetime as dt
import re

from agent.tools import scan_emotions
from integrations import tongye_client as tc

MENTION_RE = re.compile(r"@[^\s@]+")


def day_text(doc: dict) -> str:
    """只取用户正文，去掉 @角色 标记——角色名不是情绪线索。"""
    parts = []
    for block in (doc or {}).get("blocks") or []:
        if isinstance(block, dict) and block.get("type") == "user":
            parts.append(MENTION_RE.sub("", str(block.get("content") or "")))
    return "\n".join(parts).strip()


def month_range(month: str) -> tuple[dt.date, dt.date]:
    year, mon = (int(x) for x in month.split("-"))
    last_day = calendar.monthrange(year, mon)[1]
    return dt.date(year, mon, 1), dt.date(year, mon, last_day)


async def month_trail(month: str) -> dict:
    """month 形如 2026-12。返回这个月每一天 + 汇总。"""
    first, last = month_range(month)

    rows = await tc.kv_list("entries")
    by_date: dict[str, dict] = {}
    for row in rows:
        doc = row.get("data")
        if isinstance(doc, dict) and doc.get("date"):
            by_date[str(doc["date"])] = doc

    days = []
    counts: dict[str, int] = {}
    written = with_emotion = total_chars = 0
    cursor = first
    while cursor <= last:
        key = cursor.isoformat()
        doc = by_date.get(key)
        text = day_text(doc) if doc else ""
        chars = len("".join(text.split()))
        hits = scan_emotions(text) if text else []

        if doc:
            written += 1
            total_chars += chars
        if hits:
            with_emotion += 1
            for _score, name, _words in hits:
                counts[name] = counts.get(name, 0) + 1

        days.append({
            "date": key,
            "written": bool(doc),
            "chars": chars,
            "top": hits[0][1] if hits else "",
            "second": hits[1][1] if len(hits) > 1 else "",
            "words": [w for _s, _n, ws in hits for w in ws],
            "items": [{"emotion": n, "score": s, "words": ws} for s, n, ws in hits],
        })
        cursor += dt.timedelta(days=1)

    ranking = [{"emotion": n, "days": c} for n, c in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]
    top = ranking[0]["emotion"] if ranking else ""

    if not written:
        line = "这个月还没有写过日记。"
    elif not with_emotion:
        line = f"这个月写了 {written} 天，原话里没有出现明显的情绪词，更像在陈述事情。"
    else:
        line = (f"这个月写了 {written} 天，其中 {with_emotion} 天能从原话里认出情绪词；"
                f"出现最多的是「{top}」。")

    return {
        "month": month,
        "days": days,
        "summary": {
            "written": written,
            "withEmotion": with_emotion,
            "chars": total_chars,
            "counts": ranking,
            "top": top,
            "line": line,
        },
    }
