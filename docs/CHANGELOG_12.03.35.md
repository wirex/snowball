# 12.03.35 — USA Decision Engine factor display order

## 변경 사항
- USA Decision Engine 항목 표시 순서를 VIXY → SOXX → QQQ → USO → IEF → UUP로 변경합니다.
- 데이터 수집 및 내부 입력 순서(USA_ETF_INPUT_KEYS)는 그대로 유지합니다.
- 요인점수, 가중치, 신호등 부호 규칙, 전체 시장 방향 판정 및 주문 동작은 변경하지 않습니다.

## 검증
- 6개 ETF 항목이 요청한 순서대로 출력되는지 회귀 테스트 추가
- 기존 점수 부호 기반 신호등 색상 테스트 유지

## 버전
- server.py: VERSION = "12.03.35"
- decision_engine.py: VERSION = "12.03.35"
- forecast_engine.py: VERSION = "12.03.35"
