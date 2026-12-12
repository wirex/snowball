# CHAT LOG 9.25.12

## 2026-09-26

### 문제
사용자 `/ai` 결과에서 다음과 같이 표시됨:

- `NEUTRAL (중립)`
- `근거: Vertex 응답 근거 없음`
- 모델: `Vertex AI gemini-3.5-flash`

### 확인
최신 `main`의 `server.py` 9.25.11에서 Vertex JSON 파싱 보강은 이미 적용되어 있었으나, 파싱 결과가 비어 있으면:

- `bias`를 `NEUTRAL`로 대체
- `reason`을 `Vertex 응답 근거 없음`으로 대체

하는 fallback이 남아 있었음.

### 수정
9.25.12에서:

1. Vertex 응답 JSON 파싱 실패 시 즉시 분석 실패 처리.
2. 필수 필드 누락 시 분석 실패 처리.
3. 잘못된 `bias`/`horizon` 응답 시 분석 실패 처리.
4. `confidence` 숫자 검증 강화.
5. 실패 시 `NEUTRAL`로 위장하지 않고 원인을 Telegram과 로그에 표시.
6. 정상 응답에서 실제 `NEUTRAL`이 반환된 경우는 그대로 유지.

### 자동매매 영향
`/ai`는 수동 분석 경로이므로 자동매매 Quant/Supertrend 방향에는 영향을 주지 않음.
