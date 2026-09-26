# Snowball CHANGELOG 9.26.5

## 실제 Swing Point 기반 MARKET STRUCTURE 필터

### 변경 내용
- 기존 3봉 구간의 단순 최고/최저값 비교를 제거.
- 실제 Swing High / Swing Low를 `USA_STRUCTURE_SWING_BARS` 기준으로 좌우 봉을 확인해 확정.
- 연속된 실제 Swing High 2개를 직접 비교해 LH/HH를 판정.
- 연속된 실제 Swing Low 2개를 직접 비교해 LL/HL을 판정.
- BULLISH 보유 중 LH 또는 LL이면 기존 시장구조 매도 후보 필터가 정확히 작동.
- 사용자가 차트에서 표시한 '고점1 → 더 낮은 고점2'와 '저점1 → 더 낮은 저점2' 구조를 그대로 반영.
- 마지막 진행 중 봉은 Swing Point 확정에 사용하지 않음.
- 기존 Supertrend 및 완료봉 확인 절차는 유지.

## 버전
- Version: 9.26.5
