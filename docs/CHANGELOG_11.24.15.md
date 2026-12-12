# 11.24.15 — Clarify 5-minute trend terminology

## Changes
- Replaced the user-facing phrase `5분 주추세` with `5분 기준 추세`.
- Updated the final-direction label, the 5-minute trend / 1-minute entry-direction line, and the related entry/reversal explanation messages.
- No EMA calculation, direction authority, entry conditions, risk controls, or order behavior changed.

## Validation
- Updated the related regression assertions in `tests/test_ema20_1m_unified_sessions.py` and `tests/test_trading_sheet_history.py`.
- Verified source version: `VERSION = "11.24.15"`.
