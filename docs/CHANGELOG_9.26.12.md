# SnowBall CHANGELOG 9.26.12

## 비정규장 신호 알림 / 자동주문 분리

### 변경

`/auto on` 상태에서도 자동주문은 정규장에만 허용한다.

반면 PREMARKET / DAY / AFTER 등 비정규장에서는 시장판단 엔진을 계속 실행하고 BULLISH/BEARISH 방향전환 신호를 Telegram으로 알린다.

### USA

- PREMARKET → 신호 O / 자동주문 X
- REGULAR → 신호 O / 자동주문 O
- AFTER → 신호 O / 자동주문 X
- DAY → 신호 O / 자동주문 X

### 안전장치

자동주문 차단은 execute_decision()의 중앙 정규장 게이트에서 수행한다. 따라서 신호 알림 경로와 주문 경로를 분리하면서 기존 주문 안전장치를 유지한다.

기존 Supertrend / 시장구조 / 횡보 / 상승추세 보호 / Early Bearish 등 방향판단 알고리즘은 변경하지 않는다.

Version: 9.26.12