# Snowball CHANGELOG 9.26.9

## 보조 필터 구조 정리

이번 버전은 새로운 매매 필터를 추가하지 않고, 현재 구현된 보조 필터와 안전장치의 역할을 명확히 분리했다.

### USA 보조 필터

- 완료봉 확인: PREMARKET 3회 / REGULAR 2회
- 실제 Swing Point 시장구조: HH/HL/LH/LL
- 횡보/휩소 필터
- BULLISH 추세 보호
- BEARISH → BULLISH 복귀 보호
- 정규장 마감 전 필터
- 정규장 BULLISH 신규진입 거래량 게이트
- RSI2 보조 확인

### USA 시장구조

- HH + HL → 상승구조
- LH + LL → 하락구조
- HH + LL → 확장형 충돌, 방향 확정 대기
- LH + HL → 혼조, 방향 확정 대기
- LL 단독으로 BULLISH → BEARISH 전환하지 않음
- EMA5/EMA13 및 시장구조 점수 임계값은 사용하지 않음

### KOR 전용

- RSI2
- EARLY_BEARISH
- AUTO-SR
- KOR timing 확인 로직

### 안전장치

시장 방향 보조 필터와 별도로 다음 주문/계좌 보호 로직을 유지한다.

- Hard/Soft Stop
- 일일 Equity 손실 제한
- 연속 손실 제한
- Stop-loss cooldown
- Trend Exit
- 반대색 완료봉 Exit
- 체결 확인 및 중복 주문 방지

### 원칙

필터를 추가해 복잡도를 높이지 않는다. 실제 신호 지연이나 휩소가 발생하면 로그에서 어떤 필터가 차단했는지 먼저 확인한 후 개별적으로 조정한다.

## Version

9.26.9
