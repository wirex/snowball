# CHAT LOG — SnowBall 9.25.4

**날짜:** 2026-09-25  
**대상 버전:** 9.25.4

## 1. 사용자 요구사항

자동매매 ON이면 USA 정규장(REGULAR)에서만 자동매매하고, 자동매매 OFF이면 모든 자동매매를 차단하도록 정책을 명확히 했다.

## 2. USA 세션 정책

```text
DAY       → 자동매매 차단
PREMARKET → 자동매매 차단
REGULAR   → 자동매매 허용
AFTER     → 자동매매 차단
CLOSED    → 자동매매 차단
```

## 3. 자동매매 ON/OFF

자동매매 OFF 상태에서는 모든 자동주문을 차단한다. ON으로 전환해도 현재 세션이 REGULAR가 아니면 자동주문하지 않는다.

## 4. 이중 안전장치

`execute_decision()` 단계와 실제 주문 실행 단계에 세션 게이트를 추가했다. 정규장이 아닌 경우 자동주문은 차단된다.

## 5. 수동 주문

자동매매 세션 게이트는 수동 Telegram 명령 `/sw`, `/buy`, `/sell`을 차단하기 위한 것이 아니다.

## 6. 버전

### 9.25.4

- 자동매매 ON/OFF 마스터 스위치 명확화
- USA REGULAR 세션에서만 자동매매 허용
- DAY/PREMARKET/AFTER/CLOSED 자동주문 차단
- 자동 실행 경로와 실제 주문 경로에 이중 세션 게이트 적용

### Commit

`afee7859aa2ae11276ccb9a650ac423ce913ca63`
