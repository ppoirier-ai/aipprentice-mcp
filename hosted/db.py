#!/usr/bin/env python3
"""One connection seam: SQLite for local development, Postgres for Supabase.

The service code does not care which one it gets. `?` placeholders are translated
to `%s` for Postgres, rows behave like dicts in both, and `with connect() as conn`
commits on success.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime
from pathlib import Path
from decimal import Decimal
from typing import Any, Iterable

BASE_DIR = Path(__file__).resolve().parent
SQLITE_DEFAULT = BASE_DIR / "aipprentice.db"
PG_SCHEMA = BASE_DIR / "schema.postgres.sql"
SQLITE_SCHEMA = BASE_DIR / "schema.sql"


def dsn() -> str | None:
    # The deployed service sets AIPP_DATABASE_URL to the restricted app role.
    # Tooling leaves it unset and uses DATABASE_URL (owner) for migrations.
    value = (
        os.environ.get("AIPP_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or os.environ.get("SUPABASE_DB_URL")
    )
    if value:
        return value
    env_file = Path.home() / ".hermes" / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith(("DATABASE_URL=", "SUPABASE_DB_URL=", "AIPPRENTICE_SERVICE_DATABASE_URL=")):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def is_postgres() -> bool:
    target = dsn()
    return bool(target and target.startswith(("postgres://", "postgresql://")))


def _portable(value):
    """Postgres gives datetimes and Decimals; JSON responses need plain types."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


class Row(dict):
    """Dict with positional access, so both driver styles look the same."""

    def __init__(self, mapping):
        super().__init__({k: _portable(v) for k, v in dict(mapping).items()})

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class Cursor:
    def __init__(self, cur: Any, postgres: bool):
        self._cur = cur
        self._pg = postgres

    def fetchone(self):
        row = self._cur.fetchone()
        if row is None:
            return None
        return Row(row) if self._pg else row

    def fetchall(self):
        rows = self._cur.fetchall()
        return [Row(r) for r in rows] if self._pg else rows

    @property
    def rowcount(self) -> int:
        return getattr(self._cur, "rowcount", -1)

    def __iter__(self):
        for row in self._cur:
            yield Row(row) if self._pg else row


class Connection:
    def __init__(self) -> None:
        target = dsn()
        if target and target.startswith(("postgres://", "postgresql://")):
            import psycopg
            from psycopg.rows import dict_row

            self._pg = True
            self._raw = psycopg.connect(target, row_factory=dict_row, connect_timeout=20)
        else:
            self._pg = False
            path = str(target or os.environ.get("AIPP_DB") or SQLITE_DEFAULT)
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._raw = sqlite3.connect(path, timeout=10)
            self._raw.row_factory = sqlite3.Row
            self._raw.execute("PRAGMA foreign_keys=ON")

    @property
    def postgres(self) -> bool:
        return self._pg

    def execute(self, sql: str, params: Iterable[Any] = ()) -> Cursor:
        if self._pg and "?" in sql:
            sql = sql.replace("?", "%s")
        cur = self._raw.cursor()
        cur.execute(sql, tuple(params))
        return Cursor(cur, self._pg)

    def executescript(self, sql: str) -> None:
        if not self._pg:
            self._raw.executescript(sql)
            return
        cleaned = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
        for stmt in [s.strip() for s in cleaned.split(";") if s.strip()]:
            self._raw.cursor().execute(stmt)

    def __enter__(self) -> "Connection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            self._raw.commit() if exc_type is None else self._raw.rollback()
        finally:
            self._raw.close()


def connect() -> Connection:
    return Connection()


def init_db() -> str:
    """Create the schema if it is missing. Returns which backend was used."""
    with connect() as conn:
        schema = PG_SCHEMA if conn.postgres else SQLITE_SCHEMA
        conn.executescript(schema.read_text(encoding="utf-8"))
    return "postgres" if is_postgres() else "sqlite"
