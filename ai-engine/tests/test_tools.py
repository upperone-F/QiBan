"""工具注册表回归：共享/专属分层、历史检索双开关、脚本授权校验。"""
import asyncio

import storage
from agent import script_engine, tools

DATES = ["2026-12-01", "2026-12-03", "2026-12-06"]


async def seed():
    for i, date in enumerate(DATES):
        await storage.save_diary(date, "", [
            {"id": f"u-{i}", "type": "user", "content": "今天和咖啡馆的猫待了一会儿，心情很平稳。" if i == 0 else "普通的记录。"}
        ])


def test_registry_layers_and_readonly_diary():
    assert {"diary.today", "diary.search", "memory.list", "mood"} <= tools.SHARED_TOOLS
    assert {"weather", "bookkeeping.add", "sticker.pick"} <= tools.ROLE_TOOLS
    assert not {"diary.today", "diary.search"} & tools.ROLE_TOOLS
    assert all(t.mode == "read" for t in tools.REGISTRY.values() if t.target == "user")


def test_allowed_for_separates_shared_and_role():
    assert "diary.search" in tools.allowed_for({"tools": []})
    assert "weather" not in tools.allowed_for({"tools": []})
    assert "weather" in tools.allowed_for({"tools": ["weather"]})
    assert "sticker.pick" in tools.allowed_for({"tools": {"own": ["sticker.pick"]}})


def test_diary_search_needs_both_switches():
    async def scenario():
        await seed()
        kwargs = dict(date=DATES[-1], text="咖啡馆的猫", character_id="peter")
        locked = await tools.run("diary.search", **kwargs)
        assert locked["ok"] is False
        memory_only = await tools.run("diary.search", **kwargs, memory_enabled=True)
        assert memory_only["ok"] is False
        open_both = await tools.run("diary.search", **kwargs, memory_enabled=True, recall=True)
        assert open_both["ok"] is True
        assert DATES[0] in open_both["text"] and "咖啡馆" in open_both["text"]
        assert DATES[-1] not in open_both["text"]

    asyncio.run(scenario())


def test_diary_search_excludes_agent_replies():
    async def scenario():
        await seed()
        await storage.save_reply({"id": "r-1", "diary_date": DATES[0], "reply_to_block_id": "u-0",
                                  "character_id": "xiaoman", "content": "咖啡馆的猫听起来很治愈。"})
        return await tools.run("diary.search", date=DATES[-1], text="咖啡馆的猫",
                               character_id="peter", memory_enabled=True, recall=True)

    result = asyncio.run(scenario())
    assert "很治愈" not in result["text"]


def test_validate_script_checks_existence_and_authorization():
    assert script_engine.validate_script({"onSummon": [{"op": "await", "tool": "no.such.tool"}]})
    assert script_engine.validate_script(
        {"onMention": [{"op": "await", "tool": "weather"}]}, {"tools": []}
    )
    assert not script_engine.validate_script(
        {"onMention": [{"op": "await", "tool": "weather"}]}, {"tools": ["weather"]}
    )
    assert not script_engine.validate_script(
        {"onSummon": [{"op": "await", "tool": "diary.search"}]}, {"tools": []}
    )


def test_peter_config_has_recall_but_companions_do_not():
    peter = next(c for c in __import__("agent.character_engine", fromlist=["load_characters"]).load_characters()
                 if c["id"] == "peter")
    assert peter.get("recall") is True
    assert any(s.get("tool") == "diary.search" for s in peter["script"]["onSummon"])
    for cid in ("xiaoman", "axu", "xiaoyou"):
        char = next(c for c in __import__("agent.character_engine", fromlist=["load_characters"]).load_characters()
                    if c["id"] == cid)
        assert not char.get("recall")
