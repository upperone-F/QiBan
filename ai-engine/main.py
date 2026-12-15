"""Tongye 陪伴日记 · 统一业务 API。启动：uvicorn main:app --reload --port 8000"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agent import character_engine, letter_agent, model_hub
from api import characters, diaries, emotions, letters, mentions, models, scrapbook
from config import LLM_API_KEY, LLM_BASE_URL, TONGYE_API_BASE


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时：加载自建角色，然后让回信 Agent 在后台自己跑起来。"""
    try:
        await character_engine.init_custom()
    except Exception:
        pass  # KV 暂时不可用时，内置角色照常工作
    try:
        await model_hub.refresh()  # 把用户配的模型读进内存；读不到就退回 .env
    except Exception:
        pass
    scheduler = asyncio.create_task(letter_agent.run_forever())
    try:
        yield
    finally:
        scheduler.cancel()
        try:
            await scheduler
        except (asyncio.CancelledError, Exception):
            pass


app = FastAPI(title="Tongye 陪伴日记 API", version="1.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (diaries.router, characters.router, mentions.router, scrapbook.router,
               emotions.router, letters.router, models.router):
    app.include_router(router)


def config_status() -> dict:
    """给前端/自己看的接入状态：填了 key 就是全通，不泄漏 key 本身。"""
    on = model_hub.available("reply")
    return {
        "llm": on,
        "keySet": bool(LLM_API_KEY),
        "apiBase": LLM_BASE_URL,
        "model": (model_hub.pick("reply") or {}).get("model") if on else None,
        "replyModel": (model_hub.pick("reply") or {}).get("model") if on else None,
        "buildModel": (model_hub.pick("build") or {}).get("model") if on else None,
        "letterModel": (model_hub.pick("letter") or {}).get("model") if on else None,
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
