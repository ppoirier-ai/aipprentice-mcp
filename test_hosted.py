#!/usr/bin/env python3
"""End-to-end test of the hosted flow: magic link -> token -> metered call -> revoke."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).parent
BASE = "http://127.0.0.1:8099"
OUTBOX = ROOT / "hosted" / "outbox"
DB = ROOT / "hosted" / "test.db"


def wait_up(deadline=25):
    for _ in range(deadline * 4):
        try:
            if requests.get(f"{BASE}/health", timeout=2).ok:
                return True
        except Exception:
            time.sleep(0.25)
    return False


def main() -> int:
    if DB.exists():
        DB.unlink()
    env = {
        **os.environ,
        "AIPP_DB": str(DB),
        "AIPP_OUTBOX": str(OUTBOX),
        "AIPP_PUBLIC_BASE": BASE,
        "AIPP_SESSION_SECRET": "test-secret",
    }
    srv = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "hosted.auth_service:app", "--host", "127.0.0.1", "--port", "8099", "--log-level", "warning"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        assert wait_up(), "server did not start"
        print("1. health:", requests.get(f"{BASE}/health", timeout=5).json())

        email = "founder@example.com"
        r = requests.post(f"{BASE}/auth/request", json={"email": email}, timeout=10)
        print("2. request link:", r.status_code, r.json())

        files = sorted(OUTBOX.glob("*.txt"), key=lambda p: p.stat().st_mtime)
        assert files, "no email written to outbox"
        link = re.search(r"link: (\S+)", files[-1].read_text()).group(1)
        print("3. magic link written, path:", link.split("?token=")[0])

        s = requests.Session()
        r = s.get(link, timeout=10)
        print("4. verify:", r.status_code, r.json())

        r = s.post(f"{BASE}/api/tokens", json={"label": "laptop"}, timeout=10)
        token = r.json()["token"]
        print("5. token issued:", r.status_code, r.json()["token_id"], token[:14] + "..." + token[-4:])

        bad = requests.post(f"{BASE}/rpc", json={"tool": "recommend_stack", "arguments": {}}, timeout=10)
        print("6. call without token:", bad.status_code)

        body = {"tool": "recommend_stack", "arguments": {"niche": "consulting", "country": "GB", "stage": "0-to-1"}}
        r = requests.post(f"{BASE}/rpc", json=body, headers={"Authorization": f"Bearer {token}"}, timeout=15)
        res = r.json()["result"]
        print("7. authed call:", r.status_code, "| picks:", [(s2["category"], s2["tool"]) for s2 in res["stack"]])

        body2 = {"tool": "search_knowledge", "arguments": {"query": "xero uk", "limit": 2}}
        r2 = requests.post(f"{BASE}/rpc", json=body2, headers={"Authorization": f"Bearer {token}"}, timeout=15)
        print("8. second tool:", r2.status_code, "| matches:", len(r2.json()["result"]["matches"]))

        u = s.get(f"{BASE}/api/usage", timeout=10).json()
        print("9. usage by tool:", u["by_tool"])
        print("   usage by day:", u["by_day"])

        toks = s.get(f"{BASE}/api/tokens", timeout=10).json()["tokens"]
        print("10. token list:", [(t["id"], t["prefix"], "revoked" if t["revoked_at"] else "active") for t in toks])

        s.post(f"{BASE}/api/tokens/{toks[0]['id']}/revoke", timeout=10)
        after = requests.post(f"{BASE}/rpc", json=body, headers={"Authorization": f"Bearer {token}"}, timeout=10)
        print("11. call after revoke:", after.status_code, after.json().get("detail"))

        print("12. final health:", requests.get(f"{BASE}/health", timeout=5).json())
        return 0
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=10)
        except subprocess.TimeoutExpired:
            srv.kill()


if __name__ == "__main__":
    raise SystemExit(main())
