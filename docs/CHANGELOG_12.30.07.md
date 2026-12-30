# SnowBall 12.30.07 — USA KIS account snapshot parsing

## Fixed
- Replace the USA account snapshot's use of unsupported cash/equity fields from the overseas `inquire-balance` response with the official overseas `inquire-present-balance` API.
- Use `CTRP6504R` for live accounts and `VTRP6504R` for virtual accounts.
- Query foreign-currency USA balance with `WCRC_FRCR_DVSN_CD=02`, `NATN_CD=840`, `TR_MKET_CD=00`, and `INQR_DVSN_CD=00`.
- Parse positive holdings from `output1` using `pdno`, `cblc_qty13`, `avg_unpr3`, `ovrs_now_pric1`, and the exchange identifier.
- Follow KIS `tr_cont` continuation pages and combine the complete holdings list before publishing the snapshot; reject missing/repeated continuation keys or more than ten pages.
- Parse USD cash from the official foreign-currency summary field `frcr_dncl_amt_2`; alternate documented withdrawal/usable-cash fields are considered only when the primary field is absent.
- Reject non-USD summaries, missing cash fields, and positive holding rows without a ticker. Keep the last known good snapshot rather than publishing a false zero balance.
- Allow the existing read-only KIS balance scope to call the new present-balance endpoint while AUTO is OFF. Manual orders continue to use their scoped authorization.
- Preserve existing AUTO, manual order, open-order, post-fill reconciliation, and account verification gates. Incomplete account data still blocks entries.

## Regression coverage
- Official live and virtual transaction IDs and request parameters.
- USD cash-only snapshot acceptance.
- Holdings and cash parsing from KIS output sections.
- Missing USD cash data and non-USD cash rejection.
- Rate-limit response preserving the previous snapshot.
- Stale post-sell and pending-order quantity reconciliation.
