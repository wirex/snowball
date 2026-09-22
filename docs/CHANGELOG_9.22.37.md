# CHANGELOG 9.22.37

## Legacy Trend Threshold Cleanup

### 제거
실제 매매 로직에서 읽지 않고 SETTING 동기화/표시만 남아 있던 구형 추세 임계값 5개를 제거했습니다.

- `MIN_TREND_PERCENT`
- `MIN_TREND_PERCENT_USA`
- `SWITCH_UP_PERCENT`
- `RAPID_RISE_PERCENT`
- `RAPID_DROP_PERCENT`

### 함께 정리
- Google Sheet `SETTING` 동기화 코드에서 위 5개 항목 제거
- TRADING 상태표시에서 더 이상 사용하지 않는 MIN_TREND_PERCENT 출력 제거
- 구형 Rapid/MinTrend 관련 코드 블록 제거

### 확인
- 현재 Supertrend 전환 판단에 실제 사용되는 `SUPER_TREND_*` 설정은 유지했습니다.
- 손절, Equity Shutdown, 주문 체결 검증, RSI2, Auto S/R 등 실제 사용 중인 설정은 변경하지 않았습니다.
- 삭제 대상 5개 키의 코드 참조가 남지 않도록 검증했습니다.

### 버전
- `server.py`: **9.22.37**
