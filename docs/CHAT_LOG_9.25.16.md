# CHAT LOG 9.25.16

## 2026-09-26

### 요청

KOSPI200 선물과 미국 반도체 등 백데이터를 신뢰한다고 가정하고, Snowball이 실제 **매수/매도 시점을 알려줄 수 있는지** 확인한 뒤 구현 요청.

### 설계

기존 구조는 Quant/Supertrend가 장중 자동매매 방향을 결정하고 Vertex AI는 수동 `/ai KOR` 분석에만 사용한다.

자동매매 로직을 변경하지 않으면서 시점 알림을 추가하기 위해:

1. KOR Quant/Supertrend가 실제 방향 전환을 확정.
2. 해당 순간에만 Vertex AI를 호출.
3. Vertex는 기존 KOR 데이터 세트를 사용:
   - KOSPI200 야간선물 현재가
   - 5/15/30/60분 모멘텀
   - 반도체 TOP10 및 실제 지수 비중
   - SKHY, VIXY, SOXL, SOXX
4. Quant/Supertrend 방향과 Vertex 방향이 일치.
5. Vertex confidence가 70% 이상.
6. 조건을 모두 만족하면 Telegram에 `[KOR 시점 감지]` 알림.
7. Vertex가 조건을 만족하지 않으면 별도 시점 알림을 보내지 않음.
8. 동일 방향 반복 알림은 180초 cooldown.
9. 자동매매 주문은 기존 로직 그대로 유지.

### 예시

```
🟢 [KOR 시점 감지] KODEX 200 매수 시점 감지
• Quant/Supertrend: BULLISH
• Vertex AI: BULLISH | 신뢰도 78.0%
• K200 선물: ...
• 최근모멘텀: ...
• 목표값: ...
• 근거: ...
⚠️ 시점 알림만 제공하며 자동매매 주문은 변경하지 않습니다.
```

### 버전

`9.25.16`

### 검증 상태

GitHub 소스 반영까지 완료했다. Mac mini 실시간 장중 데이터와 실제 Vertex 호출을 이용한 런타임 검증은 아직 필요하다.
