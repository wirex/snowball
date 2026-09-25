# CHAT LOG 9.25.13

## 2026-09-26

### 문제
사용자에게 다음 Vertex AI 오류가 발생함:

- `⚠️ [VERTEX AI] SOXL 분석 실패`
- `raw_len=13`
- `finish=FinishReason.MAX_TOKENS`
- JSON 파싱 실패

9.25.12에서 JSON 파싱 실패를 `NEUTRAL`로 대체하지 않는 안전한 실패 처리는 정상 동작했지만, Vertex 응답 자체가 `MAX_TOKENS`로 잘려 실제 분석 결과를 받지 못하는 문제가 남아 있었음.

### 원인 확인
최신 `server.py`의 `run_vertex_ai_brain()` Vertex 호출 설정이:

- `max_output_tokens=500`

으로 설정되어 있었음.

응답은 `response_schema`를 사용하는 구조화 JSON이고 모델의 내부 처리까지 고려하면 500 토큰이 충분하지 않을 수 있어 `FinishReason.MAX_TOKENS`가 발생할 수 있음.

### 수정
9.25.13에서:

1. Vertex `max_output_tokens`를 `500 → 2048`로 확대.
2. `reason`을 한국어 한 줄, 최대 120자로 제한.
3. 기존 `response_schema`는 유지하여 JSON 형식과 필드 검증을 계속 적용.
4. 9.25.12의 JSON 파싱 실패/필드 누락 시 `NEUTRAL`로 대체하지 않는 안전장치를 유지.

### 기대 동작
정상 Vertex 응답이면 `/ai USA`에서 실제 `BULLISH / BEARISH / NEUTRAL`과 근거가 표시되어야 함.

Vertex가 다시 실패하더라도 가짜 `NEUTRAL`로 처리하지 않고 명확한 분석 실패로 표시됨.

### 검증 상태
GitHub `main` 소스의 수정 내용은 확인했음. 실제 Vertex API 호출은 이 환경에서 수행하지 않았으므로 Mac mini에서 `/ai USA` 실행으로 실응답을 확인해야 함.
