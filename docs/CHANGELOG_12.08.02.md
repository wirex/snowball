# SnowBall 12.08.02 — USA FLASH 감지와 공식 방향·주문 경로 분리

## 변경 내용
- USA SOXX/QQQ 1분봉 FLASH 급변 감지는 확인된 급등·급락에 대한 경고 전용으로 변경했다.
- FLASH 경고는 공식 Decision Engine의 BULLISH/BEARISH/NEUTRAL 결과를 덮어쓰지 않는다.
- FLASH 이벤트가 Decision Engine의 서로 다른 완료 표본 2회 확인 상태, pending flip 상태를 초기화하지 않는다.
- FLASH 감지 함수에서 SOXL/SOXS 매도·반대 ETF 매수 전환 함수를 호출하지 않는다.
- 경고 상태는 기존 회복 조건에서 해제하되, 경고 해제는 보유 포지션이나 공식 방향을 변경하지 않는다.
- KOR의 기존 급변 감시·전환 로직은 변경하지 않는다.
- 공식 USA 방향과 자동 주문은 기존 Decision Engine 확정 방향 및 AUTO·세션·시간·잔고·주문·위험 조건을 그대로 따른다.

## 회귀 테스트
- DOWN/UP FLASH 이벤트 모두 경고만 발송하는지 확인한다.
- SOXL/SOXS 보유 방향과 무관하게 FLASH만으로 매도·반대 ETF 매수가 실행되지 않는지 확인한다.
- MAIN 방향, 2회 확인 후보 및 pending flip 상태가 FLASH 이벤트 전후로 유지되는지 확인한다.
- 동일 FLASH 상태의 반복 알림이 중복 발송되지 않는지 확인한다.
- 회복 시 경고 latch만 해제되고 Decision Engine 확인 상태는 유지되는지 확인한다.

## 코드 버전
- server.py: VERSION = "12.08.02"
- decision_engine.py: VERSION = "12.08.02"
- forecast_engine.py: VERSION = "12.08.02"
- adaptive_weight_runtime.py: VERSION = "12.08.02"

## 검증 상태
- 회귀 테스트를 추가했다. GitHub Actions 결과는 PR에서 별도로 확인한다.
