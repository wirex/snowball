# 11.23.05 — Fix risk-exit Telegram line breaks

## Summary

- Fix the risk-exit Telegram message template shared by the 1-minute EMA countertrend exit and the 5-minute opposite-BOS exit.
- Replace double-escaped newline sequences with real Python newline escapes so Telegram displays each field on a separate line instead of showing the literal \\n characters.
- Keep the risk trigger rules, direction handling, exit-only order routing, and manual-protected position exclusions unchanged.

## Validation

- Add a regression test that inspects the parsed message template and verifies it contains actual newline characters, not literal backslash-n text.
- Run the full unit-test suite and confirm the GitHub Actions result before treating this version as verified.
