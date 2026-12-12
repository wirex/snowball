# CHANGELOG 9.25.13

## Vertex AI MAX_TOKENS 응답 잘림 개선

- `/ai USA`의 Vertex AI 호출에서 `max_output_tokens`를 **500 → 2048**로 확대.
- `FinishReason.MAX_TOKENS`로 JSON 응답이 중간에 잘리는 문제를 완화.
- `reason` 출력은 한국어 한 줄, 최대 120자로 제한하여 불필요한 출력 증가를 방지.
- 기존 `response_schema`를 유지하여 JSON 구조와 필드 형식은 계속 강제.
- Vertex 응답 실패 시 `NEUTRAL`로 대체하지 않는 9.25.12의 안전한 실패 처리는 그대로 유지.

## 대상

- `server.py`
- `run_vertex_ai_brain()`
- Version: `9.25.13`

## 검증

- GitHub main의 Vertex 호출부에서 `max_output_tokens=2048` 적용 확인.
- `FinishReason.MAX_TOKENS` 발생 시에도 파싱 실패를 `NEUTRAL`로 대체하지 않는 기존 로직 유지 확인.
- 실제 Vertex API 호출은 이 환경에서 수행하지 않았으므로 실서비스 응답 성공 여부는 Mac mini에서 `/ai USA`로 확인 필요.
