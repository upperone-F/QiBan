"""PAL 式角色脚本执行器：await 取上下文 / print 精准输出 / learn 留下记忆。

await 可以带 from：把前面某一步查到的内容（比如整页日记）当作这一步的输入，
这样情绪分析、选句、历史检索在「召唤」时分析的是日记本身，而不是召唤语。

脚本只描述「先做什么、再说什么」，不直接写数据库以外的任何东西；
每一步都可降级，模型没连上也能把角色动作走完。
"""
from __future__ import annotations

import re

from agent import response_policy, tools
from agent import model_hub
from integrations import llm_client

OPS = {"await", "print", "card", "learn", "llm", "respond"}
PLACEHOLDER = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


def _lookup(ctx: dict, path: str):
    node = ctx
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return ""
        node = node[part]
    return "" if node is None else node


def resolve(value, ctx: dict):
    if isinstance(value, str):
        return PLACEHOLDER.sub(lambda m: str(_lookup(ctx, m.group(1))), value)
    if isinstance(value, dict):
        return {k: resolve(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, ctx) for v in value]
    return value


def validate_script(script, character: dict | None = None) -> list[str]:
    """只开放安全动作，并校验工具存在性与角色授权，避免脚本变成任意代码执行。"""
    errors = []
    if script is None:
        return errors
    if not isinstance(script, dict):
        return ["脚本必须是一个对象"]
    allowed = tools.allowed_for(character) if character is not None else None
    for trigger, steps in script.items():
        if trigger not in ("onSummon", "onMention"):
            errors.append(f"不支持的触发点：{trigger}")
            continue
        if not isinstance(steps, list) or len(steps) > 20:
            errors.append(f"{trigger} 只能是最多 20 步的列表")
            continue
        for step in steps:
            if not isinstance(step, dict) or step.get("op") not in OPS:
                errors.append(f"{trigger} 里有不支持的动作")
                continue
            if step["op"] == "await":
                name = str(step.get("tool") or "")
                if name not in tools.REGISTRY:
                    errors.append(f"工具不存在：{name}")
                elif allowed is not None and name not in allowed:
                    errors.append(f"角色未授权这个工具：{name}")
            if step["op"] in ("print", "card", "learn", "llm") and not str(step.get("text") or step.get("instruction") or "").strip():
                errors.append(f"{trigger} 有一步没有内容")
            if step["op"] == "respond" and not str(step.get("text") or step.get("instruction") or "").strip():
                errors.append(f"{trigger} 的 respond 步缺少提示")
    return errors


