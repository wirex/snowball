# 10.01 — 10.01.01 ~ 10.01.35

> GitHub `server.py` 커밋 기록을 기준으로 정리한 10월 1일 변경 노트입니다.

## 엔진/세션 구조
- **10.01.01~10.01.05** KOR/USA 세션 경계에서 signal/reset 상태와 structure event 상태를 정리.
- **10.01.06~10.01.07** KOR reversal filter 및 USA Supertrend 전환 로직 수정.
- **10.01.08** USA 보조필터를 제거하고 Supertrend 2봉 확인 중심으로 단순화.
- **10.01.09~10.01.13** KOR/USA 보조필터 및 잔여 structure layer 제거, 공통 Supertrend 구조 정리.
- **10.01.14~10.01.17** keepalive/Sheets 상태 및 초기화 순서 복구, KOR divergence 관련 문법 오류 수정.
- **10.01.18~10.01.20** 잔여 syntax 오류 수정 및 Telegram에는 매매 타이밍 중심으로 표시하도록 정리.
- **10.01.21~10.01.22** 매매 타이밍 메시지 의미를 명확히 하고 KOR 중복 알림 제거.
- **10.01.23~10.01.25** 중복 BUY alert 제거와 KOR strong Supertrend flip 1봉 확인 적용.
- **10.01.26** KOR strong flip 설정 블록 오류 수정.
- **10.01.27** 사용하지 않는 보조필터/잔여 structure 코드 추가 정리.
- **10.01.28** KOR 자동매매 시작을 **09:05 KST**로 설정하고 당시 USA 자동매매는 REGULAR-only 정책으로 정리.
- **10.01.29~10.01.30** Vertex 429 quota cooldown 보호 및 Telegram literal newline/version 처리.
- **10.01.31~10.01.33** USA BUY/SELL 시간대 분리, 17:10 KST PREMARKET BUY 허용, EARLY REVERSAL 자동 청산 예외 경로 정리.
- **10.01.34~10.01.35** soft-stop re-entry cooldown, /auto on 직후 전환 지연 및 partial-fill flip 방어.

## 비고
- 이 날짜에는 코드 안정화와 함께 USA 세션 정책이 여러 번 변경되었습니다.
- 이후 **10.02~10.03**에서 USA 자동매매 시간 정책이 다시 정리되었고, 최종적으로 10.03.25에서 **REGULAR 정규장만 자동매매**하도록 확정되었습니다.
