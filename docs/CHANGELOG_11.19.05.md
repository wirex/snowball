# Version 11.19.05 — Swing authority labels and observer consistency

- Confirmed the final KOR/USA direction is the 40-completed-1m-bar swing structure.
- Updated all remaining operational logs and code comments that incorrectly labelled the final authority as 20 bars.
- The independent 20-bar observer uses the same pivot width of two right-side completed bars and remains observation-only.
- Internal Telegram evidence logic now checks `SWING40_FINAL_AUTHORITY`; legacy `SWING20_*` outputs are compatibility aliases only.
