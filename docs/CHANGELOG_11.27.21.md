# 11.27.21 — Remove redundant Telegram traffic-light banner

## Changes
- Remove standalone decorative header lines made only of repeated traffic-light icons when a TRADE / INVEST / MONITOR purpose/category heading is added.
- Preserve actual market-direction and event lights attached to alert titles, including the current-direction / event-direction convention.
- Preserve message bodies, message-specific headings, and all trading, signal, order, risk, and account behavior.
- Apply the cleanup to long-term SOXL/SOXS daily accumulation reports that previously showed a repeated-light banner above the INVEST heading.

## Validation
- Add a regression case with twenty standalone red lights and verify that only the decorative banner line is removed.
- Update source-version assertions to `VERSION = "11.27.21"` in `server.py`.
- Live Telegram delivery and GitHub Actions execution are not claimed as tested by this change.
