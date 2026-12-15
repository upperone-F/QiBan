"""情绪轨迹：按月扫一遍日记，只认原话里真实出现过的情绪词。"""
from fastapi.testclient import TestClient

from agent import emotion_trail
from agent.tools import scan_emotions
from main import app

client = TestClient(app)


def put(date, *lines):
    return client.put(f"/api/diaries/{date}", json={
        "title": "",
        "blocks": [{"id": f"u-{i:03d}", "type": "user", "content": t} for i, t in enumerate(lines, 1)],
    })


def day_of(payload, date):
    return next(d for d in payload["days"] if d["date"] == date)


def test_scan_finds_emotion_and_ignores_negation():
    assert scan_emotions("今天很开心")[0][1] == "喜悦"
    assert scan_emotions("今天不开心") == []
    # 单字词被歧义组合挡住：麻烦里的「烦」不算愤怒
    assert scan_emotions("这事有点麻烦") == []


def test_day_text_drops_agent_blocks_and_mentions():
    doc = {"blocks": [
        {"type": "user", "content": "@小满 今天很焦虑"},
        {"type": "agent", "content": "这条是角色留言，不该进情绪轨迹"},
    ]}
    text = emotion_trail.day_text(doc)
    assert "@小满" not in text
    assert "焦虑" in text
    assert "角色留言" not in text


def test_month_trail_reports_only_written_days():
    # 焦虑命中两个不同的词，平静只命中一个，权重不同才能分出主次
    put("2026-12-08", "今天下班很晚，心里很焦虑，手也一直紧张。不过坐下来之后踏实多了。")
    data = client.get("/api/emotions?month=2026-12").json()

    written = day_of(data, "2026-12-08")
    assert written["written"] is True
    assert written["top"] == "焦虑"
    assert written["second"] == "平静"
    assert "焦虑" in written["words"]

    blank = day_of(data, "2026-12-01")
    assert blank["written"] is False
    assert blank["top"] == ""

    assert data["summary"]["written"] == 1
    assert data["summary"]["withEmotion"] == 1
    assert {c["emotion"] for c in data["summary"]["counts"]} == {"焦虑", "平静"}


def test_tie_is_broken_by_word_list_order():
    # 命中词数相同时按词库顺序决胜：平静排在焦虑前面
    hits = scan_emotions("心里很焦虑，坐下来踏实多了。")
    assert [h[1] for h in hits] == ["平静", "焦虑"]


def test_month_trail_rejects_bad_month():
    assert client.get("/api/emotions?month=abc").status_code == 400
    assert client.get("/api/emotions?month=2026-13").status_code == 400


def test_empty_month_says_so():
    data = client.get("/api/emotions?month=2026-01").json()
    assert data["summary"]["written"] == 0
    assert "还没有写过" in data["summary"]["line"]
