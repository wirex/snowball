# 9.26.16 — KOR /ai nullable target_price 오류 수정

## 수정
- Vertex AI KOR 응답 스키마의 `target_price`는 `nullable=True`인데, 기존 검증 코드가 `None`을 필수 필드 누락으로 처리하던 오류 수정.
- NEUTRAL 응답에서는 `target_price=null`을 정상 허용.
- BULLISH/BEARISH 응답에서만 target_price를 필수 검증.
- 자동매매 방향에는 영향을 주지 않음.

## 로그에서 확인된 문제
기존:
`필수 필드 누락: target_price`

실제로는 NEUTRAL 또는 목표가격을 지정하지 않은 정상적인 응답일 가능성이 있는데도 /ai가 실패 처리됨.
