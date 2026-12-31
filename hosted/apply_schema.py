#!/usr/bin/env python3
"""Apply the schema to whichever database DATABASE_URL points at.

Usage:
    python3 hosted/apply_schema.py                 # reads DATABASE_URL from env or ~/.hermes/.env
    DATABASE_URL=postgres://... python3 hosted/apply_schema.py --check

Safe to run repeatedly: every statement is IF NOT EXISTS / DROP POLICY + CREATE POLICY.
Prints the resulting tables, row counts and RLS state so the run is verifiable,
not assumed.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_dsn() -> str:
    dsn = os.environ.get("DATABASE_URL") or os.environ.get("SUPABASE_DB_URL")
    if dsn:
        return dsn
    for candidate in (Path.home() / ".hermes" / ".env", HERE.parent / ".env"):
        if candidate.exists():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                if line.startswith(("DATABASE_URL=", "SUPABASE_DB_URL=")):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("No DATABASE_URL found. Put it in ~/.hermes/.env or pass it in the environment.")


def statements(sql: str) -> list[str]:
    cleaned = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    return [s.strip() for s in cleaned.split(";") if s.strip()]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="only report state, do not apply")
    ap.add_argument("--schema", default=str(HERE / "schema.postgres.sql"))
    args = ap.parse_args()

    import psycopg

    dsn = load_dsn()
    host = dsn.split("@")[-1].split("/")[0] if "@" in dsn else "unknown"
    print(f"target: {host}")

    with psycopg.connect(dsn, autocommit=True, connect_timeout=20) as conn:
        if not args.check:
            sql = Path(args.schema).read_text(encoding="utf-8")
            for stmt in statements(sql):
                conn.execute(stmt)
            print(f"applied {len(statements(sql))} statements from {Path(args.schema).name}")

        rows = conn.execute(
            """
            SELECT c.relname AS table,
                   c.relrowsecurity AS rls,
                   (SELECT count(*) FROM information_schema.columns col
                     WHERE col.table_name = c.relname AND col.table_schema='public') AS columns
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname='public' AND c.relkind='r'
              AND c.relname IN ('customers','login_tokens','api_tokens','usage_events')
            ORDER BY c.relname
            """
        ).fetchall()
        print(f"\n{'table':16}{'cols':>5}{'rls':>6}{'rows':>7}")
        for name, rls, cols in rows:
            count = conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            print(f"{name:16}{cols:>5}{str(rls):>6}{count:>7}")

        missing = {"customers", "login_tokens", "api_tokens", "usage_events"} - {r[0] for r in rows}
        if missing:
            print(f"\nMISSING: {sorted(missing)}")
            return 1
    print("\nok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
