# CHANGELOG 9.22.36

## Stale AI Entry Configuration Cleanup

### 변경
- 더 이상 코드에서 읽거나 쓰지 않는 구형 AI Entry 설정 7개 제거
  - `AI_ENTRY_RSI_HIGH_KOR`
  - `AI_ENTRY_RSI_LOW_KOR`
  - `AI_ENTRY_ST_GAP_MIN_PCT_USA`
  - `AI_ENTRY_ST_GAP_MIN_PCT_KOR`
  - `AI_ENTRY_RSI_HIGH_USA`
  - `AI_ENTRY_RSI_LOW_USA`
  - `AI_ENTRY_EXTERNAL_MIN_AGREE`
- 과거 AI Brain이 장중 매매를 결정하던 것으로 남아 있던 오래된 주석 블록 제거
- 현재 구조를 명확히 하는 주석으로 정리:
  - 장중 자동매매: Quant/Supertrend
  - Gemini: 장전·수동·사후복기

### 안전성 확인
- Google Sheet 설정은 `sync_sheet_settings()`의 명시적 키 매핑 방식이므로, 이번 제거 대상은 동적 Sheet 설정으로 공급되는 항목이 아님.
- 실제 코드에서 제거 대상 키의 참조가 남아 있지 않음을 확인.
- 기존 활성 Gemini 카운터와 `AI_FINAL_DIRECTION`, `AI_TREND_DIRECTION` 등 현재 사용 중인 상태값은 유지.

### 버전
- `server.py`: **9.22.36**
