# 10.06.02

## 변경
- USA 1분봉 가격 버퍼 최소 길이를 180개(약 3시간)로 확대.
- `LIVE_CONFIG["MAX_BUFFER_LEN"]`가 180보다 작아도 USA에서는 최소 180을 유지하도록 보정.
- 확정 `BUY SIGNAL`을 내부 로그/Google Sheet뿐 아니라 Telegram에도 전송하도록 복구.
- BUY SIGNAL은 실제 주문/체결과 분리된 "판단 신호"임을 메시지에 명시.
- KOR 매매 로직, Major Swing 구조, Entry Filter, 자동매매 시간 정책은 변경하지 않음.
