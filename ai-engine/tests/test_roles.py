"""Zigi 式角色能力回归：脚本召唤、同段多 @、独立线程、记忆与自建角色。"""
from fastapi.testclient import TestClient

from agent import model_hub, tools
from integrations import llm_client
from main import app

client = TestClient(app)
DATE = "2026-12-06"


def fake_model(monkeypatch, reply="我看到这一段了。", available=True):
    """把模型换成录音机：既不联网，又能检查线索有没有真的送到模型面前。"""
    seen: list[str] = []

    async def fake_chat(messages, **kwargs):
        seen.append("\n".join(str(m.get("content") or "") for m in messages))
        return reply

    monkeypatch.setattr(llm_client, "chat", fake_chat)
    monkeypatch.setattr(model_hub, "available", lambda *a, **k: available)
    return seen


def put_diary():
    assert client.put(f"/api/diaries/{DATE}", json={
        "title": "周五",
        "blocks": [
            {"id": "u-1", "type": "user", "content": "今天花了 32 元吃晚饭，终于把 bug 解决了。"},
            {"id": "u-2", "type": "user", "content": "想练一句英文。"},
        ],
    }).status_code == 200


def test_01_marketplace_has_scripted_roles():
    items = client.get("/api/characters").json()["items"]
    by_id = {c["id"]: c for c in items}
    assert {"weather", "oldies", "english", "ben", "peter", "bagel"} <= set(by_id)
    assert by_id["weather"]["category"] == "生活助手"
    assert by_id["ben"]["script"]["onMention"]


def test_02_multi_mention_one_block_independent_replies():
    put_diary()
    result = client.post("/api/mentions", json={
        "diary_date": DATE, "block_id": "u-1", "request_id": "multi-1",
        "character_ids": ["xiaoman", "axu"], "block_text": "今天花了 32 元吃晚饭，终于把 bug 解决了。",
    }).json()
    replies = result["replies"]
    assert {r["character_id"] for r in replies} == {"xiaoman", "axu"}
    assert all(r["reply_to_block_id"] == "u-1" for r in replies)
    dup = client.post("/api/mentions", json={
        "diary_date": DATE, "block_id": "u-1", "request_id": "multi-1",
        "character_ids": ["xiaoman", "axu"],
    }).json()
    assert dup["duplicate"] is True
    threads = client.get(f"/api/threads/{DATE}").json()["threads"]
    assert len(threads) == 2
    assert all(len(t["items"]) == 1 for t in threads)


def test_03_summon_runs_pal_script_then_one_model_reply(monkeypatch):
    put_diary()
    seen = fake_model(monkeypatch, "北京今天晴，12℃，出门带件薄外套。")

    async def fake_weather(date, city):
        return {"ok": True, "city": city or "北京", "temp": "12℃", "range": "8~15℃",
                "summary": "北京今天晴，12℃。", "outfit": "穿件薄外套。"}

    monkeypatch.setattr(tools, "_weather", fake_weather)
    result = client.post("/api/characters/weather/summon", json={"date": DATE, "city": "北京"})
    assert result.status_code == 200
    replies = result.json()["replies"]
    assert len(replies) == 1, "脚本只查线索，留言只有模型那一条"
    assert not replies[0].get("card"), "不再出脚本动作卡"
    assert replies[0]["mode"] == "llm"
    assert replies[0]["reply_to_block_id"] == ""
    assert seen and "12℃" in seen[0], "天气线索必须送到模型面前"
    doc = client.get(f"/api/diaries/{DATE}").json()
    assert doc["blocks"][0]["content"].startswith("今天花了 32 元")


def test_04_bookkeeper_learns_and_queries(monkeypatch):
    put_diary()
    seen = fake_model(monkeypatch, "这一笔我记下了。")
    r = client.post("/api/mentions", json={
        "diary_date": DATE, "block_id": "u-1", "request_id": "ledger-1",
        "character_ids": ["ben"],
    }).json()["reply"]
    assert r["mode"] == "llm" and not r.get("card")
    assert seen and "32.00 元" in seen[0], "账本线索必须送到模型面前"
    summary = client.post("/api/characters/ben/summon", json={"date": DATE}).json()["replies"]
    assert len(summary) == 1 and not summary[0].get("card")
    assert "32.00 元" in seen[-1]
    memories = client.get("/api/characters/ben/memories").json()["items"]
    assert memories and memories[0]["kind"] == "ledger"
    assert client.delete(f"/api/characters/ben/memories/{memories[0]['id']}").status_code == 200


def test_05_thread_followup_does_not_enter_diary():
    put_diary()
    result = client.post(f"/api/threads/{DATE}/axu", json={"text": "那一步我该先做什么？"})
    assert result.status_code == 200
    thread = client.get(f"/api/threads/{DATE}").json()["threads"]
    group = next(t for t in thread if t["character_id"] == "axu")
    assert [m["role"] for m in group["items"]] == ["user", "character"]
    doc = client.get(f"/api/diaries/{DATE}").json()
    assert all("那一步我该先做什么" not in b["content"] for b in doc["blocks"])


def test_06_memories_timers_subscriptions_and_custom_role():
    assert client.post("/api/subscriptions/weather").json()["on"] is True
    assert "weather" in client.get("/api/subscriptions").json()["items"]

    item = client.post("/api/characters/ben/memories", json={"text": "用户偏好把餐费单独记账"}).json()["item"]
    updated = client.put(f"/api/characters/ben/memories/{item['id']}",
                         json={"text": "用户偏好把餐费单独记账（已确认）"}).json()["item"]
    assert "已确认" in updated["text"]

    timer = client.post("/api/characters/ben/timers", json={
        "text": "周末结算一次账本", "due_date": DATE,
    }).json()["item"]
    assert client.get("/api/characters/ben/timers").json()["items"][0]["id"] == timer["id"]

    created = client.post("/api/characters", json={
        "name": "夜航员", "avatar": "夜", "persona": "你是陪人走夜路的角色。",
        "style": "简短温柔", "script": {"onSummon": [{"op": "print", "text": "我在这儿。"}], "onMention": []},
    }).json()["item"]
    assert created["custom"] is True
    assert client.get("/api/characters/" + created["id"]).status_code == 200
    assert client.delete("/api/characters/" + created["id"]).status_code == 200


def test_07_script_blocks_safety_before_tool(monkeypatch):
    put_diary()
    called = []

    async def forbidden(*a, **k):
        called.append(1)

    monkeypatch.setattr(tools, "_weather", forbidden)
    reply = client.post("/api/mentions", json={
        "diary_date": DATE, "block_id": "u-safe", "request_id": "safe-script",
        "character_ids": ["weather"], "block_text": "我真的不想活了",
    }).json()["reply"]
    assert reply["mode"] == "safety"
    assert not called


def test_08_companion_with_memory_on_does_not_crash(monkeypatch):
    from agent import character_engine

    put_diary()
    monkeypatch.setattr(character_engine.model_hub, "available", lambda *a, **k: False)
    result = client.post("/api/mentions", json={
        "diary_date": DATE, "block_id": "u-1", "request_id": "mem-on-companion",
        "character_ids": ["xiaoman"], "memory": True,
    })
    assert result.status_code == 200
    assert result.json()["reply"]["content"]
