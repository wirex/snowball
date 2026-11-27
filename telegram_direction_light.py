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



def normalize_telegram_market_title(message: Any) -> str:
    """Put an explicit KOR/USA market tag first in every Telegram title line.

    Examples:
      🟢 🔴 [USA 조기 반전 관찰] 단기 하락 감지
        -> <b>🟢 🔴 [USA] [조기 반전 관찰] 단기 하락 감지</b>
      📌 [매매] USA | REGULAR
        -> <b>📌 [USA] [매매] | REGULAR</b>

    Only title-like lines with an explicit KOR/USA marker are changed.
    Bullet/body rows and messages without an explicit market remain untouched.
    """
    text = str(message or "")
    if not text:
        return text

    lines = text.splitlines()
    if not lines:
        return text

    prefix = r"(?P<prefix>[^\w\[\]\r\n]*?)"

    def _normalize_title_line(original_line: str) -> str:
        leading = original_line[: len(original_line) - len(original_line.lstrip())]
        line = original_line.lstrip()
        if not line:
            return original_line

        # Never turn ordinary explanatory/bullet rows into headings.
        if line.startswith(("•", "·", "└", "├", "↳", "- ")):
            return original_line

        normalized = line
        explicit_market = False

        # 1) Existing style: [USA category] -> [USA] [category].
        match = re.match(
            prefix
            + r"\[(?P<market>USA|KOR)[ \t]+(?P<category>[^\]\r\n]+)\](?P<tail>.*)$",
            line,
            flags=re.IGNORECASE,
        )
        if match:
            market = match.group("market").upper()
            normalized = (
                f"{match.group('prefix')}[{market}] "
                f"[{match.group('category').strip()}]{match.group('tail')}"
            )
            explicit_market = True

        # 2) Older style: [alert category] USA ... -> [USA] [alert category] ...
        if not explicit_market:
            match = re.match(
                prefix
                + r"\[(?P<category>[^\]\r\n]+)\][ \t]+"
                + r"(?P<market>USA|KOR)\b(?P<tail>.*)$",
                line,
                flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                normalized = (
                    f"{match.group('prefix')}[{market}] "
                    f"[{match.group('category').strip()}]{match.group('tail')}"
                )
                explicit_market = True

        # 3) Market followed by a bracketed category: USA [CATEGORY] ...
        if not explicit_market:
            match = re.match(
                prefix
                + r"(?P<market>USA|KOR)\b[ \t]+\[(?P<category>[^\]\r\n]+)\](?P<tail>.*)$",
                line,
                flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                normalized = (
                    f"{match.group('prefix')}[{market}] "
                    f"[{match.group('category').strip()}]{match.group('tail')}"
                )
                explicit_market = True

        # 4) Already-standardized [USA] / [KOR] headings.
        if not explicit_market:
            match = re.match(
                prefix + r"\[(?P<market>USA|KOR)\](?P<tail>.*)$",
                line,
                flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                normalized = (
                    f"{match.group('prefix')}[{market}]{match.group('tail')}"
                )
                explicit_market = True

        # 5) Titles like "USA ..." with no category bracket yet.
        if not explicit_market:
            match = re.match(
                prefix + r"(?P<market>USA|KOR)\b[ \t]+(?P<tail>.+)$",
                line,
                flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                normalized = (
                    f"{match.group('prefix')}[{market}] {match.group('tail')}"
                )
                explicit_market = True

        if not explicit_market:
            return original_line

        # Entire market title is bold. Strip nested bold tags first because
        # some alert builders already bold the instrument name inside line 1.
        normalized = re.sub(r"</?b>", "", normalized, flags=re.IGNORECASE)
        return f"{leading}<b>{normalized}</b>"

    return "\n".join(_normalize_title_line(line) for line in lines)

def prepend_telegram_direction_light(message: Any, direction: Any) -> str:
    """Normalize Telegram title lights using the shared SnowBall color contract.

    Directional alerts:
      - first light: current confirmed market direction
      - second light: candidate/event direction or state
      - terminal/observation-only states: yellow second light

    Operational notices:
      - [SESSION] lifecycle: current market light + white; blue only if unknown
      - statistics / daily summaries: current market light + report decoration;
        blue only if the market direction is unknown
    """
    text = str(message or "")
    if not text:
        return text

    normalized = normalize_telegram_direction(direction)
    icon = _DIRECTION_LIGHTS[normalized]
    # Operational reports still show market context when known. Blue is reserved
    # for the case where this message's market direction cannot be resolved.
    operational_icon = icon if normalized != "UNKNOWN" else "🔵"
    lines = text.splitlines()
    if not lines:
        return text

    # Session lifecycle messages are operational notices, but their first marker
    # still reflects the current market direction whenever that state is known.
    # Normalize every SESSION title in a combined transition to market + white.
    session_header_pattern = re.compile(
        r"^(?:(?:🔵|🟢|🔴|🟡|⚪)[ \t]+){0,3}"
        r"(?P<body>\[(?:USA|KOR)\][ \t]+\[SESSION\][ \t]+"
        r"(?:ACTIVE|START|END)\b.*)$",
        re.IGNORECASE,
    )
    for index, line in enumerate(lines):
        session_header = session_header_pattern.match(line.lstrip())
        if session_header:
            lines[index] = f"{operational_icon} ⚪ {session_header.group('body')}"

    # Statistics / daily report headings are operational notices too.
    # Their first marker follows the market direction when known; preserve the
    # chart/report emoji immediately after it.
    report_header_pattern = re.compile(
        r"^(?:(?:🔵|🟢|🔴|🟡|⚪)[ \t]+)*"
        r"(?P<decoration>(?:📊|📈|📉|🧮|✅|⚠️)[ \t]+)?"
        r"(?P<body>\[(?:USA[ \t]+정규장[ \t]+통계|"
        r"당일[ \t]+누적[ \t]+실현수익률|당일[ \t]+가상매매[ \t]+집계)\].*)$",
        re.IGNORECASE,
    )
    for index, line in enumerate(lines):
        report_header = report_header_pattern.match(line.lstrip())
        if report_header:
            decoration = report_header.group("decoration") or ""
            lines[index] = f"{operational_icon} {decoration}{report_header.group('body')}"

    first_line = lines[0].lstrip()

    # Fixed operational headers must not inherit the market direction.
    if session_header_pattern.match(first_line) or report_header_pattern.match(first_line):
        return "\n".join(lines)

    # A recovered rapid-move guard is a neutralized event:
    # first light = current market direction; second light = yellow recovery state.
    rapid_recovery = re.match(
        r"^(?:(?:🔵|🟢|🔴|🟡|⚪)[ \t]+){0,3}"
        r"(?P<body>✅[ \t]+\[RAPID MOVE GUARD\].*정상화.*)$",
        first_line,
        flags=re.IGNORECASE,
    )
    if rapid_recovery:
        lines[0] = f"{icon} 🟡 {rapid_recovery.group('body')}"
        return "\n".join(lines)

    # Active rapid-move alerts use the second light for the shock direction.
    # Always show both lights, even when market and shock directions match.
    rapid_guard_header_one = re.match(
        r"^(?P<rapid>🟢|🔴)[ \t]+(?P<body>\[RAPID MOVE GUARD\][ \t]*(?:USA|KOR)\b.*)$",
        first_line,
    )
    if rapid_guard_header_one:
        lines[0] = f"{icon} {rapid_guard_header_one.group('rapid')} {rapid_guard_header_one.group('body')}"
        return "\n".join(lines)

    rapid_guard_header_two = re.match(
        r"^(?P<current>🟢|🔴|🟡|⚪)[ \t]+(?P<rapid>🟢|🔴)[ \t]+"
        r"(?P<body>\[RAPID MOVE GUARD\][ \t]*(?:USA|KOR)\b.*)$",
        first_line,
    )
    if rapid_guard_header_two:
        lines[0] = f"{icon} {rapid_guard_header_two.group('rapid')} {rapid_guard_header_two.group('body')}"
        return "\n".join(lines)

    # EMA candidate lifecycle: active candidates keep their green/red candidate light.
    # Invalidated, expired, cancelled, closed, or withdrawn candidates are yellow.
    candidate_header = re.match(
        r"^(?P<lights>(?:(?:🔵|🟢|🔴|🟡|⚪)[ \t]+){1,4})"
        r"(?P<body>\[(?:USA|KOR)[ \t]+"
        r"(?:EMA5/EMA20\b|(?:상승|하락)[ \t]+후보\b).*)$",
        first_line,
        flags=re.IGNORECASE,
    )
    if candidate_header:
        lights = re.findall(r"🔵|🟢|🔴|🟡|⚪", candidate_header.group("lights"))
        body = candidate_header.group("body")
        terminal_candidate = re.search(
            r"(?:후보[ \t]*(?:무효화|만료|취소|종료|철회|해제|중단)|"
            r"candidate[ \t]*(?:invalidated|expired|cancelled|canceled|terminated|withdrawn))",
            body,
            flags=re.IGNORECASE,
        )
        candidate_light = "🟡" if terminal_candidate else (lights[-1] if len(lights) > 1 else lights[0])
        lines[0] = f"{icon} {candidate_light} {body}"
        return "\n".join(lines)

    # CHoCH / structure observations are observations, not direction changes.
    # They always use a yellow second light.
    observation_header = re.match(
        r"^(?:(?:🔵|🟢|🔴|🟡|⚪)[ \t]+){0,4}"
        r"(?P<body>(?:📌[ \t]+)?\[[^\]]+\].*)$",
        first_line,
    )
    if observation_header and re.search(
        r"(?:CHoCH[^\]]*구조[ \t]*관찰|BOS/CHoCH STRUCTURE OBSERVATION|구조[ \t]*관찰)",
        observation_header.group("body"),
        flags=re.IGNORECASE,
    ):
        lines[0] = f"{icon} 🟡 {observation_header.group('body')}"
        return "\n".join(lines)

    # Trade alerts carry a separate destination/trade-direction light.
    trade_header_two = re.match(
        r"^(?P<current>🟢|🔴|🟡|⚪)[ \t]+"
        r"(?P<target>🟢|🔴|🟡|⚪)[ \t]+"
        r"\[매매\][ \t]*(?:USA|KOR)\b",
        first_line,
    )
    if trade_header_two:
        lines[0] = (
            f"{icon} {trade_header_two.group('target')} "
            f"{first_line[trade_header_two.end():].lstrip()}"
        )
        return "\n".join(lines)

    trade_header_one = re.match(
        r"^(?P<target>🟢|🔴|🟡|⚪)[ \t]+"
        r"\[매매\][ \t]*(?:USA|KOR)\b",
        first_line,
    )
    if trade_header_one:
        lines[0] = f"{icon} {first_line}"
        return "\n".join(lines)

    # Repair any other two-light title consistently: first is current market,
    # second is the event/candidate state. This also prevents duplicate prefixes.
    two_light_header = re.match(
        r"^(?:(?:🔵|🟢|🔴|🟡|⚪)[ \t]+){2,4}(?P<body>.+)$",
        first_line,
    )
    if two_light_header:
        lights = re.findall(r"🔵|🟢|🔴|🟡|⚪", first_line[:two_light_header.start("body")])
        lines[0] = f"{icon} {lights[-1]} {two_light_header.group('body')}"
        return "\n".join(lines)

    # Single-light headers already matching the current direction need no prefix.
    if first_line.startswith(f"{icon} ["):
        lines[0] = first_line
        return "\n".join(lines)

    # Otherwise keep the message-specific light as the second marker.
    lines[0] = f"{icon} {first_line}"
    return "\n".join(lines)
