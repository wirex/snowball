# 11.25.13 — SOXL LOOP 설정값 로그 명확화

## 변경 사항
- SOXL_LOOP 스레드 시작 로그에 첫 Google Sheets SETTING 동기화 여부를 표시한다.
- 첫 동기화 전에는 ENABLED/PAPER_MODE를 코드 기본값과 함께 표시하고, 아직 시트값 확인 전임을 명확하게 알린다.
- SETTING 동기화가 성공하면 시트 레이아웃(VERTICAL/HORIZONTAL)과 12개 SOXL_LOOP 설정의 실제 적용값을 기록한다.
- 각 설정값마다 `SETTING`, `SETTING 미설정·기존값 유지`, `SETTING 값 해석 실패·기존값 유지` 중 어느 상태인지 표시한다.
- 설정값, 출처 또는 시트 레이아웃이 바뀐 경우에만 다시 기록하여 60초 동기화 때 로그가 반복되는 것을 방지한다.

## 안전성
- 매매 조건, 진입/청산 규칙, 주문 로직은 변경하지 않았다.
- 기존 기본값은 유지한다: `SOXL_LOOP_ENABLED=FALSE`, `SOXL_LOOP_PAPER_MODE=TRUE`.
- 이 변경은 설정 적용 여부를 진단하기 위한 로그 추가다.

## 검증 범위
- 원격 `server.py` 원문을 가져와 변경 위치와 VERSION 상수를 확인했다.
- Google Sheets 성공 동기화 후 로그와 스레드 시작 대기 로그에 대한 통합 테스트 검증 항목을 추가했다.
- 이 세션에서는 실제 KIS 주문 및 운영 계좌 연동 테스트를 수행하지 않았다.

## 버전
- `server.py`: `VERSION = "11.25.13"`
