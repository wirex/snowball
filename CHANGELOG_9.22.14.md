# CHANGELOG 9.22.14

## Google Sheets TRADING 컬럼 정리

- 기존 B열 AI_FINAL_DIRECTION 기록을 제거했습니다.
- 기존 E열 AI DECISION 기록을 제거했습니다.
- AI_SHEET_ACTION 상태값과 E열 표시용 코드도 제거했습니다.
- AI_FINAL_DIRECTION은 내부 호환/상태용으로만 유지하며 Google Sheets에는 기록하지 않습니다.
- Google Sheets에서 B/E 컬럼을 삭제한 구조에 맞춰 나머지 컬럼을 2칸 왼쪽으로 조정했습니다.
- 변경 후 TRADING 주요 구조:
  - A: 시간
  - B: TREND_DIRECTION
  - C: MARKET_TYPE
  - F: HARD_STOP_PERCENT
  - G: MIN_TREND_PERCENT
  - H: MIN_TREND_PERCENT_USA
  - I: MAX_DAILY_TRADES
  - J: MAX_CONSECUTIVE_LOSS
  - K: STOP_LOSS_COOLDOWN_SEC
  - L: MAX_DAILY_LOSS_PERCENT
  - M: DECISION
  - N: SUMMARY

## 버전
- server.py: 9.22.14
- Commit: 56d1d1037ecd88b89c502c2e82a276cb98b93ece
