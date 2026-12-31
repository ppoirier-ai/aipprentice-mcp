#!/usr/bin/env python3
"""AIpprentice hosted layer: magic-link accounts, API tokens, metered tool calls.

Design decisions that matter:
- Passwordless. A customer proves control of an email with a single-use link.
- The API token is shown once and stored only as a SHA-256 hash. A leaked
  database does not leak working tokens.
- Usage is metered per tool, country and stage. The query text is never stored,
  which keeps the product defensible under GDPR and stops us sitting on other
  people's business plans.
- One seam for production: DATABASE_URL (SQLite here, Postgres in prod) and
  RESEND_API_KEY (dev writes the email to outbox/ instead of sending).

Run:  uvicorn auth_service:app --host 127.0.0.1 --port 8099
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse

BASE_DIR = Path(__file__).resolve().parent
REPO = BASE_DIR.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from server import compare_tools, get_playbook, list_coverage, recommend_stack, search_corpus, search_knowledge

ROOT = BASE_DIR
DB_PATH = Path(os.environ.get("AIPP_DB", ROOT / "aipprentice.db"))
OUTBOX = Path(os.environ.get("AIPP_OUTBOX", ROOT / "outbox"))
PUBLIC_BASE = os.environ.get("AIPP_PUBLIC_BASE", "http://127.0.0.1:8099")
SESSION_SECRET = os.environ.get("AIPP_SESSION_SECRET", "dev-only-change-me")
MAGIC_TTL_MIN = 15
TOKEN_PREFIX = "aip_live_"

app = FastAPI(title="AIpprentice accounts", version="0.1.0")


# ---------------------------------------------------------------- storage


from . import db as _db  # noqa: E402  (single seam: sqlite locally, Postgres in prod)


def db():
    return _db.connect()


def init_db() -> None:
    _db.init_db()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def as_dt(value) -> datetime:
    """Postgres hands back datetime objects, SQLite hands back strings."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value))


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# Schema creation on import is a development convenience. In production the
# service runs as a role with no DDL rights, by design, so it must not try.
if (not _db.is_postgres()) or os.environ.get("AIPP_AUTO_MIGRATE") == "1":
    init_db()


# ---------------------------------------------------------------- sessions


def sign_session(customer_id: str, minutes: int = 60 * 24 * 14) -> str:
    payload = {"cid": customer_id, "exp": int(time.time()) + minutes * 60}
    body = json.dumps(payload, separators=(",", ":")).encode()
    import base64

    raw = base64.urlsafe_b64encode(body).decode().rstrip("=")
    sig = hmac.new(SESSION_SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{raw}.{sig}"


def read_session(cookie: str | None) -> str | None:
    if not cookie or "." not in cookie:
        return None
    raw, sig = cookie.rsplit(".", 1)
    expect = hmac.new(SESSION_SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, expect):
        return None
    import base64

    pad = "=" * (-len(raw) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(raw + pad))
    except Exception:
        return None
    if payload.get("exp", 0) < time.time():
        return None
    return payload.get("cid")


def customer_from_request(request: Request, authorization: str | None) -> str:
    cid = read_session(request.cookies.get("aipp_session"))
    if cid:
        return cid
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        with db() as conn:
            row = conn.execute(
                "SELECT customer_id FROM api_tokens WHERE token_hash=? AND revoked_at IS NULL",
                (sha256(token),),
            ).fetchone()
        if row:
            return row["customer_id"]
    raise HTTPException(status_code=401, detail="sign in first")


# ---------------------------------------------------------------- email


def send_magic_link(email: str, link: str) -> None:
    key = os.environ.get("RESEND_API_KEY")
    if key:
        import urllib.request

        body = json.dumps(
            {
                "from": "AIpprentice <login@aipprentice.work>",
                "to": [email],
                "subject": "Your AIpprentice sign-in link",
                "text": f"Sign in: {link}\n\nThe link works once and expires in {MAGIC_TTL_MIN} minutes.",
            }
        ).encode()
        req = urllib.request.Request(
            "https://api.resend.com/emails",
            data=body,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=20).read()
        return
    OUTBOX.mkdir(parents=True, exist_ok=True)
    name = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(3)}.txt"
    (OUTBOX / name).write_text(f"to: {email}\nlink: {link}\n", encoding="utf-8")


