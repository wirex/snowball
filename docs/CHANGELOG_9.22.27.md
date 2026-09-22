# CHANGELOG 9.22.27

## 미사용 AI 파이프라인 헬퍼 추가 정리

- 실제 호출이 없는 `log_ai_final_trace()`
- 실제 호출이 없는 `build_ai_market_snapshot()`
- 실제 호출이 없는 `run_ai_decision_pipeline()`

위 3개 레거시 AI 파이프라인 함수를 제거했습니다.

`server.py`는 `9.22.27`로 올렸습니다.

장중 자동매매의 Quant/Supertrend 경로와 실제 사용하는 Telegram/주문/리스크 경로는 유지했습니다.