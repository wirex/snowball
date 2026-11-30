# 11.30.10 — Retire USA SOXX ORB execution loop

- Disable the USA SOXX ORB main-loop entry route and its legacy stop/trailing/structure/time exit manager.
- The ORB setting defaults to OFF; the runtime main loop no longer invokes the ORB strategy.
- Existing real ORB positions are reconciled against pending KIS orders and fresh broker holdings, then migrated into the daily held-ETF 3-minute BOS/EOD manager.
- Paper/observation-only ORB positions are discarded and cannot block a new daily entry.
- Daily entries remain KOR 10:30 KST (90 minutes after open) and USA NY 10:00 (30 minutes after open).
- Source version: `VERSION = "11.30.10"`.
