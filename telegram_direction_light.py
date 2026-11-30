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
                r"^(?P<prefix>[^\\w\\[\\]\\r\\n]*?)(?P<market>USA|KOR)\\b[ \\t]+(?P<tail>.+)$",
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

def normalize_telegram_category_title(message: Any) -> str:
    """Add SnowBall's three-level purpose/category tags to market-aware alerts.

    Canonical headings:
      [USA] [TRADE] [당일매매] ...
      [USA] [INVEST] [장기 분할매수 감시] ...
      [USA] [MONITOR] [단기 수급 감시|추세·급반전 경고|계좌·보유종목 보호|시장 브리핑] ...

    Existing alert labels and message bodies are preserved. This runs at the final
    Telegram presentation layer, after routing/logging, so legacy predicates and
    Google Sheets event classification continue to see their original messages.
    """
    text = str(message or "")
    if not text:
        return text

    lines = text.splitlines()
    if not lines:
        return text
    first_index = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first_index is None:
        return text

    first_line = lines[first_index]
    plain_lines = [
        re.sub(r"</?b>|</?strong>|\*\*", "", line, flags=re.IGNORECASE)
        for line in lines[:8]
    ]
    context = "\n".join(plain_lines).upper()

    # Do not add a second taxonomy prefix if this formatter is called again.
    # Migrate the former category label in already-normalized messages as well.
    existing_taxonomy = "\n".join(plain_lines[:3])
    if re.search(
        r"\[(?:TRADE|INVEST|MONITOR)\]\s*\["
        r"(?:당일매매|장기 분할매수 감시|단기 수급 감시|추세·급반전 경고|"
        r"추세·급변동 경고|계좌·보유종목 보호|시장 브리핑)\]",
        existing_taxonomy,
        flags=re.IGNORECASE,
    ):
        return re.sub(r"\[추세·급변동 경고\]", "[추세·급반전 경고]", text)

    category = None

    # Long-horizon daily accumulation is distinct from the intraday
    # ACCUMULATION WATCH observer, which is handled under short-term flow.
    if any(token in context for token in (
        "DAILY SPLIT RADAR",
        "SOXL DCA WATCH",
        "SOXS DCA WATCH",
        "장기 분할매수 감시",
        "분할매수 감시] WATCH",
    )):
        category = ("INVEST", "장기 분할매수 감시")

    elif any(token in context for token in (
        "FLOW WATCH",
        "ACCUMULATION WATCH",
        "SMART MONEY FLOW",
        "KOR VWAP FLOW",
    )):
        category = ("MONITOR", "단기 수급 감시")

    elif any(token in context for token in (
        "RANGE GUARD",
        "MANUAL POSITION GUARD",
        "HARD STOP",
        "SOFT STOP",
        "STOP LOSS",
        "RISK ALERT",
        "RISK MANAGEMENT EXIT",
        "RISK EXIT SIGNAL",
        "AUTO PROTECTION",
        "SLIPPAGE GUARD",
        "EVENT BLACKOUT",
        "계좌 보호",
        "보유종목 보호",
    )):
        category = ("MONITOR", "계좌·보유종목 보호")

    elif any(token in context for token in (
        "REVERSAL WATCH",
        "RAPID MOVE",
        "EARLY REVERSAL",
        "EARLY WARNING",
        "DEEP REVERSAL",
        "RESISTANCE FAILURE",
        "RESISTANCE BREAKOUT",
        "BOS STALE GUARD",
        "CHOCH",
        "CHoCH",
        "EARLY STRUCTURE",
        "STRUCTURE GATE",
        "COUNTERTREND",
        "WHIPSAW",
        "EMA CROSS",
        "추세 전환",
        "급반전",
        "급반등",
        "급변동",
        "반전 관찰",
    )):
        category = ("MONITOR", "추세·급반전 경고")

    elif any(token in context for token in (
        "[매매]",
        "[매매 타이밍]",
        "BUY SIGNAL",
        "ORDER REQUEST",
        "ORDER_PENDING",
        "ORDER_FAIL",
        "ORDER_STATUS",
        "ORDER CANCEL",
        "ORDER REJECT",
        "ORDER EXCEPT",
        "TRADE COMMAND",
        "MANUAL BUY",
        "MANUAL SELL",
        "MANUAL SELL REPLACE",
        "TRADING STATUS",
        "KOR VWAP 매수",
        "KOR VWAP 청산",
        "USA SOXX ORB",
        "USA DAY AFTER SIGNAL",
        "USA DAY AFTER SPECIAL ENTRY",
        "DAY AFTER FILTER",
        "SOX TREND PULLBACK",
        "EARLY BULLISH ORDER",
        "KOR EARLY ENTRY",
        "MANUAL EOD",
        "LIQUIDATION",
        "KOR VWAP",
        "매매 복원",
        "당일매매",
        "전량체결",
        "부분체결",
        "주문 완료",
        "매수 완료",
        "매도 완료",
    )):
        category = ("TRADE", "당일매매")

    elif any(token in context for token in (
        "[SESSION]",
        "[DIRECTION]",
        "DIRECTION NOTICE",
        "USA FINAL DIRECTION",
        "10:30 수급",
        "수급·환율 판단",
        "MACRO MONITOR",
        "DAY AFTER CONTEXT",
        "PREMARKET",
        "GAP RECOVERY",
        "OPEN WARMUP",
        "PREOPEN GAP",
        "MARKET CLOSE",
        "정규장 통계",
        "누적 실현수익률",
        "가상매매 집계",
        "시장 브리핑",
    )):
        category = ("MONITOR", "시장 브리핑")

    else:
        # All other explicitly market-tagged operational/analysis alerts belong
        # to MONITOR / market briefing. Untagged generic command replies stay as-is.
        market_in_context = re.search(r"\[(USA|KOR)\]", context, flags=re.IGNORECASE)
        if market_in_context:
            category = ("MONITOR", "시장 브리핑")

    if category is None:
        return text

    group, label = category
    line_plain = re.sub(
        r"</?b>|</?strong>|\*\*",
        "",
        first_line,
        flags=re.IGNORECASE,
    ).strip()

    # The long-term daily report starts with a decorative traffic-light banner,
    # followed by SNOWBALL / DAILY SPLIT RADAR. Give it a clean standalone heading
    # instead of burying the category tags inside the icon banner.
    decorative = bool(
        re.fullmatch(r"[🟢🔴🟡⚪🔵⚫✅🚀💎📊✨ \t]+", line_plain)
        or line_plain.upper() in ("🚀 SNOWBALL", "💎 DAILY SPLIT RADAR")
    )
    if decorative:
        # The purpose/category heading replaces the old decorative traffic-light
        # banner. Remove only a standalone line made exclusively of repeated
        # signal lights; keep meaningful lights attached to actual alert titles.
        if re.fullmatch(r"(?:[🟢🔴🟡⚪🔵⚫][ \t]*){2,}", line_plain):
            lines.pop(first_index)
        ticker_market = (
            "USA" if re.search(r"\bSOXL\b|\bSOXS\b", context)
            else "KOR" if re.search(r"\bKODEX\b|069500|114800", context)
            else ""
        )
        prefix = f"[{ticker_market}] " if ticker_market else ""
        new_heading = f"{prefix}[{group}] [{label}]"
        lines.insert(first_index, f"<b>{new_heading}</b>")
        return "\n".join(lines)

    # Market-first headings keep [USA]/[KOR] as the absolute first label.
    market_match = re.match(r"^(?:<b>)?\s*\[(USA|KOR)\](.*?)(?:</b>)?$", first_line.strip(), flags=re.IGNORECASE)
    if market_match:
        market = market_match.group(1).upper()
        rest = market_match.group(2).strip()
        # A market marker followed by the new taxonomy is already canonical.
        if re.match(r"^\[(?:TRADE|INVEST|MONITOR)\]\s*\[", rest, flags=re.IGNORECASE):
            return text
        if rest:
            new_line = f"<b>[{market}] [{group}] [{label}] {rest}</b>"
        else:
            new_line = f"<b>[{market}] [{group}] [{label}]</b>"
    else:
        # Infer the market only from the message's own ticker, never from the
        # currently selected global worker (KOR and USA can run concurrently).
        inferred_market = (
            "USA" if re.search(r"\bSOXL\b|\bSOXS\b", context)
            else "KOR" if re.search(r"\bKODEX\b|069500|114800", context)
            else ""
        )
        market_prefix = f"[{inferred_market}] " if inferred_market else ""
        title_is_bold = bool(re.match(r"^\s*<b>", first_line, flags=re.IGNORECASE))
        if title_is_bold:
            new_line = f"<b>{market_prefix}[{group}] [{label}] {line_plain}</b>"
        else:
            new_line = f"{market_prefix}[{group}] [{label}] {line_plain}"

    leading = first_line[: len(first_line) - len(first_line.lstrip())]
    lines[first_index] = leading + new_line
    return "\n".join(lines)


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
