# CHANGELOG 9.22.39

## Unused Global State Cleanup

### 제거
- `LAST_SHEET_LOAD_TIME`
  - 전역 초기화와 `sync_sheet_settings()`의 `global` 선언만 존재했고 실제 값 기록/참조가 없었습니다.
  - 따라서 Google Sheet 동기화 동작에는 영향을 주지 않는 완전 미사용 상태값으로 판단해 제거했습니다.

### 검증
- `MAX_BUFFER_LEN`은 USA 가격 버퍼 실제 trimming 로직에서 사용되므로 유지.
- KIS 요청 제한/락, 뉴스 상태, 장전 알림 상태 등 실제 런타임 상태는 유지.
- 버전: **9.22.39**
