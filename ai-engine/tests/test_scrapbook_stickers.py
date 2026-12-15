"""手账页的贴纸自由层：拖过/自己贴的贴纸要存得住，重排不能把它们弄丢。"""
import asyncio

from fastapi.testclient import TestClient

from agent import scrapbook_engine
from main import app

import storage

client = TestClient(app)
DATE = "2026-12-04"


def put_diary():
    return client.put(f"/api/diaries/{DATE}", json={
        "title": "雨夜",
        "blocks": [{"id": "u-1", "type": "user", "content": "下班路上下起了雨，躲进巷口那家咖啡馆，点了一杯热拿铁。"}],
    })


def build():
    return client.post(f"/api/scrapbook/{DATE}", json={})


def test_exists_follows_the_page(monkeypatch):
    monkeypatch.setattr(scrapbook_engine.model_hub, "available", lambda *a, **k: False)
    put_diary()
    assert client.get(f"/api/scrapbook/{DATE}/exists").json()["exists"] is False
    assert build().status_code == 200
    assert client.get(f"/api/scrapbook/{DATE}/exists").json()["exists"] is True


def test_dragged_stickers_are_saved(monkeypatch):
    monkeypatch.setattr(scrapbook_engine.model_hub, "available", lambda *a, **k: False)
    put_diary()
    build()
    r = client.put(f"/api/scrapbook/{DATE}/page", json={
        "mystk": [
            {"c": "shape", "k": "heart", "b": "p1"},
            {"c": "tape", "k": "anchorsAway", "ci": 2, "x": 120, "y": 64, "r": 15, "s": 1.2, "u": 1},
        ],
    })
    assert r.status_code == 200
    page = client.get(f"/api/scrapbook/{DATE}/page").json()
    assert page["mystk"][1]["x"] == 120 and page["mystk"][1]["r"] == 15
    assert page["mystk"][1]["u"] == 1


def test_rebuild_keeps_user_stickers(monkeypatch):
    monkeypatch.setattr(scrapbook_engine.model_hub, "available", lambda *a, **k: False)
    put_diary()
    build()
    client.put(f"/api/scrapbook/{DATE}/page", json={
        "mystk": [{"c": "pet", "k": "capy", "x": 40, "y": 90, "u": 1}],
    })
    build()
    page = client.get(f"/api/scrapbook/{DATE}/page").json()
    mine = [s for s in page["mystk"] if s.get("u")]
    assert len(mine) == 1 and mine[0]["k"] == "capy" and mine[0]["x"] == 40
    assert any(not s.get("u") for s in page["mystk"])  # 编排器新贴的也还在


def test_bad_sticker_values_are_dropped(monkeypatch):
    monkeypatch.setattr(scrapbook_engine.model_hub, "available", lambda *a, **k: False)
    put_diary()
    build()
    r = client.put(f"/api/scrapbook/{DATE}/page", json={
        "mystk": [
            {"k": "heart"},                       # 没有类别
            {"c": "shape", "k": "heart", "x": "abc", "s": 99},
        ],
    })
    assert r.status_code == 200
    page = client.get(f"/api/scrapbook/{DATE}/page").json()
    assert len(page["mystk"]) == 1
    assert "x" not in page["mystk"][0] and page["mystk"][0]["s"] == 2.6


def test_legacy_day_page_still_counts(monkeypatch):
    """旧页面留下的 day 底稿也算「这天有手账」。"""
    async def seed():
        await storage.tc.kv_put("day", "12.4", {"title": "旧页", "text": {"p1": "旧底稿"}})

    asyncio.run(seed())
    assert client.get(f"/api/scrapbook/{DATE}/exists").json()["exists"] is True
