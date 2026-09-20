# SnowBall 9.20.1 — PREMARKET SPLIT BUY

## 기준
- 9.20.0-MARKET_HOLIDAY_ISOLATION

## 변경
- 자동매수 총 목표수량을 기본 70% / 30% 2단계로 분할.
- 1차 70% 주문 후 기본 20초 동안 방향 유지 여부 재확인.
- 방향이 유지되면 2차 30% 추가매수.
- 방향이 바뀌거나 확인값이 불일치하면 2차 30%는 보류.
- 각 단계 내부에서는 기존 보충주문 구조를 유지하며 단계당 최대 3회, 전체적으로 최대 6회 주문 시도 가능.
- 수동 /buy, /sw는 기존 수동 분할매수 경로를 유지.
- 자동 진입 호출부에서 expected_signal을 명시적으로 전달하여 stale global 방향값에 의존하지 않도록 보강.
- 자동매수 분할 설정: AUTO_BUY_SPLIT_ENABLED=True, AUTO_BUY_SPLIT_FIRST_RATIO=0.70, AUTO_BUY_SPLIT_CONFIRM_SEC=20, AUTO_BUY_SPLIT_ATTEMPTS_PER_STAGE=3.

## 주의
현재 자동 BUY 주문은 시장가가 아니라 Ask1 기반 지정가(ORD_DVSN=00) 경로입니다. 따라서 기존 5~6차 주문은 의도적인 5~6등분이 아니라 주문/잔여 가능수량을 채우는 보충 구조입니다.