# Snowball 9.26.2 CHAT LOG

## User request

Google Gemini 무료 호출량을 고려하여 KOR /ai 및 자동 KOR Vertex 호출에 일일 최대 호출 수를 설정하고 초과 호출을 차단.

## Verification

- Google 공식 Gemini API 문서 확인: RPD는 모델/프로젝트별로 다르며 자정 Pacific Time에 리셋.
- Snowball KOR Gemini 일일 hard limit: 10회.
- 무료 KOR 키와 유료 fallback 모두 동일한 10회 한도에 포함.
- 한도 도달 시 실제 Gemini API 요청을 수행하지 않음.
- 버전: 9.26.2
