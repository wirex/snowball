"""Small, dependency-free helpers for current-direction Telegram headers."""

import re
from typing import Any


_DIRECTION_LIGHTS = {
    "BULLISH": "🟢",
    "BEARISH": "🔴",
    "NEUTRAL": "🟡",
    "UNKNOWN": "⚪",
}


def normalize_telegram_direction(value: Any) -> str:
    direction = str(value or "").upper().strip()
    if direction in ("BULLISH", "BEARISH", "NEUTRAL"):
        return direction
    return "UNKNOWN"


def infer_telegram_market(message: Any, current_mode: Any = None) -> str:
    """Infer the market named by a Telegram header; otherwise use the active mode."""
    text = str(message or "")
    lines = text.splitlines()[:6]

    patterns = (
        re.compile(r"\[(USA|KOR)(?=\s|\])", re.IGNORECASE),
        re.compile(r"\[\s*매매\s*\]\s*(USA|KOR)\b", re.IGNORECASE),
        re.compile(r"\b(?:시장|market|mode)\s*[:=]\s*(USA|KOR)\b", re.IGNORECASE),
    )
    for line in lines:
        for pattern in patterns:
            match = pattern.search(line)
            if match:
                return match.group(1).upper()

    # Many operational alerts put the market after a descriptor, e.g.
    # "[RAPID MOVE GUARD] USA". Use the first line only for this fallback.
    if lines:
        first_line_market = re.search(r"\\b(USA|KOR)\\b", lines[0], re.IGNORECASE)
        if first_line_market:
            return first_line_market.group(1).upper()

    active = str(current_mode or "").upper().strip()
    return active if active in ("KOR", "USA") else "UNKNOWN"


def prepend_telegram_direction_light(message: Any, direction: Any) -> str:
    """Put the current confirmed market direction light before the first message line."""
    text = str(message or "")
    if not text:
        return text

    normalized = normalize_telegram_direction(direction)
    icon = _DIRECTION_LIGHTS[normalized]
    lines = text.splitlines()
    first_line = lines[0] if lines else ""

    # Replace only a previously standardized leading light before a bracketed
    # title. Other leading emojis (warning/news/order type) remain untouched.
    first_line = re.sub(
        r"^\s*[🟢🔴🟡⚪]\s+(?=\[)",
        "",
        first_line,
        count=1,
    )
    lines[0] = f"{icon} {first_line.lstrip()}"
    return "\n".join(lines)
