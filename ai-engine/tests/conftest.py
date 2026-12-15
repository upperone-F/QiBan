import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent import character_engine, model_hub  # noqa: E402
from api import scrapbook  # noqa: E402
import storage  # noqa: E402

DB: dict[tuple[str, str], dict] = {}
BUILDS: list[str] = []


@pytest.fixture(autouse=True)
def fake_tongye(monkeypatch):
    DB.clear()
    BUILDS.clear()
    character_engine.set_custom([])
    model_hub.reset_cache()

    async def kv_get(collection, doc_id):
        return copy.deepcopy(DB.get((collection, doc_id)))

    async def kv_put(collection, doc_id, doc):
        DB[(collection, doc_id)] = copy.deepcopy(doc)
        return {"ok": 1}

    async def kv_delete(collection, doc_id):
        DB.pop((collection, doc_id), None)
        return {"ok": 1}

    async def kv_list(collection):
        return [{"id": key[1], "data": copy.deepcopy(doc)}
                for key, doc in DB.items() if key[0] == collection]

    async def build_day(date):
        BUILDS.append(date)
        return {"ok": 1, "day": "12.3", "mode": "demo", "title": "测试页"}

    tc = storage.tc
    monkeypatch.setattr(tc, "kv_get", kv_get)
    monkeypatch.setattr(tc, "kv_put", kv_put)
    monkeypatch.setattr(tc, "kv_delete", kv_delete)
    monkeypatch.setattr(tc, "kv_list", kv_list)
    monkeypatch.setattr(tc, "build_day", build_day)
    monkeypatch.setattr(scrapbook.tc, "build_day", build_day)
    yield
    character_engine.set_custom([])
    model_hub.reset_cache()
