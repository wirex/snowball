# 12.29.05 — Include ETF Universe details in USA DIRECTION messages

## Telegram direction message
- Append the USA ETF Universe explanation and six component rows (SOXX, VIXY, QQQ, USO, IEF, UUP) directly below the official EMA/ETF/BOS DIRECTION summary.
- Include price, previous-close change, score, effective weight, freshness, bar age, and exclusion reason for stale or unavailable inputs.
- Reuse the existing ETF-universe diagnostic formatter; omit its duplicate standalone header and trade-mapping footer because the DIRECTION message already carries those fields.

## Preserved behavior
- Display-only change. No modification to EMA12/EMA26 thresholds or confirmation, ETF Universe scoring or direction confirmation, 3-minute BOS, signal eligibility, AUTO, KIS orders, session rules, positions, or risk controls.
- KOR messages and existing file-only ETF diagnostic cadence remain unchanged.

## Validation
- Add regression coverage proving the official USA DIRECTION payload includes the ETF explanation and all six diagnostic rows, including stale-input exclusion reasons.

## Version
- `server.py`: `VERSION = "12.29.05"`
- Runtime and strategy version declarations aligned to `12.29.05`.
