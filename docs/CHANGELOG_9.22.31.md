# CHANGELOG 9.22.31

## 변경 내용

### 🧹 미사용 전역 변수/상수 정리
다음 항목은 `server.py` 전체에서 선언부 외 실제 참조가 없어 제거했습니다.

- `STATE_TTL_SEC`
- `LOG_FILE`
- `DB_PATH`
- `USA_RSI2_PAIR_DF`
- `USA_RSI2_PAIR_TS`
- `MARKET_CLOSE_LOCK`

### 중복 정의 정리
- `FORCE_TEST_MARKET`의 중복 전역 정의를 제거하고 단일 정의만 유지했습니다.

### 버전
- `server.py`: **9.22.31**

※ `LIVE_CONFIG`, KIS/주문 상태, Telegram/Sheets 상태, 장전 리포트 상태 등 실제 참조되는 전역 상태는 유지했습니다.
