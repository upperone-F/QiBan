"""手账编排回归：候选抽取、逐字保真、校验器收窄、本地兜底、清单边界。"""
import asyncio
import json

from agent import scrapbook_engine as engine

LINES = [
    "今天下班比平时晚，走到巷口那家咖啡馆的时候，天已经全暗了。点了一杯热拿铁，28 块，坐在靠窗的位置看了一会儿雨。",
    "其实这周一直有点绷着，项目下周要中期检查，晚上躺在床上脑子还在转。但今晚坐着的时候突然觉得，慢一点好像也没关系。",
]
ALL = "".join(LINES)


def facts():
    return engine.analyze(LINES, "慢一点")


def test_analyze_gives_indexed_candidates():
    f = facts()
    assert [p["text"] for p in f["paragraphs"]] == LINES
    assert f["quote_ids"] and all(0 <= i < len(f["sentences"]) for i in f["quote_ids"])
    assert f["underlines"] and all(u in ALL for u in f["underlines"])
    assert "咖啡馆" in f["places"]


def test_local_plan_is_verbatim():
    f = facts()
    plan, _ = engine._validate(engine._local_plan(f, {}), f, {})
    doc = engine._build_doc("2026-12-08", "12.8", f, plan, "local", [])
    assert doc["text"]["p1"] == "\n\n".join(LINES)
    assert doc["text"]["quote"]["p"] in ALL
    marks = [m for m in doc["text"]["pen"]["text"].split("[[")[1:]]
    assert marks and all(m.split("]]")[0] in ALL for m in marks)


def test_validator_pulls_bad_choices_back():
    f = facts()
    bad = {
        "title": "很长很长很长很长很长很长的标题",
        "at": "火星",
        "layout": "routemap",
        "style": "chaos",
        "p1": [9],
        "quote": 99,
        "pen": {"text": "今天[[完全不存在的话]]", "margin": "页边"},
        "mystk": [
            {"c": "tape", "k": "nope", "b": "zz"},
            {"c": "shape", "k": "heart", "b": "p1"},
            {"c": "shape", "k": "star", "b": "p1"},
        ],
    }
    plan, fixed = engine._validate(bad, f, {})
    assert plan["layout"] in {x["id"] for x in engine.layout_menu(False)}
    assert plan["style"] in {x["id"] for x in engine.style_menu()}
    assert plan["p1"] == [0, 1]
    assert plan["quote"] in f["quote_ids"]
    assert plan["at"] == "咖啡馆"
    assert "完全不存在的话" not in plan["pen"]["text"]
    assert [s["c"] for s in plan["mystk"]] == ["shape"]
    assert len(plan["title"]) <= 14
    assert fixed


def test_layout_menu_needs_photos():
    without = {x["id"] for x in engine.layout_menu(False)}
    with_photos = {x["id"] for x in engine.layout_menu(True)}
    assert "column" in without
    assert "cover" not in without and "cover" in with_photos


def test_sticker_menu_only_supported_cats():
    assert {s["c"] for s in engine.sticker_menu()} <= set(engine.STICKER_CATS)


def test_compose_local_when_no_llm(monkeypatch):
    monkeypatch.setattr(engine.model_hub, "available", lambda *a, **k: False)
    r = asyncio.run(engine.compose("2026-12-08", "12.8", LINES, "慢一点", {}))
    assert r["mode"] == "local"
    assert r["doc"]["text"]["p1"] == "\n\n".join(LINES)
    assert r["doc"]["steps"][0]["a"] == "读这天的日记"


def test_compose_uses_model_selection_verbatim(monkeypatch):
    f = facts()
    quote = f["quote_ids"][0]

    async def fake_chat(messages, **kw):
        return json.dumps({
            "title": "慢一点", "at": "咖啡馆", "layout": "letter", "style": "kraft",
            "p1": [1], "quote": quote,
            "pen": {"text": "今晚[[慢一点好像也没关系]]", "margin": "雨还在下"},
            "mystk": [{"c": "pet", "k": "capy", "b": "p1"}],
        }, ensure_ascii=False)

    monkeypatch.setattr(engine.model_hub, "available", lambda *a, **k: True)
    monkeypatch.setattr(engine.llm_client, "chat", fake_chat)
    r = asyncio.run(engine.compose("2026-12-08", "12.8", LINES, "慢一点", {}))
    doc = r["doc"]
    assert r["mode"] == "llm"
    assert doc["layout"] == "letter" and doc["style"] == "kraft"
    assert doc["text"]["p1"] == LINES[1]
    assert doc["text"]["quote"]["p"] == f["sentences"][quote]["text"]
    assert doc["mystk"] == [{"c": "pet", "k": "capy", "b": "p1", "t": ""}]


def test_pinned_layout_and_style_win(monkeypatch):
    async def fake_chat(messages, **kw):
        return json.dumps({"title": "x", "layout": "poster", "style": "night", "p1": [0], "quote": 0})

    monkeypatch.setattr(engine.model_hub, "available", lambda *a, **k: True)
    monkeypatch.setattr(engine.llm_client, "chat", fake_chat)
    r = asyncio.run(engine.compose("2026-12-08", "12.8", LINES, "", {"layout": "two", "style": "mono"}))
    assert r["doc"]["layout"] == "two" and r["doc"]["style"] == "mono"


def test_model_failure_falls_back_to_local(monkeypatch):
    async def boom(messages, **kw):
        raise RuntimeError("模型 HTTP 500")

    monkeypatch.setattr(engine.model_hub, "available", lambda *a, **k: True)
    monkeypatch.setattr(engine.llm_client, "chat", boom)
    r = asyncio.run(engine.compose("2026-12-08", "12.8", LINES, "", {}))
    assert r["mode"] == "local"
    assert "500" in (r["degraded"] or "")
    assert r["doc"]["text"]["p1"] == "\n\n".join(LINES)
