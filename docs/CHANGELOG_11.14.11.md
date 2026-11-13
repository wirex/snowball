# 11.14.11 — KST clock normalization

- Normalize incoming clock instants to aware Asia/Seoul datetimes before deriving NY display time.
- Fix the NY/KST status label when a caller supplies a KST-aware datetime; the KST clock could previously be printed under the NY label.
- Route core KOR session-boundary, rollover, daily-baseline and order close-guard clock reads through the central KST normalizer.
- Add regression tests proving KST, New York, UTC and naive-KST representations of the same instant yield the same USA session, auto-start boundary and NY/KST label.
- Leave Unix epoch comparisons (time.time()) unchanged because cooldowns, retries and elapsed durations are timezone-independent.
