# CHANGELOG 9.20.6 — API RATE-LIMIT PROTECTION

## 목적
9.20.5에서 확인된 Google Sheets 429 및 KIS AccessToken 재호출 폭주를 방지한다.

## 적용 내용

### 1. Google Sheets 429 보호
- Sheets READ/WRITE에서 429 또는 Quota exceeded 감지
- 65초간 Sheets 요청을 일시 차단하는 Circuit Breaker 추가
- SETTING 동기화 실패 시 마지막으로 정상 반영된 LIVE_CONFIG를 유지
- TRADING 로그 저장 실패 시에도 메인 매매 루프가 Sheets 오류 때문에 반복 폭주하지 않도록 보호
- 보호시간 종료 후 정상 요청 재개

### 2. KIS AccessToken 발급 보호
- AccessToken 발급에 전용 Lock 추가
- 토큰 발급 실패 시 60초 cooldown
- 여러 스레드가 동시에 토큰 발급을 요청하는 것을 방지
- 기존 유효 토큰이 있으면 계속 재사용
- 403/기타 발급 실패를 즉시 반복 호출하지 않도록 보호

### 3. 기존 매매 로직 유지
- KOR/USA Supertrend
- AI BRAIN / Gemini
- 실제 체결 기반 Trade Journal
- AI Trade Review
- 분할매수
- 손절/리스크 제어
- 수동 /buy /sell /sw
등의 판단 로직은 변경하지 않는다.

## 버전
9.20.6
