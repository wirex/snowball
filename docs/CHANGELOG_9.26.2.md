# Snowball 9.26.2

## Gemini KOR 일일 호출 상한 추가

- Google Gemini API의 RPD는 프로젝트/모델별로 달라지며 Google 공식 문서상 자정 Pacific Time에 리셋된다.
- KOR Gemini API 요청 시도를 Snowball 자체적으로 하루 최대 10회로 제한한다.
- 무료 KOR 키 호출뿐 아니라 유료 fallback 호출도 동일한 KOR 일일 상한에 포함한다.
- 상한 도달 후에는 Gemini API 요청 자체를 차단한다.
- KOR 일일 호출 카운터는 Pacific Time 날짜가 변경되면 자동 초기화한다.
- 기존 자동매매 Quant/Supertrend 방향 결정에는 영향을 주지 않는다.

## Version

- 9.26.1 → 9.26.2
