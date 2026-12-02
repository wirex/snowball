# 12.02.44 — Close SQLite test fixture connection

## Test cleanup
- Explicitly close the raw SQLite connection used to create the early-preview schema fixture.
- Commit the fixture DDL before closing so the schema is available to the migration test.
- Avoid relying on the `sqlite3.Connection` context manager for connection lifetime; it handles transaction boundaries but does not close the connection.

## Preserved behavior
- No production database, collector, scoring, session, order, or risk behavior changes.
- The 12.02.43 age-independent USA route diagnostics test alignment remains in place.

## Validation
- The user-reported ResourceWarning was traced to the unclosed test fixture connection.
- The explicit close is added in this release; rerun `python3 -m unittest discover -s tests -p "test_market_data_runtime.py"` to verify both the test fix and warning removal.
