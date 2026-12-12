# 12.03.34 — USA factor traffic lights by component score sign

## 변경 사항
- USA Decision Engine 각 ETF 항목 맨 앞의 신호등을 해당 항목에 표시되는 요인점수 부호로 결정합니다.
- 양수(+): 🟢 녹색
- 음수(-): 🔴 빨간색
- 0 또는 점수 산출 불가: 🟡 노란색
- 기존 완료봉 추세 방향은 진단 데이터로 유지하되 신호등 색상 결정에는 사용하지 않습니다.
- 요인점수·가중치·시장 방향 판정·주문 로직은 변경하지 않습니다.

## 검증
- 6개 ETF별로 요인점수 부호에 따른 색상 회귀 테스트 추가
- 완료봉 추세 방향과 점수 부호가 서로 다를 때도 점수 부호를 우선하는지 확인
- 0점 및 산출 불가 점수는 노란색인지 확인

## 버전
- server.py: VERSION = "12.03.34"
- decision_engine.py: VERSION = "12.03.34"
- forecast_engine.py: VERSION = "12.03.34"
