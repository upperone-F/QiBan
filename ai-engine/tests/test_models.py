"""模型中心：多套并存、按用途分配、key 不外泄、.env 兜底。"""
import pytest
from fastapi.testclient import TestClient

from agent import model_hub
from integrations import llm_client
from main import app

client = TestClient(app)


@pytest.fixture
def no_env(monkeypatch):
    """把 .env 兜底关掉，单独看界面配置的路由行为。"""
    monkeypatch.setattr(model_hub, "env_config", lambda: {
        "id": "env", "name": ".env 默认", "provider": "custom",
        "base_url": "", "api_key": "", "model": "", "builtin": True,
    })


def add(name="我的 DeepSeek", provider="deepseek", base_url="", key="sk-abcdefghijklmnop",
        model="deepseek-chat", cid=""):
    body = {"name": name, "provider": provider, "base_url": base_url,
            "api_key": key, "model": model}
    if cid:
        body["id"] = cid
    res = client.post("/api/models", json=body)
    assert res.status_code == 200, res.text
    return res.json()["saved"]


def test_provider_preset_fills_base_url():
    """选了供应商预设，地址自动填好，不用用户查文档。"""
    saved = add(provider="deepseek", base_url="")
    assert saved["base_url"] == "https://api.deepseek.com/v1"

    saved = add(name="本地", provider="ollama", base_url="", key="", model="qwen2.5:7b")
    assert saved["base_url"] == "http://127.0.0.1:11434/v1"


def test_ollama_needs_no_key_but_others_do(no_env):
    local = add(name="本地", provider="ollama", base_url="", key="", model="qwen2.5:7b")
    assert model_hub.available("reply") is True      # 本地模型不要 key

    client.delete(f"/api/models/{local['id']}")
    add(name="没填 key", provider="deepseek", key="")
    assert model_hub.available("reply") is False     # 其余供应商缺 key 就不算可用


def test_missing_fields_are_rejected():
    assert client.post("/api/models", json={"name": "x", "provider": "custom",
                                           "base_url": "", "model": "m"}).status_code == 400
    assert client.post("/api/models", json={"name": "x", "provider": "deepseek",
                                           "base_url": "https://a.com", "model": ""}).status_code == 400


def test_key_is_never_returned_in_plaintext():
    add(key="sk-abcdefghijklmnop")
    body = client.get("/api/models").json()
    text = str(body)
    assert "sk-abcdefghijklmnop" not in text
    assert body["configs"][0]["apiKey"] == "sk-a••••••••mnop"


def test_editing_without_retyping_key_keeps_it():
    saved = add(key="sk-abcdefghijklmnop")
    res = client.put(f"/api/models/{saved['id']}", json={
        "name": "改个名", "provider": "deepseek", "base_url": "",
        "api_key": "sk-a••••••••mnop",      # 前端把打码值原样传回来
        "model": "deepseek-reasoner",
    })
    assert res.status_code == 200
    kept = model_hub.find(saved["id"])
    assert kept["api_key"] == "sk-abcdefghijklmnop"   # 没被打码值覆盖
    assert kept["model"] == "deepseek-reasoner"


def test_purposes_can_use_different_models(no_env):
    cheap = add(name="便宜", model="small")
    good = add(name="贵的", model="big")
    for purpose in ("reply", "build", "letter"):
        assert client.post("/api/models/route", json={"purpose": purpose, "config_id": ""}).status_code == 200

    client.post("/api/models/route", json={"purpose": "reply", "config_id": cheap["id"]})
    client.post("/api/models/route", json={"purpose": "build", "config_id": good["id"]})

    assert model_hub.pick("reply")["model"] == "small"
    assert model_hub.pick("build")["model"] == "big"
    assert model_hub.pick("letter")["model"] == "small"   # 没指定 → 落到列表里第一套可用的

    client.post("/api/models/route", json={"purpose": "default", "config_id": good["id"]})
    assert model_hub.pick("letter")["model"] == "big"     # 有了默认，没指定的用途改跟默认


def test_switching_is_instant_and_reflected_in_snapshot():
    a = add(name="A", model="a")
    b = add(name="B", model="b")
    client.post("/api/models/route", json={"purpose": "reply", "config_id": a["id"]})
    assert client.get("/api/models").json()["active"]["reply"]["model"] == "a"

    client.post("/api/models/route", json={"purpose": "reply", "config_id": b["id"]})
    assert client.get("/api/models").json()["active"]["reply"]["model"] == "b"


