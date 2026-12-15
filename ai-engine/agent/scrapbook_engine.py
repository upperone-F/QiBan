"""手账编排：受限的编排器，不是自由 agent。

为什么不是自由 agent：手账的产出是一份严格 schema 的页面 JSON，价值在「挑」——
挑哪几段原话、挑哪句当引言、挑哪个版式和贴纸，而不在长链条的工具规划。
自由 agent 只会把延迟和不确定性拉长，原话还更容易被改写。

所以这里把职责拆开：
  1. 代码抽事实和候选（段落、句子、划线片段、情绪、地点、可行版式、可用贴纸）
  2. 模型只做选择 + 写少量自己的话（标题、红笔、页边、批注）
  3. 正文和引言由代码按序号原样填回，逐字保真不靠模型自觉
  4. 校验器把模型的选择收进可行域；模型不在线或乱选就走本地编排
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from agent import model_hub
from config import ROOT_DIR
from integrations import llm_client

KIT_FILE = ROOT_DIR / "server" / "journal-kit.json"
CATALOG_FILE = ROOT_DIR / "server" / "sticker-catalog.json"

# 站内手账纸真正实现了的版式 / 风格 / 贴纸类别，模型只能在这几个里选
SUPPORTED_LAYOUTS = ("column", "two", "margin", "bento", "letter", "timeline", "poster", "cover", "polaroid", "postcard")
PHOTO_LAYOUTS = ("cover", "polaroid", "postcard")
SUPPORTED_STYLES = ("qingmo", "swiss", "editorial", "mono", "sketch", "kraft", "xuan", "washi", "night", "receipt")
STICKER_CATS = ("shape", "word", "stamp", "pet", "memo")
STICKER_ANCHORS = ("ti", "p1", "qu", "pe", "tk")

SENT_SPLIT = re.compile(r"[。！？!?；;\n]+")
CLAUSE_SPLIT = re.compile(r"[，,、：:]+")
SPACE_RE = re.compile(r"[\s「」『』“”\"']")

MOOD_WORDS = {
    "low": ("难过", "沮丧", "焦虑", "崩溃", "烦", "累", "压力", "糟糕", "低落", "想哭", "绷着"),
    "warm": ("开心", "高兴", "喜欢", "温暖", "踏实", "安心", "幸福", "舒服", "放松", "开心"),
    "progress": ("搞定", "解决", "通过", "完成", "成功", "找到", "头绪", "进步", "顺"),
    "calm": ("平静", "慢慢", "安静", "发呆", "放空", "慢一点", "没关系", "也没关系"),
}
TURN_WORDS = ("但", "其实", "突然", "反而", "原来", "才发现", "不过", "幸好")
WEATHER_WORDS = ("雨", "晴", "风", "雪", "雾", "云", "降温", "闷热", "冷", "阴", "雷", "晚霞", "夜", "天黑")
PLACE_WORDS = ("咖啡馆", "巷口", "公司", "地铁", "公园", "书店", "食堂", "图书馆", "海边", "山上", "机场", "车站", "商场", "医院", "学校", "家里", "楼下", "街", "店")
TIME_RE = re.compile(r"(\d{1,2}\s*点|早上|清晨|中午|下午|傍晚|晚上|夜里|凌晨)")

_cache: dict[str, Any] = {}


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def kit() -> dict:
    if "kit" not in _cache:
        _cache["kit"] = _read_json(KIT_FILE, {"layouts": [], "styles": []})
    return _cache["kit"]


def catalog() -> list[dict]:
    if "catalog" not in _cache:
        _cache["catalog"] = (_read_json(CATALOG_FILE, {}) or {}).get("items") or []
    return _cache["catalog"]


def layout_menu(has_photos: bool) -> list[dict]:
    out = []
    for item in kit().get("layouts") or []:
        if item.get("id") not in SUPPORTED_LAYOUTS:
            continue
        if item["id"] in PHOTO_LAYOUTS and not has_photos:
            continue
        out.append({"id": item["id"], "name": item.get("name") or item["id"], "tag": item.get("tag") or ""})
    return out


def style_menu() -> list[dict]:
    out = []
    for item in kit().get("styles") or []:
        if item.get("id") in SUPPORTED_STYLES:
            out.append({"id": item["id"], "name": item.get("name") or item["id"], "tag": item.get("tag") or ""})
    return out


def sticker_menu() -> list[dict]:
    """给模型看的贴纸清单：只给站内画得出来的类别。"""
    out = []
    for item in catalog():
        if item.get("c") in STICKER_CATS:
            out.append({"c": item["c"], "k": item["k"], "n": item.get("n") or item["k"]})
    return out


def _norm(text: str) -> str:
    return SPACE_RE.sub("", str(text or ""))


def _score_sentence(text: str) -> float:
    n = len(text)
    score = 0.0
    if 8 <= n <= 46:
        score += 2.0
    elif n < 8:
        score -= 1.0
    if any(w in text for w in TURN_WORDS):
        score += 1.5
    for words in MOOD_WORDS.values():
        if any(w in text for w in words):
            score += 1.2
            break
    return score


def analyze(lines: list[str], title: str = "", photos: int = 0) -> dict:
    """把日记正文拆成模型可选的候选，所有原话都带序号。"""
    lines = [str(x).strip() for x in lines if str(x).strip()]
    sentences: list[dict] = []
    for pi, line in enumerate(lines):
        for part in SENT_SPLIT.split(line):
            text = part.strip()
            if len(text) >= 4:
                sentences.append({"i": len(sentences), "p": pi, "text": text})
    ranked = sorted(sentences, key=lambda s: -_score_sentence(s["text"]))
    quote_ids = [s["i"] for s in ranked[:4]]
    underlines: list[str] = []
    for s in ranked[:8]:
        for clause in CLAUSE_SPLIT.split(s["text"]):
            clause = clause.strip()
            if 3 <= len(clause) <= 14 and clause not in underlines:
                underlines.append(clause)
            if len(underlines) >= 8:
                break
        if len(underlines) >= 8:
            break
    mood_hits = {k: sum(1 for w in words if any(w in line for line in lines)) for k, words in MOOD_WORDS.items()}
    mood = max(mood_hits, key=lambda k: mood_hits[k]) if any(mood_hits.values()) else "calm"
    places = [w for w in PLACE_WORDS if any(w in line for line in lines)]
    weather = [w for w in WEATHER_WORDS if any(w in line for line in lines)]
    times = sorted({m.group(1) for line in lines for m in TIME_RE.finditer(line)})
    return {
        "title": str(title or "").strip(),
        "lines": lines,
        "paragraphs": [{"i": i, "text": t, "len": len(t)} for i, t in enumerate(lines)],
        "sentences": sentences,
        "quote_ids": quote_ids,
        "underlines": underlines,
        "mood": mood,
        "places": places[:4],
        "weather_words": weather[:4],
        "times": times[:6],
        "chars": sum(len(x) for x in lines),
        "photos": photos,
    }


SYSTEM = """你在帮她把今天写下的日记做成手账里的一页。日记是主角，这页要像从她写的话里长出来的。

