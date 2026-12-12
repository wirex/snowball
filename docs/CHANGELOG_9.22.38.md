# CHANGELOG 9.22.38

## Stale AI State Cleanup

### 제거
실제 코드에서 값을 기록하지만 이후 읽지 않는 구형 상태값 2개를 제거했습니다.

- `AI_ORIGINAL_DIRECTION`
- `PREMARKET_DECISION_TS`

### 확인
- `AI_FINAL_DIRECTION` / `AI_TREND_DIRECTION`은 현재 상태 표시 및 호환 경로에서 사용되므로 유지.
- `TRADE_INTENT_TRACE`는 실제 주문 의도 추적 로그를 제어하므로 유지.
- `GEMINI_CALL_PREMARKET` / `GEMINI_CALL_POST_REVIEW`는 실제 Gemini 호출 카운터에서 사용되므로 유지.
- 이번 변경은 Google Sheet 동기화 설정에는 영향을 주지 않습니다.

### 버전
- `server.py`: **9.22.38**
