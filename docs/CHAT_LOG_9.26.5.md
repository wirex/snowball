# Snowball CHAT LOG 9.26.5

## 요청
사용자는 차트에서 표시한 실제 봉우리/골짜기를 기준으로 MARKET STRUCTURE를 판단하기를 요청했다.

## 확정 규칙
- 빨간 고점 → 다음 초록 고점이 낮아지면 LH → 매도 후보.
- 노란 저점 → 다음 자주색 저점이 낮아지면 LL → 매도 후보.
- 다음 고점이 높아지면 HH, 다음 저점이 높아지면 HL로 유지 구조.

## 반영
- 기존 구간 max/min 비교 방식을 실제 Swing Point 비교 방식으로 변경.
- Swing Point는 좌우 `USA_STRUCTURE_SWING_BARS` 봉을 확인한 뒤 확정.
- 연속된 마지막 두 Swing High와 Swing Low를 비교.
- BULLISH 상태에서 LH 또는 LL 확인 시 기존 BEARISH 후보 로직과 연결.

## Version
9.26.5
