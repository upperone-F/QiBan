"""核心流程回归：写日记 → @角色 → 去重/安全/删除 → 手账交接。"""
from fastapi.testclient import TestClient

from api import scrapbook  # noqa: F401  触发 conftest 里的桩
from agent import character_engine
from integrations import llm_client
from main import app

client = TestClient(app)
DATE = "2026-12-03"


def put_diary():
    return client.put(f"/api/diaries/{DATE}", json={
        "title": "有点烦的一天",
        "blocks": [
            {"id": "u-001", "type": "user", "content": "今天写代码又报错了，真的很烦。"},
            {"id": "a-001", "type": "agent", "content": "这条不该进正文"},
            {"id": "u-002", "type": "user", "content": "不过后来终于找到原因了。"},
        ],
    })


def mention(char="xiaoman", rid="invite-1", block="u-001", text=None):
    payload = {"diary_date": DATE, "block_id": block, "character_id": char,
               "request_id": rid, "memory": False}
    if text:
        payload["block_text"] = text
    return client.post("/api/mentions", json=payload)


def test_01_diary_roundtrip():
    assert put_diary().status_code == 200
    data = client.get(f"/api/diaries/{DATE}").json()
    assert [b["id"] for b in data["blocks"]] == ["u-001", "u-002"]
    assert data["title"] == "有点烦的一天"
    assert data["replies"] == []
    assert client.get("/api/diaries").json()["items"][0]["date"] == DATE


def test_02_mention_is_idempotent_and_characters_differ():
    put_diary()
    first = mention().json()["reply"]
    assert first["reply_to_block_id"] == "u-001"
    assert first["content"]
    dup = mention().json()
    assert dup["duplicate"] is True and dup["reply"]["id"] == first["id"]
    assert len(client.get(f"/api/diaries/{DATE}").json()["replies"]) == 1
    other = mention("axu", "invite-2").json()["reply"]
    assert other["content"] != first["content"]
    assert other["character_id"] == "axu"


def test_03_safety_never_calls_model(monkeypatch):
    put_diary()
    called = []

    async def forbidden(*a, **k):
        called.append(1)
        return "不该被调用"

    monkeypatch.setattr(llm_client, "chat", forbidden)
    r = mention("xiaoman", "safe-1", block="u-new", text="我真的不想活了").json()["reply"]
    assert r["mode"] == "safety" and "热线" in r["content"]
    assert not called


def test_04_delete_and_regenerate():
    put_diary()
    rid = mention().json()["reply"]["id"]
    assert client.delete(f"/api/replies/{rid}").status_code == 200
    assert client.get(f"/api/diaries/{DATE}").json()["replies"] == []
    rid2 = mention(rid="invite-3").json()["reply"]["id"]
    again = client.post(f"/api/replies/{rid2}/regenerate").json()["reply"]
    assert again["id"] == rid2 and again["content"]


def test_05_llm_path_cleans_questions(monkeypatch):
    put_diary()
    monkeypatch.setattr(character_engine.model_hub, "available", lambda *a, **k: True)

    async def fake_chat(*a, **k):
        return "「今天被代码折腾得不轻，先歇一会儿。要不要和我说说？」"

    monkeypatch.setattr(llm_client, "chat", fake_chat)
    reply = mention("xiaoman", "llm-1").json()["reply"]
    assert reply["mode"] == "llm"
    assert "要不要和我说说" not in reply["content"]


def test_06_scrapbook_only_mirrors_user_text(monkeypatch):
    from agent import scrapbook_engine
    monkeypatch.setattr(scrapbook_engine.model_hub, "available", lambda *a, **k: False)  # 流程测试不碰真模型
    put_diary()
    mention("xiaoman", "book-1")
    r = client.post(f"/api/scrapbook/{DATE}")
    assert r.status_code == 200 and r.json()["ok"] == 1
    import asyncio
    import storage
    mirrored = asyncio.run(storage.tc.kv_get("diary", DATE))
    texts = [b["text"] for b in mirrored["blocks"]]
    assert "今天写代码又报错了，真的很烦。" in texts
    assert all("不该进正文" not in t for t in texts)
    page = asyncio.run(storage.tc.kv_get("scrapbook_pages", DATE))
    assert page["text"]["p1"] == "今天写代码又报错了，真的很烦。\n\n不过后来终于找到原因了。"
    assert "不该进正文" not in page["text"]["p1"]
