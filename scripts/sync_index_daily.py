#!/usr/bin/env python3
"""Keep the index benchmark series current in the semantic store.

Why: `index-seed` was imported once (2026-11-26) and nothing refreshes it. By
2026-11-30 the benchmark stopped at 2026-11-25 while stock bars reached
2026-11-27, so benchmark-relative metrics silently lost aligned points. The
price-source declaration says index supply is provisional; provisional still
has to be *current*.

Behaviour:
  - fetch daily bars for a fixed index list from the sina route (akshare
    `stock_zh_index_daily`; eastmoney history is refused from this network),
  - append only dates the store lacks (ON CONFLICT DO NOTHING on
    `uq_sem_obs`), same `source_used='index-seed'` provenance as the import,
  - never rewrite history, never interpolate.

Usage (inside a pod that has akshare + psycopg2 and FD_OPEN_DATA_* DSN):
    python scripts/sync_index_daily.py --dry-run
    python scripts/sync_index_daily.py --days 30
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

INDEX_CODES = ("000300", "000905")
SINA_SYMBOL = {"000300": "sh000300", "000905": "sh000905"}
SOURCE_ID = "index-seed"

#: field → (concept code, unit). Same mapping as the one-time import.
FIELD_CONCEPT = {
    "open": ("price.open", "point"),
    "close": ("price.close", "point"),
    "high": ("price.high", "point"),
    "low": ("price.low", "point"),
    "volume": ("price.volume", "shares"),
    "amount": ("price.amount", "currency"),
}


def fetch_bars(code: str, days: int) -> list[dict]:
    import akshare as ak

    df = ak.stock_zh_index_daily(symbol=SINA_SYMBOL[code])
    df = df.tail(max(days, 5))
    rows = []
    for _, r in df.iterrows():
        rows.append(
            {
                "date": str(r["date"])[:10],
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": float(r["volume"]),
            }
        )
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    dsn = (
        os.environ.get("FD_OPEN_DATA_MCP_DATABASE_URL")
        or os.environ.get("FD_OPEN_DATA_DSN")
        or os.environ.get("ASTOCK_DSN")
    )
    if not dsn:
        print(json.dumps({"state": "cannot_run", "reason": "no semantic DSN"}))
        return 2
    import psycopg2

    report: dict[str, dict] = {}
    con = psycopg2.connect(dsn, connect_timeout=10)
    try:
        cur = con.cursor()
        cur.execute(
            "SELECT id, code FROM entities WHERE entity_type = 'index' AND code = ANY(%s)",
            (list(INDEX_CODES),),
        )
        entities = {code: eid for eid, code in cur.fetchall()}
        cur.execute(
            "SELECT id, code FROM concepts WHERE entity_type = 'index' AND code LIKE 'price.%%'",
        )
        concepts = {code: cid for cid, code in cur.fetchall()}
        fetched_at = dt.datetime.utcnow()
        for code in INDEX_CODES:
            if code not in entities:
                report[code] = {"error": "entity missing"}
                continue
            bars = fetch_bars(code, args.days)
            written = existing = 0
            for bar in bars:
                for field, (concept_code, unit) in FIELD_CONCEPT.items():
                    if field not in bar:
                        continue
                    concept_id = concepts.get(concept_code)
                    if concept_id is None:
                        continue
                    if args.dry_run:
                        cur.execute(
                            "SELECT 1 FROM semantic_observations WHERE concept_id=%s AND entity_type='index'"
                            " AND entity_id=%s AND date=%s AND granularity='day' AND source_used=%s",
                            (concept_id, entities[code], bar["date"], SOURCE_ID),
                        )
                        if cur.fetchone():
                            existing += 1
                        else:
                            written += 1
                        continue
                    cur.execute(
                        "INSERT INTO semantic_observations"
                        " (concept_id, entity_type, entity_id, date, granularity, value, unit,"
                        "  source_used, fetched_at, obs_month)"
                        " VALUES (%s,'index',%s,%s,'day',%s,%s,%s,%s,%s)"
                        " ON CONFLICT (concept_id, entity_type, entity_id, date, granularity, source_used)"
                        " DO NOTHING",
                        (
                            concept_id,
                            entities[code],
                            bar["date"],
                            str(bar[field]),
                            unit,
                            SOURCE_ID,
                            fetched_at,
                            bar["date"][:7],
                        ),
                    )
                    if cur.rowcount:
                        written += 1
                    else:
                        existing += 1
            report[code] = {
                "bars": len(bars),
                "last_fetched": bars[-1]["date"] if bars else None,
                "written": written,
                "existing": existing,
            }
        if args.dry_run:
            con.rollback()
        else:
            con.commit()
    finally:
        con.close()

    out = {"state": "ok", "dry_run": args.dry_run, "source_id": SOURCE_ID, "indexes": report}
    print(json.dumps(out, ensure_ascii=False) if args.json else out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
