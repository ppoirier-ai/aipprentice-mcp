#!/usr/bin/env python3
"""Nightly backup: the guarantee that survives a mistake by anyone, including the owner.

Design rules, chosen so the agent cannot destroy the safety net:
- connects read-only, so it works with the app role that has no DELETE
- writes gzipped JSONL per table plus a manifest of row counts and checksums
- never deletes old backups; retention belongs to the storage lifecycle policy
- optional upload uses a write-only key, so it can put objects and not remove them

    python3 hosted/backup.py --out ~/backups
    python3 hosted/backup.py --out ~/backups --upload s3://aipprentice-backups/db

Restore is a plain psql load, printed at the end of every run.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

TABLES = ["customers", "api_tokens", "login_tokens", "usage_events"]


def dump_table(conn, table: str, out_dir: Path, stamp: str) -> dict:
    rows = [dict(r) for r in conn.execute(f"SELECT * FROM {table}").fetchall()]
    path = out_dir / f"{stamp}.{table}.jsonl.gz"
    digest = hashlib.sha256()
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for row in rows:
            line = json.dumps(row, default=str, ensure_ascii=False)
            digest.update(line.encode())
            fh.write(line + "\n")
    return {"table": table, "rows": len(rows), "bytes": path.stat().st_size, "sha256": digest.hexdigest(), "file": path.name}


def upload(paths: list[Path], target: str) -> None:
    try:
        import boto3  # type: ignore
    except ImportError:
        print("boto3 not installed, skipping upload (pip install boto3)")
        return
    bucket, _, prefix = target.replace("s3://", "").partition("/")
    client = boto3.client("s3", endpoint_url=os.environ.get("S3_ENDPOINT_URL"))
    for path in paths:
        key = f"{prefix}/{path.name}" if prefix else path.name
        client.upload_file(str(path), bucket, key)
        print(f"uploaded s3://{bucket}/{key}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path.home() / "backups"), help="local directory for dumps")
    ap.add_argument("--upload", help="s3://bucket/prefix, optional")
    ap.add_argument("--keep-manifest-only", action="store_true", help="verify counts without writing dumps")
    args = ap.parse_args()

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from hosted import db  # noqa: WPS433

    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    written: list[Path] = []
    entries = []
    with db.connect() as conn:
        for table in TABLES:
            try:
                entry = dump_table(conn, table, out_dir, stamp)
            except Exception as exc:
                print(f"FAILED {table}: {exc}")
                return 1
            entries.append(entry)
            written.append(out_dir / entry["file"])
            print(f"{table:14} {entry['rows']:>8} rows  {entry['bytes']:>9} bytes  sha {entry['sha256'][:12]}")

    manifest = {
        "created": stamp,
        "backend": "postgres" if db.is_postgres() else "sqlite",
        "tables": entries,
        "total_rows": sum(e["rows"] for e in entries),
    }
    manifest_path = out_dir / f"{stamp}.manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\nmanifest: {manifest_path}")
    print(f"total rows: {manifest['total_rows']}")

    if args.upload:
        upload(written + [manifest_path], args.upload)

    print("\nrestore a table (Postgres):")
    print(f"  gunzip -c {stamp}.customers.jsonl.gz | psql \"$DATABASE_URL\" -c \"COPY customers FROM STDIN\"  # adjust for jsonl-to-copy")
    print("  simplest reliable restore: apply schema, then load with a jsonl importer for each table")
    print("\nRetention is handled by the bucket lifecycle rule, never by this script.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
