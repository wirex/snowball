# 10.06.03

## 변경
- USA 3분 Major Swing 초기 상태에서 HH+HL/LH+LL 두 구조가 모두 완성될 때까지 무조건 NEUTRAL로 기다리던 문제를 보완.
- 최근 확정 Major Swing 한 쌍(L→H 또는 H→L)의 충분한 swing amplitude와 현재 완료봉의 breakout, EMA20 slope가 같은 방향으로 확인되면 초기 BULLISH/BEARISH를 시동한다.
- 초기 시동 이후의 방향 전환은 기존 HH/HL/LH/LL Major Swing 구조 로직이 계속 담당한다.
- 10.06.02의 USA 180개 1분봉 버퍼와 BUY SIGNAL Telegram 전송 복구는 유지한다.
- KOR 로직은 변경하지 않는다.