# ---------------------------------------------------------------- auth routes

_request_log: dict[str, list[float]] = {}


def rate_limited(ip: str, limit: int = 5, window: int = 3600) -> bool:
    bucket = [t for t in _request_log.get(ip, []) if time.time() - t < window]
    bucket.append(time.time())
    _request_log[ip] = bucket
    return len(bucket) > limit


@app.post("/auth/request")
def auth_request(payload: dict[str, Any], request: Request) -> JSONResponse:
    email = (payload.get("email") or "").strip().lower()
    if "@" not in email or len(email) > 254:
        raise HTTPException(status_code=400, detail="valid email required")
    ip = request.client.host if request.client else "unknown"
    if rate_limited(ip):
        raise HTTPException(status_code=429, detail="too many requests, try later")
    raw = secrets.token_urlsafe(32)
    with db() as conn:
        conn.execute(
            "INSERT INTO login_tokens (id, customer_id, email, token_hash, expires_at, created_at) VALUES (?,?,?,?,?,?)",
            (
                secrets.token_hex(8),
                None,
                email,
                sha256(raw),
                (datetime.now(timezone.utc) + timedelta(minutes=MAGIC_TTL_MIN)).isoformat(timespec="seconds"),
                now(),
            ),
        )
    send_magic_link(email, f"{PUBLIC_BASE}/auth/verify?token={raw}")
    # Always the same answer: no way to test whether an address is a customer.
    return JSONResponse({"status": "if that address can sign in, a link is on its way"}, status_code=202)


@app.get("/auth/verify")
def auth_verify(token: str, response: Response) -> JSONResponse:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM login_tokens WHERE token_hash=? AND used_at IS NULL", (sha256(token),)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=400, detail="link is invalid or already used")
        if as_dt(row["expires_at"]) < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="link expired, request a new one")
        conn.execute("UPDATE login_tokens SET used_at=? WHERE id=?", (now(), row["id"]))
        cust = conn.execute("SELECT * FROM customers WHERE email=?", (row["email"],)).fetchone()
        if not cust:
            cid = "cus_" + secrets.token_hex(8)
            conn.execute(
                "INSERT INTO customers (id, email, created_at) VALUES (?,?,?)", (cid, row["email"], now())
            )
        else:
            cid = cust["id"]
    out = JSONResponse({"customer_id": cid, "email": row["email"], "next": "POST /api/tokens to create a token"})
    out.set_cookie(
        "aipp_session", sign_session(cid), httponly=True, secure=PUBLIC_BASE.startswith("https"), samesite="lax"
    )
    return out


@app.post("/api/tokens")
def create_token(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)) -> JSONResponse:
    cid = customer_from_request(request, authorization)
    raw = TOKEN_PREFIX + secrets.token_hex(24)
    tid = "tok_" + secrets.token_hex(6)
    with db() as conn:
        conn.execute(
            "INSERT INTO api_tokens (id, customer_id, token_hash, prefix, label, created_at) VALUES (?,?,?,?,?,?)",
            (tid, cid, sha256(raw), raw[:14], (payload.get("label") or "default")[:60], now()),
        )
    return JSONResponse(
        {
            "token_id": tid,
            "token": raw,
            "notice": "This is the only time the token is shown. Store it now.",
            "connect": f"{PUBLIC_BASE}/mcp  with header: Authorization: Bearer <token>",
        }
    )


@app.get("/api/tokens")
def list_tokens(request: Request, authorization: str | None = Header(default=None)) -> JSONResponse:
    cid = customer_from_request(request, authorization)
    with db() as conn:
        rows = conn.execute(
            "SELECT id, prefix, label, created_at, last_used_at, revoked_at FROM api_tokens WHERE customer_id=? ORDER BY created_at DESC",
            (cid,),
        ).fetchall()
    return JSONResponse({"tokens": [dict(r) for r in rows]})


