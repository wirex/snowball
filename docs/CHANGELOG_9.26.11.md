# Snowball CHANGELOG 9.26.11

## KOR 시장구조 추가

KOR에도 실제 Swing Point 기반 HH/HL/LH/LL 시장구조 알고리즘을 적용했다.

### 적용 규칙

- HH + HL → 상승구조
- LH + LL → 하락구조
- HH + LL → 확장형 충돌
- LH + HL → 혼조
- LL 단독으로 즉시 BEARISH 전환하지 않음

### 매매 적용

- BULLISH + HH/HL: 약한 Supertrend 하락전환을 보류
- BULLISH + LH/LL: BEARISH 후보를 조기에 시작
- BEARISH → BULLISH는 시장구조만으로 즉시 복귀시키지 않고 기존 완료봉 확인을 유지

기존 KOR 횡보필터, 상승추세 보호, EARLY_BEARISH, AUTO-SR, 완료봉 2회 확인은 유지한다.

## Version

9.26.11
