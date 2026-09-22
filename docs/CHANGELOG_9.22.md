# SnowBall 9.22 — Quant / Gemini 최종판단 구조 개선

**변경 기간:** 2026-09-22  
**Production source:** `server.py`  
**최종 문서 버전:** `9.22.12`

## 9.22.13 — QUANT-ONLY 장중 매매 / 4봉 반대색 청산

- 장중 자동매매에서 Gemini 호출 제거
  - Quant 방향 전환 시 Gemini 즉시 호출 제거
  - 5분 주기 Gemini 재평가 제거
  - 장중 `/ai`도 Gemini를 호출하지 않고 Quant/Supertrend만 즉시 재평가
- **KOR/USA 장전 Gemini 호출은 유지**
- `AI_FINAL_DIRECTION`, 기존 Google Sheets 컬럼 구조는 유지
  - 장중 실제 매매 방향은 Quant 방향을 표시
  - D열의 기존 엔진/시장 타입 표시도 그대로 유지
- 실제 장중 매매는 Quant/Supertrend 기준으로 복귀
  - BULLISH → 레버리지
  - BEARISH → 인버스
  - 기존 Pre-flight / Risk Gate / 체결확인 / 일일손실 제한 등 안전장치는 유지
- Supertrend 보유 포지션 보호용 **반대색 4봉 연속 전량청산** 추가
  - 레버리지 보유 + 음봉 4개 연속 → 레버리지 전량 매도
  - 인버스 보유 + 양봉 4개 연속 → 인버스 전량 매도
  - 진행 중 봉은 제외하고 완료봉만 검사
  - 청산 후 60초 재진입 쿨다운
- 기존 장전 전략 및 장전 뉴스 리포트는 변경하지 않음.

## 1. 9.22 계열 변경 개요

9.22 계열에서는 기존 Supertrend 중심 Quant 엔진을 유지하면서, Telegram 명령 및 AI 최종판단 구조를 정리했다.

핵심 방향은 다음과 같다.

- KOR / USA Quant의 기존 **Supertrend 중심 판단 로직은 유지**한다.
- Quant는 데이터 루프에서 약 10초 단위로 계속 판단한다.
- Gemini는 매 루프 호출하지 않고 **실제 최종 의사결정이 필요한 시점에만 호출**한다.
- Quant 방향이 실제로 전환되면 Gemini를 즉시 호출한다.
- Gemini의 최종 방향과 실행 조건은 분리하여 관리한다.
- Gemini가 NEUTRAL이면 5분 후 재평가한다.
- Gemini가 BULLISH/BEARISH이면 같은 Quant 방향이 유지되는 동안 5분 주기 재호출하지 않는다.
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
- 9.22.5: `20c4a1d2eda15759c7f0dd885ee7801f82a2b065`
  - Gemini 신규매매 보류 시 5분 후 재평가
- 9.22.6: `debd4684700cc8aa222f0a1c672859e3b7a67475`
  - 동일 방향에서도 5분 Gemini 재평가 구조
- 9.22.8: `7e4d7091f955cb1142beaae9898f266a5d36d3bb`
  - Gemini 원판단과 실제 실행판단 분리
- 9.22.9: `d38d8489b205939dd904fc0a22d220aa1d0b9f71`
  - Gemini NEUTRAL일 때만 5분 재평가

## 11. 9.22.8 — Gemini 원판단과 실제 실행판단 분리

- Google Sheets `TRADING` E열을 **Gemini 원판단** 기준으로 표시하도록 수정.
- `BULLISH → 매수`, `BEARISH → 매도`, `NEUTRAL → 관망`으로 표시.
- `entry_allowed=False` 또는 재진입 cooldown으로 실제 실행 판단이 `NEUTRAL`이 되어도, Gemini가 최초 판단한 방향은 `AI_ORIGINAL_DIRECTION`에 보존.

## 12. 9.22.9 — Gemini NEUTRAL 5분 재평가

- Quant가 BULLISH/BEARISH로 전환되면 기존대로 Gemini를 즉시 호출.
- Gemini가 BULLISH/BEARISH를 판단한 경우 같은 방향 유지 중에는 5분 주기 재호출하지 않음.
- Gemini가 NEUTRAL을 판단한 경우에만 마지막 호출 후 5분마다 재평가.
- 최초 Gemini 판단이 필요한 경우에는 즉시 호출.
- `server.py` 버전: **9.22.9**

## 13. 9.22.10 — KOR / USA 장중 Gemini 호출 정책 명확화

9.22.9의 실제 운용 구조를 문서로 명확히 기록한다.

### 공통 원칙

**기술신호(Quant)가 먼저 판단하고, Gemini가 그 신호를 확인하는 구조**다.

```
기술 데이터
   ↓
Quant / Supertrend
   ↓
📊 기술신호
   ↓
Gemini
   ↓
AI 최종판단
   ↓
매매 조건 / Risk Gate
```

따라서 Telegram의 다음 메시지:

```
📊 [기술신호]
• 방향: 🟢 상승
• 진입품질: 64.9 (OK)
• Regime: TRENDING_DOWN
```

에서 **방향: 상승은 Gemini 도움 없이 기술 엔진이 산출한 1차 신호**다.

### 🇰🇷 KOR 장중

