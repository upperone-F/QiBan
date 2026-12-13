"""角色精调回归：阵容对位、自述/演示素材、差异化脚本、用户画像只读。"""
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import storage  # noqa: E402
from agent import character_engine, script_engine, tools  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)
DATE = "2026-12-08"


def test_all_roles_have_first_person_intro_and_sample():
    roles = character_engine.all_characters()
    ids = {r["id"] for r in roles}
    for must in ("ben", "bagel", "weather", "peter", "bruno", "hongyee", "laura"):
        assert must in ids, f"缺少对位 Zigi 的角色：{must}"
    for r in roles:
        public = character_engine.public(r)
        assert public.get("intro") and public.get("sample"), f"{r['id']} 缺少自述或演示片段"
        assert public.get("summonText"), f"{r['id']} 缺少召唤文案"
        assert public["intro"].startswith(("我", "我是", "别人", "在电台", "坐一会儿")) or \
            any(r["intro"].startswith(x) for x in ("我", "别人", "在电台")), \
            f"{r['id']} 的自述不是第一人称"


def test_companion_scripts_are_structurally_different():
    small = character_engine.get_character("xiaoman")
    xu = character_engine.get_character("axu")
    you = character_engine.get_character("xiaoyou")
    for c in (small, xu, you):
        assert script_engine.validate_script(c.get("script"), c) == [], f"{c['id']} 脚本校验失败"
    tools_of = lambda c: [s.get("tool") for s in c["script"]["onMention"] if s.get("op") == "await"]
    assert tools_of(small) == ["mood"]
    assert tools_of(xu) == ["diary.today"]
    assert set(tools_of(you)) == {"mood", "sticker.pick"}
    assert "sticker.pick" in you["tools"]


def test_profile_roundtrip_and_readonly_tool():
    r = client.put("/api/profile", json={
        "gender": "女", "age": "25", "city": "杭州", "notes": "怕早晚温差",
    })
    assert r.status_code == 200 and r.json()["item"]["city"] == "杭州"
    got = client.get("/api/profile").json()["item"]
    assert got["notes"] == "怕早晚温差"

    async def check():
        ctx = dict(date=DATE, text="", character_id="weather")
        return await tools.run("user.profile", **ctx)
    out = asyncio.run(check())
    assert out["ok"] is True and "杭州" in out["text"]
    assert tools.REGISTRY["user.profile"].mode == "read"
    assert tools.REGISTRY["user.profile"].scope == "shared"


def test_weather_summon_uses_profile_without_key():
    client.put("/api/profile", json={"city": "杭州", "notes": "怕温差"})
    r = client.post("/api/characters/weather/summon", json={"date": DATE, "memory": False})
    assert r.status_code == 200
    cards = [x["card"]["data"] for x in r.json()["replies"] if x.get("card")]
    assert any("画像" in c and "杭州" in str(c["画像"]) for c in cards)


def test_all_character_json_are_valid():
    for path in (ROOT / "characters").glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data.get("id") and data.get("name"), path.name
        errors = script_engine.validate_script(data.get("script"), data)
        assert not errors, f"{path.name}: {errors}"
