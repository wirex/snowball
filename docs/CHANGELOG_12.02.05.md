# 12.02.05 — Restore timezone for KIS USA ETF collection

## Root cause

The KIS USA instrument snapshot functions are rebound to the shared `server.py` global namespace by `bind_server_function`. They use `timezone.utc`, but PR #110 removed `timezone` from the `server.py` datetime import. Every ETF collector therefore failed before its KIS request with `NameError: name 'timezone' is not defined`.

## Fix

- Restore `timezone` to the `server.py` datetime import.
- Align `server.py` and `decision_engine.py` at `VERSION = "12.02.05"`.
- Add a regression test that parses the server import and runs the rebound collector preflight for QQQ, SOXX, VIXY, USO, IEF, and UUP without making network requests.

## Validation

- Run market-data runtime tests and Decision Engine startup tests.
- Run the full unit suite and PR compile checks before merging.
- This change fixes the identified NameError. It does not by itself prove KIS credentials, exchange permissions, or each ticker's API response are valid.
