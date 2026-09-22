# CHANGELOG 9.22.25

## 미사용 레거시 함수 정리

### 제거한 함수
- `fetch_usa_ask_price`
- `check_trendline_and_break`
- `detect_market_type`
- `calculate_kama_adx`
- `calculate_usa_rsi2_signal`
- `notify_switch`
- `_post_close_reassess_and_entry`
- `fetch_daily_closes_yahoo`
- `bias_from_daily_closes`
- `ret_nd`
- `get_gemini_call_count_text`
- `ai_risk_gate`
- `position_aligned_with_trend`
- `position_on_correct_st_side`

### 정리 원칙
- 현재 `server.py`에서 함수 정의 외 실제 호출이 확인되지 않은 함수만 1차 제거했습니다.
- 장중 실제 매매에 사용되는 Quant/Supertrend 및 계좌/주문/Telegram/장전 리포트 경로는 유지했습니다.
- `/ai` 수동 분석 및 장전 Gemini 경로는 이번 단계에서 유지했습니다. 즉, 실제 사용 여부를 추가 검증하지 않고 삭제하지 않았습니다.
- 다음 정리에서는 미사용 `LIVE_CONFIG` 설정값과 import까지 호출 관계를 기준으로 별도 점검할 수 있습니다.

### 기준
- 이전 버전: 9.22.24
- 현재 버전: 9.22.25
- 이전 코드 정리 커밋: `ba18eed15020bde610181c008e81ed74f00aef6a`