# 12.07.10 — 타이밍 워크시트 기록 런타임 연결 수정

## 문제
- 12.07.09에서 확정 타이밍 알림의 워크시트 기록 함수를 추가했지만, `install_market_regime_runtime()`의 export 목록에 포함하지 않아 런타임에서 `NameError`가 발생했다.

## 수정
- `_market_regime_log_confirmed_timing_sheet`를 설치 함수의 반환 목록에 추가해 재바인딩된 알림 함수가 서버 네임스페이스에서 호출할 수 있도록 했다.
- 기본 타이밍 및 USA FAST TIMING 알림 경로는 그대로 발송 성공 후 기록한다.
- 타이밍 테스트 하네스에 설치 함수 export 검증을 추가했다.
- server.py, decision_engine.py, forecast_engine.py의 코드상 VERSION을 12.07.10으로 동기화했다.

## 동작 범위
- Telegram 전송 실패 시 시트에 기록하지 않는다.
- 확정 방향, BUY/SELL, 시장 구분, SOXL/KODEX 200 기준가격, SUMMARY 저장 형식은 12.07.09 동작을 유지한다.
- 시장 점수, 방향 계산, 주문 실행 및 주문 허가 조건은 변경하지 않는다.
