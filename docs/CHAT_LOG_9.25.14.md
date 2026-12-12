# CHAT LOG 9.25.14

## 2026-09-26

### 요청
사용자는 `/ai USA`가 Vertex AI로 정상 분석되는 것과 달리 `/ai KOR`가 기존 장전 통계/Gemini 메시지만 출력하는 것을 확인하고 KOR도 Vertex AI로 전환 요청.

### 변경
1. `/ai KOR`를 기존 `send_premarket_bias()` 경로에서 분리.
2. `run_vertex_kor_ai_brain()` 신규 추가.
3. KOSPI200 야간선물 현재값과 5/15/30/60분 모멘텀을 최우선 입력으로 사용.
4. 미국 반도체 상위 10개 종목은 실제 지수 비중을 사용해 보조 입력.
5. 하이닉스 ADR, VIXY, SOXL, SOXX를 보조 입력.
6. Vertex JSON schema로 bias/confidence/target_price/horizon/reason을 강제.
7. `max_output_tokens=2048` 적용.
8. Vertex 실패 시 NEUTRAL로 대체하지 않음.
9. 수동 `/ai KOR` 결과는 자동매매 방향에 영향을 주지 않음.

### 출력 형태
`/ai USA`와 동일한 형식으로 KOR도 Vertex AI의 방향, 현재가, 목표가, 전망기간, 신뢰도, K200 선물 모멘텀, 근거, 모델을 Telegram으로 표시.

### 버전
`9.25.14`

### 검증 상태
GitHub main의 소스 변경과 호출 경로를 확인함. 실제 Vertex API 호출은 이 환경에서 수행하지 않았으므로 Mac mini에서 `/ai KOR` 실행으로 최종 확인 필요.
