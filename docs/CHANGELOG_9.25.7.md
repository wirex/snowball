# Snowball CHANGELOG 9.25.7

## Vertex AI 수동 분석 연동

### 변경
- USA `/ai` 명령을 Vertex AI 기반 SOXL 분석으로 연결.
- 기존 Google Gen AI SDK를 Vertex AI 모드로 사용하며, 기본 모델은 `gemini-3.5-flash`.
- 최근 6개월 SOXL 일봉을 Yahoo Chart API에서 수집.
- SMA20/SMA50, EMA12/EMA26, MACD, MACD Signal, RSI14, Bollinger Band, 일간수익률, 연율화 변동성을 계산.
- 최근 30개 완성 일봉과 최신 기술지표를 Vertex AI 모델에 전달.
- 모델 응답을 JSON(`bias`, `confidence`, `target_price`, `horizon`, `reason`)으로 요청하고 Telegram으로 결과 표시.
- Vertex AI 결과는 수동 `/ai` 분석 전용이며 자동매매 방향/포지션을 변경하지 않음.
- KOR `/ai`는 기존 장전 통계/Gemini 경로를 유지.
- Vertex 프로젝트는 `VERTEX_PROJECT_ID` 또는 `GCP_PROJECT_ID`, 위치는 `VERTEX_LOCATION` 또는 `GCP_LOCATION`, 모델은 `VERTEX_MODEL`로 설정 가능.
- 인증은 기존 `SERVICE_ACCOUNT` 파일을 우선 재사용하고, 없으면 ADC를 사용.

### 필요한 로컬 설정
config.json에 다음 키를 추가할 수 있음:
- `VERTEX_AI_ENABLED`: `true`
- `VERTEX_PROJECT_ID`: GCP 프로젝트 ID
- `VERTEX_LOCATION`: 예: `us-central1`
- `VERTEX_MODEL`: 예: `gemini-3.5-flash`

또는 환경변수로 동일하게 설정 가능.

### 주의
참고로 제공된 custom Endpoint 예제와 달리, 현재 9.25.7은 별도 Endpoint ID가 필요하지 않은 Vertex AI Gemini 분석 경로로 먼저 연동했다. 실제로 학습한 custom time-series 모델 Endpoint를 연결하려면 해당 모델의 입력 스키마와 Endpoint ID가 추가로 필요하다.

## 검증
- GitHub 업로드 전 정적 테스트 13개 통과.
- 업로드 후 `server.py` 재조회로 9.25.7, Vertex 경로, USA /ai 연결, KOR 기존 경로 유지 확인.
- Commit: `9691e0ffa724983c8d1027c3b850bf904a3713bf`
