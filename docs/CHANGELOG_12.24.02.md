# 12.24.02 — USA AUTO trading start at 10:00 KST

## Change

- Change the USA fallback order-window opening from 11:00 to 10:00 KST.
- Set the in-source `REGULAR_TRADING_HOURS_OPEN_USA` fallback to `1000`, matching the SETTING worksheet value.
- Keep U.S. daylight-time conversion from opening earlier than 10:00 KST, the supported KIS DAY start.
- Allow the automatic order session gate to accept BUY/SELL during the 10:00~11:00 KST KIS DAY interval on eligible U.S. trading weekdays.
- Preserve the existing 09:50~10:00 KST AFTER sell-only window, U.S. holiday/weekend blocks, supported-session checks, AUTO authorization, broker quote/balance/order checks, and risk protections.

## Regression coverage

- Update the default trade-window expectation to 10:00 KST.
- Verify BUY is allowed at 10:00 and 10:59 KST in the standard-time KIS DAY window.
- Verify the automatic session gate accepts the 10:00 KST KIS DAY start.
- Keep the DST, holiday, weekend, sell-only, and close-deadline regression cases.

## Validation

- Source and regression-test changes were committed to `main`.
- The test suite was not executed in this change session.
