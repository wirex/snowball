# Snowball CHANGELOG 9.26.3

## AI Bearish Inverse Target Display

### 변경 내용
- USA/KOR AI 분석에서 BULLISH와 BEARISH의 목표 매매종목을 방향에 따라 분리.
- USA: BULLISH → SOXL / BEARISH → (SOXS)
- KOR: BULLISH → KODEX 200 (069500) / BEARISH → (KODEX 200선물인버스2X, 114800)
- BEARISH 판단 시 기존 레버리지 종목 가격을 목표가로 잘못 표시하지 않도록 실제 인버스 종목의 현재가를 기준으로 목표가를 계산/표시.
- /ai USA, /ai KOR 출력에 목표종목을 명시.
- KOR 자동 Vertex 확인/CONFIRMED 알림에도 AI가 반환한 목표종목/목표가를 표시.
- 장전 자동 Gemini 판단에도 방향별 목표종목과 목표가를 추가.
- 자동매매 주문 로직 자체는 변경하지 않음.

## 표시 예
- USA: 판단: 🔴 BEARISH (하락) → (SOXS) / 목표가: SOXS xx.xx
- KOR: 판단: 🔴 BEARISH (하락) → (KODEX 200선물인버스2X) / 목표가: xxxx.xx

## 버전
- Version: 9.26.3
