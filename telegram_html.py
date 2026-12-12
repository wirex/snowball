"""Safe HTML text escaping for Telegram's HTML parse mode.

Keep intentional bold/italic/code inline tags used by SnowBall, while escaping
literal comparison symbols and ampersands in ordinary message text.
"""
from __future__ import annotations

import html
import re


_TELEGRAM_HTML_TOKEN = re.compile(
    r"</?(?:b|i|code)>|&(?:amp|lt|gt|quot|#\\d+|#x[0-9a-f]+);",
    flags=re.IGNORECASE,
)


def escape_telegram_html(text: str) -> str:
    """Escape text for Telegram HTML while preserving intentional bold/italic/code tags.

    Existing bold/italic/code tags and HTML entities are retained to avoid double-escaping
    intentional formatting. Raw '<', '>', and '&' characters are escaped, including EMA comparison
    strings such as 'PIVOT_HIGH_2 > PIVOT_HIGH_1'.
    """
    value = str(text or "")
    parts: list[str] = []
    cursor = 0
    for match in _TELEGRAM_HTML_TOKEN.finditer(value):
        parts.append(html.escape(value[cursor:match.start()], quote=False))
        parts.append(match.group(0))
        cursor = match.end()
    parts.append(html.escape(value[cursor:], quote=False))
    return "".join(parts)
