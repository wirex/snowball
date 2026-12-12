# 11.25.10 — Remove global direction light from SOXL observer alerts

## Telegram presentation
- Add the optional `apply_direction_light` argument to `send_telegram_message`, defaulting to `True` to preserve existing behavior.
- The independent SOXL accumulation watcher sends its daily report with `apply_direction_light=False`.
- Existing trade-direction, risk, order/fill, session, and manual-command messages keep the default market-direction prefix.
- Preserve the red/green directional label for the PHLX SOX index inside the SOXL report; it describes the semiconductor-index input, not the main engine direction.

## Safety and isolation
- No SOXL scoring, downside scenario, capitulation, macro filter, BUY1/BUY2/BUY3, or order behavior was changed.
- The SOXL watcher remains observation-only and submits no KIS orders.

## Validation
- Added static regression tests for per-message direction-light opt-out and the SOXL watcher call site.
- Updated current source-version regression assertions to 11.25.10.
- Verified the saved source block indentation and opt-out call by re-reading GitHub main.
- Python test suite was not executed in this session.

## Version
- `server.py`: `VERSION = "11.25.10"`
