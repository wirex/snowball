# CHANGELOG 9.26.14

## 핵심 수정

### 1. EARLY REVERSAL의 방향 강제전환 제거
- EARLY_BULLISH / EARLY_BEARISH는 선행 후보·진단으로만 사용.
- EARLY 결과가 `new_signal`을 직접 덮어쓰지 않도록 수정.
- 실제 BULLISH/BEARISH 전환은 기존 Supertrend + 완료봉 확인 로직을 그대로 통과한다.
- 동일한 EARLY 후보가 반복 호출될 때 매번 SIGNAL/주문판단이 반복되는 문제를 방지한다.

### 2. AUTO-SR 최종 S/R 정합성 검증
- 최종 support는 현재가보다 낮아야 하고 resistance는 현재가보다 높아야 한다.
- support >= current 또는 resistance <= current인 후보는 무효화한다.
- support >= resistance이면 양쪽 레벨을 무효화한다.
- 잘못된 S/R을 서로 swap하지 않는다.
- 무효화 시 관련 score/touches/break/rebound/reject 상태도 함께 초기화한다.

### 3. Google Sheets 동기화 주기 완화
- 메인 루프 설정 동기화: 10초 → 60초.
- 429 quota 보호 cooldown: 65초 → 90초.
- Telegram의 명시적 /sync는 기존대로 즉시 실행 가능.
- 2026-09-20 로그에서 확인된 Sheets API 429 반복을 줄이기 위한 운영 안정화다.

### 4. 버전/로그 명확화
- VERSION = 9.26.14
- 소스 상단의 오래된 9.26.10 표기를 9.26.14로 정리.

## 이번 버전에서 유지하는 것
- USA 완료봉[-2] 기준
- USA PREMARKET 3 / REGULAR 2 완료봉 확인
- KOR 완료봉 2회 확인
- USA/KOR 실제 Swing Point HH/HL/LH/LL
- 횡보 필터 및 상승추세 보호
- 정규장 RVOL 게이트
- KOR Timing/Vertex 확인은 정보성 경로
- 자동매매의 정규장 세션 제한

## 로그에서 확인된 과거 문제
- 9/22: `usa_after`, `candle_exit_cooldown` NameError가 반복 발생한 구버전 로그가 존재했으나, 현재 main 소스에서는 관련 경로가 정리되어 있다.
- 9/25: Vertex AI 403은 AI 수동분석 경로의 권한 문제이며 Quant 방향 결정과 분리되어 있다.
