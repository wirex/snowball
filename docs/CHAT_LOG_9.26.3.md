# Snowball CHAT LOG 9.26.3

## 요청
사용자는 /ai 수동 실행이든 자동 AI 실행이든 USA/KOR 구분 없이, 레버리지 계열 분석 결과가 BEARISH이면 대응하는 인버스 종목을 괄호로 표시하고 그 인버스 종목의 목표가를 표시하도록 요청했다.

## 반영
- USA: SOXL ↔ SOXS
- KOR: KODEX 200(069500) ↔ KODEX 200선물인버스2X(114800)
- BEARISH일 때 목표가격의 기준종목을 인버스로 전환.
- 수동 Vertex AI와 장전 Gemini 출력에 목표종목/목표가 반영.
- KOR 자동 Vertex CONFIRMED 알림에도 목표정보 반영.
- 자동 주문 방향을 AI 출력 때문에 변경하지 않음.

## Version
9.26.3
