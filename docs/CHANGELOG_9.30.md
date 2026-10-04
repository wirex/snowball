# 9.30 — 9.30.1 ~ 9.30.20

> GitHub `server.py` 커밋 기록을 기준으로 정리한 9월 30일 변경 노트입니다.

## QUANT / Supertrend
- **9.30.1** USA 방향판정을 완료된 1분봉 기준으로 복원.
- **9.30.2~9.30.3** USA/KOR QUANT 로그 개행 및 표시 정리.
- **9.30.4** Vertex AI에 QUANT/시장 컨텍스트를 연결하고 Telegram에 강화된 컨텍스트를 표시.
- **9.30.5~9.30.8** Vertex 단기 모멘텀/충돌 판단, SOXL 단기 방향 2-of-3, RSI2 과열 및 NQ 데이터 시점 보강.
- **9.30.9** USA 단기 Bias 강제 반영 및 KOR AI 병렬 조회.
- **9.30.11** Vertex bias와 entry risk를 분리.
- **9.30.13** KOR bearish reversal protection 보강.
- **9.30.14~9.30.15** 시장별 reset 및 KOR bullish reversal / AUTO-SR 관련 동작 수정.
- **9.30.16~9.30.18** KOR bullish confirmation 유지, 명시적 signal confirmation log, counter-move warning을 hold alert로 명확화.
- **9.30.19** KOR/USA Supertrend 엔진 및 threshold 정렬/정리.

## 운영 안정화
- **9.30.20** /fast 자동 스위칭 복원 및 버전 정리.
- 중간 버전들에서 Vertex/ThreadPool/JSONL/로그 중복 및 상태 관련 오류를 단계적으로 수정.

## 비고
- `9.30.12 AUTO KOR mode starts at 07:00 KST` 변경은 당시 운영 정책으로 반영되었으며, 이후 버전에서 시장별 자동매매 시간 정책이 다시 조정되었습니다.
