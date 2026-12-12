# CHAT LOG 9.20.3 — AI TRADE JOURNAL

## 요청
사용자는 유튜브 AI 자동매매 강의에서 설명한 "거래 기록 → 회고 → 다음 판단 활용" 구조를 SnowBall에 적용해 달라고 요청했다.

## 판단
일반 서버 로그를 매번 AI에 통째로 넣는 방식 대신, 실제 체결 결과를 구조화한 Trade Journal을 별도로 유지하기로 했다.

## 구현
- 버전: 9.20.3-AI_TRADE_JOURNAL
- server.py에 실제 체결 기반 journal 기록 함수 추가.
- 실제 BUY/SELL 체결 확인 후에만 journal 반영.
- 분할매수는 하나의 open position으로 가중평균 누적.
- 부분매도는 전량 청산 전까지 open position을 유지.
- 전량 청산 시 완료 거래로 저장.
- AI BRAIN과 장전 Gemini 입력에 최근 완료 거래 최대 8건 제공.
- 과거 거래는 보조 참고자료로만 사용하도록 프롬프트 강화.
- trade_journal.json은 로컬 런타임 데이터로 유지하며 GitHub에서 제외.

## 운영 원칙
이 버전은 AI가 매매전략 파라미터를 자동 변경하거나 주문 안전장치를 우회하지 않는다. AI는 과거 실적을 참고하고, 실제 주문은 기존 SnowBall 실행/체결 검증 구조가 담당한다.

## 검증
GitHub 최신 server.py에서 버전/저널 함수/AI snapshot 연동/장전 Gemini 연동을 재확인했다. 실제 KIS 주문 실행 테스트는 수행하지 않았으며, 첫 실거래 이후 trade_journal.json 생성과 체결 누적을 확인해야 한다.
