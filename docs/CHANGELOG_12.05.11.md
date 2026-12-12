# SnowBall 12.05.11 — Market-aware AUTO ON confirmation

## Changes
- Replace the USA-only `/auto on` Telegram notice with a market-aware summary.
- Show KOR rules only when KOR is selected and USA rules only when USA is selected.
- Display the actual selected market set, based on the same market-selection helper used by the Decision Engine.
- KOR notice identifies KODEX 200 (069500), KODEX Inverse (114800), SETTING order windows, and the worksheet CLOSE+10 liquidation rule.
- USA notice preserves the existing SETTING/DAY/PREMARKET/REGULAR/AFTER, KST 07:00~10:00 GAP, and overnight-holding policy.
- Shared text explains the one-time opposite-holding exit check after explicit AUTO ON and the existing order/account/risk guards.
- No market selection, signal, order, or risk-management behavior is changed by this notice-only update.

## Validation
- Updated `tests/test_auto_on_notice.py` to cover the selected-market KOR/USA notice.
- Version aligned to `12.05.11` in `server.py`, `decision_engine.py`, and `forecast_engine.py`.
