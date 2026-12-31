"""One ASGI app: accounts API plus the real MCP streamable-HTTP endpoint.

The accounts side (magic link, tokens, usage) comes from hosted.auth_service.
This module adds:

  POST /mcp   the MCP protocol endpoint, stateless so it runs on serverless,
              guarded by a bearer token checked against api_tokens, or against
              AIPP_STATIC_TOKEN when no database is reachable.

Run locally:
    uvicorn hosted.app:app --port 8099

On serverless (Vercel) api/index.py exports this same object.
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from starlette.middleware.base import BaseHTTPMiddleware  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402

from hosted.auth_service import app, sha256  # noqa: E402
from hosted import db as _db  # noqa: E402
from server import server as mcp_server  # noqa: E402

STATIC_TOKEN = os.environ.get("AIPP_STATIC_TOKEN", "").strip()

MCP_APP = mcp_server.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,   # every request stands alone: no session to keep alive
    json_response=True,    # plain JSON replies instead of an SSE stream
)


@asynccontextmanager
async def lifespan(_app):
    """The MCP session manager has to be running even in stateless mode."""
    async with mcp_server.session_manager.run():
        yield


app.router.lifespan_context = lifespan


def _resolve_token(token: str) -> tuple[str | None, str | None]:
    """Return (customer_id, token_id) for a live token, or (None, None)."""
    if not token:
        return None, None
    try:
        with _db.connect() as conn:
            row = conn.execute(
                "SELECT id, customer_id FROM api_tokens WHERE token_hash=? AND revoked_at IS NULL",
                (sha256(token),),
            ).fetchone()
            if not row:
                return None, None
            conn.execute("UPDATE api_tokens SET last_used_at=? WHERE id=?", (_now(), row["id"]))
            return row["customer_id"], row["id"]
    except Exception as exc:  # noqa: BLE001
        if os.environ.get("AIPP_DEBUG_GATE"):
            import traceback

            traceback.print_exc()
        return None, None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _static_ok(token: str) -> bool:
    """Fallback for a deployment with no database attached yet."""
    return bool(STATIC_TOKEN) and token == STATIC_TOKEN


def _tool_call(body: bytes) -> tuple[str | None, dict]:
    """Pull the tool name out of a JSON-RPC tools/call, ignoring everything else."""
    try:
        payload = json.loads(body or b"{}")
    except Exception:
        return None, {}
    messages = payload if isinstance(payload, list) else [payload]
    for message in messages:
        if isinstance(message, dict) and message.get("method") == "tools/call":
            params = message.get("params") or {}
            args = params.get("arguments") or {}
            meta = {k: args.get(k) for k in ("country", "stage") if isinstance(args, dict)}
            return params.get("name"), meta
    return None, {}


def _record(customer_id, token_id, tool, args, ok, ms) -> None:
    try:
        with _db.connect() as conn:
            conn.execute(
                "INSERT INTO usage_events (customer_id, api_token_id, tool, country, stage, ok, ms, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (customer_id, token_id, tool, args.get("country"), args.get("stage"), ok, ms, _now()),
            )
    except Exception:
        pass  # metering must never break a tool call


class MCPTokenGate(BaseHTTPMiddleware):
    """Bearer gate for /mcp, plus tool-call metering.

    Metering happens here rather than inside the MCP server because the token,
    and therefore the customer, is an HTTP concern. Only the tool name and
    argument metadata are stored; never the query text.
    """

    async def dispatch(self, request, call_next):
        path = request.url.path.rstrip("/")
        if path not in ("/mcp", "/mcp/messages"):
            return await call_next(request)

        auth = request.headers.get("authorization") or ""
        token = auth.split(" ", 1)[1].strip() if auth.lower().startswith("bearer ") else ""
        customer_id, token_id = _resolve_token(token)
        if not customer_id and not _static_ok(token):
            return JSONResponse(
                {"error": "unauthorized", "hint": "send Authorization: Bearer <your aip_live_... token>"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )

        body = await request.body()

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        tool, args = _tool_call(body)
        started = time.monotonic() if tool else 0.0
        response = await call_next(Request(request.scope, receive))

        if tool and token_id:
            elapsed = int((time.monotonic() - started) * 1000)
            _record(customer_id, token_id, tool, args, 0 if response.status_code >= 400 else 1, elapsed)
        return response


app.add_middleware(MCPTokenGate)

# Mounted last so every explicit route above wins. The MCP app matches /mcp.
app.mount("/", MCP_APP)
