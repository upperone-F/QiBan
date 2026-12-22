"""PAL 式角色脚本执行器：await 取上下文 / learn 留下记忆 / 回应一律交给模型。

await 可以带 from：把前面某一步查到的内容（比如整页日记）当作这一步的输入，
这样情绪分析、选句、历史检索在「召唤」时分析的是日记本身，而不是召唤语。

脚本只负责「先查什么」：await 取线索、learn 留记忆；
print / card 只把内容并进线索，不再单独出一条留言。
每个角色每次只出一条回应，正文一律由模型写（respond / llm 步，
或把线索交给统一回应链），模型没连上时降级成角色自己的语气库短句。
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


def branch_of(ctx: dict, notes: list[str] | None = None) -> str:
    """把脚本查到的线索拼成给模型看的背景，并提醒事实以原文为准。"""
    lines = [
        f"{k}：{v.get('text', '')}" for k, v in ctx.items()
        if isinstance(v, dict) and str(k) not in ("date", "text", "previous", "name")
    ]
    lines += [f"脚本原文：{n}" for n in (notes or [])]
    lines = [x for x in lines if x.strip()]
    if lines:
        lines.append("以上线索由工具查得，其中涉及的事实（金额、天气、牌面、日期、引用）需要提到时原样采用，不要改写或编造。")
    return "\n".join(lines)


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
    """没有脚本的角色返回 None，调用方回退到普通 @ 回应。

    返回的 beats 恒为一条：要么是脚本里 respond / llm 步写出的模型回应，
    要么是脚本只查了线索、没写回应步时把线索交给统一回应链写出的模型回应。
    """
    script = character.get("script") or {}
    steps = script.get(trigger) if isinstance(script, dict) else None
    if not isinstance(steps, list) or not steps:
        return None

    guard = await response_guard(text)
    if guard:
        return {"beats": [{"content": guard, "kind": "text", "mode": "safety"}], "learned": 0, "mode": "safety"}

    ctx = {
        "date": date, "text": text, "previous": previous,
        "name": character.get("name", "伙伴"),
    }
    allowed = tools.allowed_for(character)
    beats: list[dict] = []
    notes: list[str] = []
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

        if op in ("print", "card"):
            # 不再单独出留言：内容并进线索，交给模型在回应里自然带到
            content = str(resolve(step.get("text", ""), ctx)).strip()
            if content:
                notes.append(content)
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
            branch = branch_of(ctx, notes)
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

    if not beats:
        # 脚本只查了线索、没写回应步：把线索交给统一回应链，回应照样由模型写
        from agent.character_engine import respond as _respond
        result = await _respond(
            character, text, date=date, previous=previous,
            memory_enabled=memory_enabled, context=previous, branch=branch_of(ctx, notes),
        )
        beats.append({
            "content": result.get("content", ""),
            "kind": result.get("responseType", "companion"),
            "mode": result.get("mode", "demo"),
        })

    beat = beats[0]  # 每个角色每次只留一条回应
    return {"beats": [beat], "learned": learned, "mode": beat.get("mode") or mode}


async def response_guard(text: str) -> str:
    if response_policy.decide(text)["safety"]:
        return response_policy.SAFETY_REPLY
    return ""
