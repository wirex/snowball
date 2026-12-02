# SnowBall 12.02.25

## USA three-core ETF policy and sparse-regression quality weighting
- Require valid QQQ, SOXX, and VIXY factor signals for a USA score. Missing or expired data for any one of the three returns DATA_WAIT; USO, IEF, and UUP are optional context factors.
- Keep the existing fixed six-factor weights: QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, UUP 8%. Missing optional weights remain zero in the fixed 100% denominator and are not redistributed.
- Preserve strict QQQ/SOXX freshness and the 15-minute decay bands for supporting context. For VIXY, the latest completed price age controls price/momentum freshness; older 5m trend-history age independently attenuates only the trend leg.
- Sparse completed-5m regression returns its raw slope score and R² separately. Apply sqrt(R²) and the trend-history age factor only to the trend portion of the common 70% trend / up-to-30% momentum blend; the latest-price age controls price freshness, and real confirmed momentum remains undiminished by old trend history. If VIXY trend is waiting but real 1m momentum is available, only the original 30% momentum share contributes; the missing 70% is not redistributed. If trend age exceeds 15 minutes and no current momentum exists, VIXY is unavailable for the required-core check.
- Scale directional-consensus weight by the reliability of the resulting trend/momentum mix. This reduces confidence from a poorly fitted sparse regression without dropping VIXY from the three-core model.
- Log R², trend quality, and combined signal quality in the full file/Google Sheets diagnostic. Telegram's compact direction-change message remains unchanged.
- KOR scoring, base weights, direction thresholds, fixed score denominator, two-sample confirmation, order sessions, /auto behavior, and risk gates are unchanged.
- Add regression tests proving that QQQ/SOXX/VIXY are required, USO/IEF/UUP are optional, poor sparse-regression fit reduces trend contribution/consensus, and valid 1m momentum retains its separate contribution.
