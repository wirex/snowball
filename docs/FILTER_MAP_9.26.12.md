# SnowBall FILTER MAP — 9.26.12

## /auto on 세션 정책

### 자동주문
`/auto on`은 **정규장에만 자동주문을 허용**한다.

- KOR 정규장: 자동매매 가능
- USA REGULAR: 자동매매 가능
- USA DAY: 자동주문 없음
- USA PREMARKET: 자동주문 없음
- USA AFTER: 자동주문 없음
- 장외: 자동주문 없음

### 신호

자동매매가 ON인 상태에서는 정규장 이외에도 엔진이 정상적으로 방향을 계산하고 **BULLISH/BEARISH 방향전환 신호를 Telegram으로 알린다.**

즉:

**신호 계산과 주문 실행을 분리한다.**

    /auto on
        │
        ├─ 정규장
        │    └─ 신호 → 자동주문
        │
        └─ 비정규장
             └─ 신호 → 알림만
                        └─ 자동주문 없음

## USA 세션

- PREMARKET: 신호 O / 자동주문 X
- REGULAR: 신호 O / 자동주문 O
- AFTER: 신호 O / 자동주문 X
- DAY: 신호 O / 자동주문 X

USA AFTER에서는 거래량 부족 때문에 신호를 숨기지 않는다. 거래량 로직은 참고용으로 계산할 수 있지만 주문은 중앙 정규장 게이트에서 차단한다.

## 기존 시장판단 알고리즘

Supertrend, HH/HL/LH/LL 시장구조, 횡보필터, 상승추세 보호, Early Bearish 등 기존 판단 로직은 변경하지 않는다.