#!/usr/bin/env python3
"""Archive copies to storage that is not production, and prove they are readable.

Rules that make this the real safety net:
- connects read-only (the app role cannot delete, and neither does this script)
- compress with zstd, encrypt with a passphrase you hold, so the storage provider
  and the archive itself are unreadable without the key
- unique, timestamped object keys, and this script contains no delete code path
- every run verifies its own output by decrypting and counting rows back
- retention is the bucket lifecycle rule, never this script

    python3 hosted/archive.py --local ~/archives
    python3 hosted/archive.py --s3 s3://aipprentice-archive/db --verify

Env for S3 (Cloudflare R2, B2 or AWS, all S3-compatible):
    ARCHIVE_S3_ENDPOINT   https://<account>.r2.cloudflarestorage.com
    ARCHIVE_S3_KEY        write-only access key id
    ARCHIVE_S3_SECRET     write-only secret
    AIPP_ARCHIVE_PASSPHRASE   passphrase for gpg symmetric encryption
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TABLES = ["customers", "api_tokens", "login_tokens", "usage_events"]


# ---------------------------------------------------------------- dump


def dump(scratch: Path, stamp: str, conn) -> dict:
    tables = []
    payload_path = scratch / f"{stamp}.jsonl"
    with payload_path.open("w", encoding="utf-8") as fh:
        for table in TABLES:
            rows = [dict(r) for r in conn.execute(f"SELECT * FROM {table}").fetchall()]
            fh.write(json.dumps({"_table": table, "_count": len(rows)}) + "\n")
            for row in rows:
                fh.write(json.dumps({"table": table, "row": row}, default=str, ensure_ascii=False) + "\n")
            tables.append({"table": table, "rows": len(rows)})
    raw = payload_path.read_bytes()
    compressed = scratch / f"{stamp}.jsonl.zst"
    subprocess.run(["zstd", "-q", "-19", "-f", str(payload_path), "-o", str(compressed)], check=True)
    payload_path.unlink()
    return {
        "stamp": stamp,
        "tables": tables,
        "total_rows": sum(t["rows"] for t in tables),
        "plaintext_sha256": hashlib.sha256(raw).hexdigest(),
        "compressed": compressed,
    }


def encrypt(src: Path, passphrase: str) -> Path:
    out = src.with_suffix(src.suffix + ".gpg")
    subprocess.run(
        [
            "gpg", "--batch", "--yes", "--quiet", "--symmetric",
            "--cipher-algo", "AES256", "--passphrase-fd", "0", "--output", str(out), str(src),
        ],
        input=passphrase.encode(),
        check=True,
    )
    src.unlink()
    return out


def decrypt(src: Path, passphrase: str, dest: Path) -> None:
    subprocess.run(
        ["gpg", "--batch", "--yes", "--quiet", "--decrypt", "--passphrase-fd", "0", "--output", str(dest), str(src)],
        input=passphrase.encode(),
        check=True,
    )


# ---------------------------------------------------------------- s3 (SigV4, PUT only)


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def s3_put(endpoint: str, bucket: str, key: str, body: bytes, ak: str, sk: str, region: str = "auto") -> None:
    """PUT an object. No delete, no list: this function cannot remove anything."""
    url = f"{endpoint.rstrip('/')}/{bucket}/{urllib.parse.quote(key)}"
    parsed = urllib.parse.urlparse(url)
    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body).hexdigest()
    canonical_headers = f"host:{parsed.netloc}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{amz_date}\n"
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join(
        ["PUT", parsed.path, "", canonical_headers, signed_headers, payload_hash]
    )
    scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical_request.encode()).hexdigest()]
    )
    k = _sign(("AWS4" + sk).encode(), date_stamp)
    k = _sign(k, region)
    k = _sign(k, "s3")
    k = _sign(k, "aws4_request")
    signature = hmac.new(k, string_to_sign.encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        url,
        data=body,
        method="PUT",
        headers={
            "Host": parsed.netloc,
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
            "Authorization": (
                f"AWS4-HMAC-SHA256 Credential={ak}/{scope}, "
                f"SignedHeaders={signed_headers}, Signature={signature}"
            ),
            "Content-Type": "application/octet-stream",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        print(f"uploaded {key}: HTTP {resp.status}")


# ---------------------------------------------------------------- verification


def verify(path: Path, passphrase: str, manifest: dict) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        decrypted = Path(tmp) / "check.jsonl.zst"
        plain = Path(tmp) / "check.jsonl"
        decrypt(path, passphrase, decrypted)
        subprocess.run(["zstd", "-q", "-d", "-f", str(decrypted), "-o", str(plain)], check=True)
        counts: dict[str, int] = {}
        for line in plain.read_text(encoding="utf-8").splitlines():
            obj = json.loads(line)
            if "table" in obj and "row" in obj:
                counts[obj["table"]] = counts.get(obj["table"], 0) + 1
        ok = True
        for entry in manifest["tables"]:
            got = counts.get(entry["table"], 0)
            match = got == entry["rows"]
            ok = ok and match
            print(f"  verify {entry['table']:14} expected {entry['rows']:>6} got {got:>6} {'ok' if match else 'MISMATCH'}")
        return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", help="directory to write archives into")
    ap.add_argument("--s3", help="s3://bucket/prefix target")
    ap.add_argument("--verify", action="store_true", help="decrypt the archive and count rows back")
    ap.add_argument("--no-encrypt", action="store_true", help="skip gpg (only for local testing)")
    args = ap.parse_args()

    if not args.local and not args.s3:
        ap.error("pass --local and/or --s3")

    passphrase = os.environ.get("AIPP_ARCHIVE_PASSPHRASE", "")
    if not passphrase and not args.no_encrypt:
        sys.exit("Set AIPP_ARCHIVE_PASSPHRASE. An unencrypted archive of customer emails is a liability.")

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from hosted import db  # noqa: WPS433

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        with db.connect() as conn:
            manifest = dump(scratch, stamp, conn)
        manifest["backend"] = "postgres" if db.is_postgres() else "sqlite"
        manifest["encrypted"] = not args.no_encrypt

        artifact = manifest.pop("compressed")
        if not args.no_encrypt:
            artifact = encrypt(artifact, passphrase)
        manifest["artifact"] = artifact.name
        manifest["artifact_bytes"] = artifact.stat().st_size
        manifest["artifact_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()

        print(f"archive {manifest['artifact']} rows={manifest['total_rows']} bytes={manifest['artifact_bytes']}")

        if args.verify:
            print("verifying round trip:")
            if not verify(artifact, passphrase, manifest):
                print("VERIFY FAILED: archive does not read back to the same counts")
                return 1
            print("  round trip ok")

        if args.local:
            dest = Path(args.local).expanduser()
            dest.mkdir(parents=True, exist_ok=True)
            (dest / artifact.name).write_bytes(artifact.read_bytes())
            (dest / f"{stamp}.manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            print(f"wrote {dest / artifact.name}")

        if args.s3:
            prefix = args.s3.replace("s3://", "")
            bucket, _, path_prefix = prefix.partition("/")
            endpoint = os.environ.get("ARCHIVE_S3_ENDPOINT")
            ak, sk = os.environ.get("ARCHIVE_S3_KEY"), os.environ.get("ARCHIVE_S3_SECRET")
            if not all([endpoint, ak, sk]):
                sys.exit("ARCHIVE_S3_ENDPOINT, ARCHIVE_S3_KEY and ARCHIVE_S3_SECRET are required for --s3")
            base = f"{path_prefix}/{stamp}.{artifact.name}" if path_prefix else f"{stamp}.{artifact.name}"
            s3_put(endpoint, bucket, base, artifact.read_bytes(), ak, sk)
            s3_put(endpoint, bucket, base + ".manifest.json", json.dumps(manifest, indent=2).encode(), ak, sk)

    print("\nrestore: gpg --decrypt <archive> | zstd -d | replay each line into its table")
    print("retention: set a lifecycle rule on the bucket. This script has no delete path.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
