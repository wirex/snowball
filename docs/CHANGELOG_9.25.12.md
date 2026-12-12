# CHANGELOG 9.25.12

## Vertex AI /ai 응답 실패 처리 개선

- `/ai USA`의 Vertex AI 응답이 비어 있거나 JSON 파싱에 실패했을 때 `NEUTRAL`로 임의 대체하던 fallback을 제거.
- 필수 응답 필드(`bias`, `confidence`, `target_price`, `horizon`, `reason`)가 누락되면 분석 실패로 처리.
- 잘못된 `bias` 또는 `horizon` 응답도 분석 실패로 처리.
- 실패 원인과 `finish_reason`을 로그에 기록하고 Telegram에 명확히 표시.
- Vertex AI 분석 실패가 자동매매 방향에 영향을 주지 않도록 기존 수동 분석 경계를 유지.
- 정상적인 Vertex 응답에서 `NEUTRAL`이 반환되는 경우에는 실제 AI 판단으로 그대로 표시.

## 대상

- `server.py`
- `run_vertex_ai_brain()`
- Version: `9.25.12`
