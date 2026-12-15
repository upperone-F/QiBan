"""模型中心接口：用户自己配模型，多套并存、随时切换、按用途分配。

返回给前端的 key 一律打码（model_hub.public），明文只留在服务端。
"""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from agent import model_hub
from integrations import llm_client

router = APIRouter(prefix="/api/models", tags=["models"])


class ConfigIn(BaseModel):
    id: str = ""
    name: str = ""
    provider: str = "custom"
    base_url: str = ""
    api_key: str = ""
    model: str = ""


class RouteIn(BaseModel):
    purpose: str
    config_id: str = ""


@router.get("")
async def read_models():
    return model_hub.snapshot()


@router.post("")
async def create_config(body: ConfigIn):
    try:
        record = await model_hub.save_config(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {**model_hub.snapshot(), "saved": model_hub.public(record)}


@router.put("/{config_id}")
async def update_config(config_id: str, body: ConfigIn):
    if not model_hub.find(config_id):
        raise HTTPException(404, "没有这套配置")
    try:
        record = await model_hub.save_config({**body.model_dump(), "id": config_id})
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {**model_hub.snapshot(), "saved": model_hub.public(record)}


@router.delete("/{config_id}")
async def remove_config(config_id: str):
    if not model_hub.find(config_id):
        raise HTTPException(404, "没有这套配置")
    await model_hub.delete_config(config_id)
    return model_hub.snapshot()


@router.post("/route")
async def set_route(body: RouteIn):
    try:
        await model_hub.set_route(body.purpose, body.config_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return model_hub.snapshot()


@router.post("/import-env")
async def import_env():
    record = await model_hub.import_env()
    return {**model_hub.snapshot(), "imported": model_hub.public(record) if record else None}


@router.post("/{config_id}/test")
async def test_config(config_id: str):
    """真调一次模型，确认这套配置能不能用。返回耗时和模型的回话。

    直接把配置传给调用层，不改动用户自己的用途分配。
    """
    cfg = model_hub.find(config_id)
    if not cfg:
        raise HTTPException(404, "没有这套配置")
    if not model_hub.usable(cfg):
        raise HTTPException(400, "这套配置还缺地址、模型名或密钥")

    started = time.perf_counter()
    try:
        text = await llm_client.chat(
            [{"role": "user", "content": "请只回复两个字：可以"}],
            temperature=0.1, max_tokens=16, config=cfg,
        )
    except Exception as e:
        return {"ok": False, "error": str(e)[:300], "model": cfg.get("model")}

    return {
        "ok": True,
        "model": cfg.get("model"),
        "latencyMs": round((time.perf_counter() - started) * 1000),
        "sample": str(text or "").strip()[:60],
    }
