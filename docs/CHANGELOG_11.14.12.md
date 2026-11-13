# 11.14.12 — Post-sell remaining quantity verification

- Fix false SWITCH partial-sell alerts caused by account_balance(force=True) returning the cached pre-sell quantity while the 5-second minimum ledger-request interval is active.
- Require a successful balance request started after sell confirmation before treating any quantity as post-sell evidence.
- Treat a fresh zero balance as fully sold; require two fresh positive snapshots separated by the ledger request interval before reporting a partial sell.
- If a fresh broker balance cannot be confirmed, report verification pending and keep the opposite-side buy blocked instead of reporting a stale residual quantity.
- Add tests for stale-cache rejection, post-fill freshness, confirmed zero, confirmed positive residual, and duplicate/too-early snapshots.
