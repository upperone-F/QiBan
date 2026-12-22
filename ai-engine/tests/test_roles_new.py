"""特色角色回归：文学 / 科学 / 占卜 / 情绪分析 / 记忆回溯 / 文字游戏。

重点守三件事：新工具只读、占卜不预测、脚本 from 真的分析日记而不是召唤语。
"""
import asyncio

from fastapi.testclient import TestClient

from agent import character_engine, model_hub, script_engine, tools
from integrations import llm_client
from main import app

client = TestClient(app)
DATE = "2026-12-09"
NEW_ROLES = ("mobai", "gewu", "aqian", "zhiwei", "shiyi", "changhe")


def fake_model(monkeypatch, reply="我看到这一段了。"):
    """把模型换成录音机：既不联网，又能检查线索有没有真的送到模型面前。"""
    seen: list[str] = []

    async def fake_chat(messages, **kwargs):
        seen.append("\n".join(str(m.get("content") or "") for m in messages))
        return reply

    monkeypatch.setattr(llm_client, "chat", fake_chat)
    monkeypatch.setattr(model_hub, "available", lambda *a, **k: True)
    return seen


def run(name: str, **kwargs):
    return asyncio.run(tools.run(name, date=DATE, character_id="test", **kwargs))


def test_new_tools_are_role_scoped_and_readonly():
    names = {"lit.echo", "sci.lens", "divination.draw", "emotion.scan", "poem.cue"}
    assert names <= tools.ROLE_TOOLS
    for name in names:
        tool = tools.REGISTRY[name]
        assert tool.mode == "read", f"{name} 不该写任何东西"
        assert tool.target in ("asset", "context")
        assert name not in tools.allowed_for({"tools": []})
    # 没有任何工具能写用户日记这条边界不能被新工具破坏
    assert all(t.mode == "read" for t in tools.REGISTRY.values() if t.target == "user")


def test_lit_echo_only_serves_lines_from_library_with_source():
    seen = set()
    for text in ("今天很烦。", "终于跑通了。", "一个人待着。", "想家了。", "加班到十点。"):
        out = run("lit.echo", text=text)
        assert out["ok"] is True
        assert any(x["line"] == out["line"] for x in tools.LIT_LIBRARY)
        assert out["source"] and out["source"] in out["text"]
        seen.add(out["line"])
    assert len(seen) >= 2, "不同情绪应该挑到不同的句子"


def test_divination_is_deterministic_and_never_predicts():
    first = run("divination.draw", text="下周要做一个决定。")
    again = run("divination.draw", text="下周要做一个决定。")
    assert first["n"] == again["n"] and first["side"] == again["side"]
    assert first["disclaimer"] == tools.DIVINATION_NOTE
    assert tools.DIVINATION_NOTE in first["text"]
    assert first["n"] in {c["n"] for c in tools.DIVINATION_DECK}
    assert len(tools.DIVINATION_DECK) == 24
    # 牌面只有话头，没有吉凶、日期、涨跌这类断言
    banned = ("吉", "凶", "必", "一定会", "涨停", "病", "寿")
    for card in tools.DIVINATION_DECK:
        assert not any(b in card["up"] + card["rev"] for b in banned), card


def test_emotion_scan_reads_mixed_emotions_and_respects_negation():
    out = run("emotion.scan", text="表面上有点烦，但写完发现更多是舍不得；不过也没那么焦虑了。")
    assert out["top"] and out["second"]
    assert "焦虑" not in out["text"], "被否定的情绪不该算进来"
    assert "舍不得" in out["words"]

    plain = run("emotion.scan", text="今天天气不错，去公园走了走。")
    assert plain["top"] == "喜悦"

    negated = run("emotion.scan", text="其实不累，就是有点担心下周的事。")
    assert negated["top"] == "焦虑" and "累" not in negated["words"]


def test_sci_lens_and_poem_cue_stay_deterministic():
    lens = run("sci.lens", text="明明没做什么特别的事，晚上却累得不行。")
    assert lens["lens"] and lens["ask"] and lens["lens"] in lens["text"]
    assert {x["n"] for x in tools.SCI_LENSES} >= {lens["lens"]}
    # 视角只给追问，不给数字
    assert not any(ch.isdigit() for ch in lens["text"])

    cue = run("poem.cue", text="窗外的雨下了一整天。")
    assert cue["image"] in tools.POEM_IMAGES


def test_new_characters_are_valid_and_declare_their_tools():
    for cid in NEW_ROLES:
        char = character_engine.get_character(cid)
        assert char, f"缺少角色 {cid}"
        public = character_engine.public(char)
        assert public.get("intro", "").startswith("我是"), f"{cid} 自述要第一人称"
        assert public.get("summonText") and public.get("sample")
        assert script_engine.validate_script(char.get("script"), char) == [], cid

    assert character_engine.get_character("mobai")["tools"] == ["lit.echo"]
    assert character_engine.get_character("aqian")["tools"] == ["divination.draw"]
    assert character_engine.get_character("zhiwei")["tools"] == ["emotion.scan"]
    shiyi = character_engine.get_character("shiyi")
    assert shiyi.get("recall") is True
    assert any(s.get("tool") == "diary.search" for s in shiyi["script"]["onMention"])


def test_aqian_summon_passes_disclaimer_to_model(monkeypatch):
    seen = fake_model(monkeypatch, "签推到你面前了，仅供玩味。")
    r = client.post("/api/characters/aqian/summon", json={"date": DATE, "memory": False})
    assert r.status_code == 200
    replies = r.json()["replies"]
    assert len(replies) == 1 and not replies[0].get("card"), "只留一条模型回应"
    assert seen and tools.DIVINATION_NOTE in seen[0], "免责声明必须跟着线索进模型"
    memories = client.get("/api/characters/aqian/memories").json()["items"]
    assert memories and "抽到" in memories[0]["text"]


def test_zhiwei_summon_scans_the_diary_not_the_summon_line(monkeypatch):
    """from 生效：情绪切片必须来自日记正文，而不是那句召唤语。"""
    seen = fake_model(monkeypatch, "这一段里焦虑更重一些。")
    client.put(f"/api/diaries/{DATE}", json={
        "title": "周三",
        "blocks": [{"id": "u-1", "type": "user", "content": "今天一直很担心下周的事，整个人都绷着。"}],
    })
    r = client.post("/api/characters/zhiwei/summon", json={"date": DATE, "memory": False})
    assert r.status_code == 200
    replies = r.json()["replies"]
    assert len(replies) == 1 and not replies[0].get("card")
    assert seen, "情绪切片必须交给模型写回应"
    assert "焦虑" in seen[0] and "担心" in seen[0], "线索要来自日记正文"


def test_shiyi_never_invents_an_old_line(monkeypatch):
    """记忆关着时，拾遗不许引用任何旧句子。"""
    monkeypatch.setattr(character_engine.model_hub, "available", lambda *a, **k: False)
    client.put(f"/api/diaries/{DATE}", json={
        "title": "周三",
        "blocks": [{"id": "u-1", "type": "user", "content": "又是加班到十点的一天。"}],
    })
    r = client.post("/api/mentions", json={
        "diary_date": DATE, "block_id": "u-1", "request_id": "shiyi-1",
        "character_ids": ["shiyi"], "block_text": "又是加班到十点的一天。",
    })
    assert r.status_code == 200
    content = r.json()["reply"]["content"]
    assert content in character_engine.get_character("shiyi")["fallbacks"]["default"] + \
        character_engine.get_character("shiyi")["fallbacks"].get("negative", [])
    assert "「" not in content
