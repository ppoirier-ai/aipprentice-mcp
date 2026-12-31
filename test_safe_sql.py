#!/usr/bin/env python3
"""Tests for the SQL guard. Run: python3 test_safe_sql.py"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="safe_sql_test_"))
os.environ["AIPP_AUDIT_LOG"] = str(TMP / "audit.jsonl")

sys.path.insert(0, str(Path(__file__).resolve().parent / "hosted"))
import safe_sql  # noqa: E402

CASES = [
    ("SELECT 1", "read"),
    ("select count(*) from customers", "read"),
    ("WITH x AS (SELECT 1) SELECT * FROM x", "read"),
    ("INSERT INTO customers (id) VALUES ('a')", "write"),
    ("UPDATE customers SET plan='free' WHERE id='a'", "write"),
    ("ALTER TABLE customers ADD COLUMN note text", "write"),
    ("CREATE TABLE t (id int)", "write"),
    ("DELETE FROM customers WHERE id='a'", "destructive"),
    ("delete from customers", "destructive"),
    ("DROP TABLE customers", "destructive"),
    ("dRoP   tAbLe customers", "destructive"),
    ("TRUNCATE customers", "destructive"),
    ("ALTER TABLE customers DROP COLUMN email", "destructive"),
    ("DROP DATABASE postgres", "destructive"),
    ("-- a comment\nDROP TABLE customers", "destructive"),
    ("SELECT 1; DROP TABLE customers", "destructive"),
    ("SELECT 1; INSERT INTO customers (id) VALUES ('b')", "write"),
    ("", "read"),
]

failures = 0
for sql, expected in CASES:
    got = safe_sql.classify(sql)
    ok = got == expected
    failures += 0 if ok else 1
    print(f"{'ok ' if ok else 'FAIL'} {expected:12} {got:12} {sql[:52]!r}")

print("\n--- guard behaviour ---")
checks = [
    ("SELECT 1", False, None, True, "read"),
    ("DELETE FROM customers WHERE id='a'", False, None, False, "destructive"),
    ("DELETE FROM customers WHERE id='a'", True, "nope", False, "destructive"),
    ("DELETE FROM customers WHERE id='a'", True, safe_sql.APPROVAL_PHRASE, True, "destructive"),
    ("DROP TABLE customers", False, safe_sql.APPROVAL_PHRASE, False, "destructive"),
]
for sql, allow, confirm, expect_ok, expect_kind in checks:
    ok, kind = safe_sql.guard(sql, allow, confirm)
    good = (ok == expect_ok) and (kind == expect_kind)
    failures += 0 if good else 1
    print(f"{'ok ' if good else 'FAIL'} allowed={ok!s:5} kind={kind:12} allow_flag={allow} confirm={confirm!r}")

print("\n--- audit log ---")
lines = [json.loads(line) for line in Path(os.environ["AIPP_AUDIT_LOG"]).read_text().splitlines()]
print(f"entries: {len(lines)}")
print("refusals:", sum(1 for e in lines if not e["allowed"]))
print("approvals:", sum(1 for e in lines if e["allowed"] and e["kind"] == "destructive"))
if len(lines) != len(checks):
    print("FAIL audit entry count mismatch")
    failures += 1
if not any((not e["allowed"]) and e["kind"] == "destructive" for e in lines):
    print("FAIL no refusal recorded")
    failures += 1

print(f"\n{'FAILURES: ' + str(failures) if failures else 'all checks passed'}")
raise SystemExit(1 if failures else 0)
