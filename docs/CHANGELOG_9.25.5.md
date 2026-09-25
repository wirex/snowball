# SnowBall 9.25.5 — 시장 분석과 자동주문 세션 분리

**변경일:** 2026-09-25  
**Production source:** `server.py`  
**Version:** `9.25.5`

## 핵심 변경

9.25.4에서 정규장 이외 자동주문을 차단하면서 시장 분석 루프까지 함께 멈추던 문제를 수정했다.

**시장 분석 세션과 자동주문 세션을 분리한다.**

### USA

| 세션 | Quant/Supertrend 분석 | 자동주문 |
|---|---|---|
| DAY | ✅ | ❌ |
| PREMARKET | ✅ | ❌ |
| REGULAR | ✅ | ✅ |
| AFTER | ✅ | ❌ |
| CLOSED | ❌ | ❌ |

즉 DAY/PREMARKET/AFTER에서도 BULLISH/BEARISH 방향을 계속 계산하고 상태를 갱신한다.

실제 자동주문은 기존 `is_regular_auto_trade_session()` 게이트를 통해 **REGULAR에서만** 허용한다.

## 주요 수정

### 1. check_market_time()

기존:

- USA DAY → 분석 루프 진입 차단
- USA PREMARKET → 분석 루프 진입 차단
- USA AFTER → 분석 루프 진입 차단

변경:

- DAY/PREMARKET/REGULAR → 분석 루프 진행
- AFTER → 분석 루프 진행
- CLOSED → 분석 루프 중지

### 2. 자동주문 보호

`execute_decision()` 및 실제 주문 경로의 정규장 게이트는 유지한다.

따라서:

```
Quant/Supertrend
      ↓
BULLISH / BEARISH
      ↓
자동주문 여부 확인
      ↓
REGULAR → 자동주문 가능
DAY/PREMARKET/AFTER → 분석만, 자동주문 차단
```

## 기대 동작

예를 들어 USA DAY에서:

```
🔍 [QUANT] BEARISH → BULLISH
📊 USA ST ...
```

같은 분석 로그가 계속 발생할 수 있다.

하지만 자동매매 ON이어도:

```
🛑 [AUTO] 정규장 이외 → 자동주문 차단
```

으로 실제 주문은 실행하지 않는다.

따라서 **신호가 없는 것과 주문이 없는 것을 분리해서 확인할 수 있다.**

## 테스트

GitHub 반영 전에 다음 정적 테스트를 통과했다.

- 9.25.5 버전 확인
- DAY/PREMARKET 분석 허용 확인
- AFTER 분석 허용 확인
- CLOSED 분석 중지 확인
- 자동주문 정규장 게이트 유지 확인
- USA Supertrend 호출 경로 유지 확인

GitHub 반영 후 `server.py`를 다시 읽어 동일 항목을 재검증했다.

## Commit

`80e6c1a67126451234af63f7e02cc3bb187148fe`
