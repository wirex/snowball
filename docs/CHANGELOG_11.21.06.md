# CHANGELOG 11.21.06 — Emergency Hard Stop Only

## 목적
SOXL/SOXS 단일 방향 운용에서 작은 역방향 가격 흔들림만으로 포지션을 청산하던 고정 비율 보조 손절을 제거하고, 비상 상황용 Hard Stop만 유지한다.

## 변경 사항
- `stop_loss_thread()`는 이제 고정 비율 Hard Stop만 감시한다.
- 소프트 손절 임계값에 도달해도 별도 청산하지 않는다.
- 소프트 손절 유예 타이머와 그에 종속된 SOXL 가격 방향 비교 함수를 제거했다.
- USA Hard Stop은 기존처럼 신선한 실시간 가격을 주문 직전에 재확인한 뒤 매도한다.
- Hard Stop 전량 체결이 확인된 경우에만 `STOP_LOSS_COOLDOWN_SEC`를 적용한다.
- 기존 `/range` 범위 청산, EMA20 방향 전환, BOS exit-only, 장 마감 청산, 일일 Equity 손실 한도는 유지한다.

## Google Sheets 설정 변경

다음 세 열은 더 이상 읽지 않으므로 SETTING 탭에서 제거할 수 있다.

- `SOFT_STOP_PERCENT`
- `SOFT_STOP_PERCENT_USA`
- `SOFT_STOP_HOLD_SEC`

다음 설정은 유지한다.

- `HARD_STOP_PERCENT` — KOR 비상 Hard Stop (기본값 0.40%)
- `HARD_STOP_PERCENT_USA` — USA 비상 Hard Stop (기본값 1.00%)
- `STOP_LOSS_COOLDOWN_SEC` — Hard Stop 전량 체결 후 동일 종목 재매수 대기
- `MAX_DAILY_LOSS_PERCENT` — 계좌 Equity 기준 당일 신규진입 제한

## 검증 범위
- 소스 버전과 헤더를 `11.21.06`으로 갱신.
- 소프트 손절 설정 키, 판정 분기, 유예 타이머 및 전용 추세 비교 함수가 서버 코드에서 제거됐는지 확인.
- Hard Stop, 전량체결 후 쿨다운, `/range` 청산 경로 유지 확인.
- 회귀 테스트에 Hard Stop 유지 및 Soft Stop 제거 검증을 추가하고 관련 버전 기대값을 갱신.
