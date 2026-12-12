# Snowball CHAT LOG 9.26.4

## 요청
사용자는 SOXL 차트의 고점/저점 구조를 보고 매도 보조 필터를 추가하도록 요청했다.

## 확정 규칙
- 첫 번째 의미 있는 고점보다 다음 고점이 낮아지면 LH(Lower High) → 매도 후보.
- 첫 번째 의미 있는 저점보다 다음 저점이 낮아지면 LL(Lower Low) → 매도 후보.
- 저점이 높아지는 HL(Higher Low)은 유지.
- 기존 Supertrend를 대체하지 않고 보조 필터로 사용.

## 반영
- USA BULLISH 상태에서 LH 또는 LL 확인 시 BEARISH 후보를 시작.
- 기존 완료봉 확인 절차를 유지.
- 마감전/횡보 필터와 충돌할 경우 기존 안전장치가 우선.
- USA_STRUCTURE_EXIT_ON_LH_LL=True.

## Version
9.26.4
