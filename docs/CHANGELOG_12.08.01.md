# 12.08.01 — USA Gemini 시간별 분석 시작 시각 변경

## 변경
- USA Adaptive Weight Gemini 분석의 시작 시각을 KST 21:00에서 19:00으로 2시간 앞당겼다.
- 시간별 분석은 기존 10회 간격을 유지하며, KST 19:00, 20:00, 21:00, 22:00, 23:00, 00:00, 01:00, 02:00, 03:00, 04:00에 실행한다.
- 슬롯 인덱스와 뉴욕 거래일 기준 run key 매핑을 새 시간대에 맞게 조정했다.
- 기존 미국 주말 및 USA_HOLIDAYS 휴장일 제외 로직은 그대로 유지한다.
- Gemini 호출 전 Shadow 증거 기준 확인, 데이터 부족 시 baseline warm-up 저장, Gemini 후보 검증 및 Shadow Mode 전용 동작은 변경하지 않는다.

## 영향 범위
- 운영 Decision Engine 점수, 실시간 방향 알림, 주문, 위험관리에는 영향이 없다.
- 자동매매나 Gemini 실호출 조건은 바꾸지 않고, 시간대만 변경한다.

## 테스트
- tests/test_adaptive_weight_runtime.py의 10개 슬롯 매핑, 경계 시간, 저장 슬롯 검증을 19:00~익일 04:00 기준으로 갱신했다.
- 로컬 테스트 및 GitHub Actions 결과는 실행 후 별도 확인한다.

## 코드 버전
- server.py: VERSION = "12.08.01"
- decision_engine.py: VERSION = "12.08.01"
- forecast_engine.py: VERSION = "12.08.01"
- adaptive_weight_runtime.py: VERSION = "12.08.01"
