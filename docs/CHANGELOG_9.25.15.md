# CHANGELOG 9.25.15

## `/ai KOR` Vertex 인증 프로젝트 fallback 수정

- KOR Vertex 경로에서도 USA와 동일하게 서비스계정 파일의 `project_id`를 fallback으로 사용하도록 수정.
- `config.json`에 `VERTEX_PROJECT_ID`/`GCP_PROJECT_ID`가 없어도 `SERVICE_ACCOUNT`의 프로젝트 ID를 사용할 수 있도록 처리.
- 서비스계정 로드 실패 시 기존처럼 ADC fallback을 유지.
- `/ai KOR`의 Vertex 분석 기능 자체와 자동매매 비개입 원칙은 유지.

## 대상

- `server.py`
- `run_vertex_kor_ai_brain()`
- Version: `9.25.15`

## 검증

- GitHub main에서 KOR Vertex 인증 경로가 USA와 동일한 서비스계정 project_id fallback을 사용하는 것을 확인.
- 실제 Vertex API 호출은 이 환경에서 수행하지 않았으므로 Mac mini에서 `/ai KOR` 실행으로 최종 확인 필요.
