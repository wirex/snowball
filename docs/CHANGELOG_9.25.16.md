# CHANGELOG 9.25.16

## KOR Vertex 실시간 매수/매도 시점 확인 알림

### 변경 내용

- KOR Quant/Supertrend가 `BULLISH` 또는 `BEARISH` 방향 전환을 실제로 확정했을 때만 Vertex AI를 추가 호출.
- KOSPI200 야간선물 현재값과 5/15/30/60분 모멘텀, 반도체 TOP10 실제 지수비중, SKHY/VIXY/SOXL/SOXX 데이터를 기존 KOR Vertex 분석과 동일하게 사용.
- Quant/Supertrend의 전환 방향과 Vertex AI 방향이 일치하고 Vertex 신뢰도가 기본 70% 이상일 때 Telegram으로 **[KOR 시점 감지]** 알림.
- 동일 방향의 반복 알림은 기본 180초 cooldown으로 제한.
- Vertex 확인은 알림 전용이며 자동매매 주문/포지션 결정에는 연결하지 않음.
- 기존 `/ai KOR` 수동 전체 분석 메시지는 그대로 유지.
- `/ai` 도움말의 KOR 설명을 Vertex AI로 통일.

### 기본 설정

- `VERTEX_KOR_SIGNAL_ALERT_ENABLED = True`
- `VERTEX_KOR_SIGNAL_MIN_CONFIDENCE = 0.70`
- `VERTEX_KOR_SIGNAL_CHECK_COOLDOWN_SEC = 180`

### 검증

- GitHub main의 `server.py`에 버전 9.25.16 및 KOR Vertex timing 경로가 반영된 것을 확인.
- 실제 Mac mini에서 KOR 장중 방향 전환 및 Vertex API 호출/Telegram 발송까지의 런타임 검증은 아직 수행하지 않음.
