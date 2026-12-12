# SnowBall 보조 필터 정리 — 9.26.11

## KOR 시장구조 추가

KOR에도 USA와 동일한 실제 Swing Point 기반 시장구조를 추가했다.

### 구조 판정

- **HH + HL → BULLISH 구조**
- **LH + LL → BEARISH 구조**
- **HH + LL → 확장형 충돌**
- **LH + HL → 혼조**
- **LL 단독 → 즉시 BEARISH 전환하지 않음**
- 실제 Swing Point를 좌우 3개 봉으로 확정한 뒤 연속 Swing High/Low를 비교한다.

### KOR 적용 방법

시장구조는 Supertrend를 대체하지 않는다.

- BULLISH 상태 + HH/HL → Supertrend의 약한 BEARISH 전환을 보류
- BULLISH 상태 + LH/LL → BEARISH 후보를 조기에 시작
- BEARISH 상태에서 HH/HL → 즉시 BULLISH로 뒤집지 않고 기존 Supertrend 완료봉 확인 절차를 적용
- LL 단독 / 혼조 / 충돌 → 강제 방향전환하지 않음

## 전체 KOR 흐름

**Supertrend → 횡보 필터 → 시장구조(HH/HL/LH/LL) → 상승추세 보호 → EARLY_BEARISH/AUTO-SR → 완료봉 2회 확인 → 방향 확정 → 주문**

RSI2와 KOR Timing은 진단/정보용이다.

## 설정

- KOR_STRUCTURE_FILTER_ENABLED = True
- KOR_STRUCTURE_LOOKBACK = 20
- KOR_STRUCTURE_SWING_BARS = 3
- KOR_STRUCTURE_MIN_SWING_PCT = 0.10%

USA 시장구조와 같은 실제 Swing Point 알고리즘을 사용하되, KOR 전용 설정값으로 분리했다.
