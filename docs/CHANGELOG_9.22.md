# SnowBall 9.22 — Quant / Gemini 최종판단 구조 개선

**변경 기간:** 2026-09-22  
**Production source:** `server.py`  
**최종 버전:** `9.22.6`

## 1. 9.22 계열 변경 개요

9.22 계열에서는 기존 Supertrend 중심 Quant 엔진을 유지하면서, Telegram 명령 및 AI 최종판단 구조를 정리했다.

핵심 방향은 다음과 같다.

- KOR / USA Quant의 기존 **Supertrend 중심 판단 로직은 유지**한다.
- Quant는 데이터 루프에서 약 10초 단위로 계속 판단한다.
- Gemini는 매 루프 호출하지 않고 **실제 최종 의사결정이 필요한 시점에만 호출**한다.
- Quant 방향이 실제로 전환되면 Gemini를 즉시 호출한다.
- Gemini가 신규매매를 보류하면 같은 Quant 방향이 유지되어도 기본 5분 후 다시 Gemini로 재평가한다.
- Gemini의 최종 방향이 자동매매의 최종 방향으로 사용된다.
- 기존 Risk Gate / Pre-flight / 체결 확인 구조는 유지한다.

## 2. 9.22.1 — 기존 시스템 상태 및 최종판단 표시 정리

9.22.1 계열에서는 실제 운용 중인 시장/엔진 상태가 시스템 표시와 일치하도록 정리하는 작업을 진행했다.

주요 방향:

- KOR / USA 시장모드와 실제 엔진 상태 표시를 분리한다.
- 실제 운용 엔진은 Supertrend 중심으로 유지한다.
- `TREND_DIRECTION`, `MARKET_TYPE`, AI 최종판정 관련 표시가 실제 내부 상태를 따라가도록 수정했다.
- 기존 Supertrend / RSI2 / KAMA / ADX / MA20 / AUTO-SR 등 보조 필터 체계는 유지한다.

## 3. 9.22.2 — /sw 안전성 강화

`/sw` 명령은 현재 시장의 관리 대상 LEV/INV 페어만 전환하도록 제한했다.

### KOR

```
069500 ↔ 114800
```

### USA

```
SOXL ↔ SOXS
```

주요 안전 개선:

- 현재 시장의 관리 대상 종목 이외의 보유종목은 `/sw` 전환 과정에서 매도하지 않는다.
- LEV/INV 매도 후 체결/잔량을 다시 확인한다.
- 관리 대상 포지션의 잔량이 남아 있으면 목표 포지션 매수를 진행하지 않도록 보호한다.
- 따라서 NVDA, AAPL, 삼성전자 등 비관리 종목은 `/sw` 전환 때문에 임의로 매도하지 않는다.

## 4. 9.22.3 — Quant 빠른 판단 + Gemini 최종판단

### 기존 구조

기존에는 Quant의 실제 방향 전환(`real_flip`)이 발생한 경우를 중심으로 Gemini를 호출했다.

### 변경 구조

9.22.3에서는 다음과 같이 변경했다.

```
Quant (약 10초마다)
      ↓
BULLISH / BEARISH 지속 판단
      ↓
 ┌─────────────────────────────┐
 │ 방향 전환       → Gemini 즉시 │
 │ 같은 방향 60초 경과 → Gemini │
 │                  재확인       │
 └─────────────────────────────┘
      ↓
Gemini 최종 방향
      ↓
자동매매 실행
```

새 설정:

```
AI_BRAIN_REFRESH_SEC = 60
```

즉:

1. **Quant는 빠르게 계속 계산**
2. **Gemini는 불필요하게 매 10초마다 호출하지 않음**
3. **방향 전환은 즉시 Gemini 확인**
4. **같은 방향이 지속되면 60초마다 Gemini 재평가**
5. **Gemini 최종 방향을 실제 자동매매 판단에 사용**

## 5. 9.22.4 — Gemini 호출을 Quant 방향 전환 시로 제한

