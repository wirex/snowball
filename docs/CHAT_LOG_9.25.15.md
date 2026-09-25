# CHAT LOG 9.25.15

## 2026-09-26

### 문제
`/ai KOR` 실행 시 Vertex AI 프로젝트를 찾지 못해 다음 오류 발생:

`RuntimeError: Vertex AI 프로젝트가 없습니다. config.json의 VERTEX_PROJECT_ID 또는 GCP_PROJECT_ID를 설정하세요.`

### 원인
9.25.14에서 추가한 KOR Vertex 함수는 `_get_vertex_ai_config()`에서 반환된 `project_id`만 사용했다. 반면 기존 정상 동작하는 USA Vertex 함수는 `SERVICE_ACCOUNT` 파일을 로드하고, config에 project_id가 없으면 서비스계정의 `credentials.project_id`를 fallback으로 사용하고 있었다.

### 수정
9.25.15에서 KOR Vertex 경로에도 USA와 동일한 인증/프로젝트 fallback 로직을 적용했다.

- `SERVICE_ACCOUNT`가 존재하면 서비스계정 credentials 로드
- config/env의 project_id가 없으면 `credentials.project_id` 사용
- 서비스계정 로드 실패 시 ADC fallback
- 그래도 project_id가 없을 때만 기존 오류 발생

### 버전
`9.25.15`
