# CHANGELOG 9.25.8

## USA BULLISH reversal peak-reclaim guard

- USA Supertrend에서 기존 BEARISH 상태가 BULLISH로 바뀌는 구간에 추가 필터를 적용.
- RSI2가 과매수권(기본 80 이상)인데 최근 15개 완료봉 고점을 충분히 회복하지 못한 경우 BULLISH 전환을 보류.
- 기본 허용 범위는 최근 고점 대비 -0.50% 이내.
- 2026-09-25 22:35 사례처럼 SOXL 150.86이 최근 고점 약 152.19보다 약 -0.87% 낮은 반등은 BEARISH 유지.
- 2026-09-25 23:48~23:49 사례처럼 최근 고점을 거의 회복한 반등은 기존 REGULAR 2봉 확인 절차로 통과.
- KOR 로직은 변경하지 않음.
