# SnowBall 9.21.01

## 2026-09-21 변경 기록

> 이 문서는 2026-09-21 채팅에서 확인·수정한 내용을 버전별로 기록한다.  
> 소스의 실제 변경과 운영 중 발견된 문제를 구분하여 기록한다.

---

## 9.20.8 — AUTO 시작 상태 수정

### 문제
- 서버 재시작 직후 Telegram `/st`에서 자동매매가 ON으로 표시되는 문제가 확인됨.
- 중복 실행 프로세스가 존재하여 서로 다른 서버 프로세스가 상태를 덮어쓰는 문제도 확인됨.

### 수정
- 서버 시작 기본값을 자동매매 OFF(관망)로 변경.
- `OBSERVATION_MODE = True`
- `/auto on` → 자동매매 활성화.
- `/auto off` → 관망모드.
- `/st`가 실제 관망 상태를 표시하도록 수정.
- 엔진 자체는 계속 실행하되 신규 자동매매만 OFF 상태로 시작.

### 운영 확인
- `pgrep -af "python.*server.py"` 결과 서버 프로세스 1개만 유지하도록 조치.

---

## 9.20.9 — Daily Equity 기준값 수정

### 발견된 문제
기존 Equity 기준값이 다음과 같이 같은 거래일에 여러 번 생성됨:

- 00:31 — AUTO_INIT
- 09:04 — AUTO_INIT
- 09:04 — RESTART_SAME_DAY
- 09:08 — RESTART_SAME_DAY
- 09:08 — AUTO_INIT

이 때문에 실제 장 시작 기준이 아닌 다른 시점의 계좌 평가금액이 Daily Equity 기준값으로 사용될 수 있었음.

### 수정
- `update_daily_equity_risk()`에서 Equity 기준값이 없다고 해서 임의로 `AUTO_INIT`하지 않도록 변경.
- 같은 거래일 재시작에서는 기존 Equity 기준값을 다시 캡처하지 않도록 변경.
- 거래일 변경 시 해당 시장의 Equity 상태를 초기화.
- 정규장 시작 시점에 시장별 Equity baseline을 1회 캡처하는 `ensure_session_equity_baseline()` 추가.
- KOR 정규장 기준: 09:00 KST.
- USA 정규장 기준: 09:30 America/New_York.
- 늦게 시작한 경우 `KOR_LATE_START` / `USA_LATE_START`로 기록.

### 운영 확인
- 2026-09-21 09:16:59 KOR 기준값:
  - Equity = ₩1,832,415
  - reason = `KOR_LATE_START`
- 이후 동일 거래일에 기준값이 다시 생성되지 않는 것을 확인.

---

## 9.20.10 — Equity Monitor 정규장 시간 게이트

### 발견된 문제
한국시간 KOR 장중에 USA Equity 계좌를 반복 조회하면서:

```
USA total=$0.00
USA 기준 평가금액을 가져오지 못함
```

메시지가 반복 발생함.

### 수정
`update_daily_equity_risk()`에 정규장 시간 게이트 추가:

- KOR: 09:00~15:30 KST
- USA: 09:30~16:00 America/New_York

정규장 외에는 Equity risk 계좌 조회를 수행하지 않음.

---

## 9.20.11 — USA baseline 교차 호출 차단

### 발견된 문제
9.20.10 이후에도 KOR 모드에서 USA baseline 확인이 계속 호출되는 문제가 로그에서 확인됨.

예:
```
[09:21:39] [USA] 잔고 조회 완료: total=$0.00
[09:21:39] [EQUITY] USA 기준 평가금액을 가져오지 못함
```

### 수정
`ensure_session_equity_baseline()`이 현재 시장 모드와 일치하는 시장만 baseline 처리하도록 변경.

- CURRENT_MODE=KOR → KOR baseline만 처리
- CURRENT_MODE=USA → USA baseline만 처리

또한 USA/KOR baseline의 장 시작 캡처 시간 조건을 원래의 정규장 시작 구간으로 제한.

---

## 9.21.01 — SIGNAL_CONFIRM_COUNT 기본값 2

### 사용자 요청
Google Sheet에 `SIGNAL_CONFIRM_COUNT`가 없을 경우 어떤 기본값을 사용할지 검토.

### 확인 결과
기존 코드에는:

```python
"SIGNAL_CONFIRM_COUNT": 3
```

가 있었고, 실제 Supertrend 확정 로직은:

```python
base_required_count = max(
    2,
    int(LIVE_CONFIG.get("SIGNAL_CONFIRM_COUNT", 2) or 2)
)
```

형태로 동작하고 있었음.

### 변경
1분봉 Supertrend 확인 횟수를 기본 2봉으로 통일.

```python
"SIGNAL_CONFIRM_COUNT": 2
```

Google Sheet에 해당 설정이 없으면 코드 기본값 2를 사용.

### 의미
- 완료 1분봉 1개: 방향 전환 감지
- 완료 1분봉 2개: 동일 방향 확인
- 이후 확정

1분봉 자동매매에서 3봉 확인보다 반응이 빠르도록 설정.

---

## 버전 규칙 변경

2026-09-21부터 버전명은 날짜 기반으로 관리한다.

- 2026-09-21 → `9.21.xx`
- 2026-09-22 → `9.22.xx`
- 2026-10-01 → `10.01.xx`

현재 버전:

```
VERSION = "9.21.01"
```

현재 버전명:

```
9.21.01-SIGNAL-CONFIRM-2
```

---

## 운영상 중요한 현재 상태

### Daily Equity
- KOR 현재 기준값: ₩1,832,415
- 같은 거래일에는 baseline을 다시 캡처하지 않음.
- KOR 장중에 USA Equity를 조회하지 않음.

### Signal Confirmation
- 기본값: 2
- Google Sheet에 값이 없으면: 2
- 명시적으로 다른 값을 Sheet에 넣으면 그 값을 사용.

### 실행 전 확인
서버 재시작 전:

```bash
git pull --ff-only origin main
python3 -m py_compile server.py
```

컴파일 성공 후 서버 실행.

---

## 관련 커밋

- 9.20.7 — Trade Intent / Pre-flight / Risk Gate
- 9.20.8 — AUTO-OFF-STARTUP
- 9.20.9 — Equity Session Baseline
- 9.20.10 — Equity Monitor Gate
- 9.20.11 — Equity Monitor Fix
- 9.21.01 — SIGNAL_CONFIRM_COUNT 기본값 2

## 주의

이 문서는 채팅에서 확인한 운영 문제와 소스 변경 이력을 함께 기록하기 위한 것이다. 실제 운영 환경에서의 계좌 상태나 장중 기준값은 로그를 기준으로 확인한다.
