# SnowBall 9.21.03 — GEOPOLITICAL SHOCK

**변경일:** 2026-09-21  
**Production source:** `server.py`

## 1. 변경 목적

지정학적 충격이 발생했을 때 일반적인 Quant/AI 방향 신호만으로 신규 자동매수가 실행되지 않도록 **GEOPOLITICAL SHOCK**를 중앙 Risk Event로 추가했다.

핵심 원칙은 다음과 같다.

- 지정학적 충격은 **자동으로 추정하거나 뉴스만으로 자동 발동하지 않는다.**
- 사용자가 사실관계를 확인한 뒤 Telegram에서 수동으로 Risk Event를 ON/OFF 한다.
- ON 상태에서는 **신규 자동 BUY를 차단**한다.
- 기존 포지션의 **SELL/청산/손절은 허용**한다.
- Telegram의 명시적인 수동 주문(`/buy`, `/sell`, `/sw`)은 기존처럼 허용한다.
- 기존 Quant, Supertrend, AI BRAIN, Gemini 판단 로직 자체는 변경하지 않는다.

## 2. Telegram 명령

### ON

```
/geo on
```

사유를 함께 기록할 수도 있다.

```
/geo on 중국 지정학적 충격 확인
```

### OFF

```
/geo off
```

### 상태 조회

```
/geo
```

또는 `/status`에서도 현재 상태를 확인할 수 있다.

## 3. Risk Gate 적용

자동 BUY 경로에서 다음과 같이 추가 차단한다.

```
GEOPOLITICAL_SHOCK = ON
        ↓
신규 자동 BUY 차단
        ↓
기존 포지션 SELL / 손절 / 청산 허용
```

Risk Gate에 `GEOPOLITICAL_SHOCK` 검사를 추가했고, KIS 주문 전 `execute_order()`에도 마지막 직접 차단을 추가했다.

따라서 `PREFLIGHT_ENABLED` 설정이 변경되더라도 지정학적 충격 차단이 우회되지 않도록 이중 안전장치를 둔다.

## 4. 상태 표시

`/status`에 다음 상태가 추가된다.

```
• GEOPOLITICAL SHOCK: 🟢 OFF (정상)
```

ON이면:

```
• GEOPOLITICAL SHOCK: 🔴 ON | 신규 자동매수 차단 | ...
```

## 5. 기존 시스템과의 관계

이번 버전은 다음 기존 기능을 변경하지 않는다.

- KOR / USA Quant Engine
- Supertrend
- RSI2
- KAMA / ADX / MA20
- AUTO-SR
- AI BRAIN / Gemini
- Final Judge
- Trade Intent
- Pre-flight
- Daily Equity Shutdown
- Stop Loss
- 실제 체결 확인 / Reconciliation

즉 **GEOPOLITICAL SHOCK는 기존 판단을 대체하는 새로운 방향성 신호가 아니라, 그 위에 추가되는 Risk Gate**다.

## 6. 운영 예

지정학적 충격이 공식적으로 확인되어 신규 자동매수를 일시 중단하려는 경우:

```
/geo on 중국 지정학적 이벤트 확인
```

이후:

- BULLISH → 자동 BUY 차단
- BEARISH → 자동 BUY 차단
- 보유 포지션의 위험 청산 → 허용
- 손절 → 허용
- 수동 주문 → 허용

상황이 해소되었다고 판단하면:

```
/geo off
```

## 7. 버전 백업

이전 Production source는 다음 위치에 보관한다.

```
old/server_9.21.02-AI-DISPLAY.py
```

관련 commit:

- 9.21.03 server: `7acfde61bd514f80a6568073d672f62b07ca17d0`
- 9.21.02 backup: `b76b8e035b732fc5ff3fb2287d30523c6c73a8d7`
