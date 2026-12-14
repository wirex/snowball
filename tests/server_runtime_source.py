"""Load server.py plus its extracted runtime modules for source-level regression tests."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_MODULES = (
    "telegram_notification_runtime.py",
    "market_session_runtime.py",
    "kis_transport_runtime.py",
    "trade_risk_runtime.py",
    "position_guard_runtime.py",
)


def load_server_runtime_source() -> str:
    """Return the original server source followed by extracted function definitions.

    Runtime functions are rebound into server.py's global namespace in production.
    Static regression tests use this combined view to retain visibility into the
    functions without putting their implementations back into server.py.
    """
    parts = [(ROOT / "server.py").read_text(encoding="utf-8")]
    for filename in RUNTIME_MODULES:
        source = (ROOT / filename).read_text(encoding="utf-8")
        # The combined source is a test-only AST input; each runtime module's
        # future import has already served its real module at import time.
        source = re.sub(r"^from __future__ import annotations\s*$", "", source, flags=re.M)
        parts.append(source)
    return "\n\n".join(parts)
