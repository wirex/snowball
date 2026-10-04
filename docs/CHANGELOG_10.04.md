# 10.04.04 — 3분봉 시장구조(HH/HL/LH/LL) 통합

## 주요 변경

### V자 전용 판단 제거
- 10.04.01~10.04.03에서 사용하던 Higher Low / Lower High V 전용 후보 로직을 MAJOR SWING CORE에서 제거했다.
- 별도 V 모양을 신호로 사용하지 않고, 동일한 3분 Major Swing pivot을 시장구조로 해석한다.

### 양방향 시장구조 판정
- **HH + HL**: BULLISH 추세 유지
- **LH + LL**: BEARISH 추세 유지
- BULLISH에서 새 **LH**가 나오면 BEARISH 후보로 대기하고, 최근 HL을 완료 3분봉 종가로 이탈하면 BEARISH 확정.
- BEARISH에서 새 **HL**이 나오면 BULLISH 후보로 대기하고, 최근 LH를 완료 3분봉 종가로 돌파하면 BULLISH 확정.
- BULLISH 중 **LL** 확정 또는 BEARISH 중 **HH** 확정은 구조가 이미 깨졌으므로 즉시 반대 방향으로 확정.
- 후보 상태에서는 현재 추세 방향의 신규진입을 잠시 보류한다.

### 유지되는 매매 정책
- 3분봉 Major Swing: KOR L4/R3, 0.80%, 7봉 / USA L3/R4, 0.60%, 8봉.
- KOR Entry Filter: BOS / EMA20·50 / RSI2 중 2개 이상.
- USA Entry Filter: EMA20·50 + EMA20 slope + RSI2 모두 확인.
- REENTRY_WAIT 유지.
- KOR 자동매매 09:05~15:20 KST.
- USA 자동매매는 정규장만 허용, 장마감 10분 전은 청산만 허용.

### 핵심 의미
- 이제 Snowball은 단순히 V 모양이 나왔는지를 보는 것이 아니라 **HH/HL/LH/LL이 계속 유지되는지, 또는 이전 구조 레벨이 깨지는지**로 추세 지속/종료를 판단한다.
- 따라서 `매수 → 매수 → 매수`처럼 상승 흐름이 이어질 때는 HH/HL 구조가 유지되는 동안 BULLISH를 유지하고, `매수 → 매수 → 매도` 구조가 실제 하단 레벨까지 깨지면 BEARISH로 전환한다.
- 반대 방향도 완전히 대칭으로 동작한다.

---
# 10.04.03 — Lower High V 대칭 반전 추가

## 주요 변경

### Lower High V 반전 감지
- 기존 Higher Low V와 대칭되는 Lower High V를 추가했다.
- BULLISH 추세에서 이전 Swing High보다 낮은 새 Swing High가 확정되면 반전 후보로 기록한다.
- 즉시 BEARISH로 전환하지 않고, 후보 고점 아래의 이전 Swing Low를 완료 3분봉 종가로 이탈해야 BEARISH를 확정한다.
- 후보 고점 대비 이전 Swing Low까지의 예상 하락폭 최소 기준:
  - KOR: 0.30% 이상
  - USA: 0.50% 이상
- 후보 상태에서 가격이 Lower High 고점을 다시 돌파하면 후보를 무효화한다.
- 후보 대기 중에는 기존 BULLISH 신규진입을 잠시 보류한다.

### 양방향 V자 시장구조
- BEARISH → Higher Low V → 이전 Swing High 돌파 → BULLISH
- BULLISH → Lower High V → 이전 Swing Low 이탈 → BEARISH
- 두 방향 모두 실제 반전 확정은 완료 3분봉 종가를 기준으로 한다.
- 실제 신규매수는 기존 KOR/USA Entry Filter를 통과해야 한다.

## 매매 의미
- 상승 중 매수 → 매수 흐름에서 고점이 낮아지는 구조가 나타나고 하단 지지가 깨지면 인버스 매수(BEARISH) 방향으로 전환할 수 있다.
- 반대로 하락 중 매도 → 매도 흐름에서 저점이 높아지고 상단 저항이 돌파되면 레버리지 매수(BULLISH) 방향으로 전환한다.

# 10.04.02 — MAJOR SWING 3M 전환

## 주요 변경

### 전체 MAJOR SWING 시간축을 5분봉 → 3분봉으로 전환
- KOR / USA 장중 MAJOR SWING 전체 판단을 완료 3분봉 기준으로 변경.
- 1분 원천 데이터를 3분 OHLC로 집계하고, 미완성 3분봉은 사용하지 않는다.
- 기존 구조는 유지한다.
  - KOR: L4 / R3, 최소폭 0.80%, 최소간격 7봉(21분)
  - USA: L3 / R4, 최소폭 0.60%, 최소간격 8봉(24분)
- Higher Low V도 별도 시간축이 아니라 동일한 3분 Major Swing 흐름에서 판정한다.
- Higher Low V의 후보 → 이전 Swing High 돌파 → BULLISH 확정 구조와 KOR 0.30% / USA 0.50% 최소 반등 기준은 그대로 유지한다.
- 최근 Swing history는 기존 10시간 범위를 유지하도록 3분봉 200개를 보관한다.

### 유지되는 매매 정책
- KOR Entry Filter: BOS / EMA20·50 / RSI2 중 2개 이상.
- USA Entry Filter: EMA20·50 + EMA20 slope + RSI2 모두 확인.
- REENTRY_WAIT 유지.
- KOR 자동매매 09:05~15:20 KST 유지.
- USA 자동매매는 정규장만 허용, 장마감 10분 전은 청산만 허용.
- 프리마켓 / 애프터 / CLOSED는 자동매매 금지, 수동매매 허용.

### 변수/표시명
- 엔진 표시값을 MAJOR_SWING_3M으로 변경.
- 내부 상태/트리거/설정 키도 MAJOR_SWING_3M_*로 통일.
- 기존 AI용 1M/5M/15M 보조 분석과 기존 방어 로직의 별도 5M 계산은 이번 변경 대상이 아니다. 이번 변경은 장중 MAJOR SWING CORE 전체에 한정한다.

## 10.04.01 Higher Low V와의 관계
- 10.04.01에서 추가된 Higher Low V 2단계 확정 로직은 유지한다.
- 10.04.02에서는 그 로직의 입력 시간축을 5분봉에서 3분봉으로 변경했다.

---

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