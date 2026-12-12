# 11.11.16 — Event-ordered EMA and BOS/CHoCH final direction

## Direction rules
- EMA5/EMA20 remains the baseline direction source. A new completed 1-minute golden/dead cross changes the final direction.
- A fresh completed 5-minute BOS/CHoCH may change the final direction. A same-direction BOS confirms the current direction only; it never adds to an existing position.
- A fresh structural break opposite to the active final direction is treated as a reversal relative to that final direction, even if the BOS observer's independent state still labels the event as BOS.
- When EMA and structural events are observed in the same polling cycle, compare their completed-bar confirmation times. The newest event wins; a same-time structural reversal takes precedence over an EMA cross, while a same-direction BOS does not.
- After a CHoCH, a static EMA alignment cannot pull the direction back. The final direction changes again only when a new EMA cross or a newer structural event is confirmed.

## State and execution safety
- Persist direction-event keys and final direction by market/session so restart or repeated polling cannot replay an old event.
- A market/session reset starts from the current EMA baseline while retaining same-session replay protection across a market-mode switch.
- Preserve existing order sizing, strategy holdings, stop-loss, liquidation retry, and risk controls. Same-direction BOS does not create an add-entry.
- A CHoCH exit is emitted only when the newest structural event reverses the previously active final direction.

## Validation
- Add state-machine tests for persistence, event timestamp ordering, same-direction BOS confirmation, opposite structural reversal, replay protection, and session rollover.
- Extend action-routing and server safety tests for event-order authority and version declaration.
