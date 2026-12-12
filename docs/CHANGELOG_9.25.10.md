# Snowball 9.25.10

## USA 시장구조 필터 추가

- 미국 USA 엔진에 최근 완료봉의 LH(Lower High) / LL(Lower Low) / HH(Higher High) / HL(Higher Low) 구조 판정을 추가.
- 최근 3개 완료봉 스윙과 직전 3개 완료봉 스윙을 비교하고 EMA5/EMA13 방향을 보조점수로 사용.
- 구조 점수 3점 중 2점 이상이면 BULLISH 또는 BEARISH 구조로 판정하며 단일 LH/LL만으로 방향을 바꾸지 않음.
- 이미 BULLISH인 상태에서 LH+LL 등 하락구조가 확인되면 Supertrend가 아직 BULLISH여도 BEARISH 전환 후보를 시작.
- 구조에 의한 조기 BEARISH 전환도 기존 완료봉 확인 절차를 그대로 적용하여 REGULAR 2봉, PREMARKET 3봉, 마감전 3봉 확인 규칙을 따름.
- 이미 BEARISH인 상태에서 Supertrend가 BULLISH로 바뀌더라도 LH/LL 하락구조가 유지되면 BULLISH 복귀를 보류.
- 미국 정규장 마감 전 기존 9.25.9 필터가 우선하도록 하여 마감 직전 구조 신호가 새로운 휩소 경로가 되지 않도록 처리.
- KOR 엔진, 수동 /sw /buy /sell 경로, 기존 9.25.8 상승전환 필터 및 9.25.9 마감전 필터는 유지.
- Telegram/로그에 시장구조 관련 차단/조기하락 사유가 표시되도록 상태를 추가.
- Vertex AI Gemini 3.5 Flash 응답 파싱을 보강해 `response.text`가 비어 있어도 `candidates[].content.parts[].text`에서 JSON을 복구하도록 수정.
- `response_schema`를 추가해 `bias/confidence/target_price/horizon/reason` JSON 형식을 명시.

## 테스트

- 수정 전 preflight 검사 PASS
- 버전 문자열 일치 확인
- 구조 함수 및 기존 USA Supertrend 함수 중복 없음 확인
- 괄호/대괄호/중괄호 lexical balance 검사 PASS
- LH+LL+EMA 하락구조 → BEARISH 시뮬레이션 PASS
- HH+HL+EMA 상승구조 → BULLISH 시뮬레이션 PASS
- 단일 LH만 발생 → NEUTRAL 시뮬레이션 PASS
- 마감전 구조 조기하락은 기존 마감전 필터가 우선하도록 적용 확인
- Vertex 응답 텍스트 fallback 및 JSON schema 구조 검증 PASS

## 관련 버전

- 9.25.9: USA 마감전 20분 전환 필터
- 9.25.8: USA BEARISH → BULLISH 성급한 복귀 필터
