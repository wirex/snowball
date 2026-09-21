# CHAT LOG — SnowBall 9.21.03

**날짜:** 2026-09-21

## 요청

사용자가 시진핑 사망설과 같은 지정학적 충격이 실제로 발생했을 경우 주식시장에 미칠 영향을 질문했다.

논의 후 다음과 같은 시스템 기능을 추가하기로 했다.

> GEOPOLITICAL SHOCK

## 설계 결정

단순한 뉴스/루머를 시스템이 자동으로 사실로 판단하여 매매 방향을 바꾸지 않는다.

대신 사용자가 사실관계를 확인한 뒤 다음 명령으로 Risk Event를 수동 발동한다.

```
/geo on [사유]
```

발동 시:

- 신규 자동 BUY 차단
- 기존 포지션 SELL 허용
- 손절/청산 허용
- 수동 `/buy`, `/sell`, `/sw` 허용

해제:

```
/geo off
```

상태:

```
/geo
```

## 코드 적용

`server.py`에 다음을 추가했다.

1. `GEOPOLITICAL_SHOCK_ENABLED`
2. `GEOPOLITICAL_SHOCK_REASON`
3. `GEOPOLITICAL_SHOCK_TS`
4. `is_geopolitical_shock_active()`
5. `geopolitical_shock_status_text()`
6. `set_geopolitical_shock()`
7. Telegram `/geo` 명령
8. 중앙 `risk_gate()` 차단 조건
9. `execute_order()`의 KIS 전송 직전 직접 차단
10. `/status` 상태 표시
11. `/help` 명령 안내

이번 변경은 Quant/AI의 방향성 판단 자체를 수정하지 않고 **Risk Gate 계층에만 지정학적 충격 차단을 추가**했다.

## 버전

`9.21.02` → `9.21.03`

파일:

- `server.py`
- `docs/CHANGELOG_9.21.03.md`
- `docs/CHAT_LOG_9.21.03.md`
- `old/server_9.21.02-AI-DISPLAY.py`
