# 12.08.02 — USA Flash Crash 경고와 공식 방향 판단 분리

## 변경
- USA Flash Crash 확정 신호는 별도 위험 경고로만 발송한다.
- Flash Crash 신호 자체로 SOXL/SOXS 방향전환, 보유 ETF 강제청산, 반대 ETF 매수를 실행하지 않는다.
- Flash Crash 경고는 Decision Engine의 공식 방향, 마지막 방향, 2회 확인 후보 카운터 및 pending flip 상태를 초기화하거나 덮어쓰지 않는다.
- 급변 경고 활성 중에는 신규 매수를 차단하고, 회복 확인 후 3분간 추가 대기한다.
- 최초 진입·방향 반전 주문과 재시작 후 방향 알림은 서로 다른 완료 데이터 표본 2개에서 같은 공식 방향이 연속 확인된 경우에만 진행한다.
- KOR Flash Crash 보호 동작은 변경하지 않는다.

## 테스트
- USA DOWN/UP 급변 신호가 경고만 발송하고 포지션 청산·반대 ETF 매수를 실행하지 않는지 확인한다.
- Flash 경고 중 공식 방향 후보·카운터·pending flip 상태가 유지되는지 확인한다.
- 회복 시 Flash 매수 차단 상태만 해제하고 기존 포지션과 공식 방향 상태는 유지하는지 확인한다.
- KOR/USA 재시작 방향 알림이 각 시장별 2개 완료 표본 확인 후에만 발송되는지 확인한다.
- GitHub Actions 필수 검증 결과는 PR에서 확인한다.

## 코드 버전
- server.py: VERSION = "12.08.02"
- decision_engine.py: VERSION = "12.08.02"
- forecast_engine.py: VERSION = "12.08.02"
- adaptive_weight_runtime.py: VERSION = "12.08.02"
