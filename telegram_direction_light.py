"""Small, dependency-free helpers for current-direction Telegram headers."""
from __future__ import annotations

import re
from typing import Any

VERSION = "12.26.01"


_DIRECTION_LIGHTS = {
    "BULLISH": "🟢",
    "BEARISH": "🔴",
    "NEUTRAL": "🟡",
    "WAIT": "🟡",
    "UNKNOWN": "⚪",
}


def normalize_telegram_direction(value: Any) -> str:
    direction = str(value or "").upper().strip()
    if direction in ("BULLISH", "BEARISH", "NEUTRAL", "WAIT"):
        return direction
    return "UNKNOWN"


_DIRECTION_LABEL_PATTERN = re.compile(
    r"(?<![\w])(?P<spacing>[ \t]*)"
    r"(?:(?P<existing_light>🟢|🔴|🟩|🟠|🟡|🔵|⚪)[ \t]*)?"
    r"(?P<direction>BULLISH|BEARISH|NEUTRAL|WAIT)\b",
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
        # Preserve an explicit blue WAIT marker authored by the USA EMA/ETF
        # disagreement classifier; ordinary WAIT labels remain yellow.
        existing_light = match.group("existing_light")
        icon = (
            "🔵"
            if direction.upper() == "WAIT" and existing_light == "🔵"
            else _DIRECTION_LIGHTS[direction.upper()]
        )
        separator = "" if direction.upper() == "WAIT" else " "
        return f"{match.group('spacing')}{icon}{separator}{direction}"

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

    # Some legacy trade alerts put the market on its own line immediately
    # below the title, e.g. "[매매] ..." followed by "USA" and then "DAY".
    if lines and ("[" in lines[0] or "📌" in lines[0]):
        for line in lines[1:5]:
            standalone = re.fullmatch(r"\s*(USA|KOR)\s*", line, re.IGNORECASE)
            if standalone:
                return standalone.group(1).upper()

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
    """Put [KOR]/[USA] at the absolute start of market titles.

    The market may be embedded in a bracket (for example, [REVERSAL WATCH — USA]),
    appended after a category (for example, [FLOW WATCH] — USA), or emitted as a
    standalone line immediately below the title. All forms become [USA] <title>;
    duplicate/suffix market markers are removed. Body rows are left untouched.
    """
    text = str(message or "")
    if not text:
        return text

    lines = text.splitlines()
    if not lines:
        return text

    market_only = re.compile(r"^(USA|KOR)$", re.IGNORECASE)
    title_index = next((i for i, line in enumerate(lines) if line.strip()), None)
    if title_index is None:
        return text

    first_line = lines[title_index]
    first_plain = re.sub(r"</?b>", "", first_line, flags=re.IGNORECASE).strip()

    # Startup restart notices deliberately place the fixed checkmark before the market tag.
    # Keep this layout through the Telegram title-normalization pass.
    startup_restart_header = re.match(
        r"^✅[ \\t]+\\[(?P<market>USA|KOR)\\][ \\t]+"
        r"\\[SYSTEM RESTART\\][ \\t]+\\[STARTUP DIRECTION\\](?P<tail>.*)$",
        first_plain,
        flags=re.IGNORECASE,
    )
    if startup_restart_header:
        lines[title_index] = (
            f"<b>✅ [{startup_restart_header.group('market').upper()}] "
            f"[SYSTEM RESTART] [STARTUP DIRECTION]{startup_restart_header.group('tail')}</b>"
        )
        return "\\n".join(lines)

    # Legacy Decision Engine title:
    # signal light -> market -> message category -> engine label.
    decision_header = re.match(
        r"^(?P<light>🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+(?:🧭[ \t]+)?"
        r"\[DIRECTION\][ \t]+\[DECISION ENGINE\][ \t]+"
        r"\[(?P<market>USA|KOR)\](?P<tail>.*)$",
        first_plain,
        flags=re.IGNORECASE,
    )
    if decision_header:
        lines[title_index] = (
            f"<b>{decision_header.group('light')} "
            f"[{decision_header.group('market').upper()}] "
            f"[DIRECTION] [DECISION ENGINE]{decision_header.group('tail')}</b>"
        )
        return "\n".join(lines)

    # Legacy session title: move the fixed blue marker behind the market tag.
    legacy_session = re.match(
        r"^(?P<direction>🟢|🔴|🟩|🟠|🟡|⚪)?[ \t]*🔵[ \t]*"
        r"(?P<market>\[(?:USA|KOR)\])[ \t]+"
        r"(?P<category>\[SESSION\][ \t]+(?:ACTIVE|START|END)\b.*)$",
        first_plain,
        flags=re.IGNORECASE,
    )
    if legacy_session:
        direction = legacy_session.group("direction")
        market = legacy_session.group("market").upper()
        category = legacy_session.group("category")
        prefix = f"{direction} " if direction else "🔵 "
        event = " 🔵" if direction else ""
        lines[title_index] = f"<b>{prefix}{market}{event} {category}</b>"
        return "\n".join(lines)

    canonical_session = re.match(
        r"^(?P<lights>(?:(?:🟢|🔴|🟩|🟠|🟡|⚪|🔵)[ \t]+)*)"
        r"(?P<market>\[(?:USA|KOR)\])[ \t]+"
        r"(?:(?P<event>🔵)[ \t]+)?"
        r"(?P<category>\[SESSION\][ \t]+(?:ACTIVE|START|END)\b.*)$",
        first_plain,
        flags=re.IGNORECASE,
    )
    if canonical_session:
        lights = re.findall(r"🟢|🔴|🟩|🟠|🟡|⚪|🔵", canonical_session.group("lights"))
        market = canonical_session.group("market").upper()
        category = canonical_session.group("category")
        primary = lights[0] if lights else "🔵"
        event = " 🔵" if primary != "🔵" or canonical_session.group("event") else ""
        lines[title_index] = f"<b>{primary} {market}{event} {category}</b>"
        return "\n".join(lines)

    inferred_market = None
    remove_market_line = None

    # Infer a market from a dedicated metadata line directly below a titled
    # heading (some legacy trade alerts put USA/KOR on its own line).
    title_like = "[" in first_plain and not first_plain.startswith("[COMMAND]")
    if title_like:
        for index in range(title_index + 1, min(len(lines), title_index + 5)):
            candidate = lines[index].strip()
            match = market_only.fullmatch(candidate)
            if match:
                inferred_market = match.group(1).upper()
                remove_market_line = index
                break

    def _normalize_title_line(original_line: str, fallback_market: str | None = None) -> str:
        leading = original_line[: len(original_line) - len(original_line.lstrip())]
        line = original_line.lstrip()
        if not line or line.startswith(("•", "·", "└", "├", "↳", "- ")):
            return original_line

        # Strip pre-existing bold tags so the whole normalized heading can be
        # wrapped exactly once, including headings that were bolded upstream.
        line = re.sub(r"</?b>", "", line, flags=re.IGNORECASE)
        market = None
        clean = line

        # [USA category] -> category without the market token.
        match = re.match(
            r"^(?P<prefix>[^\w\[\]\r\n]*?)\[(?P<market>USA|KOR)[ \t]+(?P<category>[^\]\r\n]+)\](?P<tail>.*)$",
            clean, flags=re.IGNORECASE,
        )
        if match:
            market = match.group("market").upper()
            clean = f"{match.group('prefix')}[{match.group('category').strip()}]{match.group('tail')}"

        # [CATEGORY — USA] -> [CATEGORY].
        if not market:
            match = re.match(
                r"^(?P<prefix>[^\w\[\]\r\n]*?)\[(?P<category>[^\]\r\n]*?)"
                r"[ \t]*[—–-][ \t]*(?P<market>USA|KOR)\s*\](?P<tail>.*)$",
                clean, flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                clean = f"{match.group('prefix')}[{match.group('category').strip()}]{match.group('tail')}"

        # [USA] [CATEGORY] -> [CATEGORY].
        if not market:
            match = re.match(
                r"^(?P<prefix>[^\w\[\]\r\n]*?)\[(?P<market>USA|KOR)\](?P<tail>.*)$",
                clean, flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                clean = f"{match.group('prefix')}{match.group('tail').lstrip()}"

        # USA [CATEGORY] -> [CATEGORY].
        if not market:
            match = re.match(
                r"^(?P<prefix>[^\w\[\]\r\n]*?)(?P<market>USA|KOR)\b[ \t]+"
                r"\[(?P<category>[^\]\r\n]+)\](?P<tail>.*)$",
                clean, flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                clean = f"{match.group('prefix')}[{match.group('category').strip()}]{match.group('tail')}"

        # [CATEGORY] USA — detail / [CATEGORY] — USA -> remove the market word.
        if not market:
            match = re.match(
                r"^(?P<prefix>[^\w\[\]\r\n]*?\[[^\]\r\n]+\])"
                r"[ \t]*(?:[—–|][ \t]*)?(?P<market>USA|KOR)\b(?P<tail>.*)$",
                clean, flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                clean = f"{match.group('prefix')}{match.group('tail')}"
        if not market:
            # Remove a market suffix only when it is visibly a title suffix.
            match = re.match(
                r"^(?P<body>.*\[[^\]\r\n]+\].*?)[ \t]*(?:[—–|][ \t]*)(?P<market>USA|KOR)$",
                clean, flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                clean = match.group("body").rstrip()

        # Plain market-first headings without a bracketed category, e.g. "USA market open".
        if not market:
            match = re.match(
                r"^(?P<prefix>[^\w\[\]\r\n]*?)(?P<market>USA|KOR)\b[ \t]+(?P<tail>.+)$",
                clean, flags=re.IGNORECASE,
            )
            if match:
                market = match.group("market").upper()
                clean = f"{match.group('prefix')}{match.group('tail')}"

        market = market or fallback_market
        if not market:
            return original_line

        clean = clean.strip()
        if not clean:
            return original_line
        return f"{leading}<b>[{market}] {clean}</b>"

    output = []
    for index, line in enumerate(lines):
        if index == remove_market_line:
            continue
        fallback = inferred_market if index == title_index else None
        normalized = _normalize_title_line(line, fallback_market=fallback)
        output.append(normalized)

    return "\n".join(output)

def prepend_telegram_direction_light(message: Any, direction: Any) -> str:
    """Normalize Telegram title lights using the shared SnowBall color contract.

    Directional alerts:
      - first light: current confirmed market direction
      - second light: candidate/event direction or state
      - terminal/observation-only states: yellow second light

    Operational notices:
      - [SESSION] lifecycle: current market direction light first, then blue event marker
      - statistics / daily summaries: current market light + report decoration;
        blue only if the market direction is unknown
    """
    text = str(message or "")
    if not text:
        return text

    normalized = normalize_telegram_direction(direction)
    # Non-trade status notices use nearby shades so they cannot be mistaken
    # for executable trade signals. Actual trade/order/signal headers retain
    # the original saturated green/red lights.
    title_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    is_trade_header = bool(re.search(
        r"\[(?:매매|SOXL SIGNAL|BUY SIGNAL|TRADE|ORDER|FILL|VERTEX DETECTION SIGNAL|STR V1\.1 SIGNAL|RAPID MOVE SIGNAL)\]",
        title_line,
        flags=re.IGNORECASE,
    ))
    _status_direction_lights = {
        "BULLISH": "🔵",
        "BEARISH": "🟠",
        "NEUTRAL": "🟡",
        "WAIT": "🟡",
        "UNKNOWN": "⚪",
    }
    icon = (
        _DIRECTION_LIGHTS[normalized]
        if is_trade_header
        else _status_direction_lights[normalized]
    )
    # Operational reports still show market context when known. Blue is reserved
    # for the case where this message's market direction cannot be resolved.
    operational_icon = icon if normalized != "UNKNOWN" else "🔵"
    lines = text.splitlines()
    if not lines:
        return text

    # Session title order: signal light -> market -> blue event marker -> category.
    # If direction is unknown, blue alone is the leading signal light.
    session_header_pattern = re.compile(
        r"^(?:(?:🔵|🟢|🔴|🟩|🟠|🟡|⚪)[ \t]*){0,3}"
        r"(?P<body>\[(?:USA|KOR)\][ \t]+\[SESSION\][ \t]+"
        r"(?:ACTIVE|START|END)\b.*)$",
        re.IGNORECASE,
    )
    for index, line in enumerate(lines):
        session_header = session_header_pattern.match(line.lstrip())
        if session_header:
            body_match = re.match(
                r"(?P<market>\[(?:USA|KOR)\])(?P<rest>[ \t]+\[SESSION\].*)",
                session_header.group("body"),
                flags=re.IGNORECASE,
            )
            if body_match:
                market = body_match.group("market").upper()
                rest = body_match.group("rest").lstrip()
                if normalized == "UNKNOWN":
                    lines[index] = f"🔵 {market} {rest}"
                else:
                    lines[index] = f"{icon} {market} 🔵 {rest}"

    # Statistics / daily report headings are operational notices too.
    # Their first marker follows the market direction when known; preserve the
    # chart/report emoji immediately after it.
    report_header_pattern = re.compile(
        r"^(?:(?:🔵|🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+)*"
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
        r"^(?:(?:🔵|🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+){0,3}"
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
        r"^(?P<current>🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+(?P<rapid>🟢|🔴)[ \t]+"
        r"(?P<body>\[RAPID MOVE GUARD\][ \t]*(?:USA|KOR)\b.*)$",
        first_line,
    )
    if rapid_guard_header_two:
        lines[0] = f"{icon} {rapid_guard_header_two.group('rapid')} {rapid_guard_header_two.group('body')}"
        return "\n".join(lines)

    # EMA candidate lifecycle: active candidates keep their green/red candidate light.
    # Invalidated, expired, cancelled, closed, or withdrawn candidates are yellow.
    candidate_header = re.match(
        r"^(?P<lights>(?:(?:🔵|🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+){1,4})"
        r"(?P<body>\[(?:USA|KOR)[ \t]+"
        r"(?:EMA5/EMA20\b|(?:상승|하락)[ \t]+후보\b).*)$",
        first_line,
        flags=re.IGNORECASE,
    )
    if candidate_header:
        lights = re.findall(r"🔵|🟢|🔴|🟩|🟠|🟡|⚪", candidate_header.group("lights"))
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
        r"^(?:(?:🔵|🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+){0,4}"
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
        r"^(?P<current>🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+"
        r"(?P<target>🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+"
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
        r"^(?P<target>🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+"
        r"\[매매\][ \t]*(?:USA|KOR)\b",
        first_line,
    )
    if trade_header_one:
        lines[0] = f"{icon} {first_line}"
        return "\n".join(lines)

    # Repair any other two-light title consistently: first is current market,
    # second is the event/candidate state. This also prevents duplicate prefixes.
    two_light_header = re.match(
        r"^(?:(?:🔵|🟢|🔴|🟩|🟠|🟡|⚪)[ \t]+){2,4}(?P<body>.+)$",
        first_line,
    )
    if two_light_header:
        lights = re.findall(r"🔵|🟢|🔴|🟩|🟠|🟡|⚪", first_line[:two_light_header.start("body")])
        lines[0] = f"{icon} {lights[-1]} {two_light_header.group('body')}"
        return "\n".join(lines)

    # Single-light headers already matching the current direction need no prefix.
    if first_line.startswith(f"{icon} ["):
        lines[0] = first_line
        return "\n".join(lines)

    # Otherwise keep the message-specific light as the second marker.
    lines[0] = f"{icon} {first_line}"
    return "\n".join(lines)


_TITLE_LIGHT_PATTERN = re.compile(r"🔵|🟢|🔴|🟩|🟠|🟡|⚪")
_TITLE_SEPARATOR_PATTERN = re.compile(r"[ \t]+[—–|][ \t]+")


def move_telegram_title_lights_to_front(message: Any) -> str:
    """Order title markers as signal -> market -> message category.

    The first traffic light is the current market signal. Secondary lights stay
    after the [USA]/[KOR] tag as event/candidate indicators. Body text is preserved.
    """
    text = str(message or "")
    if not text:
        return text

    lines = text.splitlines()
    first_nonempty = next(
        (index for index, line in enumerate(lines) if line.strip()), None
    )
    if first_nonempty is None:
        return text

    for index, original_line in enumerate(lines):
        if not original_line.strip():
            continue
        leading = original_line[:len(original_line) - len(original_line.lstrip())]
        body = original_line.lstrip()
        if body.startswith(("•", "·", "└", "├", "↳", "- ")):
            continue

        opening_tag = ""
        closing_tag = ""
        if body.lower().startswith("<b>") and body.lower().endswith("</b>"):
            opening_tag, closing_tag = body[:3], body[-4:]
            body = body[3:-4]

        separator = _TITLE_SEPARATOR_PATTERN.search(body)
        if separator:
            title_part = body[:separator.start()]
            suffix = body[separator.start():]
        else:
            title_part, suffix = body, ""

        market_match = re.search(r"\[(USA|KOR)\]", title_part, re.IGNORECASE)
        if market_match:
            before = title_part[:market_match.start()]
            after = title_part[market_match.end():]
            before_lights = _TITLE_LIGHT_PATTERN.findall(before)
            after_lights = _TITLE_LIGHT_PATTERN.findall(after)

            if before_lights:
                primary = before_lights[0]
                remaining_lights = " ".join(before_lights[1:])
                remaining_text = _TITLE_LIGHT_PATTERN.sub("", before).strip()
                if remaining_lights:
                    remaining_text = " ".join(
                        part for part in (remaining_lights, remaining_text) if part
                    )
                remainder = " ".join(
                    part for part in (remaining_text, after.strip()) if part
                )
            elif after_lights:
                primary = after_lights[0]
                remainder = _TITLE_LIGHT_PATTERN.sub("", after, count=1).strip()
            else:
                continue

            market = market_match.group(1).upper()
            normalized_title = f"{primary} [{market}]"
            if remainder:
                normalized_title += f" {remainder}"
        elif index == first_nonempty:
            title_lights = _TITLE_LIGHT_PATTERN.findall(title_part)
            if not title_lights:
                continue
            primary = title_lights[0]
            remainder = _TITLE_LIGHT_PATTERN.sub("", title_part, count=1).strip()
            normalized_title = primary
            if remainder:
                normalized_title += f" {remainder}"
        else:
            continue

        remainder = re.sub(r"[ \t]{2,}", " ", normalized_title).strip()
        lines[index] = (
            f"{leading}{opening_tag}{remainder}{suffix}{closing_tag}"
        )

    return "\n".join(lines)
