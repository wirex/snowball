# CHANGELOG 9.20.5 — AI TRADE REVIEW TRACE

## 목적
9.20.4의 장마감 AI 복기 계층이 실제 AI BRAIN 입력과 최종 판단까지 연결되는지를 운영 로그에서 확인할 수 있도록 추적 계층을 추가한다.

## 적용 내용

### 1. AI Review → AI BRAIN 추적
- 최근 장마감 복기의 존재 여부를 `[AI REVIEW→BRAIN]` 로그로 확인한다.
- 실제 snapshot에 들어간 최근 복기 개수와 마지막 복기 시각/거래수/승률/평균손익을 기록한다.
- 마지막 핵심 교훈을 `[AI REVIEW INPUT]` 로그로 남긴다.
- 복기가 없을 경우에도 명시적으로 기록한다.

### 2. AI BRAIN 최종판단 추적
- Quant 방향
- AI 방향
- confidence
- FINAL 방향
- FINAL source
- entry_allowed
- 최종 reason
을 `[AI FINAL TRACE]` 한 줄로 기록한다.

### 3. 장마감 AI 복기 저장 확인
- 복기 저장 직후 `[AI REVIEW STORED]` 로그를 남긴다.
- POST_REVIEW 성공 호출 카운터를 별도로 집계한다.
- 저장 직후 AI 입력용 context를 다시 읽어 저장/조회 연결을 확인한다.

### 4. 버전
- server.py: 9.20.5
- AI_BRAIN_VERSION: 9.20.5-AI_TRADE_REVIEW_TRACE

### 5. 기존 안전장치 유지
- AI 복기는 주문 실행을 직접 변경하지 않는다.
- 현재 시장 데이터 우선 원칙을 유지한다.
- 실제 체결 기반 Trade Journal만 복기한다.
- 기존 PENDING / 부분체결 / 일일손실 / 장마감 청산 / 분할매수 안전장치를 변경하지 않는다.
