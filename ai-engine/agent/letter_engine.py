"""角色回信：隔了几天，角色主动写一封短信，引用你过去日记里的原话。

规矩和手账编排一样——代码负责抽原话候选和校验，模型只负责挑一句、写几句自己的话。
被引用的那句由代码按序号原样填回；模型写的正文里不许出现引号，也不许把原话抄进去，
免得它顺手编出第二句「原话」。模型不在线或校验不过，就走本地模板。

和日记里的留言不同：留言不追问、不抢话；回信是隔了几天的开场白，可以问一句。
"""
from __future__ import annotations

import json
import re

from agent.tools import scan_emotions
from integrations import llm_client

MENTION_RE = re.compile(r"@[^\s@]+")
SENTENCE_RE = re.compile(r"[^。！？!?\n]+[。！？!?]?")
QUOTE_MARKS = ("「", "」", "『", "』", '"', "“", "”", "‘", "’")

# 哪种情绪交给谁回信：确定性映射，不让模型挑人
BY_EMOTION = {
    "焦虑": "zhiwei", "迷茫": "zhiwei", "自我怀疑": "zhiwei",
    "疲惫": "xiaoman", "委屈": "xiaoman", "孤独": "xiaoman", "愤怒": "xiaoman",
    "喜悦": "changhe", "期待": "changhe",
    "感激": "mobai", "平静": "mobai",
    "释然": "shiyi",
}
DEFAULT_WRITER = "shiyi"
MAX_LETTERS = 12
MIN_GAP_DAYS = 2


class NoQuote(ValueError):
    """这篇日记里没有够长、可以引用的句子——正常情况，不是故障。"""

LOCAL_BODY = {
    "zhiwei": "隔了几天再回头看这一句，情绪的层次比当天清楚一点。我不替它下结论，只把它摆在这儿。",
    "xiaoman": "这一句我记了好几天。不用急着解决它，先让它有个地方放着。",
    "changhe": "隔了几天，想接你这一句的下半句。你写的那半句我不动。",
    "mobai": "这一句有它自己的节奏。隔几天读，还是那句原话，只是读的人不一样了。",
    "shiyi": "这是你自己写下的话，我原样带回来给你看，一个字没添。",
}

RULES = (
    "这是用户几天前写下的日记，现在由你主动写一封短信。\n"
    "硬规矩：\n"
    "1. 只能从给出的候选句里挑一句来引用，写它的序号；不许改写、不许拼两句。\n"
    "2. body 写你自己的话，2–3 句，40–120 字；不要把被引用的那句抄进 body。\n"
    "3. body 里不许出现任何引号（「」『』\"\" 都算），也不许编造用户没写过的事。\n"
    "4. 不做诊断，不贴标签，不给建议清单。你不是心理咨询师。\n"
    "5. 可以问一个问题——回信本来就是一次开场白；但只问一个，且要问得具体。\n"
    "6. title 不超过 10 个字。\n"
    "只输出 JSON：{\"pick\": 序号, \"body\": \"正文\", \"title\": \"标题\"}"
)


def day_text(doc: dict) -> str:
    """只取用户正文，去掉 @角色 标记。"""
    parts = []
    for block in (doc or {}).get("blocks") or []:
        if isinstance(block, dict) and block.get("type") == "user":
            parts.append(MENTION_RE.sub("", str(block.get("content") or "")))
    return "\n".join(parts).strip()


def candidates(text: str) -> list[str]:
    """原话候选：够长、不是问句、去重。"""
    out = []
    for m in SENTENCE_RE.finditer(text):
        s = m.group(0).strip()
        if 6 <= len(s) <= 46 and not s.endswith(("？", "?")):
            out.append(s)
    return list(dict.fromkeys(out))[:8]


def writer_for(text: str) -> str:
    hits = scan_emotions(text)
    return BY_EMOTION.get(hits[0][1], DEFAULT_WRITER) if hits else DEFAULT_WRITER


def parse_json(raw: str) -> dict:
    s = str(raw or "").strip()
    s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("模型没返回 JSON")
    return json.loads(s[a:b + 1])


def _check(pick: int, body: str, cands: list[str]) -> None:
    if not 0 <= pick < len(cands):
        raise ValueError("挑的序号不在候选里")
    if not 4 <= len(body) <= 120:
        raise ValueError("正文长度不对")
    if any(q in body for q in QUOTE_MARKS):
        raise ValueError("正文里出现了引号")
    if cands[pick] in body:
        raise ValueError("正文把原话抄进去了")


async def write(date: str, doc: dict, character: dict, *, days_ago: int = 0) -> dict:
    """给 date 这天的日记写一封回信。返回 {quote, body, title, mode}。"""
    text = day_text(doc)
    cands = candidates(text)
    if not cands:
        raise NoQuote("这篇日记里没有够长、可以引用的句子")

    system = "\n".join([
        f"你是「{character.get('name', '伙伴')}」。",
        f"人格：{character.get('persona', '')}",
        f"说话风格：{character.get('style', '')}",
        RULES,
    ])
    user = "\n\n".join([
        f"这封回信写给 {date}（{days_ago} 天前）的日记。",
        f"那天的原话：\n{text}",
        "候选句（只能引用其中一句）：\n" + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(cands)),
    ])

    try:
        raw = await llm_client.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=float(character.get("temperature") or 0.7),
            max_tokens=320,
            json_mode=True,
            purpose="letter",
        )
        data = parse_json(raw)
        pick = int(data.get("pick") or 0) - 1
        body = str(data.get("body") or "").strip()
        title = str(data.get("title") or "").strip()[:10]
        _check(pick, body, cands)
        if not title:
            title = f"关于 {date}"
        quote, mode = cands[pick], "llm"
    except Exception:
        quote = cands[0]
        body = LOCAL_BODY.get(str(character.get("id")), LOCAL_BODY[DEFAULT_WRITER])
        title = f"关于 {date}"
        mode = "local"

    return {"quote": quote, "body": body, "title": title, "mode": mode}