def test_default_route_covers_unassigned_purposes():
    a = add(name="A", model="a")
    client.post("/api/models/route", json={"purpose": "default", "config_id": a["id"]})
    assert model_hub.pick("reply")["model"] == "a"
    assert model_hub.pick("build")["model"] == "a"
    assert model_hub.pick("letter")["model"] == "a"


def test_routing_to_unknown_config_is_rejected():
    assert client.post("/api/models/route", json={"purpose": "reply",
                                                 "config_id": "nope"}).status_code == 400
    assert client.post("/api/models/route", json={"purpose": "不存在",
                                                 "config_id": ""}).status_code == 400


def test_deleting_a_config_clears_its_routes():
    a = add(name="A", model="a")
    client.post("/api/models/route", json={"purpose": "reply", "config_id": a["id"]})
    assert model_hub.pick("reply")["id"] == a["id"]

    assert client.delete(f"/api/models/{a['id']}").status_code == 200
    assert model_hub.find(a["id"]) is None
    assert a["id"] not in client.get("/api/models").json()["routes"].values()


def test_new_config_takes_effect_without_assigning_a_purpose():
    """新配了一套却没分配用途——应该直接生效，不能悄悄退回 .env。"""
    cfg = add(name="新配的", model="new-one")
    assert model_hub.pick("reply")["id"] == cfg["id"]
    assert client.get("/api/models").json()["active"]["reply"]["source"] == "hub"


def test_env_is_the_fallback_when_nothing_is_configured():
    """界面上一套都没配时，.env 那套仍然顶上——不会因为加了功能就变哑。"""
    model_hub.reset_cache()
    snapshot = client.get("/api/models").json()
    assert snapshot["configs"] == []
    assert snapshot["envReady"] is True
    assert model_hub.available("reply") is True
    assert model_hub.pick("reply")["id"] == "env"


def test_import_env_takes_over_from_the_ui():
    assert client.post("/api/models/import-env").json()["imported"]["id"] == "env"
    assert any(c["id"] == "env" for c in client.get("/api/models").json()["configs"])
    # 再导一次不重复
    client.post("/api/models/import-env")
    assert sum(1 for c in client.get("/api/models").json()["configs"] if c["id"] == "env") == 1


def test_test_button_really_calls_the_model(monkeypatch):
    seen = {}

    async def chat(messages, **kw):
        seen.update(kw)
        return "可以"
    monkeypatch.setattr(llm_client, "chat", chat)

    cfg = add(name="A", model="a")
    res = client.post(f"/api/models/{cfg['id']}/test").json()
    assert res["ok"] is True
    assert res["sample"] == "可以"
    assert seen["config"]["model"] == "a"          # 测的是这套，不是当前路由那套
    assert "purpose" not in seen                   # 不靠改路由来测，不污染用户分配


def test_test_button_reports_failure_instead_of_raising(monkeypatch):
    async def boom(messages, **kw):
        raise RuntimeError("模型 HTTP 401: key 无效")
    monkeypatch.setattr(llm_client, "chat", boom)

    cfg = add(name="A", model="a")
    res = client.post(f"/api/models/{cfg['id']}/test").json()
    assert res["ok"] is False
    assert "401" in res["error"]


def test_test_button_refuses_incomplete_config():
    model_hub.reset_cache()
    cfg = add(name="缺 key", provider="deepseek", key="")
    assert client.post(f"/api/models/{cfg['id']}/test").status_code == 400
    assert client.post("/api/models/nope/test").status_code == 404


def test_imported_env_config_is_managed_by_the_ui():
    """导入之后它归界面管，不再标成「.env 兜底」，供应商也要认得出来。"""
    client.post("/api/models/import-env")
    snapshot = client.get("/api/models").json()
    cfg = next(c for c in snapshot["configs"] if c["id"] == "env")
    assert cfg["builtin"] is False
    assert snapshot["active"]["reply"]["source"] == "hub"
    assert model_hub.guess_provider("https://api.deepseek.com/v1") == "deepseek"
    assert model_hub.guess_provider("https://my-own.host/v1") == "custom"
