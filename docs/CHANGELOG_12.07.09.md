# 12.07.09 — 확정 매매 타이밍 워크시트 기록

## 변경 내용
- 기본 Decision Engine의 확정 매수·매도 타이밍 알림을 Telegram 전송 성공 후 TRADING 탭에 기록한다.
- USA FAST TIMING 선행 알림도 Telegram 전송 성공 후 같은 TRADING 기록 경로를 사용한다.
- B열은 BULLISH/BEARISH, C열은 DECISION_ENGINE, F열은 USA/KOR를 기록한다.
- SYMBOL/PRICE는 방향과 무관하게 USA=SOXL, KOR=KODEX 200 기준으로 기록하며 Telegram 메시지의 신호 시점 가격을 우선 사용한다.
- DECISION 열은 BULLISH=BUY, BEARISH=SELL로 표시하고 SUMMARY에는 Telegram으로 발송한 메시지 전문을 저장한다.
- 미확정 신호, Telegram 미발송 알림, 일반 관찰 메시지는 이 경로에서 기록하지 않는다.
- 시장 점수·방향 판정·주문 실행 및 /auto·세션·시간·리스크 게이트는 변경하지 않는다.
- server.py, decision_engine.py, forecast_engine.py의 코드상 VERSION을 12.07.09로 동기화했다.

## 회귀 테스트
- 기본 타이밍과 FAST TIMING 모두 서로 다른 완료 표본 2개 확정 후 Telegram 발송 성공 시 1회 기록한다.
- Telegram 발송 실패 시 워크시트 행을 생성하지 않는다.
- 방향, 알고리즘 분류, 롱 ETF 기준 SYMBOL/PRICE 및 DECISION 저장 경로를 확인한다.
