# 12.03.33 — USA ETF factor trend traffic lights

## 변경 사항
- USA Decision Engine의 각 ETF 항목 맨 앞에 해당 ETF 자체의 완료봉 추세 신호등을 표시합니다.
- BULLISH(상승)는 🟢, BEARISH(하락)는 🔴, WAIT/FLAT/NEUTRAL(보합·방향 미확정)은 🟡로 표시합니다.
- 신호등은 시장 방향에 기여하는 요인점수 부호가 아니라, 각 ETF의 원본 완료봉 추세 방향을 사용합니다.
- 따라서 VIXY·USO처럼 종목 자체의 가격 방향과 시장에 미치는 점수 기여 방향이 반대일 수 있는 ETF도 혼동 없이 구분됩니다.
- 전일 종가 대비 등락률 표시는 유지하며, 점수·가중치·방향 판정·주문 로직은 변경하지 않습니다.

## 검증
- factor row에 원본 완료봉 trend_direction 전달 여부 회귀 테스트 추가
- 6개 ETF별 신호등 표시 및 요인점수 부호와 독립적인 판정 테스트 추가

## 버전
- server.py: VERSION = "12.03.33"
- decision_engine.py: VERSION = "12.03.33"
- forecast_engine.py: VERSION = "12.03.33"
