# SnowBall 9.20.0

## 기준 버전
- 9.19.22-KOR_DIVERGENCE_RISK_ALERT

## 주요 변경
1. KOR/USA 휴장일을 시장별로 독립 처리.
2. KOR 휴장일이면 KOR 장전 리포트, KOR Gemini, KOR 자동매매를 실행하지 않음.
3. USA 휴장일이면 USA 장전 리포트, USA Gemini, USA 자동매매를 실행하지 않음.
4. 다른 시장이 정상 거래일이면 해당 시장은 정상적으로 동작.
5. FORCE_TEST_MARKET=KOR/USA는 기존처럼 테스트 목적으로 휴장/장외 실행을 강제할 수 있음.
6. 기존 K200 선물↔KODEX 괴리 감시 및 Telegram 위험 알림 기능은 유지.
7. 버전 표시를 9.20.0으로 통일.

## 검증
- Python py_compile 통과.
- 전체 소스는 `server_9.20.0-MARKET_HOLIDAY_ISOLATION.py`에 보존.
