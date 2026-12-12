# 12.12.08 — Retire Vertex Detection V1/V2 implementations

- Remove the inactive monolithic V1 direction analyzers and their V1-only pivot/ATR/status helpers from `vertex_detection.py`.
- Remove the obsolete V1 regression suite; retain V3 pivot primitives that are directly used by the active split engines.
- Keep `VERTEX_DETECTION_V3` as the only active USA Vertex strategy, routed through the BULLISH engine, BEARISH engine, and direction coordinator.
- Identify the two split engines as V3 components and update stale runtime comments, startup notice wording, tests, and current README guidance.
- Preserve historical changelog records and retain negative regression checks that reject legacy V1/V2 notices/snapshots.
- Align active runtime source VERSION declarations at `12.12.08`.