@app.post("/api/tokens/{token_id}/revoke")
def revoke_token(token_id: str, request: Request, authorization: str | None = Header(default=None)) -> JSONResponse:
    cid = customer_from_request(request, authorization)
    with db() as conn:
        cur = conn.execute(
            "UPDATE api_tokens SET revoked_at=? WHERE id=? AND customer_id=? AND revoked_at IS NULL",
            (now(), token_id, cid),
        )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="token not found")
    return JSONResponse({"status": "revoked", "token_id": token_id})


@app.get("/api/usage")
def usage(request: Request, days: int = 30, authorization: str | None = Header(default=None)) -> JSONResponse:
    cid = customer_from_request(request, authorization)
    since = (datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))).isoformat(timespec="seconds")
    with db() as conn:
        by_tool = conn.execute(
            "SELECT tool, COUNT(*) n, SUM(ok) ok, CAST(COALESCE(AVG(ms),0) AS INTEGER) avg_ms FROM usage_events WHERE customer_id=? AND created_at>=? GROUP BY tool ORDER BY n DESC",
            (cid, since),
        ).fetchall()
        day_expr = "to_char(created_at, 'YYYY-MM-DD')" if _db.is_postgres() else "substr(created_at,1,10)"
        by_day = conn.execute(
            f'SELECT {day_expr} AS "day", COUNT(*) n FROM usage_events WHERE customer_id=? AND created_at>=? GROUP BY 1 ORDER BY 1',
            (cid, since),
        ).fetchall()
    return JSONResponse({"window_days": days, "by_tool": [dict(r) for r in by_tool], "by_day": [dict(r) for r in by_day]})


# ---------------------------------------------------------------- metered tools

TOOLS = {
    "recommend_stack": recommend_stack,
    "compare_tools": compare_tools,
    "get_playbook": get_playbook,
    "search_corpus": search_corpus,
    "search_knowledge": search_knowledge,
    "list_coverage": list_coverage,
}


@app.post("/rpc")
def call_tool(payload: dict[str, Any], request: Request, authorization: str | None = Header(default=None)) -> JSONResponse:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="bearer token required")
    token = authorization.split(" ", 1)[1].strip()
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM api_tokens WHERE token_hash=? AND revoked_at IS NULL", (sha256(token),)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="invalid or revoked token")
        conn.execute("UPDATE api_tokens SET last_used_at=? WHERE id=?", (now(), row["id"]))

    name = payload.get("tool")
    args = payload.get("arguments") or {}
    if name not in TOOLS:
        raise HTTPException(status_code=400, detail=f"unknown tool, one of: {sorted(TOOLS)}")

    started = time.time()
    ok = 1
    try:
        result = TOOLS[name](**args)
    except TypeError as exc:
        ok = 0
        result = {"error": f"bad arguments: {exc}"}
    except Exception as exc:  # tool bugs must not take the endpoint down
        ok = 0
        result = {"error": str(exc)}
    elapsed = int((time.time() - started) * 1000)

    with db() as conn:
        conn.execute(
            "INSERT INTO usage_events (customer_id, api_token_id, tool, country, stage, ok, ms, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (row["customer_id"], row["id"], name, args.get("country"), args.get("stage"), ok, elapsed, now()),
        )
    return JSONResponse({"result": result, "meta": {"tool": name, "ms": elapsed, "customer_id": row["customer_id"]}})


@app.get("/health")
def health() -> dict[str, Any]:
    """Never 500: a deploy without a reachable database still serves /mcp."""
    try:
        with db() as conn:
            customers = conn.execute("SELECT COUNT(*) c FROM customers").fetchone()["c"]
            tools_called = conn.execute("SELECT COUNT(*) c FROM usage_events").fetchone()["c"]
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "degraded",
            "database": "unreachable",
            "error": f"{type(exc).__name__}: {str(exc).splitlines()[0][:120]}",
            "note": "the MCP endpoint still works with AIPP_STATIC_TOKEN",
        }
    return {"status": "ok", "database": "reachable", "customers": customers, "tool_calls": tools_called}
