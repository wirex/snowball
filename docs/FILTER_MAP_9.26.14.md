# FILTER MAP 9.26.14

## 방향 결정

### USA
1. Supertrend — 주 방향 엔진
2. 실제 Swing Point 시장구조 — HH/HL/LH/LL 보조
3. 횡보/휩소 필터
4. BULLISH 상승추세 보호
5. BEARISH→BULLISH 최근 고점 회복 필터
6. 마감 전 필터
7. 완료봉 확인 — PREMARKET 3 / REGULAR 2
8. 정규장 BULLISH 신규진입 RVOL 게이트

**EARLY REVERSAL**
- 선행 후보/진단 전용.
- Supertrend 완료봉 확인을 우회하지 않는다.
- 후보 자체가 최종 방향이나 주문을 강제하지 않는다.

### KOR
1. Supertrend — 주 방향 엔진
2. 실제 Swing Point 시장구조 — HH/HL/LH/LL 보조
3. 횡보 필터
4. BULLISH 상승추세 보호
5. EARLY_BEARISH
6. AUTO-SR
7. 완료봉 2회 확인

**KOR Timing / Vertex**
- K200 선물 + 반도체 + SOXX + Vertex를 이용한 시점 확인/알림.
- 자동주문 방향을 직접 변경하지 않는다.

## AUTO-SR 불변조건
- support < current price < resistance
- support >= resistance이면 유효 S/R 없음
- 잘못된 레벨을 swap하지 않고 무효화

## 운영 안정화
- Google Sheets 설정 자동 동기화 60초
- Sheets 429 보호 90초
- Telegram /sync는 수동 즉시 동기화
