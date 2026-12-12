# CHANGELOG 9.22.35

## 레거시 AI Brain 상태 정리

### 변경
- 장중 자동매매에서 더 이상 생성/소비되지 않는 `AI_BRAIN_LAST_RESULT` 상태를 제거했습니다.
- 더 이상 읽히지 않는 `AI_BRAIN_BLOCKED_KEY` / `AI_BRAIN_BLOCKED_UNTIL` 상태를 제거했습니다.
- 사용되지 않는 `GEMINI_CALL_AI_BRAIN` 카운터를 제거했습니다.
- `AI_BRAIN_VERSION`의 단독 정의를 제거했습니다.
- 거래 저널의 AI Brain 파이프라인 참조를 제거하고, 현재 실제 사용되는 Quant/AI 최종 방향 및 장전 Gemini 정보만 기록하도록 정리했습니다.
- `_gemini_call_counter()`에서 폐기된 AI Brain 전용 카운터 분기를 제거했습니다.
- 관련 주석을 현재 구조에 맞게 수정했습니다.

### 유지
- 장전 Gemini 최종판단
- Telegram 수동 Gemini 분석
- 사후 AI Trade Review
- `AI_FINAL_DIRECTION` / `AI_TREND_DIRECTION` 표시 상태
- Quant/Supertrend 장중 자동매매

### 안전성
이번 변경은 현재 호출 경로에서 사용되지 않는 AI Brain 전용 상태/카운터 제거에 한정하며, 실제 주문 판단 로직은 변경하지 않았습니다.

### 커밋
- server.py: `1fb39ecddfcb94ed2f42918eb7369d6971ed1a87`
