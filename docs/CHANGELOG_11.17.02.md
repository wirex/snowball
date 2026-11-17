# Changelog — 11.17.02

## Fix state restoration and remove orphaned scheduled AI calls

- Define `saved_ai_direction` from the saved `AI_FINAL_DIRECTION`, falling back to `AI_TREND_DIRECTION` and then `NEUTRAL`, before restoring the legacy AI status fields. This prevents `apply_saved_engine_state()` from aborting with a `NameError` and allows the rest of the USA/KOR engine state to restore.
- Remove the KOR and USA automatic pre-open Local AI scheduling blocks. The current source has no implementation for the referenced one-shot claim or worker functions, and the system is configured for manual-only `/ai`.
- Preserve KOR premarket market-data snapshot collection. USA premarket snapshot collection remains disabled as before.
- No change to EMA520 direction calculations, the 3-vote swing confirmation, trading orders, AUTO state, stop-loss, or session windows.

## Validation

- Add regression tests confirming the restored AI direction is defined before use.
- Add regression tests confirming automatic pre-open AI scheduler references are absent while KOR snapshot collection remains.
- Source version is `VERSION = "11.17.02"`.
