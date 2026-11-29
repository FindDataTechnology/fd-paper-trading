#!/usr/bin/env python3
"""Dual-channel coverage check for the rotation universe seed file.

Every seeded member must be readable on BOTH channels at the same water mark:

  channel B  fd-daas-mcp  alerts_get_series_latest(source_table=scraw_<code>_daily)
             -> rows > 0, series_ref.as_of_max == the run's max over all members
  channel T  fd-paper-trading market provider -> >= MIN_BARS daily bars, last bar
             == the same max

The seed file is the single source of truth
(DAAS/fd-daas-mcp/daas-mcp/seeds/rotation-universe.txt). A member that fails is a
real gap: the rotation pack would rank it on B and then fail to backtest it on T.

Exit codes: 0 all good / 1 violations / 2 cannot run (transport, provider, seed).

Usage (inside the fd-paper-trading pod, or any env with its deps):

    python3 scripts/check_rotation_universe.py --seed-file /etc/seed/rotation-universe.txt \
        --daas-url http://fd-daas-mcp:8311/mcp --json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone

PROTOCOL_VERSION = "2024-11-05"
MIN_BARS = 60


def parse_seed(path: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 3:
                continue
            out.append((parts[0], parts[2]))
    return out


# ── channel B over MCP ─────────────────────────────────────────────


def _parse_sse(body: str) -> dict:
    for line in body.splitlines():
        if line.startswith("data:"):
            try:
                return json.loads(line[5:].strip())
            except ValueError:
                continue
    try:
        return json.loads(body)
    except ValueError:
        return {}


def _post(url: str, payload: dict, session: str | None = None) -> tuple[dict, str | None]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session:
        headers["mcp-session-id"] = session
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        return _parse_sse(response.read().decode("utf-8", "replace")), response.headers.get(
            "mcp-session-id"
        )


class DaasClient:
    def __init__(self, url: str):
        self.url = url
        self.session: str | None = None

    def connect(self) -> None:
        _, self.session = _post(
            self.url,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "rotation-universe-check", "version": "1"},
                },
            },
        )
        if not self.session:
            raise RuntimeError("no mcp-session-id from initialize")
        _post(
            self.url,
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            self.session,
        )

    def series(self, code: str) -> dict:
        reply, _ = _post(
            self.url,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "alerts_get_series_latest",
                    "arguments": {
                        "source_table": f"scraw_{code}_daily",
                        "date_column": "date",
                        "value_column": "Close",
                        "limit": 2,
                    },
                },
            },
            self.session,
        )
        result = (reply or {}).get("result") or {}
        content = result.get("content") or []
        text = content[0].get("text") if content and isinstance(content[0], dict) else ""
        payload = json.loads(text) if text else {}
        return payload


# ── channel T ─────────────────────────────────────────────────────


async def channel_t(seed: list[tuple[str, str]]) -> dict[str, dict]:
    from fd_paper_trading.config import get_settings
    from fd_paper_trading.marketdata import build_market_data_provider

    provider = build_market_data_provider(get_settings())
    out: dict[str, dict] = {}
    for code, _group in seed:
        bars = await provider.get_bars(code, "1d", MIN_BARS)
        last = (
            datetime.fromtimestamp(bars[-1].ts, tz=timezone.utc).date().isoformat()
            if bars
            else None
        )
        out[code] = {"bars": len(bars), "last": last}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed-file", required=True)
    ap.add_argument("--daas-url", default="http://fd-daas-mcp:8311/mcp")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        seed = parse_seed(args.seed_file)
    except OSError as exc:
        print(json.dumps({"state": "cannot_run", "reason": str(exc)}) if args.json else exc)
        return 2
    if not seed:
        print(json.dumps({"state": "cannot_run", "reason": "empty seed file"}) if args.json else "empty seed")
        return 2

    try:
        client = DaasClient(args.daas_url)
        client.connect()
        b_facts: dict[str, dict] = {}
        for code, _group in seed:
            payload = client.series(code)
            rows = payload.get("rows") or []
            ref = payload.get("series_ref") or {}
            b_facts[code] = {
                "rows": len(rows),
                "as_of_max": ref.get("as_of_max"),
                "error": payload.get("error"),
            }
        t_facts = asyncio.run(channel_t(seed))
    except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as exc:
        print(json.dumps({"state": "cannot_run", "reason": f"{type(exc).__name__}: {exc}"}) if args.json else exc)
        return 2

    marks = [f["as_of_max"] for f in b_facts.values() if f["as_of_max"]]
    expected = max(marks) if marks else None
    violations = []
    for code, group in seed:
        b = b_facts.get(code) or {}
        t = t_facts.get(code) or {}
        if not b.get("rows") or b.get("as_of_max") != expected:
            violations.append(
                {
                    "code": code,
                    "group": group,
                    "channel": "B",
                    "reason": b.get("error") or f"rows={b.get('rows')} as_of_max={b.get('as_of_max')} (expected {expected})",
                }
            )
        if t.get("bars", 0) < MIN_BARS or t.get("last") != expected:
            violations.append(
                {
                    "code": code,
                    "group": group,
                    "channel": "T",
                    "reason": f"bars={t.get('bars')} last={t.get('last')} (expected {expected})",
                }
            )

    verdict = {
        "state": "violation" if violations else "ok",
        "expected_as_of_max": expected,
        "members": len(seed),
        "groups": len({g for _c, g in seed}),
        "violations": violations,
    }
    print(json.dumps(verdict, ensure_ascii=False) if args.json else verdict)
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
