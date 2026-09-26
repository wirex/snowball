# SnowBall 보조 필터 정리 — 9.26.10

## 1. KOR 실제 신호 판단

KOR의 주 방향 엔진은 **Supertrend**입니다.

| 구분 | 필터 | 실제 역할 | 적용 |
|---|---|---|---|
| ① | Supertrend | 기본 방향 결정 | KOR |
| ② | 횡보/휩소 필터 | 좁은 박스·저효율 구간에서 방향 전환 보류 | KOR |
| ③ | BULLISH 추세 보호 | 약한 ST 하락전환으로 즉시 BEARISH 전환하는 것 방지 | KOR |
| ④ | EARLY_BEARISH | 명확한 단기 급락을 Supertrend보다 먼저 감지 | KOR |
| ⑤ | AUTO-SR | 바로 앞 지지/저항에서 약한 전환을 한 봉 더 기다림 | KOR |
| ⑥ | 완료봉 확인 | 서로 다른 완료 1분봉에서 방향 유지 확인 | KOR 2봉 |
| ⑦ | RSI2 | 과매수/과매도 상태를 표시하는 진단용 보조지표 | KOR, 방향 차단 없음 |

### KOR에서 의도적으로 제외한 USA 필터

- USA 시장구조 HH/HL/LH/LL → KOR에는 아직 적용하지 않음
- USA BEARISH→BULLISH 최근고점 회복 필터 → 적용하지 않음
- USA 마감 전 20분 필터 → 적용하지 않음
- USA 정규장 RVOL 거래량 게이트 → 적용하지 않음

KOR은 필터를 계속 추가하기보다 **Supertrend + 최소한의 휩소 보호 + 완료봉 확인** 구조를 유지한다.

## 2. KOR 횡보/휩소 필터

USA에서 사용하던 동일한 계산 원리를 KOR에도 적용한다.

- 최근 15개 완료봉의 가격 범위
- 순방향 이동폭
- 이동 효율(Efficiency Ratio)
- Supertrend 기울기

모두 좁은 범위에 들어오면 횡보로 보고 방향 전환을 잠시 보류한다.

기준값:
- Range ≤ 1.50%
- Net Move ≤ 0.60%
- Efficiency ≤ 0.35
- Supertrend slope ≤ 0.20%

## 3. KOR BULLISH 추세 보호

BULLISH 상태에서 Supertrend가 잠깐 BEARISH로 바뀌었다고 바로 뒤집지 않는다.

다음과 같은 실제 하락 구조가 확인되면 보호를 해제한다.

- 5분 하락폭이 충분히 큼
- MA20 하향 이탈
- 최근 고점 대비 충분한 하락 + MA20 이탈 + 1분 추가하락

그 외의 약한 눌림은 기존 BULLISH 방향을 유지한다.

EARLY_BEARISH가 별도의 급락 조건을 통과한 경우에는 이 보호보다 우선한다.

## 4. KOR EARLY_BEARISH / AUTO-SR

기존 기능을 유지한다.

- EARLY_BEARISH: Supertrend보다 빠른 단기 하락 감지
- AUTO-SR: 저항선 앞 BULLISH 전환 또는 지지선 위 BEARISH 전환을 일시 보류
- EARLY_BEARISH 확인은 기존 설정값(현재 3개 완료봉)을 유지

## 5. KOR Timing / Divergence는 정보용

다음은 실제 자동주문을 차단하는 방향 필터가 아니다.

- K200 선물
- 반도체 TOP10
- SOXX
- Vertex
- K200 선물 ↔ KODEX 괴리

이 데이터는 Telegram/모니터링/확인 정보로 유지한다.

## 6. 핵심 흐름

**Supertrend → 횡보 필터 → BULLISH 추세 보호 → EARLY_BEARISH/AUTO-SR → 완료봉 2회 확인 → 방향 확정 → 주문**

RSI2는 진단용이며 방향을 뒤집지 않는다.

## 7. 안전장치

아래 주문/계좌 보호 로직은 시장 방향 필터와 별개로 유지한다.

- Hard Stop / Soft Stop
- 일일 Equity 손실 제한
- 연속 손실 제한
- Stop-loss cooldown
- Trend Exit
- 반대색 완료봉 Exit
- 체결 확인
- 중복 주문 방지
- 계좌/주문 가능금액 확인