9.22.3 운영에서 동일 방향 60초마다 Gemini를 재호출하는 빈도가 너무 높다고 판단하여, Gemini 호출 정책을 **Quant 실제 방향 전환 시 1회 호출**로 변경했다.

- BULLISH → BULLISH: Gemini 호출 없음
- BEARISH → BEARISH: Gemini 호출 없음
- BULLISH → BEARISH: Gemini 즉시 호출
- BEARISH → BULLISH: Gemini 즉시 호출
- AI_BRAIN_REFRESH_SEC 기반 동일방향 주기 호출 제거
- Quant의 약 10초 주기 판단 자체는 그대로 유지
- Gemini 최종 방향, Risk Gate / Pre-flight / 체결 확인 구조는 유지

## 6. Quant 엔진은 무엇인가?

9.22에서도 기존 Quant 알고리즘의 중심은 **Supertrend**다.

### KOR

- Supertrend 주 엔진
- RSI2 보조 필터
- KAMA / ADX
- MA20 필터
- EARLY_BEARISH
- AUTO-SR
- 기타 기존 확인봉/변동폭 조건

### USA

- Supertrend 주 엔진
- RSI2 보조 엔진
- KAMA / ADX
- MA20 필터
- EARLY_BEARISH
- AUTO-SR
- USA 전용 완료봉 확인 조건

따라서 9.22에서 Quant 알고리즘 자체를 Gemini로 대체한 것이 아니다.

**Quant = 기술적 시장 방향 후보**

**Gemini = 외부시장상황/리스크를 반영한 최종판단**

## 7. Gemini 최종판단 원칙

9.22의 AI 구조에서는 Gemini가 자동매매의 최종 방향 결정에 실제로 참여한다.

기본 개념:

```
Quant 후보
   +
Gemini 시장판단
   ↓
AI FINAL DIRECTION
   ↓
Trade Intent
   ↓
Pre-flight
   ↓
Risk Gate
   ↓
KIS 주문
   ↓
체결 확인
```

Gemini가 실패하면 Quant 단독으로 자동매매를 강행하지 않고 신규 자동매매를 보류하는 기존 안전정책을 유지한다.

## 8. 자동매수 분할

기존 분할매수 구조도 유지한다.

```
1차 70%
   ↓
20초 대기
   ↓
방향 유효성 재확인
   ↓
2차 30%
```

2차 진입 시 AI 최종방향과 현재 방향 유효성을 다시 확인하도록 되어 있다.

## 9. GEOPOLITICAL SHOCK와의 관계

9.21.03에서 추가한 `GEOPOLITICAL SHOCK` Risk Gate는 9.22에서도 유지한다.

```
Quant
  ↓
Gemini
  ↓
Risk Gate
  ├─ 정상 → 신규 BUY 가능
  └─ GEOPOLITICAL SHOCK ON → 신규 자동 BUY 차단
```

기존 포지션의 SELL / 손절 / 청산은 허용하고, 명시적 수동 주문은 기존 정책을 따른다.

## 10. 주요 버전 / Commit

- 9.22.2: `c80155afcf3daed465ac8114747ebfa84fbcc228`
  - `/sw`를 관리 대상 LEV/INV 페어만 전환하도록 수정
- 9.22.3: `7f0a12fd264cec96435f8663254667bc020f2c93`
  - Quant 약 10초 판단 + Gemini 최종판단 구조 도입
- 9.22.4: `82b4c84b5a7c9f8fee60b852ed318528950d9e92`
  - 동일 방향 60초 Gemini 재호출 제거
  - Quant 실제 방향 전환 시에만 Gemini 호출
  - Gemini 최종판단을 실제 자동매매 방향으로 사용

## 11. 운영상 주의

9.22.3에서 Gemini 호출 빈도는 줄였지만, **주문 자체가 60초마다 반복된다는 의미는 아니다.**