- 국내시장 장중 Quant가 BULLISH/BEARISH 방향을 판단한다.
- Quant 방향이 실제로 BULLISH ↔ BEARISH 전환되면 Gemini를 즉시 호출한다.
- Gemini가 BULLISH 또는 BEARISH를 판단하면 같은 방향이 유지되는 동안 5분 주기 재호출하지 않는다.
- Gemini가 NEUTRAL이면 5분 후 다시 Gemini에 재평가를 요청한다.
- Quant 방향이 다시 전환되면 5분 타이머와 관계없이 즉시 Gemini를 호출한다.

### 🇺🇸 USA 장중

- 미국시장 장중 Quant가 BULLISH/BEARISH 방향을 판단한다.
- Quant 방향이 실제로 BULLISH ↔ BEARISH 전환되면 Gemini를 즉시 호출한다.
- Gemini가 BULLISH 또는 BEARISH를 판단하면 같은 방향이 유지되는 동안 5분 주기 재호출하지 않는다.
- Gemini가 NEUTRAL이면 5분 후 다시 Gemini에 재평가를 요청한다.
- Quant 방향이 다시 전환되면 5분 타이머와 관계없이 즉시 Gemini를 호출한다.

### 장전과 장중의 구분

장전 Gemini 판단 로직은 장중 Gemini 호출과 별도의 정책이다.

- **장중:** Quant 기술신호를 기반으로 필요 시 Gemini 확인
- **장전:** 별도의 장전 Gemini 판단 스케줄에 따라 호출
- 장전 호출이 있다고 해서 장중 Gemini가 계속 주기적으로 호출되는 것은 아니다.

### 최종 정리

```
[KOR 장중] ─┐
             ├─ Quant 기술신호 → Gemini → AI 판단
[USA 장중] ─┘

Quant 방향 전환
      ↓
Gemini 즉시

Gemini = BULLISH / BEARISH
      ↓
같은 방향 유지 → 추가 5분 호출 없음

Gemini = NEUTRAL
      ↓
5분 후 Gemini 재평가

Quant 방향 재전환
      ↓
5분 대기 없이 Gemini 즉시
```

**핵심:** KOR과 USA 모두 장중에는 **Quant가 먼저 기술적 방향을 만들고, Gemini는 그 방향을 확인/판단하는 역할**을 한다.

---

## 14. 운영상 주의

- Gemini 호출은 Quant 약 10초 판단 루프와 동일한 빈도로 실행되는 기능이 아니다.
- Gemini BULLISH/BEARISH 상태에서는 같은 방향이 유지되는 한 5분 주기 호출을 하지 않는다.
- Gemini NEUTRAL 상태에서만 5분 재평가가 발생한다.
- 실제 주문은 Gemini 판단만으로 즉시 실행되는 것이 아니라 기존 포지션/신호/쿨다운/Risk Gate/Pre-flight/체결확인 로직에 의해 별도로 통제된다.


## 15. 9.22.11 — Google Sheets E열을 실제 매매 행동으로 표시

기존 E열은 Gemini의 원판단 방향만 보고 `BULLISH → 매수`, `BEARISH → 매도`로 표시했다. 이 방식은 **하락 방향이지만 진입이 차단된 경우에도 매수 행동처럼 보이는 문제**가 있었다.

예:

```text
🧠 [AI 판단] KOR
• 의견: 🔴 하락
• 매매: ⏸️ 인버스 매수 대기
```

이 경우 Google Sheets E열도 `매도`가 아니라 **`인버스 매수 대기`**로 표시하도록 변경했다.

### E열 표시 기준

- BULLISH + 진입 허용 → **레버리지 매수**
- BULLISH + 진입 차단 → **레버리지 매수 대기**
- BEARISH + 진입 허용 → **인버스 매수**
- BEARISH + 진입 차단 → **인버스 매수 대기**
- NEUTRAL → **관망**

즉 E열은 더 이상 단순히 **AI 방향**을 표시하지 않고, Telegram의 `• 매매:` 항목과 동일하게 **현재 실제 매매 행동**을 표시한다.

### 9.22.11 Commit

`d313252d8af5cbd6ab9cba91738ac5c2db7e2d0d`


## 16. 9.22.12 — /ai 수동 명령을 장중 5분 Gemini 재평가와 동일하게 통합

기존 /ai는 장전 Gemini 리포트(send_premarket_bias)를 호출했다.

9.22.12부터 /ai는 현재 Quant 기술신호를 먼저 계산한 뒤 Gemini AI BRAIN을 즉시 1회 재평가한다.

### 동작

- /ai → 현재 시장의 Quant → Gemini 즉시 재평가
- /ai kor → KOR 강제 재평가
- /ai usa → USA 강제 재평가
- 자동 5분 주기를 기다리지 않고 명령 즉시 Gemini 호출
- AI_BRAIN_LAST_TS를 즉시 갱신하여 중복 호출 방지
- Gemini NEUTRAL → 기존 정책대로 다음 5분 재평가 대상
- Gemini BULLISH/BEARISH → 기존 정책대로 같은 방향 유지 중 자동 5분 재호출 없음
- Gemini 결과의 entry_allowed, Risk Gate, Pre-flight 등 기존 실행 경로를 그대로 사용
- 자동매매 ON + 정규장이면 /ai 결과도 execute_decision()을 통해 실제 자동매매 판단에 반영
- 장외/장전 또는 자동매매 OFF에서는 분석만 수행하며 신규 실주문은 실행하지 않음

즉 /ai는 별도의 다른 Gemini 질문이 아니라 장중 자동 AI BRAIN을 사용자가 즉시 수동 호출하는 명령으로 통일된다.

### Commit

server.py 9.22.12: f4ad172a4705976759090044e4c3a643e46df7f1
