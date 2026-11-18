# Changelog — 11.18.18

- Updated Telegram direction evidence to explicitly state that countertrend 5-minute CHoCH is warning-only.
- Clarified that an opposite confirmed 5-minute BOS is ordinarily an exit-only risk action and does not buy the opposite ETF.
- Kept the separate 60-bar fast-reversal exception: an opposite ETF switch is allowed only when the strong completed-1m impulse/volume FAST evaluation, 60-bar range break, EMA alignment, and fresh same-direction 5-minute BOS all pass.
- Updated source VERSION, README, and this changelog.

GitHub Actions validation for the preceding 11.18.17 policy/test corrections completed successfully. This 11.18.18 commit is submitted for a fresh compile and unit-test run.