Gemini의 주기적 재평가는 최종 방향을 최신 상태로 갱신하기 위한 것이며, 실제 주문은 기존 포지션/신호/쿨다운/Risk Gate/체결확인 로직에 의해 별도로 통제된다.


## 12. 9.22.5 — 신규매매 보류 5분 후 Gemini 재평가

9.22.4의 방향 전환 즉시 호출 정책을 유지하면서, Gemini가 **신규매매 보류**를 결정한 경우 같은 방향이 계속 유지되어도 5분 후 재평가하도록 수정했다.

- BULLISH → Gemini → 신규매매 보류 → 5분 후 재평가
- BEARISH → Gemini → 신규매매 보류 → 5분 후 재평가
- 재평가에서도 보류하면 다시 5분 후 재평가
- Quant 방향이 BULLISH ↔ BEARISH로 바뀌면 5분을 기다리지 않고 즉시 Gemini 호출
- Quant 자체는 약 10초마다 계속 계산
- 5분 재평가는 신규 진입 Gate 해제를 위한 재판단이며, 주문을 5분마다 반복 실행하는 기능이 아니다.

Commit: `20c4a1d2eda15759c7f0dd885ee7801f82a2b065`


## 13. 9.22.6 — 동일 방향에서도 5분마다 Gemini 재평가

9.22.5의 문제는 5분 재평가가 이전 Gemini가 신규매매를 보류한 경우에만 동작한다는 점이었다. 따라서 Quant가 계속 BULLISH 또는 BEARISH를 유지해도 Gemini 호출 자체가 발생하지 않는 상황이 생길 수 있었다.

9.22.6에서는 Gemini 호출 기준을 AI_BRAIN_BLOCKED_KEY가 아니라 AI_BRAIN_LAST_TS 기반 시간 간격으로 변경했다.

- Quant 방향 전환(BULLISH ↔ BEARISH) → Gemini **즉시 호출**
- 동일 방향 지속 → 마지막 Gemini 호출 후 **5분마다 재평가**
- 첫 유효 BULLISH/BEARISH 신호이고 Gemini 호출 이력이 없으면 → **즉시 호출**
- 이전 Gemini가 신규매매를 허용했는지 보류했는지와 관계없이 5분 타이머 적용
- Gemini API 오류/JSON 오류가 발생해도 호출 시각을 기록하여 약 10초 Quant 루프에서 연속 재호출하지 않음
- 시초 관망(`open_quiet`) 및 유효하지 않은 신호에서는 Gemini 호출하지 않음

즉 최종 구조는 다음과 같다.

```text
Quant 약 10초
    ↓
BULLISH / BEARISH
    ├─ 방향 전환 → Gemini 즉시
    └─ 같은 방향 → 마지막 Gemini + 5분 → Gemini 재평가
                         ↓
                    다시 5분 후 반복
```

### 9.22.6 Commit

`debd4684700cc8aa222f0a1c672859e3b7a67475`


## 9.22.8 — Gemini 원판단과 실제 실행판단 분리

- Google Sheets `TRADING` E열을 **Gemini 원판단** 기준으로 표시하도록 수정.
- `BULLISH → 매수`, `BEARISH → 매도`, `NEUTRAL → 관망`으로 표시.
- `entry_allowed=False` 또는 재진입 cooldown으로 실제 실행 판단이 `NEUTRAL`이 되어도, Gemini가 최초 판단한 방향은 `AI_ORIGINAL_DIRECTION`에 보존.
- `server.py` 버전: **9.22.8**


## 9.22.9 — Gemini NEUTRAL 5분 재평가

- Quant가 BULLISH/BEARISH로 전환되면 기존대로 Gemini를 즉시 호출.
- Gemini가 BULLISH/BEARISH를 판단한 경우 같은 방향 유지 중에는 5분 주기 재호출하지 않음.
- Gemini가 NEUTRAL을 판단한 경우에만 마지막 호출 후 5분마다 재평가.
- 최초 Gemini 판단이 필요한 경우에는 즉시 호출.
- `server.py` 버전: **9.22.9**
