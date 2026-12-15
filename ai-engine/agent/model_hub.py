"""模型中心：用户自己配模型。多套并存、随时切换、按用途分配。

配置存在 Tongye KV 的 `model_configs` 里，路由（哪个用途用哪套）存在 `model_routes`。
为了不让每次调用都读一次 KV，配置在启动时读进内存缓存，写操作后立刻刷新。

优先级：用途指定的配置 → 默认配置 → .env 兜底。
.env 永远保留——它既是初始值，也是「界面上一套都没配」时的退路。
"""
from __future__ import annotations

import storage
from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from integrations import tongye_client as tc

COLLECTION = "model_configs"
ROUTES_ID = "routes"

# OpenAI 兼容接口的常见供应商。选了预设就自动填地址，key 和模型名仍由用户填。
PROVIDERS = [
    {"id": "deepseek", "name": "DeepSeek", "baseUrl": "https://api.deepseek.com/v1",
     "models": ["deepseek-chat", "deepseek-reasoner"], "needKey": True},
    {"id": "siliconflow", "name": "硅基流动", "baseUrl": "https://api.siliconflow.cn/v1",
     "models": ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen2.5-7B-Instruct"], "needKey": True},
    {"id": "dashscope", "name": "通义千问", "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "models": ["qwen-plus", "qwen-turbo"], "needKey": True},
    {"id": "zhipu", "name": "智谱 GLM", "baseUrl": "https://open.bigmodel.cn/api/paas/v4",
     "models": ["glm-4-flash", "glm-4-plus"], "needKey": True},
    {"id": "moonshot", "name": "月之暗面 Kimi", "baseUrl": "https://api.moonshot.cn/v1",
     "models": ["moonshot-v1-8k", "moonshot-v1-32k"], "needKey": True},
    {"id": "openai", "name": "OpenAI", "baseUrl": "https://api.openai.com/v1",
     "models": ["gpt-4o-mini", "gpt-4o"], "needKey": True},
    {"id": "ollama", "name": "本地 Ollama", "baseUrl": "http://127.0.0.1:11434/v1",
     "models": ["qwen2.5:7b", "llama3.1"], "needKey": False},
    {"id": "custom", "name": "自定义地址", "baseUrl": "", "models": [], "needKey": True},
]

PURPOSES = {
    "reply": "角色回应",
    "build": "手账排版",
    "letter": "角色回信",
}

_cache: dict = {"configs": [], "routes": {}}


def provider(pid: str) -> dict:
    return next((p for p in PROVIDERS if p["id"] == pid), PROVIDERS[-1])


def mask(key: str) -> str:
    """接口返回给前端时用：只露头尾，中间一律打码。"""
    k = str(key or "")
    if not k:
        return ""
    if len(k) <= 8:
        return k[:2] + "••••"
    return f"{k[:4]}••••••••{k[-4:]}"


def public(cfg: dict) -> dict:
    """给前端看的配置：key 打码，不泄漏明文。"""
    return {**{k: v for k, v in cfg.items() if k != "api_key"}, "apiKey": mask(cfg.get("api_key"))}


# ---- 缓存 ------------------------------------------------------------------
async def refresh() -> dict:
    """把 KV 里的配置和路由读进内存。启动时和每次写操作后调用。"""
    global _cache
    rows = await tc.kv_list(COLLECTION)
    configs = [r["data"] for r in rows if isinstance(r.get("data"), dict)]
    routes_doc = await tc.kv_get(COLLECTION + "_routes", ROUTES_ID)
    routes = routes_doc if isinstance(routes_doc, dict) else {}
    _cache = {
        "configs": sorted(configs, key=lambda x: str(x.get("created_at") or "")),
        "routes": {k: str(v) for k, v in routes.items() if k in PURPOSES or k == "default"},
    }
    return _cache


def reset_cache() -> None:
    global _cache
    _cache = {"configs": [], "routes": {}}


def cached() -> dict:
    return _cache


def find(config_id: str) -> dict | None:
    return next((c for c in _cache["configs"] if str(c.get("id")) == str(config_id)), None)


def env_config() -> dict:
    """.env 里那套，永远可用，作为兜底。"""
    return {
        "id": "env", "name": ".env 默认", "provider": "custom",
        "base_url": LLM_BASE_URL, "api_key": LLM_API_KEY, "model": LLM_MODEL,
        "builtin": True,
    }


def usable(cfg: dict | None) -> bool:
    """有地址，且（需要 key 的供应商填了 key）。本地 Ollama 不需要 key。"""
    if not cfg or not str(cfg.get("base_url") or "").strip():
        return False
    if not str(cfg.get("model") or "").strip():
        return False
    return bool(str(cfg.get("api_key") or "").strip()) or not provider(str(cfg.get("provider")))["needKey"]


def pick(purpose: str = "reply") -> dict | None:
    """这个用途实际会用哪套配置。

    用途指定的 → 默认的 → 列表里第一套可用的 → .env 兜底。
    「第一套可用的」这一档是必要的：用户新配了一套模型却没去分配用途，
    应该直接生效，而不是悄悄退回 .env 让他以为配置没起作用。
    """
    routes = _cache["routes"]
    for cid in (routes.get(purpose), routes.get("default")):
        cfg = find(str(cid or ""))
        if usable(cfg):
            return cfg
    for cfg in _cache["configs"]:
        if usable(cfg):
            return cfg
    env = env_config()
    return env if usable(env) else None


def available(purpose: str = "reply") -> bool:
    return pick(purpose) is not None


# ---- 写操作 ----------------------------------------------------------------
async def save_config(cfg: dict) -> dict:
    """新增或更新。api_key 传空串或打码值时保留原来的 key。"""
    cid = str(cfg.get("id") or "").strip() or storage.new_id("md")
    old = find(cid)
    key = str(cfg.get("api_key") or "").strip()
    if old and (not key or "••" in key):
        key = str(old.get("api_key") or "")
    base = str(cfg.get("base_url") or "").strip().rstrip("/")
    pid = str(cfg.get("provider") or "custom")
    if not base and pid != "custom":
        base = provider(pid)["baseUrl"]
    if not base:
        raise ValueError("接口地址不能为空")
    model = str(cfg.get("model") or "").strip()
    if not model:
        raise ValueError("模型名不能为空")

    record = {
        "id": cid,
        "name": str(cfg.get("name") or "").strip() or provider(pid)["name"],
        "provider": pid,
        "base_url": base,
        "api_key": key,
        "model": model,
        "created_at": (old or {}).get("created_at") or storage.now_iso(),
        "updated_at": storage.now_iso(),
    }
    await tc.kv_put(COLLECTION, cid, record)
    await refresh()
    return record


async def delete_config(config_id: str) -> None:
    await tc.kv_delete(COLLECTION, config_id)
    routes = {k: v for k, v in _cache["routes"].items() if v != config_id}
    await tc.kv_put(COLLECTION + "_routes", ROUTES_ID, routes)
    await refresh()


async def set_route(purpose: str, config_id: str) -> dict:
    """把某个用途指给某套配置。传空串表示取消，交给默认或 .env。"""
    if purpose != "default" and purpose not in PURPOSES:
        raise ValueError(f"没有这个用途：{purpose}")
    routes = dict(_cache["routes"])
    if config_id:
        if not find(config_id):
            raise ValueError("没有这套配置")
        routes[purpose] = config_id
    else:
        routes.pop(purpose, None)
    await tc.kv_put(COLLECTION + "_routes", ROUTES_ID, routes)
    await refresh()
    return routes


def guess_provider(base_url: str) -> str:
    """按接口地址认出供应商，导入 .env 那套时用，省得它显示成「自定义地址」。"""
    host = str(base_url or "").lower()
    for p in PROVIDERS:
        if p["id"] != "custom" and p["baseUrl"] and p["baseUrl"].lower().rstrip("/") in host:
            return p["id"]
    return "custom"


async def import_env() -> dict | None:
    """.env 里有 key 就导入成一条配置，方便用户从界面接手。已存在就不重复导入。

    导入后它就是界面上的一条普通配置（builtin 置 False），不再是「兜底」。
    """
    env = env_config()
    if not usable(env):
        return None
    if any(c.get("id") == "env" for c in _cache["configs"]):
        return next(c for c in _cache["configs"] if c.get("id") == "env")
    record = {
        **env,
        "id": "env",
        "name": ".env 默认",
        "provider": guess_provider(env.get("base_url")),
        "builtin": False,
        "created_at": storage.now_iso(),
    }
    await tc.kv_put(COLLECTION, "env", record)
    await refresh()
    return record


def snapshot() -> dict:
    """给前端看的全貌：预设、配置（打码）、路由、每个用途实际在用哪套。"""
    active = {}
    for purpose in PURPOSES:
        cfg = pick(purpose)
        active[purpose] = ({"name": cfg.get("name"), "model": cfg.get("model"),
                            "id": cfg.get("id"), "source": "env" if cfg.get("builtin") else "hub"}
                           if cfg else None)
    return {
        "providers": PROVIDERS,
        "purposes": PURPOSES,
        "configs": [public(c) for c in _cache["configs"]],
        "routes": _cache["routes"],
        "active": active,
        "envReady": usable(env_config()),
    }
