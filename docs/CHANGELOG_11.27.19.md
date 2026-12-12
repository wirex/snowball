# 11.27.19 — Restore market-first [매매] decision history

## Changes
- Fix the TRADING worksheet row classifier to recognize the current market-first Telegram title, including `[USA] 🔴 📌 [매매]` and `[KOR] 🟢 📌 [매매]`.
- Preserve legacy `📌 [매매] USA/KOR` title compatibility.
- Record every `[매매]` decision row regardless of `WAIT`, `BLOCKED`, or observation mode (`/auto off`).
- Keep decision history separate from actual order requests, order lifecycle updates, and verified fills.
- Do not change entry filters, direction selection, observation-mode policy, or KIS order execution.

## Validation
- Added tests covering legacy, market-first, bold HTML/Markdown, WAIT, BLOCKED, and observation-mode trade headers.
- Source version: `VERSION = "11.27.19"` in `server.py`.
- Live Google Sheets delivery and live KIS order/fill behavior are not simulated by source-level tests.