硬规矩：
1. 正文和引言只能用给出的序号，正文由系统按序号原样填进去，你不能改写、概括或润色原话。
2. 你自己的话只能出现在 title、pen.text、pen.margin、ann，而且要短，像陪她过日子的人，不是编辑也不是心理咨询师。
3. pen.text 是红笔写的一句自己的话，里面必须用 [[原话片段]] 标出要划线的那几个字，片段必须逐字来自候选划线片段。
4. 贴纸只能从清单里选 c 和 k，最多 3 张，来自不同类别，b 只能填 ti/p1/qu/pe/tk。
5. layout 和 style 只能填清单里的 id。
6. 只输出一个 JSON 对象，不要解释、不要 Markdown 围栏。

输出结构：
{"title":"10字以内","at":"地点或空字符串","layout":"id","style":"id","p1":[段落序号],"quote":句子序号,
 "pen":{"text":"一句自己的话，[[划线片段]]","margin":"页边一句"},
 "ann":"可省略","mystk":[{"c":"类别","k":"键","b":"贴在哪块","t":"字贴上的字，可省略"}]}"""


def _prompt_user(facts: dict, prefs: dict) -> str:
    payload = {
        "日记标题": facts["title"],
        "段落": [{"i": p["i"], "原话": p["text"]} for p in facts["paragraphs"]],
        "候选引言": [{"i": i, "原话": facts["sentences"][i]["text"]} for i in facts["quote_ids"]],
        "候选划线片段": facts["underlines"],
        "情绪": facts["mood"],
        "提到的地点": facts["places"],
        "提到的天气": facts["weather_words"],
        "时间点": facts["times"],
        "字数": facts["chars"],
        "可选版式": layout_menu(facts["photos"] > 0),
        "可选风格": style_menu(),
        "可选贴纸": sticker_menu(),
    }
    if prefs.get("layout"):
        payload["指定版式"] = prefs["layout"]
    if prefs.get("style"):
        payload["指定风格"] = prefs["style"]
    if prefs.get("hint"):
        payload["她对这一页的要求"] = str(prefs["hint"])[:120]
    return json.dumps(payload, ensure_ascii=False)


def _extract(raw: str) -> dict:
    text = str(raw or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise RuntimeError("模型没有返回 JSON 对象")
    try:
        return json.loads(text[a:b + 1])
    except json.JSONDecodeError:
        return json.loads(re.sub(r",\s*([}\]])", r"\1", text[a:b + 1]))


def _index_list(value: Any, limit: int) -> list[int]:
    out = []
    for x in value if isinstance(value, list) else []:
        try:
            i = int(x)
        except (TypeError, ValueError):
            continue
        if 0 <= i < limit and i not in out:
            out.append(i)
    return out


def _default_layout(facts: dict) -> str:
    if facts["photos"]:
        return "cover"
    if facts["chars"] < 90:
        return "poster"
    if len(facts["lines"]) >= 4:
        return "two"
    return "column"


def _local_plan(facts: dict, prefs: dict) -> dict:
    """没有模型时的确定性编排：全部用原话，不编一句自己的话。"""
    first = facts["lines"][0] if facts["lines"] else ""
    title = (facts["title"] or CLAUSE_SPLIT.split(first)[0]).strip()[:10]
    quote = facts["quote_ids"][0] if facts["quote_ids"] else None
    underline = facts["underlines"][0] if facts["underlines"] else ""
    stickers = [{"c": "word", "k": "jinri", "b": "ti", "t": title or "今日"}]
    if facts["mood"] in ("warm", "calm"):
        stickers.append({"c": "shape", "k": "heart", "b": "p1"})
    elif facts["mood"] == "low":
        stickers.append({"c": "pet", "k": "sheep", "b": "p1"})
    else:
        stickers.append({"c": "shape", "k": "spark", "b": "p1"})
    return {
        "title": title,
        "at": facts["places"][0] if facts["places"] else "",
        "layout": prefs.get("layout") or _default_layout(facts),
        "style": prefs.get("style") or "qingmo",
        "p1": [p["i"] for p in facts["paragraphs"]],
        "quote": quote,
        "pen": {"text": f"[[{underline}]]" if underline else "", "margin": ""},
        "ann": "",
        "mystk": stickers,
    }


def _validate(plan: dict, facts: dict, prefs: dict) -> tuple[dict, list[str]]:
    """把模型的选择收进可行域：原话逐字、id 合法、长度受限。"""
    fixed: list[str] = []
    layouts = {x["id"] for x in layout_menu(facts["photos"] > 0)}
    styles = {x["id"] for x in style_menu()}
    stickers = {(s["c"], s["k"]) for s in sticker_menu()}
    haystack = _norm("".join(facts["lines"]))

    layout = str(plan.get("layout") or "").strip()
    if prefs.get("layout") in layouts:
        layout = prefs["layout"]
    elif layout not in layouts:
        fixed.append("版式不在可行范围")
        layout = _default_layout(facts)
    style = str(plan.get("style") or "").strip()
    if prefs.get("style") in styles:
        style = prefs["style"]
    elif style not in styles:
        fixed.append("风格不在可行范围")
        style = "qingmo"

    p1 = _index_list(plan.get("p1"), len(facts["paragraphs"])) or [p["i"] for p in facts["paragraphs"]]
    quote = plan.get("quote")
    try:
        quote = int(quote)
    except (TypeError, ValueError):
        quote = None
    if quote is None or not (0 <= quote < len(facts["sentences"])):
        if quote is not None:
            fixed.append("引言序号越界")
        quote = facts["quote_ids"][0] if facts["quote_ids"] else None

    pen = plan.get("pen") if isinstance(plan.get("pen"), dict) else {}
    pen_text = str(pen.get("text") or "").strip()[:60]
    marks = re.findall(r"\[\[(.+?)\]\]", pen_text)
    if marks and not all(_norm(m) in haystack for m in marks):
        fixed.append("红笔划线不是原话")
        keep = facts["underlines"][0] if facts["underlines"] else ""
        pen_text = f"[[{keep}]]" if keep else ""
    if not marks and facts["underlines"]:
        keep = facts["underlines"][0]
        pen_text = (pen_text + f" [[{keep}]]").strip()
    pen_margin = str(pen.get("margin") or "").strip()[:30]

    title = str(plan.get("title") or "").strip()[:14] or facts["title"][:14]
    at = str(plan.get("at") or "").strip()[:12]
    if at and _norm(at) not in haystack:
        fixed.append("地点不是日记里出现的")
        at = facts["places"][0] if facts["places"] else ""
    ann = str(plan.get("ann") or "").strip()[:30] if facts["photos"] else ""  # 批注是给照片写的，没照片就不留

    picks: list[dict] = []
    seen_cats: set[str] = set()
    for s in plan.get("mystk") if isinstance(plan.get("mystk"), list) else []:
        if not isinstance(s, dict):
            continue
        c, k = str(s.get("c") or ""), str(s.get("k") or "")
        if (c, k) not in stickers or c in seen_cats:
            continue
        seen_cats.add(c)
        picks.append({
            "c": c, "k": k,
            "b": str(s.get("b") or "tk") if str(s.get("b") or "tk") in STICKER_ANCHORS else "tk",
            "t": str(s.get("t") or "").strip()[:8],
        })
        if len(picks) >= 3:
            break

    return {
        "title": title, "at": at, "layout": layout, "style": style, "p1": p1,
        "quote": quote, "pen": {"text": pen_text, "margin": pen_margin},
        "ann": ann, "mystk": picks,
    }, fixed


def _build_doc(date: str, day: str, facts: dict, plan: dict, mode: str, steps: list[dict], degraded: str = "") -> dict:
    lines = facts["lines"]
    p1 = "\n\n".join(lines[i] for i in plan["p1"] if 0 <= i < len(lines))
    text: dict[str, Any] = {"p1": p1}
    if plan["quote"] is not None and 0 <= plan["quote"] < len(facts["sentences"]):
        text["quote"] = {"p": facts["sentences"][plan["quote"]]["text"], "t": ""}
    if plan["pen"]["text"]:
        text["pen"] = {"text": plan["pen"]["text"], "margin": plan["pen"]["margin"]}
    if plan["ann"]:
        text["ann"] = plan["ann"]
    # 没进正文和引言的原话做成小纸条，最多三张
    used = set(plan["p1"])
    chat = [
        {"w": "her", "t": "", "p": s["text"], "g": "diary", "ph": 0}
        for s in facts["sentences"] if s["p"] not in used and len(s["text"]) <= 40
    ][:3]
    doc = {
        "day": day, "date": date, "status": "done", "by": "me", "mode": mode,
        "title": plan["title"], "at": plan["at"], "layout": plan["layout"], "style": plan["style"],
        "text": text, "mystk": plan["mystk"], "chat": chat, "photos": [],
        "steps": steps, "ts": int(time.time() * 1000),
    }
    if degraded:
        doc["degraded"] = degraded
    return doc


async def compose(date: str, day: str, lines: list[str], title: str = "", prefs: dict | None = None) -> dict:
    """读正文 → 抽候选 → 模型选 → 校验 → 拼页。返回 {doc, mode, degraded}。"""
    prefs = prefs or {}
    facts = analyze(lines, title, photos=int(prefs.get("photos") or 0))
    if not facts["lines"]:
        raise ValueError("这天还没有正文，先写一段再做成手账")
    steps = [
        {"a": "读这天的日记", "b": f"{len(facts['lines'])} 段", "ok": True},
        {"a": "抽出原话候选", "b": f"{len(facts['sentences'])} 句", "ok": True},
    ]
    plan: dict | None = None
    mode = "local"
    degraded = ""
    if model_hub.available('build'):
        try:
            raw = await llm_client.chat(
                [{"role": "system", "content": SYSTEM},
                 {"role": "user", "content": _prompt_user(facts, prefs)}],
                temperature=0.6, max_tokens=700, json_mode=True, purpose="build",
            )
            plan, fixed = _validate(_extract(raw), facts, prefs)
            mode = "llm"
            steps.append({"a": "模型编排", "b": "选原话 · 选版式 · 贴贴纸", "ok": True})
            if fixed:
                steps.append({"a": "校验器修正", "b": "、".join(fixed)[:40], "ok": True})
        except Exception as e:  # 模型不在线或乱吐：退回本地编排，页面照常出
            degraded = str(e)[:120]
            plan = None
    if plan is None:
        plan, _ = _validate(_local_plan(facts, prefs), facts, prefs)
        steps.append({"a": "本地编排", "b": "模型没连上" if degraded else "未配模型", "ok": True})
    steps.append({"a": "逐字核对", "b": "正文与引言按序号原样填入", "ok": True})
    doc = _build_doc(date, day, facts, plan, mode, steps, degraded)
    return {"doc": doc, "mode": mode, "degraded": degraded or None, "facts": facts}
