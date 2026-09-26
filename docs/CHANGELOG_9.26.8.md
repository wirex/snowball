# Snowball CHANGELOG 9.26.8

## 시장구조 필터 단순화

### 제거
- USA 시장구조의 EMA5/EMA13 계산 제거.
- EMA를 시장구조 점수에 섞던 로직 제거.
- `USA_STRUCTURE_MIN_SCORE` 제거.
- 시장구조 방향 판단에서 불필요한 점수 임계값 의존 제거.

### 유지
- 실제 확정 Swing High / Swing Low만 시장구조의 핵심 판단기준으로 사용.
- HH + HL → BULLISH
- LH + LL → BEARISH
- HH + LL → 확장형 충돌, 방향 확정 대기
- LH + HL → 구조 혼조, 방향 확정 대기
- BULLISH 상태에서 LL 단독은 매도 전환하지 않음.
- LH는 상승구조 훼손으로 BEARISH 후보를 시작.
- 기존 Supertrend, 완료봉 확인, 횡보필터, 급락보호, 마감전 필터는 그대로 유지.

### 목적
시장구조 / Supertrend / 보호필터의 역할을 분리하여 필터 중첩과 과도한 조건화를 줄인다.

## Version
9.26.8
