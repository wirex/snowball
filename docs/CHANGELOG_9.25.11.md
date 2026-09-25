# Snowball 9.25.11

## Vertex AI Gemini 3.5 Flash 연결 수정

- `gemini-3.5-flash`는 Vertex/Gemini Enterprise Agent Platform의 `global` location을 사용하도록 수정.
- 기존 로컬 설정에 `VERTEX_LOCATION=us-central1`이 남아 있어도 Gemini 3.5 Flash에서는 `global`로 자동 보정.
- `google-genai` 클라이언트를 기존 `vertexai=True`에서 현재 SDK의 `enterprise=True` 방식으로 변경.
- 프로젝트 ID와 기존 서비스 계정 인증은 그대로 사용.
- 사용자가 직접 실행한 REST 호출에서 동일 프로젝트/서비스 계정 + `locations/global` + `gemini-3.5-flash` 조합이 HTTP 200으로 정상 응답한 것을 기준으로 수정.
- 자동매매 방향 판단 로직에는 영향을 주지 않음.

## 테스트

- GitHub 반영 전 preflight PASS
  - 버전 9.25.11 일치
  - Vertex 함수 중복 없음
  - 기존 `vertexai=True` 클라이언트 설정 제거 확인
  - `gemini-3.5-flash` → `global` 강제 보정 확인
  - `project`, `credentials`, `v1` 설정 유지 확인
  - 실제 사용 리소스 경로가 `locations/global/publishers/google/models/gemini-3.5-flash`로 선택되는지 확인
- GitHub 반영 후 server.py를 다시 읽어 위 변경 내용이 실제 main에 저장되었음을 확인.

## 관련 버전

- 9.25.10: USA 시장구조 필터
- 9.25.9: USA 마감 전 전환 필터
