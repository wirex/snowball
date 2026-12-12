# Snowball CHANGELOG 9.26.10

## KOR 보조 필터 단순화

KOR 장에 USA에서 실제로 유용하게 사용하던 보조필터 중 **횡보/휩소 필터와 BULLISH 추세 보호**만 가져왔다.

### 적용

- KOR 횡보/휩소 필터 추가
- KOR BULLISH 추세 보호 추가
- KOR RSI2는 진단용 보조지표로 명확히 분리
- 기존 EARLY_BEARISH 유지
- 기존 AUTO-SR 유지
- KOR 완료봉 확인 2회 유지
- KOR Timing은 자동주문 차단 없이 정보/확인용으로 유지
- K200 선물 ↔ KODEX divergence도 모니터링용으로 유지

### 적용하지 않음

KOR에 다음 USA 필터는 추가하지 않았다.

- USA HH/HL/LH/LL 시장구조
- BEARISH → BULLISH 최근고점 회복 필터
- 정규장 마감 전 필터
- 정규장 RVOL 거래량 게이트

### 추가 수정

USA 시장구조 확인값을 참조하기 전에 계산하도록 초기화 순서를 정리했다.

## Version

9.26.10
