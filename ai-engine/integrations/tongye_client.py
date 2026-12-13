"""与 Tongye Node 后端通信：通用 JSON KV + 手账一键排版。"""
from __future__ import annotations

import httpx

from config import TONGYE_API_BASE, TONGYE_TOKEN


def _headers() -> dict[str, str]:
    h = {"Accept": "application/json"}
    if TONGYE_TOKEN:
        h["Authorization"] = "Bearer " + TONGYE_TOKEN
    return h


async def _request(method: str, path: str, payload: dict | None = None):
    url = TONGYE_API_BASE + path
    async with httpx.AsyncClient(timeout=20.0, headers=_headers()) as client:
        r = await client.request(method, url, json=payload)
    if r.status_code == 404:
        return None
    if not r.is_success:
        raise RuntimeError(f"Tongye {method} {path} HTTP {r.status_code}: {r.text[:200]}")
    try:
        return r.json()
    except Exception:
        return None


async def kv_get(collection: str, doc_id: str):
    return await _request("GET", f"/kv/{collection}/{doc_id}")


async def kv_put(collection: str, doc_id: str, doc: dict):
    return await _request("PUT", f"/kv/{collection}/{doc_id}", doc)


async def kv_delete(collection: str, doc_id: str):
    return await _request("DELETE", f"/kv/{collection}/{doc_id}")


async def kv_list(collection: str) -> list[dict]:
    rows = await _request("GET", f"/kv/{collection}/")
    return rows if isinstance(rows, list) else []


async def build_day(date: str) -> dict:
    return await _request("POST", "/build", {"date": date}) or {}
