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


_DIRECTION_LABEL_PATTERN = re.compile(
    r"(?<![\w])(?P<spacing>[ \t]*)"
    r"(?:(?P<existing_light>🟢|🔴|🟡|⚪)[ \t]*)?"
    r"(?P<direction>BULLISH|BEARISH|NEUTRAL)\b",
    re.IGNORECASE,
)


def format_direction_labels(message: Any) -> str:
    """Add or repair the correct light immediately before each direction word.

    Existing lights are replaced when their color does not match the label,
    so a stale red marker can never remain attached to BULLISH (or vice versa).
    """

    text = str(message or "")

    def _replace(match):
        direction = match.group("direction")
        icon = _DIRECTION_LIGHTS[direction.upper()]
        return f"{match.group('spacing')}{icon} {direction}"

    return _DIRECTION_LABEL_PATTERN.sub(_replace, text)


def resolve_telegram_final_direction(
    market: Any,
    current_mode: Any,
    final_direction: Any,
    usa_last_direction: Any = None,
) -> str:
    """Resolve the header light from EMA final state, never from BOS context."""

    market_name = str(market or "").upper().strip()
    active_mode = str(current_mode or "").upper().strip()
    if market_name in ("KOR", "USA") and market_name == active_mode:
        return normalize_telegram_direction(final_direction)
    if market_name == "USA":
        return normalize_telegram_direction(usa_last_direction)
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
        first_line_markets = {
            value.upper()
            for value in re.findall(r"\b(USA|KOR)\b", lines[0], re.IGNORECASE)
        }
        if len(first_line_markets) == 1:
            return next(iter(first_line_markets))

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

    # Session lifecycle notices describe operations, not market direction.
    # Normalize every ACTIVE/START/END title in the message (including both
    # sides of a session transition) to blue + white, regardless of direction.
    session_header_pattern = re.compile(
        r"^(?:(?:🔵|🟢|🔴|🟡|⚪)[ \t]+){0,2}"
        r"(?P<body>\[(?:USA|KOR)\][ \t]+\[SESSION\][ \t]+"
        r"(?:ACTIVE|START|END)\b.*)$",
        re.IGNORECASE,
    )
    session_notice_found = False
    for index, line in enumerate(lines):
        session_header = session_header_pattern.match(line.lstrip())
        if session_header:
            lines[index] = f"🔵 ⚪ {session_header.group('body')}"
            session_notice_found = True
    if session_notice_found:
        return "\n".join(lines)

    first_line = lines[0] if lines else ""

    # [매매] headers carry their own second light: the destination direction.
    # The function argument remains the first light (current active direction).
    first_line = first_line.lstrip()

    # Rapid-move recovery is a neutralized guard state, so it uses a fixed blue
    # marker instead of inheriting the current market-direction light.
    rapid_recovery = re.match(
        r"^(?:(?:🔵|🟢|🔴|🟡|⚪)[ \t]+)?(?P<body>✅[ \t]+\[RAPID MOVE GUARD\].*정상화.*)$",
        first_line,
        flags=re.IGNORECASE,
    )
    if rapid_recovery:
        lines[0] = f"🔵 {rapid_recovery.group('body')}"
        return "\n".join(lines)

    # Active rapid-move alerts carry two independent lights: current trend,
    # then the direction of the price shock. Keep the second light unchanged.
    rapid_guard_header_two = re.match(
        r"^(?P<current>🟢|🔴|🟡|⚪)[ \t]+(?P<rapid>🟢|🔴)[ \t]+\[RAPID MOVE GUARD\]\s*(?:USA|KOR)\b",
        first_line,
    )
    if rapid_guard_header_two:
        if rapid_guard_header_two.group("current") == icon:
            return text
        lines[0] = f"{icon} {first_line[rapid_guard_header_two.end('current') + 1:]}"
        return "\n".join(lines)

    trade_header_two = re.match(
        r"^(?P<current>🟢|🔴|🟡|⚪)[ \t]+(?P<target>🟢|🔴|🟡|⚪)[ \t]+\[매매\]\s*(?:USA|KOR)\b",
        first_line,
    )
    if trade_header_two:
        if trade_header_two.group("current") == icon:
            return text
        lines[0] = f"{icon} {first_line[trade_header_two.end('current') + 1:]}"
        return "\n".join(lines)
    trade_header_one = re.match(
        r"^(?P<target>🟢|🔴|🟡|⚪)[ \t]+\[매매\]\s*(?:USA|KOR)\b",
        first_line,
    )
    if trade_header_one:
        lines[0] = f"{icon} {first_line}"
        return "\n".join(lines)

    # EMA candidate lifecycle notices carry the second light in their title.
    # Always prepend the active final direction, even when both colors match.
    candidate_header_pattern = (
        r"^(?:🟢|🔴|🟡|⚪)[ \t]+\[(?:USA|KOR)\s+"
        r"(?:EMA5/EMA20\b|(?:상승|하락)\s+후보\b)"
    )
    candidate_title = re.match(candidate_header_pattern, first_line, flags=re.IGNORECASE)
    two_light_title = re.match(
        r"^(?P<current>🟢|🔴|🟡|⚪)[ \t]+(?:🟢|🔴|🟡|⚪)[ \t]+\[(?:USA|KOR)\s+"
        r"(?:EMA5/EMA20\b|(?:상승|하락)\s+후보\b)",
        first_line,
        flags=re.IGNORECASE,
    )
    if two_light_title and two_light_title.group("current") == icon:
        return text
    if candidate_title:
        lines[0] = f"{icon} {first_line}"
        return "\n".join(lines)
    if first_line.startswith(f"{icon} ["):
        return text
    lines[0] = f"{icon} {first_line}"
    return "\n".join(lines)
