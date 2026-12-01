"""Instrument reference and relationship enrichment.

Change `multi-asset-trading`, capability `reference-data`. The ontology is the
master; `fd-open-data-mcp` entity resolution is the fallback; the business graph
enriches. Missing data is omitted, never invented, and an unavailable source
serves the last known good entry marked degraded/stale.

The source calls are injected callables so this module stays pure and testable
and knows no HTTP details. The live wiring supplies them from the data systems.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

Lookup = Callable[[str], Awaitable[dict[str, Any] | None]]


@dataclass(frozen=True)
class InstrumentReference:
    symbol: str
    asset_class: str
    venue: str
    quote_currency: str
    name: str = ""
    source: str = ""
    as_of: float = 0.0
    degraded: bool = False
    stale: bool = False
    relationships: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "asset_class": self.asset_class,
            "venue": self.venue,
            "quote_currency": self.quote_currency,
            "name": self.name,
            "source": self.source,
            "as_of": self.as_of,
            "degraded": self.degraded,
            "stale": self.stale,
            "relationships": dict(self.relationships),
        }


class ReferenceDataProvider:
    """Resolve an instrument reference with cache, fallback and degradation.

    ``ontology_lookup`` is the master; ``entity_resolver`` is the fallback.
    ``graph_lookup`` returns relationship facts (venue/issuer/industry/index) and
    is optional. Any source raising is a degradation, not a crash.
    """

    def __init__(
        self,
        ontology_lookup: Lookup,
        entity_resolver: Lookup,
        graph_lookup: Lookup | None = None,
        *,
        ttl_seconds: float = 3600.0,
        freshness_seconds: float = 86400.0,
    ) -> None:
        self._ontology = ontology_lookup
        self._resolver = entity_resolver
        self._graph = graph_lookup
        self._ttl = ttl_seconds
        self._freshness = freshness_seconds
        self._cache: dict[str, tuple[InstrumentReference, float]] = {}

    async def resolve(self, symbol: str) -> InstrumentReference | None:
        key = (symbol or "").strip().upper()
        if not key:
            return None
        cached = self._cache.get(key)
        if cached is not None and time.time() - cached[1] < self._ttl:
            ref, fetched = cached
            return self._with_freshness(ref, fetched)

        payload, source, outage = await self._lookup(key)
        if payload is None:
            if outage and cached is not None:
                # A source outage is not "unknown symbol": serve the last known
                # good reference and say so.
                return self._degraded(cached[0])
            return None
        ref = self._build(key, payload, source)
        self._cache[key] = (ref, time.time())
        return self._with_freshness(ref, time.time())

    async def detail(self, symbol: str) -> dict[str, Any] | None:
        ref = await self.resolve(symbol)
        if ref is None:
            return None
        relationships = await self._relationships(symbol, ref)
        return {
            **ref.as_dict(),
            "relationships": relationships,
            "degraded": ref.degraded or bool(relationships.get("degraded")),
        }

    async def _lookup(
        self, symbol: str
    ) -> tuple[dict[str, Any] | None, str, bool]:
        outage = False
        try:
            payload = await self._ontology(symbol)
        except Exception:  # noqa: BLE001 - a source outage is a fallback trigger
            payload = None
            outage = True
        if payload is not None:
            return payload, "ontology", False
        try:
            payload = await self._resolver(symbol)
        except Exception:  # noqa: BLE001
            payload = None
            outage = True
        if payload is not None:
            return payload, "fd-open-data", False
        return None, "", outage

    def _build(self, symbol: str, payload: dict[str, Any], source: str) -> InstrumentReference:
        asset_class = payload.get("asset_class")
        if not asset_class:
            raise ValueError(
                f"reference for {symbol} has no asset_class; refusing to guess"
            )
        return InstrumentReference(
            symbol=symbol,
            asset_class=str(asset_class),
            venue=str(payload.get("venue") or ""),
            quote_currency=str(payload.get("quote_currency") or "USD"),
            name=str(payload.get("name") or ""),
            source=source,
            as_of=float(payload.get("as_of") or time.time()),
        )

    async def _relationships(self, symbol: str, ref: InstrumentReference) -> dict[str, Any]:
        if self._graph is None:
            return {}
        try:
            facts = await self._graph(symbol)
        except Exception:  # noqa: BLE001 - enrichment is fail-soft
            return {"degraded": True}
        if not facts:
            return {}
        return dict(facts)

    @staticmethod
    def _degraded(ref: InstrumentReference) -> InstrumentReference:
        return InstrumentReference(
            symbol=ref.symbol,
            asset_class=ref.asset_class,
            venue=ref.venue,
            quote_currency=ref.quote_currency,
            name=ref.name,
            source=ref.source,
            as_of=ref.as_of,
            degraded=True,
            stale=True,
            relationships=ref.relationships,
        )

    def _with_freshness(self, ref: InstrumentReference, fetched_at: float) -> InstrumentReference:
        age = max(0.0, time.time() - fetched_at)
        return InstrumentReference(
            symbol=ref.symbol,
            asset_class=ref.asset_class,
            venue=ref.venue,
            quote_currency=ref.quote_currency,
            name=ref.name,
            source=ref.source,
            as_of=ref.as_of,
            degraded=ref.degraded,
            stale=age >= self._freshness,
            relationships=ref.relationships,
        )
