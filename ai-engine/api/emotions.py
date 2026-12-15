"""情绪轨迹接口：按月返回每天的情绪词命中与汇总。"""
from __future__ import annotations

import datetime as dt
import re

from fastapi import APIRouter, HTTPException

from agent import emotion_trail

router = APIRouter(prefix="/api", tags=["emotions"])

MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
CST = dt.timezone(dt.timedelta(hours=8))


@router.get("/emotions")
async def read_emotions(month: str = ""):
    if not month:
        month = dt.datetime.now(CST).date().strftime("%Y-%m")
    if not MONTH_RE.match(month):
        raise HTTPException(400, "月份要写成 YYYY-MM")
    try:
        emotion_trail.month_range(month)
    except (ValueError, TypeError):
        raise HTTPException(400, "月份要写成 YYYY-MM")
    return await emotion_trail.month_trail(month)
