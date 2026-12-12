# 11.24.12 — Remove redundant FLOW WATCH icon explanation

## Changes
- Removed the `• 아이콘:` explanation row from FLOW WATCH Telegram messages.
- The two direction lights remain in the FLOW WATCH title: current QUANT direction first, detected flow direction second.
- Removing the row also removes its literal `\\n` text, so the next `• 탐지:` row follows with normal line breaks.
- ACCUMULATION WATCH formatting and its icon explanation are unchanged.
- Detection thresholds, event classification, observation-only behavior, entry filters, and automatic orders are unchanged.

## Version
- `server.py`: `VERSION = "11.24.12"`
- `README.md`: current version aligned to `11.24.12`
