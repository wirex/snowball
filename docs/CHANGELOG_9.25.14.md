# CHANGELOG 9.25.14

## `/ai KOR` Vertex AI 전환

- 기존 `/ai KOR`의 장전 통계/Gemini 메시지 경로를 제거하고 Vertex AI 전용 분석으로 전환.
- KOSPI200 야간선물 현재 방향과 5/15/30/60분 모멘텀을 최우선 입력으로 사용.
- 미국 반도체 상위 10개 종목은 기존 실제 지수 비중(`SEMICONDUCTOR_INDEX_TOP10_WEIGHTS`)을 반영하여 보조 입력으로 사용.
- 하이닉스 ADR, VIXY, SOXL, SOXX를 보조 시장 데이터로 포함.
- Vertex 응답은 `BULLISH / BEARISH / NEUTRAL`, 신뢰도, 목표가, 전망기간, 근거를 JSON schema로 강제.
- `max_output_tokens=2048`을 사용하여 `MAX_TOKENS`에 의한 JSON 잘림을 방지.
- 응답 실패/필드 누락 시 `NEUTRAL`로 대체하지 않음.
- `/ai KOR`는 계속 수동 분석이며 자동매매 방향은 변경하지 않음.

## 대상

- `server.py`
- `run_vertex_kor_ai_brain()`
- `run_manual_ai_brain()`
- Version: `9.25.14`

## 검증

- GitHub main의 KOR 수동 `/ai` 경로가 `run_vertex_kor_ai_brain()`을 호출하도록 변경된 것을 확인.
- 실제 Vertex API 호출은 이 환경에서 수행하지 않았으므로 Mac mini에서 `/ai KOR` 실행으로 실응답 확인 필요.
