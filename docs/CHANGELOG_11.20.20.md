# SnowBall 11.20.20

## Google Sheets direction quote columns

- Use the existing blank TRADING columns D/E as SYMBOL and PRICE.
- For BULLISH direction/startup/final/trade-signal audit rows, record the selected long ETF and its KIS current quote: USA SOXL, KOR 069500.
- For BEARISH rows, record the selected inverse ETF and its KIS current quote: USA SOXS, KOR 114800.
- NEUTRAL and non-directional rows keep D/E blank.
- Fetch the quote in the asynchronous sheet worker so price lookup does not delay Quant evaluation or direction selection.
- If the quote cannot be retrieved (including USA GAP), retain the symbol and leave PRICE blank.
- Populate D1/E1 only if those headers are empty; preserve any existing user-defined header and all historical rows.
- Keep the existing F:N settings, DECISION, and SUMMARY column positions unchanged.
