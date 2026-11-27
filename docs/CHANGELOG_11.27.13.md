# 11.27.13 — Prefix USA EMA trade alerts with the market tag

- USA EMA trade alerts now place `[USA]` before `[매매]` in the title.
- The repeated `| USA` suffix is removed from that USA title; the session label remains.
- KOR EMA trade alert titles retain their existing format.
- Updated the source version, README current-version label, and version regression assertions.
- Added a title-normalization regression test for the `[USA] [매매]` heading.

## Validation

- Verified in `server.py`: `VERSION = "11.27.13"`.
- Verified the USA title builder and KOR-preserving branch in source.
- The Python test suite was not executed from this GitHub editing session.
