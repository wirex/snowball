# SnowBall 12.09.17 — Restore Google Sheets audit history

## Changes

- Restore the December 8 TRADING worksheet policy for SYSTEM/BOOT/MODE/SESSION operational events, KOR/USA Decision Engine direction snapshots, confirmed normal/FAST timing alerts, CHoCH observations, trade decisions, order lifecycle events, and verified fills.
- Restore KOR/USA session ACTIVE/START/END worksheet rows with retryable SHEET delivery and duplicate-transition protection.
- Restore per-source-sample Decision Engine status rows to the TRADING worksheet while preserving the current USA SOXX-only structure status key and duplicate suppression.
- Restore successful confirmed timing-alert worksheet records only after Telegram delivery succeeds.
- Keep detailed runtime file logging; worksheet insertion failures do not alter market analysis or order execution.
- No scoring, SOXX structure, SOXL/SOXS action mapping, session schedule, AUTO, balance, pending-order, broker, or risk policy changes.
- Synchronize source VERSION declarations to `12.09.17`.

## Regression coverage

- Verify colored KOR/USA Decision Engine status headings are accepted by the TRADING worksheet allowlist.
- Verify SYSTEM/SESSION and confirmed normal/FAST timing events are persisted.
- Verify failed Telegram delivery does not create a confirmed timing row.
- Verify session events are routed through the worksheet with retry state retained.
- Verify status publication calls the shared file-and-sheet logger.
