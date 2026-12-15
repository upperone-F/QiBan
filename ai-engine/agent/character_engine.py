"""角色执行器：加载人格配置 → 判断回应类型 → 按需用工具 → 调模型 → 校验降级。"""
from __future__ import annotations

import hashlib
import json

from agent import prompt_builder, response_policy, tools
from agent import model_hub
from config import CHARACTERS_DIR
from integrations import llm_client

_characters: list[dict] | None = None
_custom: list[dict] = []
PUBLIC_FIELDS = (
    "id", "name", "avatar", "color", "intro", "tag", "category", "style",
    "summonText", "sample", "scene", "tools", "memory", "recall",
    "script", "temperature", "custom",
)


def load_characters() -> list[dict]:
    global _characters
    if _characters is not None:
        return _characters
    items = []
    for path in sorted(CHARACTERS_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and data.get("id"):
            data.setdefault("category", "陪伴聊天")
            items.append(data)
    _characters = items
    return items


def set_custom(items: list[dict]) -> None:
    """自建角色由 KV 载入，改动后立刻替换，内置角色不受影响。"""
    global _custom
    _custom = [c for c in items if isinstance(c, dict) and c.get("id")]


def all_characters() -> list[dict]:
    built = [c for c in load_characters() if c.get("id") not in {x.get("id") for x in _custom}]
    return built + _custom


def public(character: dict) -> dict:
    return {k: character.get(k) for k in PUBLIC_FIELDS if k in character}


async def init_custom() -> None:
    import storage
    set_custom(await storage.custom_characters())


def get_character(character_id: str):
    return next((c for c in all_characters() if c.get("id") == character_id), None)


def fallback(character: dict, decision: dict, text: str) -> str:
    """无模型或调用失败时，用角色自己的语气库给一条确定性回应。"""
    pools = character.get("fallbacks") or {}
    topic = decision.get("topic") or "default"
    items = pools.get(topic) or pools.get("default") or ["我把这段记下来了，先陪你待一会儿。"]
    if not isinstance(items, list) or not items:
        items = ["我把这段记下来了，先陪你待一会儿。"]
    seed = int(hashlib.md5((str(character.get("id")) + str(text)).encode("utf-8")).hexdigest(), 16)
    return str(items[seed % len(items)])


async def respond(character: dict, text: str, *, date: str, previous: str = "",
                  memory_enabled: bool = False, context: str = "", branch: str = "") -> dict:
    decision = response_policy.decide(text)
    if decision["safety"]:
        return {
            "content": response_policy.SAFETY_REPLY,
            "mode": "safety",
            "responseType": "safety",
            "topic": "negative",
        }

    snippets: list[str] = []
    character_id = str(character.get("id") or "")
    memory_on = bool((character.get("memory") or {}).get("enabled"))
    if memory_enabled and memory_on:
        diary_ctx = await tools.run("diary.recent", date=date, character_id=character_id,
                                    memory_enabled=True, limit=3)
        mem_ctx = await tools.run("memory.list", date=date, character_id=character_id, memory_enabled=True)
        snippets = [str(x) for x in (diary_ctx.get("lines") or [])]
        snippets += [str(m.get("text") or "") for m in (mem_ctx.get("items") or []) if isinstance(m, dict)]
    if memory_enabled and character.get("recall"):
        search = await tools.run(
            "diary.search", date=date, text=text, character_id=character_id,
            memory_enabled=True, recall=True, limit=5,
        )
        snippets += [str(x) for x in (search.get("lines") or [])]
    snippets = [s for s in snippets if s][:6]

    messages = prompt_builder.build(
        character, text, date=date, previous=previous,
        memories=snippets, mode=decision["type"], context=context, branch=branch,
    )
    degraded = None
    if model_hub.available('reply'):
        try:
            raw = await llm_client.chat(messages, temperature=float(character.get("temperature") or 0.8), purpose="reply")
            content = response_policy.clean(raw, decision["type"])
            if content:
                return {
                    "content": content, "mode": "llm", "responseType": decision["type"],
                    "topic": decision["topic"], "memories": snippets,
                }
            degraded = "模型返回了空回应"
        except Exception as exc:  # 出错不丢日记，退回角色短句
            degraded = str(exc)

    return {
        "content": fallback(character, decision, text),
        "mode": "demo", "responseType": decision["type"], "topic": decision["topic"],
        "memories": snippets, "degraded": degraded,
    }


async def respond_with_safety(character: dict, text: str, **kwargs) -> dict | None:
    """高风险表达不进模型，也不跑脚本；直接返回统一安全回应。"""
    from agent import response_policy
    if response_policy.decide(text)["safety"]:
        return {"content": response_policy.SAFETY_REPLY, "mode": "safety",
                "responseType": "safety", "topic": "negative"}
    return None
