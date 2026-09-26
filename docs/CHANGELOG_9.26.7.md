# Snowball CHANGELOG 9.26.7

## Swing 시장구조 기반 방향판정 정리

### 변경 내용
- 실제 확정 Swing High / Swing Low 비교를 시장구조의 1차 판정 기준으로 고정.
- HH + HL → BULLISH 구조 유지.
- LH + LL → BEARISH 구조.
- HH + LL → 확장형 충돌로 방향 확정 대기.
- LH + HL → 구조 혼조로 방향 확정 대기.
- BULLISH 상태에서 LL 단독으로는 BEARISH 후보를 만들지 않음.
- BULLISH 상태에서 LH가 확인되면 BEARISH 후보를 시작하고, LH + LL이면 하락구조를 강화.
- EMA5/EMA13은 시장구조 방향을 결정하지 않고 참고 정보로만 유지.
- 단순히 전체 가격 곡선이 우하향하거나 EMA가 하락한다는 이유만으로 시장구조 매도신호를 생성하지 않음.
- 기존 실제 Swing Point 확정 방식, Supertrend, 완료봉 확인 절차는 유지.

## 의도한 동작
- 고점↑ + 저점↑ → 🟢 상승구조 유지
- 고점↓(LH) → 🔴 BEARISH 후보
- 고점↑(HH) → 🟢 상승구조 강화
- HH↑ + LL↓ → 🟡 방향 확정 대기
- 단순 우하향 곡선 → 🟡 구조 매도신호 아님

## Version
9.26.7
