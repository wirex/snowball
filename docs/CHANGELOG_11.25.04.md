# 11.25.04 — Clarify BOS structure events and EMA entry decisions

## Log terminology
- Replace the ambiguous `[5M BOS ENTRY]` label for the priority BOS/CHoCH event with `[5M BOS STRUCTURE EVENT]`.
- The structure event log now shows event type, structural direction, whether the direction changed or was maintained, analyzed chart/timeframe, observed close, and the target strategy ETF.
- Explicitly state that a BOS structure event is not an order submission or verified fill.
- Rename the legacy non-priority BOS label to `[5M BOS ENTRY CANDIDATE]` so it cannot be confused with an executed order.

## Separate EMA entry decision
- Add a rate-limited `[BOS EMA ENTRY CHECK]` diagnostic after the latched BOS/CHoCH direction is active.
- The diagnostic reports 5-minute BOS direction, completed 1-minute EMA20 direction, 1-minute angle and adaptive threshold, persistence status, ALLOW/BLOCKED result, target ETF, and the reason.
- Existing broker submission, order safety gates, fill verification, and risk controls remain separate and unchanged.

## Telegram and documentation
- Update `[매매]` wording to explain that 5-minute BOS/CHoCH owns final direction while 1-minute EMA20 confirms new entries.
- Update Telegram evidence so BOS-authority mode is described before the legacy SESSION_EMA-only evidence path.
- Update startup engine description and README direction/entry responsibilities to match the active BOS priority latch.
- Clarify the legacy EMA-primary BOS risk helper documentation.

## Version and validation
- `server.py`: `VERSION = "11.25.04"`.
- Updated `tests/test_primary_trend_gate.py` to assert the new structure and EMA entry diagnostic labels and source version.
- Static source changes were committed. Live KIS order execution and live Telegram delivery were not exercised as part of this source update.

## Trading behavior
- This release is a diagnostic, wording, and documentation clarification. The existing BOS break-quality requirements, BOS direction latch, 1-minute EMA entry-persistence gate, reversal watch, and order/risk protections are retained.