# SnowBall 12.10.22 — SOXL Vertex runtime export fix

## 문제
- SOXX에서 SOXL로 Vertex Detection V1을 전환한 뒤 `install_market_regime_runtime()`의 반환 설정에 이전 상수명 `USA_VERTEX_SOXX_MAX_BAR_AGE_SEC`가 남아 시작 시 `NameError`가 발생했습니다.

## 수정
- 런타임 설치 설정을 `USA_VERTEX_SOXL_MAX_BAR_AGE_SEC`로 통일했습니다.
- SOXL 설정 export 회귀 테스트를 추가했습니다.
- 매매 방향·진입/청산 조건은 변경하지 않았습니다.

## 버전
- `server.py`, `decision_engine.py`, `forecast_engine.py`: `12.10.22`
