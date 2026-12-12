# 11.16.02 — Save confirmed startup direction notices to Google Sheets

## Problem
`log_to_sheet_col()` already identified `🚀 [시작 방향]` rows and classified them as EMA direction history, but its final allow-list omitted `is_start_direction_row`. The logger therefore returned `False` before the asynchronous Google Sheets write was queued.

## Change
- Add confirmed `[시작 방향]` notices to the TRADING history allow-list.
- Accept an optional direction-light prefix before the startup marker, while preserving the normal unprefixed form.
- Store the startup direction as `EMA520_CROSS_1M` and parse `• 최종 방향` for the B-column direction snapshot.
- Keep startup direction history separate from order requests and verified fills.

## Safety
- No change to EMA direction calculation, startup confirmation, AUTO state, order submission, position management, or stop-loss behavior.
- Version verified in `server.py`: `VERSION = "11.16.02"`.
