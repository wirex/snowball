# 10.04.01 — MAJOR SWING 5M Higher Low V 추가

## 주요 변경

### Higher Low V 반전 감지
- 기존 **MAJOR_SWING_5M**에 새로운 상승 전환 조건을 추가.
- 기존 방향이 **BEARISH**인 상태에서 새 **Swing Low(V형 저점)**가 확정되고, 직전 Swing Low보다 **높은 가격**에 형성되면 **BULLISH** 전환 후보로 인정.
- V의 오른쪽 확인봉(`R`)이 모두 완성된 뒤에만 확정하므로 미래 데이터를 미리 사용하지 않음.
- 기존 Major Swing의 **최소 폭 / 최소 간격 / pivot 조건은 그대로 적용**.
- KOR/USA 모두 적용.

### 매매 연결
- Higher Low V가 감지되면 `HIGHER_LOW_V` 트리거로 기록.
- 신규 매수는 기존 시장별 Entry Filter를 그대로 통과해야 실행.
  - KOR: BOS / EMA20·50 / RSI2 중 2개 이상
  - USA: EMA20·50 + EMA20 slope + RSI2 모두 확인
- 기존 포지션 청산 및 REENTRY_WAIT 정책은 그대로 유지.

## 의도

하락 추세가 계속되는 상황에서도 저점이 계속 낮아지는 대신,
오른쪽에서 **더 높은 V형 저점(Higher Low)**이 만들어지면
하락 추세의 힘이 약해지고 상승 전환 가능성이 커진 것으로 판단한다.
