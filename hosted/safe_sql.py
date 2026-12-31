#!/usr/bin/env python3
"""A guard in front of any SQL this agent runs against a real database.

Three things it does:
1. Classifies every statement as read, write or destructive.
2. Refuses destructive statements unless an explicit approval phrase is passed.
3. Appends every attempt, allowed or refused, to an audit log.

The point is not that the agent is malicious. It is that a confident agent with a
connection string will eventually run the wrong statement, and a refusal plus a log
turns a disaster into a message.

Usage:
    python3 hosted/safe_sql.py "SELECT count(*) FROM customers"
    python3 hosted/safe_sql.py --file migration.sql            # forward-only DDL
    python3 hosted/safe_sql.py --allow-destructive "DELETE ..." --confirm "I APPROVE DELETION"

Env:
    DATABASE_URL        connection target (Postgres or sqlite path)
    AIPP_AUDIT_LOG      where to append JSONL (default ~/.hermes/logs/safe_sql.jsonl)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

APPROVAL_PHRASE = "I APPROVE DELETION"
AUDIT_LOG = Path(os.environ.get("AIPP_AUDIT_LOG", Path.home() / ".hermes" / "logs" / "safe_sql.jsonl"))

DESTRUCTIVE = [
    r"^\s*drop\s+(table|database|schema|index|view|materialized|function|trigger|policy|role|extension)\b",
    r"^\s*truncate\b",
    r"^\s*delete\s+from\b",
    r"^\s*alter\s+table\b.*\bdrop\s+(column|constraint)\b",
    r"^\s*alter\s+database\b",
    r"^\s*drop\s+owned\b",
    r"^\s*reassign\s+owned\b",
    r"^\s*pg_terminate_backend\b",
]
WRITE = [
    r"^\s*insert\b",
    r"^\s*update\b",
    r"^\s*alter\s+table\b",
    r"^\s*create\s+(table|index|view|materialized|function|trigger|policy|schema|extension)\b",
    r"^\s*grant\b",
    r"^\s*revoke\b",
    r"^\s*comment\s+on\b",
]
READ = [r"^\s*(select|with|show|explain|values)\b"]


def classify(sql: str) -> str:
    """read, write or destructive, taking the worst case across statements."""
    body = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    statements = [s.strip() for s in body.split(";") if s.strip()]
    if not statements:
        return "read"
    rank = {"read": 0, "write": 1, "destructive": 2}
    worst = "read"
    for stmt in statements:
        low = stmt.lower()
        if any(re.search(p, low, re.I | re.S) for p in DESTRUCTIVE):
            return "destructive"
        if any(re.search(p, low, re.I | re.S) for p in WRITE):
            kind = "write"
        elif any(re.search(p, low, re.I | re.S) for p in READ):
            kind = "read"
        else:
            kind = "write"
        if rank[kind] > rank[worst]:
            worst = kind
    return worst


def audit(sql: str, kind: str, allowed: bool, note: str = "") -> None:
    AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": kind,
        "allowed": allowed,
        "note": note,
        "sha256": hashlib.sha256(sql.encode()).hexdigest()[:16],
        "sql": sql.strip()[:500],
        "cwd": os.getcwd(),
    }
    with AUDIT_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def guard(sql: str, allow_destructive: bool, confirm: str | None) -> tuple[bool, str]:
    kind = classify(sql)
    if kind != "destructive":
        audit(sql, kind, True)
        return True, kind
    if not allow_destructive:
        audit(sql, kind, False, "refused: destructive without --allow-destructive")
        return False, kind
    if (confirm or "").strip() != APPROVAL_PHRASE:
        audit(sql, kind, False, "refused: missing approval phrase")
        return False, kind
    audit(sql, kind, True, "approved by phrase")
    return True, kind


def execute(sql: str) -> list[dict]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from hosted import db  # noqa: WPS433

    started = time.time()
    with db.connect() as conn:
        rows: list[dict] = []
        cur = conn.execute(sql)
        try:
            rows = [dict(r) for r in cur.fetchall()]
        except Exception:
            rows = []
        elapsed = int((time.time() - started) * 1000)
        if rows:
            print(f"{len(rows)} row(s) in {elapsed}ms")
        else:
            print(f"ok in {elapsed}ms (rowcount {cur.rowcount})")
        return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("sql", nargs="?", help="statement to run")
    ap.add_argument("--file", help="run statements from a .sql file")
    ap.add_argument("--allow-destructive", action="store_true")
    ap.add_argument("--confirm", help=f'approval phrase: "{APPROVAL_PHRASE}"')
    ap.add_argument("--classify-only", action="store_true", help="print the classification and exit")
    args = ap.parse_args()

    sql = Path(args.file).read_text(encoding="utf-8") if args.file else (args.sql or "")
    if not sql.strip():
        ap.error("pass a statement or --file")

    if args.classify_only:
        print(classify(sql))
        return 0

    ok, kind = guard(sql, args.allow_destructive, args.confirm)
    print(f"classification: {kind}")
    if not ok:
        print(
            "REFUSED. Destructive statements need --allow-destructive and "
            f'--confirm "{APPROVAL_PHRASE}", and in this setup they need the owner, not the agent.'
        )
        return 2

    rows = execute(sql)
    if rows:
        print(json.dumps(rows[:20], indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
