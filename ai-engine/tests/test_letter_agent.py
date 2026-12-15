"""回信 Agent：到点自己写，不用用户点；错过要能补；每篇日记只回一封。"""
import asyncio
import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

import storage
from agent import letter_agent, letter_engine
from main import app

client = TestClient(app)

CST = dt.timezone(dt.timedelta(hours=8))
TEXT = "今天开会被否了方案，心里很焦虑。回家路上买了热豆浆，慢慢走回家就好多了。"


def days_ago(n: int) -> str:
    return (letter_agent.today() - dt.timedelta(days=n)).isoformat()


def put(date, text=TEXT):
    return client.put(f"/api/diaries/{date}", json={
        "title": "",
        "blocks": [{"id": "u-001", "type": "user", "content": text}],
    })


def fake_model(monkeypatch, payload=None):
    async def chat(messages, **kwargs):
        return json.dumps(payload or {"pick": 1, "body": "隔了几天再读这句，还是那句原话。", "title": "隔几天"})
    monkeypatch.setattr(letter_engine.llm_client, "chat", chat)


def freeze(monkeypatch, when: dt.datetime):
    monkeypatch.setattr(letter_agent, "now", lambda: when)


def at(hour=20, days=0) -> dt.datetime:
    base = letter_agent.now().replace(hour=hour, minute=0, second=0, microsecond=0)
    return base + dt.timedelta(days=days)


# ---- 何时回 ----------------------------------------------------------------
def test_first_letter_is_due_immediately():
    """从没发过信：现在就是最早的时候，别让用户干等。"""
    s = dict(letter_agent.DEFAULT_SETTINGS, lastSentAt=None)
    assert letter_agent.next_due(s, at()) == at()


def test_next_due_follows_frequency_and_hour():
    last = at(hour=9).isoformat()
    s = dict(letter_agent.DEFAULT_SETTINGS, everyDays=3, hour=20, lastSentAt=last)

    due = letter_agent.next_due(s, at(hour=10, days=1))
    assert due.date() == (at(hour=9) + dt.timedelta(days=3)).date()
    assert (due.hour, due.minute) == (20, 0)
    assert letter_agent.is_due(s, at(hour=10, days=1)) is False
    assert letter_agent.is_due(s, at(hour=21, days=3)) is True


def test_paused_never_fires():
    s = dict(letter_agent.DEFAULT_SETTINGS, enabled=False, lastSentAt=None)
    assert letter_agent.next_due(s, at()) is None
    assert letter_agent.is_due(s, at()) is False


def test_missed_letter_is_caught_up():
    """电脑关了一整天，错过的那封下次启动要立刻补上。"""
    last = at(hour=9, days=-6).isoformat()
    s = dict(letter_agent.DEFAULT_SETTINGS, everyDays=3, hour=20, lastSentAt=last)
    assert letter_agent.is_due(s, at(hour=8)) is True


# ---- 真的自己写 ------------------------------------------------------------
def test_agent_writes_on_its_own_when_due(monkeypatch):
    fake_model(monkeypatch)
    put(days_ago(5))

    out = asyncio.run(letter_agent.tick(at(hour=20)))
    assert out["reason"] == "sent"
    letter = out["sent"]
    assert letter["auto"] is True
    assert letter["date"] == days_ago(5)
    assert letter["quote"] in TEXT          # 引用必须是原话
    assert letter["read"] is False

    s = asyncio.run(letter_agent.get_settings())
    assert s["lastSentAt"]                   # 发出去了，频率才重新计时


def test_agent_stays_quiet_before_due(monkeypatch):
    fake_model(monkeypatch)
    put(days_ago(5))
    asyncio.run(letter_agent.tick(at(hour=20)))     # 第一封

    out = asyncio.run(letter_agent.tick(at(hour=21)))  # 隔一天，频率是 3 天
    assert out["sent"] is None
    assert out["reason"] == "not-due"


def test_one_letter_per_diary(monkeypatch):
    fake_model(monkeypatch)
    put(days_ago(5))
    put(days_ago(4), "另外一天，写的是完全不同的事，也没那么焦虑。")

    first = asyncio.run(letter_agent.tick(at(hour=20)))
    assert first["reason"] == "sent"

    s = asyncio.run(letter_agent.get_settings())
    s["lastSentAt"] = None                   # 假装频率允许，立刻再跑一次
    asyncio.run(letter_agent._put_settings(s))
    second = asyncio.run(letter_agent.tick(at(hour=21)))

    assert second["reason"] == "sent"
    assert second["sent"]["date"] != first["sent"]["date"]   # 换了一篇


def test_todays_diary_is_left_alone(monkeypatch):
    """刚写的日记不回——回信要隔几天才有「想起来」的感觉。"""
    fake_model(monkeypatch)
    put(days_ago(0))
    out = asyncio.run(letter_agent.tick(at(hour=20)))
    assert out["sent"] is None
    assert out["reason"] == "no-diary"


def test_paused_agent_does_not_write(monkeypatch):
    fake_model(monkeypatch)
    put(days_ago(5))
    asyncio.run(letter_agent.save_settings({"enabled": False}))
    out = asyncio.run(letter_agent.tick(at(hour=20)))
    assert out["sent"] is None
    assert out["reason"] == "disabled"


