"""OpenAI 兼容 chat/completions 调用。失败直接抛错，由角色引擎决定降级。

配置来自模型中心（agent/model_hub.py）：每个用途（角色回应 / 手账排版 / 角色回信）
可以用不同的模型，用户在界面上随时换。模型中心没配任何东西时退回 .env。
"""
from __future__ import annotations

import httpx

from agent import model_hub
from config import LLM_TIMEOUT


async def chat(
    messages: list[dict],
    *,
    temperature: float = 0.8,
    model: str | None = None,
    max_tokens: int = 400,
    json_mode: bool = False,
    purpose: str = "reply",
    config: dict | None = None,
) -> str:
    cfg = config or model_hub.pick(purpose)
    if not cfg:
        raise RuntimeError("还没有配置模型接口")
    base_url = str(cfg.get("base_url") or "").rstrip("/")
    api_key = str(cfg.get("api_key") or "")
    name = model or str(cfg.get("model") or "")

    payload = {
        "model": name,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:  # 本地 Ollama 不需要 key
        headers["Authorization"] = "Bearer " + api_key

    async def post(body: dict) -> httpx.Response:
        async with httpx.AsyncClient(timeout=LLM_TIMEOUT, headers=headers) as client:
            return await client.post(base_url + "/chat/completions", json=body)

    r = await post({**payload, **({"response_format": {"type": "json_object"}} if json_mode else {})})
    if r.status_code == 400 and json_mode:
        # 不是所有兼容接口都认 response_format；退一步再来一次，别因为这个字段白白降级
        r = await post(payload)
    if not r.is_success:
        raise RuntimeError(f"模型 HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    try:
        return str(data["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("模型返回内容格式不对")
