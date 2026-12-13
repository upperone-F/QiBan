"""Tongye 陪伴日记 · 统一业务 API。启动：uvicorn main:app --reload --port 8000"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agent import character_engine
from api import characters, diaries, mentions, scrapbook
from config import (
    BUILD_MODEL, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL,
    REPLY_MODEL, TONGYE_API_BASE, has_llm,
)

app = FastAPI(title="Tongye 陪伴日记 API", version="1.1.0")


@app.on_event("startup")
async def load_custom_characters():
    try:
        await character_engine.init_custom()
    except Exception:
        pass  # KV 暂时不可用时，内置角色照常工作
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (diaries.router, characters.router, mentions.router, scrapbook.router):
    app.include_router(router)


def config_status() -> dict:
    """给前端/自己看的接入状态：填了 key 就是全通，不泄漏 key 本身。"""
    on = has_llm()
    return {
        "llm": on,
        "keySet": bool(LLM_API_KEY),
        "apiBase": LLM_BASE_URL,
        "model": LLM_MODEL if on else None,
        "replyModel": REPLY_MODEL if on else None,
        "buildModel": BUILD_MODEL if on else None,
        "features": {
            "characterReply": "llm" if on else "demo",
            "scriptedRoles": "on",
            "independentThreads": "on",
            "roleMemory": "on",
            "scrapbookBuild": "llm" if on else "demo",
            "memory": "on",
            "safety": "on",
        },
        "tongye": TONGYE_API_BASE,
    }


@app.get("/api/health")
async def health():
    return {"ok": 1, **config_status()}


@app.get("/api/config")
async def read_config():
    return config_status()


@app.exception_handler(RuntimeError)
async def runtime_error(request: Request, exc: RuntimeError):
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