def test_full_box_stops_writing(monkeypatch):
    fake_model(monkeypatch)
    put(days_ago(5))
    for i in range(letter_engine.MAX_LETTERS):
        asyncio.run(letter_agent.send_one({"date": days_ago(5), "days_ago": 5}))
    out = asyncio.run(letter_agent.tick(at(hour=20)))
    assert out["reason"] == "full"


# ---- 挑哪篇、交给谁 --------------------------------------------------------
def test_picks_the_more_emotional_older_diary(monkeypatch):
    put(days_ago(3), "今天天气还行，吃了面。")
    put(days_ago(6), "心里很焦虑，也很委屈，一整天都不太想说话。")
    items = asyncio.run(letter_agent.candidates())
    assert items[0]["date"] == days_ago(6)


def test_skips_diary_without_quotable_sentence(monkeypatch):
    """太短、凑不出候选句的日记直接跳过——跳过是正常情况，不是故障。"""
    put(days_ago(6), "你好")
    put(days_ago(4))
    items = asyncio.run(letter_agent.candidates())
    assert [x["date"] for x in items] == [days_ago(4)]


def test_writer_follows_the_mood():
    assert letter_agent.choose_writer({"emotion": "焦虑"}) == "zhiwei"
    assert letter_agent.choose_writer({"emotion": "喜悦"}) == "changhe"
    assert letter_agent.choose_writer({"emotion": ""}) == letter_engine.DEFAULT_WRITER


# ---- 设置接口 --------------------------------------------------------------
def test_settings_api_round_trip():
    res = client.put("/api/letters/settings", json={"everyDays": 7, "hour": 22})
    assert res.status_code == 200
    assert res.json()["everyDays"] == 7
    assert res.json()["hour"] == 22

    got = client.get("/api/letters/settings").json()
    assert got["enabled"] is True
    assert got["maxLetters"] == letter_engine.MAX_LETTERS


def test_bad_frequency_falls_back_to_default():
    res = client.put("/api/letters/settings", json={"everyDays": 99, "hour": 99})
    assert res.json()["everyDays"] == 3
    assert res.json()["hour"] == 23


def test_reading_letters_never_triggers_writing(monkeypatch):
    """打开回信页只是看——写信是后台 Agent 的事，接口不该偷偷调模型。"""
    calls = []

    async def chat(messages, **kwargs):
        calls.append(1)
        return "{}"
    monkeypatch.setattr(letter_engine.llm_client, "chat", chat)
    put(days_ago(5))

    assert client.get("/api/letters").status_code == 200
    assert calls == []


def test_stale_note_is_hidden_after_the_letter_is_put_away():
    """「回信已写好」那条备注，信被收起来后就不该再显示。"""
    put(days_ago(5))
    fake_letter = asyncio.run(letter_agent.send_one({"date": days_ago(5), "days_ago": 5}))

    s = asyncio.run(letter_agent.get_settings())
    s["lastNote"] = f"回信已写好：{days_ago(5)}"
    asyncio.run(letter_agent._put_settings(s))
    assert asyncio.run(letter_agent.status())["lastNote"] == f"回信已写好：{days_ago(5)}"

    asyncio.run(storage.delete_letter(fake_letter["id"]))
    assert asyncio.run(letter_agent.status())["lastNote"] == ""


def test_tick_never_calls_the_model_unless_it_actually_writes(monkeypatch):
    """每分钟醒一次，但只有真要写的那一刻才调模型——这是烧不烧钱的关键。"""
    calls = []

    async def chat(messages, **kwargs):
        calls.append(1)
        return json.dumps({"pick": 1, "body": "隔了几天再读这句，还是那句原话。", "title": "隔几天"})
    monkeypatch.setattr(letter_engine.llm_client, "chat", chat)
    put(days_ago(5))

    # 1) 暂停时：一次都不调
    asyncio.run(letter_agent.save_settings({"enabled": False}))
    asyncio.run(letter_agent.tick(at(hour=20)))
    assert calls == []

    # 2) 开着但没到点：一次都不调
    asyncio.run(letter_agent.save_settings({"enabled": True, "everyDays": 7}))
    s = asyncio.run(letter_agent.get_settings())
    s["lastSentAt"] = at(hour=20, days=-1).isoformat()   # 昨天刚写过
    asyncio.run(letter_agent._put_settings(s))
    for _ in range(20):                                   # 模拟连醒 20 分钟
        asyncio.run(letter_agent.tick(at(hour=10)))
    assert calls == []

    # 3) 冷却期里：一次都不调
    s = asyncio.run(letter_agent.get_settings())
    s["lastSentAt"] = None
    s["lastTriedAt"] = at(hour=10).isoformat()
    asyncio.run(letter_agent._put_settings(s))
    asyncio.run(letter_agent.tick(at(hour=10)))
    assert calls == []

    # 4) 真到点了：恰好一次
    s = asyncio.run(letter_agent.get_settings())
    s["lastTriedAt"] = None
    asyncio.run(letter_agent._put_settings(s))
    asyncio.run(letter_agent.tick(at(hour=10)))
    assert len(calls) == 1
