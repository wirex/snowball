# CHANGELOG 9.22.34

## USA 시장시간 판정 로직 통합

### 변경
- USA 세션 시간의 단일 기준을 `get_usa_session()`으로 통합했습니다.
- `is_usa_regular_hours()`와 `is_usa_premarket_hours()`는 기존 호출 호환성을 유지하면서 `get_usa_session()` 결과를 사용하도록 변경했습니다.
- `resolve_session_mode()`가 USA 프리마켓/정규장 판정을 직접 `get_usa_session()`으로 처리하도록 정리했습니다.
- `check_market_time()`의 USA 시간대별 분기에서 중복된 04:00~09:30 / 09:30~16:00 판정을 제거했습니다.
- 미국 정규장 15:45~16:00 마감 청산 구간과 프리마켓 자동주문 대기 동작은 기존과 동일하게 유지했습니다.
- 파일 상단 버전 표기도 9.22.34로 동기화했습니다.

### 안전성
- 주문 조건, Supertrend/Quant 판정, 손절 조건 자체는 변경하지 않았습니다.
- 이번 변경은 시장 세션 판정의 중복 제거와 단일 기준화에 한정합니다.

### 커밋
- server.py: `1f5e5ecf398ddd8b58272c6baf45979731288cb5`
