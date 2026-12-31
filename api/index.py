"""Vercel entry point.

Vercel's Python runtime imports this module and serves the exported ASGI
application. Everything the service needs (routes, MCP transport, token gate)
lives in hosted/app.py; this file only fixes the import path, because the
runtime's working directory is not the repository root.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("AIPP_ENV", "vercel")

from hosted.app import app  # noqa: E402,F401  (exported for the runtime)
