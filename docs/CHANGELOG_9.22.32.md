# CHANGELOG 9.22.32

## 변경 내용

### 🧹 2차 dead-code 정리
전체 `server.py` 정적 사용 분석에서 선언/대입 후 실제로 사용되지 않는 변수들을 확인하여 제거했습니다.

제거:
- 전역 `trading_shutdown_flag`
- 전역 `spreadsheet`
- `master_quant_engine()` 내부의 미사용 `engine_type`
- KOR Supertrend 내부의 미사용 `in_cooldown`
- Equity 손실 처리 내부의 미사용 `baseline_session`
- K200 선물 조회 함수 내부의 미사용 `TR_ID`

### 유지한 항목
- 실제 매매/주문/잔고/상태저장/Telegram/Google Sheets에 사용되는 전역 상태
- `resolve_engine_type()` 자체는 다른 경로에서 사용될 가능성이 있어 유지
- Gemini/장전 기능은 실제 호출 경로를 추가 확인한 뒤 별도로 정리

### 버전
- `server.py`: **9.22.32**
