# CHAT LOG — SnowBall 9.25.5

**날짜:** 2026-09-25  
**대상 버전:** 9.25.5

## 1. 문제 확인

사용자가 최근 자동매매 수정 이후 시장을 분석해서 BULLISH/BEARISH 신호가 나오지 않는 것 같다고 요청했다.

소스 확인 결과 USA `check_market_time()`이 DAY/PREMARKET/AFTER에서 `False`를 반환하여 메인 Quant 루프 자체가 실행되지 않는 구조를 확인했다.

따라서 문제는 Supertrend 계산 함수가 사라진 것이 아니라 **시장 분석 루프의 세션 게이트가 자동주문 게이트와 함께 묶여 있던 것**이었다.

## 2. 수정 원칙

사용자와 확인한 기준:

> 시장 분석은 계속하고, 자동매매는 정규장에서만 한다.

이를 다음처럼 분리했다.

```
시장 데이터
   ↓
Quant / Supertrend
   ↓
BULLISH / BEARISH
   ↓
자동주문 세션 확인
   ├─ REGULAR → 자동주문 가능
   └─ DAY/PREMARKET/AFTER → 분석만
```

## 3. USA 세션별 동작

- DAY: Quant/Supertrend 분석 O / 자동주문 X
- PREMARKET: Quant/Supertrend 분석 O / 자동주문 X
- REGULAR: Quant/Supertrend 분석 O / 자동주문 O
- AFTER: Quant/Supertrend 분석 O / 자동주문 X
- CLOSED: 분석 X / 자동주문 X

## 4. 기존 자동주문 보호 유지

9.25.4에서 추가한 `is_regular_auto_trade_session()`은 그대로 유지했다.

따라서 이번 수정은 자동매매를 DAY/PREMARKET/AFTER로 다시 허용하는 변경이 아니다.

**신호 계산만 다시 활성화한 것이다.**

## 5. 검증

GitHub 반영 전 정적 테스트를 통과했다.

- 버전 9.25.5
- DAY/PREMARKET 분석 허용
- AFTER 분석 허용
- CLOSED 차단
- REGULAR 자동주문 게이트 유지
- USA Supertrend 경로 유지

반영 후 GitHub의 `server.py`를 다시 읽어 동일 조건을 확인했다.

## Commit

`80e6c1a67126451234af63f7e02cc3bb187148fe`
