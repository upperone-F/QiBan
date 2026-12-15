"""配置契约：用户只填一个 key，其余走默认值，所有功能都是 llm 模式。"""
import config
import main
from fastapi.testclient import TestClient

client = TestClient(main.app)


def test_key_alone_enables_llm(monkeypatch):
    """base_url / model 留空时也有默认值，只判断 key。"""
    monkeypatch.setattr(config, "LLM_API_KEY", "sk-test-only-key")
    assert config.has_llm() is True
    assert config.LLM_BASE_URL  # 默认 DeepSeek 地址，不需要用户填
    assert config.LLM_MODEL      # 默认模型，不需要用户填


def test_no_key_is_demo(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    assert config.has_llm() is False


def test_health_reflects_one_key(monkeypatch):
    monkeypatch.setattr(main, "LLM_API_KEY", "sk-test-only-key")
    monkeypatch.setattr(main.model_hub, "available", lambda *a, **k: True)
    data = client.get("/api/health").json()
    assert data["ok"] == 1 and data["llm"] is True and data["keySet"] is True
    assert data["apiBase"].startswith("https://")
    assert data["features"]["characterReply"] == "llm"
    assert data["features"]["scrapbookBuild"] == "llm"
    assert "sk-test" not in str(data)  # key 不能泄漏到接口
