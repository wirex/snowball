# 10.04.01 — MAJOR SWING 5M Higher Low V 보강

## 주요 변경

### Higher Low V 반전 감지
- 기존 **MAJOR_SWING_5M**에 하락 추세 약화/상승 전환을 더 일찍 포착하기 위한 **Higher Low V** 조건을 추가.
- 기존 방향이 **BEARISH**인 상태에서 새 **Swing Low(V형 저점)**가 직전 Swing Low보다 높은 가격에 형성되면 **반전 후보**로 기록.
- Higher Low V가 발생했다고 즉시 BULLISH로 전환하지 않는다.

### 2단계 상승 전환 확인
1. **Higher Low V 확정**
   - V의 오른쪽 확인봉(R)이 모두 완성된 pivot만 사용.
   - KOR/USA 기존 Major Swing의 최소 폭·최소 간격 조건을 그대로 적용.
2. **반등 고점 돌파**
   - Higher Low V 이후 가격이 직전 Swing High를 **완료 5분봉 종가 기준으로 돌파**해야 BULLISH 확정.
   - V 저점에서 직전 Swing High까지 필요한 최소 반등폭:
     - KOR: **0.30% 이상**
     - USA: **0.50% 이상**

### 후보 무효화
- Higher Low V 후보 이후 가격이 해당 V 저점을 다시 하회하면 후보를 무효화.
- 후보 대기 중에는 기존 BEARISH 신규진입을 추가로 발생시키지 않고 대기.

### 매매 연결
- `HIGHER_LOW_V`: 반전 후보.
- `HIGHER_LOW_BREAKOUT`: Higher Low V + 직전 Swing High 돌파로 BULLISH 확정.
- 실제 신규 매수는 기존 시장별 Entry Filter를 최종 통과해야 실행.
  - KOR: BOS / EMA20·50 / RSI2 중 2개 이상
  - USA: EMA20·50 + EMA20 slope + RSI2 모두 확인
- 기존 포지션 청산 및 REENTRY_WAIT 정책은 그대로 유지.

## 의도

하락 추세에서 저점이 계속 낮아지는 **Lower Low** 흐름이 멈추고
더 높은 저점(**Higher Low**)이 만들어지는 순간을 먼저 포착하되,
단순 반등에 속지 않도록 **직전 Swing High 돌파까지 확인한 뒤 상승 전환을 확정**한다.