"""OpenAI 兼容 chat/completions 调用。失败直接抛错，由角色引擎决定降级。"""
from __future__ import annotations

import httpx

from config import LLM_BASE_URL, LLM_API_KEY, LLM_MODEL, LLM_TIMEOUT


async def chat(
    messages: list[dict],
    *,
    temperature: float = 0.8,
    model: str | None = None,
    max_tokens: int = 400,
    json_mode: bool = False,
) -> str:
    if not LLM_BASE_URL or not LLM_API_KEY:
        raise RuntimeError("没有配置模型接口")
    payload = {
        "model": model or LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:  # DeepSeek / OpenAI 兼容接口都认这个字段，模型只吐 JSON
        payload["response_format"] = {"type": "json_object"}
    headers = {
        "Authorization": "Bearer " + LLM_API_KEY,
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=LLM_TIMEOUT, headers=headers) as client:
        r = await client.post(LLM_BASE_URL + "/chat/completions", json=payload)
    if not r.is_success:
        raise RuntimeError(f"模型 HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    try:
        return str(data["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("模型返回内容格式不对")
