"""运行配置。默认面向本机单用户演示，密钥只留在服务端。

用户只需在一个地方填 `LLM_API_KEY`，其余全部有默认值：
  - 模型接口默认 DeepSeek，可按需用 LLM_BASE_URL 覆盖（OpenAI 兼容接口均可）
  - 角色回应 / 手账排版默认同一模型，可用 REPLY_MODEL / BUILD_MODEL 单独指定
  - Tongye 后端 token 默认空，与 `JOURNAL_TOKEN=` 启动的 Node 后端一致
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
CHARACTERS_DIR = BASE_DIR / "characters"

try:  # 有 .env 就读；先项目根、再 ai-engine（后者不覆盖前者）
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env")
    load_dotenv(BASE_DIR / ".env")
except Exception:
    pass


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


# Tongye 原生后端：只用它做 JSON KV 与手账排版，不再让浏览器直接访问。
# 空 token 与 `JOURNAL_TOKEN= node server/journal-server.mjs` 的默认启动方式一致。
TONGYE_API_BASE = env("TONGYE_API_BASE", "http://127.0.0.1:8787/journal").rstrip("/")
TONGYE_TOKEN = env("TONGYE_TOKEN", "")

# 大模型：唯一必填的是 API Key；地址和模型都有默认值，留空即可。
LLM_BASE_URL = (env("LLM_BASE_URL") or env("OPENAI_BASE_URL") or "https://api.deepseek.com/v1").rstrip("/")
LLM_API_KEY = env("LLM_API_KEY") or env("OPENAI_API_KEY")
LLM_MODEL = env("LLM_MODEL") or env("OPENAI_MODEL") or "deepseek-chat"
REPLY_MODEL = env("REPLY_MODEL") or LLM_MODEL
BUILD_MODEL = env("BUILD_MODEL") or LLM_MODEL
LLM_TIMEOUT = float(env("LLM_TIMEOUT", "30"))

# 记忆默认关闭，由前端在邀请时显式开启
MEMORY_DAYS = int(env("MEMORY_DAYS", "7"))


def has_llm() -> bool:
    """只要填了 key 就走真模型；地址/模型都有默认值，不再要求用户填。"""
    return bool(LLM_API_KEY)
