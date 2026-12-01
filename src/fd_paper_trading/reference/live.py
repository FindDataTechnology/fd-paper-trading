"""Wire the reference provider to the deployed data services.

Entity identity/class comes from fd-open-data-mcp (`get_entity`); relationships
come from fd-find-data-business-mcp (`graph_search`). Both calls are optional:
without a URL the corresponding lookup is absent and the provider degrades
honestly. Credentials are bearer tokens from the deployment's env secret.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from ..marketdata.mcp_client import McpHttpClient
from ..marketdata.provider import classify_symbol
from .provider import ReferenceDataProvider

_ENTITY_BY_CLASS = {
    "crypto_spot": ("crypto", "USD"),
    "cn_equity": ("stock", "CNY"),
    "us_equity": ("stock", "USD"),
}


def _entity_code(symbol: str) -> str:
    s = (symbol or "").strip().upper()
    for suffix in ("-USD", "-USDT", "/USD", "/USDT"):
        if s.endswith(suffix):
            return s[: -len(suffix)]
    return s


def build_reference_provider(
    open_data_url: str = "",
    open_data_token: str = "",
    business_url: str = "",
    business_token: str = "",
) -> ReferenceDataProvider | None:
    if not open_data_url:
        return None
    od = McpHttpClient(open_data_url, token=open_data_token)
    biz = McpHttpClient(business_url, token=business_token) if business_url else None

    async def entity_lookup(symbol: str) -> dict[str, Any] | None:
        cls = classify_symbol(symbol) or "us_equity"
        entity_type, currency = _ENTITY_BY_CLASS[cls.value]
        entity = await asyncio.to_thread(
            od.call_tool, "get_entity",
            {"entity_type": entity_type, "code": _entity_code(symbol)},
        )
        if not isinstance(entity, dict) or not entity.get("code"):
            return None
        metadata = entity.get("metadata") or {}
        return {
            "asset_class": cls.value,
            "venue": str(metadata.get("exchange") or ""),
            "quote_currency": currency,
            "name": str(entity.get("name_en") or entity.get("name_zh") or entity["code"]),
            "as_of": datetime.now(timezone.utc).timestamp(),
        }

    async def graph_lookup(symbol: str) -> dict[str, Any] | None:
        if biz is None:
            return None
        result = await asyncio.to_thread(
            biz.call_tool, "graph_search",
            {"algorithm": "neighbors", "start_entity_code": _entity_code(symbol)},
        )
        if not isinstance(result, dict):
            return None
        return {"neighbors": result.get("results") or []}

    return ReferenceDataProvider(entity_lookup, entity_lookup, graph_lookup)
