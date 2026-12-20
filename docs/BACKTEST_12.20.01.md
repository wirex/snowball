# KOR 069500 direction replay — 12.20.01

## Dataset and method

- Source: Minion-2 local `KOR_BACKTEST_DATA.zip`; 1-minute KIS OHLCV for KODEX 200 (069500).
- Replay window: 62 sessions, 2026-04-21 through 2026-07-22.
- Split: first 42 sessions (reference sample), next 20 sessions (holdout sample).
- Engine: existing `COMMON_PATTERN_ENGINE_V1` KOR logic from 12.19.04. The KOR implementation is unchanged in 12.20.01.
- Completed bars only; rolling 120-minute window; KOR regular-session flag enabled; configured order window 10:30–15:20 KST.
- No parameter was fitted or adjusted from this replay. It is a retrospective directional/cycle-quality check, not a full portfolio simulation.

## Signal and cycle frequency

| Metric | First 42 sessions | Next 20 sessions |
|---|---:|---:|
| Confirmed official direction changes | 390 | 245 |
| Direction changes per session | 9.29 | 12.25 |
| Trade-cycle events | 139 | 72 |
| Trade-cycle events per session | 3.31 | 3.60 |
| Normal scheduled cycles | 126 | 60 |
| Rapid extra cycles | 13 | 12 |

Daily cycle distribution:

- First 42 sessions: 29 sessions had 3 cycles; 13 sessions had 4 cycles.
- Next 20 sessions: 8 sessions had 3 cycles; 12 sessions had 4 cycles.

The engine already produces more than five official direction changes per session on average, but the execution schedule limits actual trade-cycle events to roughly 3.3–3.6 per session. Therefore, the apparent five-signal target is not a threshold problem: the system already changes direction more often than that, while the configured schedule permits at most three normal cycles plus one rapid extra cycle.

## Trade-cycle forward returns

Direction-adjusted close-to-close return after each trade-cycle event, before fees and slippage:

| Horizon | First 42 sessions: mean | Positive | Next 20 sessions: mean | Positive |
|---|---:|---:|---:|---:|
| 1 minute | -0.024% | 46.0% | -0.013% | 52.8% |
| 3 minutes | -0.026% | 52.5% | +0.013% | 51.4% |
| 5 minutes | -0.014% | 51.1% | +0.007% | 51.4% |
| 10 minutes | +0.037% | 51.1% | -0.026% | 45.1% |
| 15 minutes | +0.015% | 47.5% | -0.042% | 49.3% |
| 30 minutes | -0.018% | 50.7% | +0.019% | 50.7% |

Average favorable/adverse excursion after trade-cycle events:

| Horizon | First 42 sessions MFE | First 42 sessions MAE | Next 20 sessions MFE | Next 20 sessions MAE |
|---|---:|---:|---:|---:|
| 5 minutes | +0.229% | -0.265% | +0.397% | -0.373% |
| 10 minutes | +0.353% | -0.339% | +0.544% | -0.516% |
| 15 minutes | +0.427% | -0.405% | +0.643% | -0.661% |
| 30 minutes | +0.552% | -0.572% | +0.931% | -0.889% |

## Interpretation and decision

1. Do not lower KOR rapid thresholds or increase the number of trade cycles based on frequency alone. Direction changes already average 9–12 per session, while trade-cycle frequency is capped at 3–4.
2. Forward directional returns are close to flat and positive-return rates are near 50%; these results do not establish a profitable edge.
3. The next KOR improvement should target false direction reversals and realized trade outcomes, not simply generate more signals.
4. Keep the current 3 scheduled + 1 rapid cycle limits and all risk gates unchanged until a complete execution-aware backtest demonstrates that additional cycles improve net returns after spread, fees, slippage, exits, and position sizing.

## Limitations

- This replay uses historical 1-minute OHLCV and does not simulate broker fills, bid/ask spread, partial fills, order latency, taxes/fees, currency conversion, or the full SELL → verified-flat → BUY lifecycle.
- Forward-return statistics are diagnostic labels, not account returns or investment performance.
- The 20-session holdout is a sample split for comparison; no claim of live performance or statistical significance is made.
- The available USA archive does not contain the complete six-ETF input set required for a faithful replay of the current USA ETF-consensus fallback. A full USA official-engine backtest remains blocked until synchronized KIS history for QQQ, SOXX, VIXY, USO, IEF, UUP, and SOXL is available.