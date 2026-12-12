# 12.10.24

- Send a Telegram observer notice immediately whenever a new confirmed SOXL inverse-pivot high is detected.
- Detection-time notification is independent of AUTO state, trade-adapter gates, order readiness, and order authorization.
- Preserve pivot-key deduplication and retry behavior; do not create additional same-direction BUY signals.
- No changes to direction calculation, order routing, session rules, or risk controls.