async def run(character: dict, trigger: str, *, date: str, text: str = "",
              previous: str = "", memory_enabled: bool = False,
              city: str = "") -> dict | None:
    """没有脚本的角色返回 None，调用方回退到普通 @ 回应。"""
    script = character.get("script") or {}
    steps = script.get(trigger) if isinstance(script, dict) else None
    if not isinstance(steps, list) or not steps:
        return None

    guard = await response_guard(text)
    if guard:
        return {"beats": [{"content": guard, "kind": "text", "mode": "safety"}], "learned": 0, "mode": "script"}

    ctx = {
        "date": date, "text": text, "previous": previous,
        "name": character.get("name", "伙伴"),
    }
    allowed = tools.allowed_for(character)
    beats: list[dict] = []
    learned = 0
    mode = "script"

    for step in steps[:20]:
        op = step.get("op")
        if op == "await":
            name = str(step.get("tool") or "")
            if name not in allowed:
                result = {"ok": False, "text": ""}
            else:
                # from：让这一步分析前面某一步查到的内容（比如整页日记），而不是召唤语
                source = str(step.get("from") or "")
                if source:
                    node = ctx.get(source)
                    tool_text = str(node.get("text") or "") if isinstance(node, dict) else str(node or "")
                else:
                    tool_text = text
                result = await tools.run(
                    name, date=date, text=tool_text,
                    character_id=str(character.get("id") or ""),
                    memory_enabled=memory_enabled,
                    recall=bool(character.get("recall")),
                    city=city,
                    limit=int(step.get("limit") or 3),
                )
            if not isinstance(result, dict):
                result = {"ok": False, "text": ""}
            alias = str(step.get("as") or step.get("tool") or "result").replace(".", "_")
            ctx[alias] = result
            ctx[alias + "Text"] = result.get("text", "")
            continue

        if op == "print":
            content = str(resolve(step.get("text", ""), ctx)).strip()
            if content:
                beats.append({"content": content, "kind": "text", "mode": "script"})
            continue

        if op == "card":
            content = str(resolve(step.get("text", ""), ctx)).strip()
            if content:
                beats.append({
                    "content": content, "kind": "card", "mode": "script",
                    "card": {
                        "kind": step.get("kind") or "note",
                        "title": str(resolve(step.get("title") or "便签", ctx)),
                        "text": content,
                        "data": resolve(step.get("data") or {}, ctx),
                    },
                })
            continue

        if op == "learn":
            content = str(resolve(step.get("text", ""), ctx)).strip()
            if content:
                import storage
                await storage.save_memory({
                    "character_id": str(character.get("id") or ""),
                    "kind": str(step.get("kind") or "fact"),
                    "date": date, "text": content,
                })
                learned += 1
            continue

        if op == "respond":
            # 差异化分支：前面 await 到的线索交给统一回应链，安全/清洗/降级都不重写。
            from agent.character_engine import respond as _respond
            branch = "\n".join(
                f"{k}：{v.get('text', '')}" for k, v in ctx.items()
                if isinstance(v, dict) and str(k) not in ("date", "text", "previous", "name")
            )
            hint = str(resolve(step.get("text") or step.get("instruction") or "", ctx)).strip()
            if hint:
                branch = (branch + "\n" + hint).strip()
            result = await _respond(
                character, text, date=date, previous=previous,
                memory_enabled=memory_enabled, context=previous, branch=branch,
            )
            beats.append({
                "content": result.get("content", ""),
                "kind": result.get("responseType", "companion"),
                "mode": result.get("mode", "demo"),
            })
            if result.get("degraded"):
                mode = "demo"
            continue

        if op == "llm":
            instruction = str(resolve(step.get("instruction", ""), ctx)).strip()
            raw = ""
            if model_hub.available('reply'):
                messages = [
                    {"role": "system", "content": (
                        f"你是「{character.get('name', '伙伴')}」，{character.get('persona', '')} "
                        f"说话风格：{character.get('style', '')}。"
                        "只输出角色回应正文，不加名字、引号或标题；不编造没发生过的事。"
                    )},
                    {"role": "user", "content": "\n\n".join([
                        f"日期：{date}", f"这次看到的日记段落或追问：\n{text}",
                        instruction,
                        "执行时拿到的上下文：\n" + "\n".join(
                            f"{k}：{v.get('text', '')}" for k, v in ctx.items() if isinstance(v, dict)
                        ),
                        (f"这个角色线程里前面说过（不要重复）：\n{previous[-800:]}" if previous else ""),
                    ])},
                ]
                try:
                    raw = await llm_client.chat(messages, temperature=float(character.get("temperature") or 0.8), purpose="reply")
                except Exception:
                    raw = ""
            content = response_policy.clean(raw, "advice") if raw else ""
            if not content:
                from agent.character_engine import fallback
                content = fallback(character, {"topic": response_policy.decide(text)["topic"]}, text)
                mode = "demo"
            beats.append({"content": content, "kind": "text", "mode": "llm" if raw else mode})
            continue

    return {"beats": beats, "learned": learned, "mode": mode}


async def response_guard(text: str) -> str:
    if response_policy.decide(text)["safety"]:
        return response_policy.SAFETY_REPLY
    return ""
