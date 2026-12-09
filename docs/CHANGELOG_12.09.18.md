# 12.09.18 — Trade-signal-only TRADING worksheet

## Change

- Restrict the Google Sheets `TRADING` worksheet to confirmed standardized trade events only:
  `[KOR/USA] [매매] BUY <SYMBOL>` and `[KOR/USA] [매매] SELL <SYMBOL>`.
- Exclude Decision Engine direction snapshots, including NEUTRAL/WAIT; startup and session notices; direction summaries; normal/FAST timing notices; CHoCH observations; raw order requests; order lifecycle statuses; and fill notices.
- Preserve the shared trade-event dispatcher as the worksheet signal path. The same confirmed event remains sent to Telegram and the worksheet independently.
- Keep runtime file logs, Decision Engine calculations, SOXX-only USA direction, SOXL/SOXS trade mapping, session/AUTO/order protections, and risk controls unchanged.

## Regression coverage

- Verify accepted BUY/SELL titles for KOR and USA.
- Verify NEUTRAL/WAIT, direction, timing, session, observation, order, and fill messages are rejected.
- Verify the source versions remain aligned at `12.09.18`.

## Version

- `server.py`: `VERSION = "12.09.18"`
- `decision_engine.py`: `VERSION = "12.09.18"`
- `forecast_engine.py`: `VERSION = "12.09.18"`

## Validation

- Source-level regression tests added/updated.
- Full Python test suite not run in this editing environment.
