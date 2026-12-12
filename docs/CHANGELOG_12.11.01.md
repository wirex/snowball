# 12.11.01

- Fixed Telegram's USA Vertex Detection notice allowlist to accept the active `VERTEX_DETECTION_V2` algorithm ID.
- Kept the strict BULLISH/BEARISH title validation; WAIT and unrelated algorithm notices remain blocked.
- Updated Vertex notice runtime tests to use V2 and added regression coverage for the Telegram allowlist.
