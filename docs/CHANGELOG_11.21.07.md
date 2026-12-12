# CHANGELOG 11.21.07 — USA Emergency Hard Stop 5%

## 변경 목적
미국 거래의 SOXL/SOXS는 3배 레버리지 ETF이므로, 고정 비율 손절은 일반적인 가격 흔들림에 민감하게 반응하지 않도록 비상 안전장치 수준으로 둔다.

## 변경 사항
- `HARD_STOP_PERCENT_USA` 기본값을 **1.00% → 5.00%**로 상향.
- Google Sheets 값이 없거나 빈 값일 때 사용하는 parser fallback도 5.00%로 변경.
- TRADING 로그의 설정값 표시 fallback과 실제 Hard Stop 감시부의 fallback도 5.00%로 통일.
- KOR `HARD_STOP_PERCENT`는 0.40%로 유지.
- 소프트 손절은 11.21.06에서 제거한 상태를 유지한다.

## Google Sheets에서 직접 변경할 값
SETTING 탭의 기존 `HARD_STOP_PERCENT_USA` 셀을 **5.00**으로 바꿔야 한다.

중요: Google Sheets에 이미 저장된 숫자는 코드의 기본값보다 우선한다. 따라서 셀에 1.00 또는 2.00이 남아 있으면 그 값이 계속 적용된다. 실제 Google Sheets 문서는 이 커밋에서 직접 수정하지 않았다.

## 적용 범위와 주의
- 미국 DAY / PREMARKET / REGULAR / AFTER의 기존 비상 Hard Stop 감시에 동일하게 적용된다.
- 손절 판정은 보유 종목의 실제 매입 평단 대비 손실률 기준이다.
- 감시 주기는 기존 15초다. 가격 급변이나 갭이 발생하면 실제 매도 체결 손실이 5%를 넘을 수 있으며, 5%는 체결가를 보장하는 손실 한도가 아니다.
