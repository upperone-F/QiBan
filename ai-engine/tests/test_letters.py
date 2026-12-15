"""角色回信：引用的那句必须逐字来自原话；模型乱选就退回本地模板。"""
import pytest
from fastapi.testclient import TestClient

from agent import letter_engine
from main import app

client = TestClient(app)

OLD = "2026-01-05"  # 够旧，能进自动补信的候选
TEXT = "今天开会被否了方案，心里很焦虑。回家路上买了热豆浆，慢慢走回家就好多了。"


def put(date=OLD, *lines):
    return client.put(f"/api/diaries/{date}", json={
        "title": "",
        "blocks": [{"id": f"u-{i:03d}", "type": "user", "content": t}
                   for i, t in enumerate(lines or (TEXT,))],
    })


def fake_model(monkeypatch, payload):
    async def chat(messages, **kwargs):
        return payload if isinstance(payload, str) else __import__("json").dumps(payload)
    monkeypatch.setattr(letter_engine.llm_client, "chat", chat)


def test_candidates_skip_questions_and_short_bits():
    cands = letter_engine.candidates("嗯。今天很焦虑。明天会好吗？")
    assert "今天很焦虑。" in cands
    assert not any(c.endswith("？") for c in cands)
    assert "嗯。" not in cands


def test_writer_follows_the_diary_mood():
    assert letter_engine.writer_for("心里很焦虑") == "zhiwei"
    assert letter_engine.writer_for("今天很开心") == "changhe"
    assert letter_engine.writer_for("今天中午吃了碗面") == letter_engine.DEFAULT_WRITER


def test_quote_is_verbatim_from_the_diary(monkeypatch):
    put()
    fake_model(monkeypatch, {"pick": 2, "body": "隔了几天再看这句，还是想问问你后来怎么样。", "title": "后来呢"})
    letter = client.post("/api/letters", json={"date": OLD}).json()
    assert letter["mode"] == "llm"
    assert letter["quote"] in TEXT
    assert letter["quote"] == letter_engine.candidates(TEXT)[1]
    assert letter["title"] == "后来呢"


@pytest.mark.parametrize("payload", [
    {"pick": 99, "body": "序号越界了，应该退回本地。", "title": "x"},      # 序号不在候选里
    {"pick": 1, "body": "他说「我很好」，其实是编的。", "title": "x"},      # 正文出现引号
    {"pick": 1, "body": TEXT, "title": "x"},                              # 把原话整段抄进正文
    {"pick": 1, "body": "短", "title": "x"},                              # 正文太短
    "这不是 JSON",                                                         # 模型没按格式回
])
def test_bad_model_output_falls_back_to_local(monkeypatch, payload):
    put()
    fake_model(monkeypatch, payload)
    letter = client.post("/api/letters", json={"date": OLD}).json()
    assert letter["mode"] == "local"
    assert letter["quote"] in TEXT
    assert letter["body"] == letter_engine.LOCAL_BODY[letter["character_id"]]


def test_read_and_delete():
    put()
    fake_model_none = {"pick": 1, "body": "隔了几天，想问问你后来怎么样。", "title": "后来呢"}
    import json as _json

    async def chat(messages, **kwargs):
        return _json.dumps(fake_model_none)

    letter_engine.llm_client.chat = chat
    try:
        letter = client.post("/api/letters", json={"date": OLD}).json()
        assert client.get("/api/letters").json()["unread"] == 1

        assert client.post(f"/api/letters/{letter['id']}/read").json()["read"] is True
        assert client.get("/api/letters").json()["unread"] == 0

        assert client.delete(f"/api/letters/{letter['id']}").json()["ok"] == 1
        assert client.get("/api/letters").json()["items"] == []
    finally:
        from integrations import llm_client as real
        letter_engine.llm_client.chat = real.chat


def test_letter_never_invents_a_quote_without_model(monkeypatch):
    put()
    async def boom(messages, **kwargs):
        raise RuntimeError("模型没连上")
    monkeypatch.setattr(letter_engine.llm_client, "chat", boom)

    letter = client.post("/api/letters", json={"date": OLD}).json()
    assert letter["mode"] == "local"
    assert letter["quote"] in TEXT
