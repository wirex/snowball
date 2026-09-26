# Snowball CHANGELOG 9.26.6

## HH↑ + LL↓ 확장형 시장구조 보류 필터

### 변경 내용
- MARKET STRUCTURE에서 최신 Swing High가 계속 높아지는 HH와 최신 Swing Low가 계속 낮아지는 LL이 동시에 나타나는 경우를 `EXPANDING CONFLICT`로 인식.
- 이 구간에서는 LH/LL 매도 보조 필터를 즉시 작동시키지 않고 다음 Swing Point가 방향을 확정할 때까지 대기.
- 기존 시장구조 BEARISH 점수 필터도 이 확장형 충돌 구간에서는 BULLISH 상태를 성급하게 BEARISH 후보로 바꾸지 않도록 보류.
- 다음 구조가 HH+HL 쪽으로 진행되면 상승구조 유지, LH+LL 쪽으로 진행되면 하락구조로 전환할 수 있도록 기존 Swing Point 비교를 유지.
- Supertrend 및 기존 완료봉 확인 절차는 변경하지 않음.

### 의도한 동작
- HH↑ + LL↓ → ⏸️ 방향 확정 대기
- 이후 HH↑ + HL↑ → 상승구조 유지
- 이후 LH↓ + LL↓ → 하락구조/매도 후보

## 버전
- Version: 9.26.6
