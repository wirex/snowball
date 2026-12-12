# Snowball CHAT LOG 9.25.7

## 사용자 요청
현재 `server.py`에 Google Vertex AI를 도입하여 주가 향방 분석을 `/ai` 명령어와 연동 요청. 제공된 yfinance + Vertex custom endpoint 예제는 참고용으로 사용.

## 구현 방향
별도 custom Endpoint ID가 현재 제공되지 않았기 때문에, 기존 서버에 이미 존재하는 Google Gen AI SDK를 활용해 Vertex AI 모드로 연결했다.

USA `/ai`:
1. SOXL 최근 6개월 일봉 수집
2. SMA20/50, EMA12/26, MACD, RSI14, Bollinger, 변동성 계산
3. 최근 30개 일봉 + 최신 지표를 Vertex AI Gemini에 전달
4. BULLISH/BEARISH/NEUTRAL, confidence, target_price, horizon, reason을 JSON으로 수신
5. Telegram에 결과 표시
6. 자동매매 방향/포지션은 변경하지 않음

KOR `/ai`:
- 기존 장전 통계/Gemini 분석 경로 유지.

## 인증/설정
- 기존 SERVICE_ACCOUNT 파일을 우선 재사용.
- VERTEX_PROJECT_ID / VERTEX_LOCATION / VERTEX_MODEL 설정 지원.
- 프로젝트 ID가 없으면 서비스계정의 project_id를 사용할 수 있도록 구성.
- 서비스계정 파일이 없으면 ADC를 사용할 수 있도록 구성.

## 테스트
GitHub 업로드 전에 정적 테스트를 통과시킨 후 반영했고, 업로드 직후 파일을 다시 조회하여 핵심 Vertex 로직과 `/ai` 라우팅을 재검증함.
