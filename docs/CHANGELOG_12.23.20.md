# SnowBall 12.23.20

## Fix: USA EMA official direction publication

- Add USA_EMA12_EMA26_3M_PRIMARY_V1 to the explicit official-direction allow-lists used by Google Sheets and Telegram.
- Keep the concrete USA EMA strategy ID in the worksheet DIRECTION_ALGORITHM column instead of the generic STRATEGY_PLUGIN_V1 label.
- Publish SOXL and its event-time quote on USA direction rows even when the official state is WAIT, including startup snapshots.
- Keep KOR symbol selection and all direction/order/risk logic unchanged.
- Add regression tests for the EMA publication filters and worksheet field mapping.
