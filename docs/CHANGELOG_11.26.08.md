# 11.26.08 — Unified manual BUY aliases and KOR/USA final close

- /b, /bu, and /buy share one handler. Use /b lev or /b inv; all aliases are identical.
- The former separate /bu,/buy BUY path is removed so all manual entries use max available buying power and the same tracked-position risk manager.
- /manual and /man remain identical. Manual mode defaults OFF.
- /manual on permits actual manual BUY while /auto is OFF. /manual off blocks new entries only; existing positions remain managed.
- Captured HARD_STOP_PERCENT_USA/KOR and PROFIT_PCT thresholds drive automatic stop-loss and take-profit.
- KOR manual positions are submitted for liquidation in the 15:20~15:30 KST close window.
- USA manual positions are submitted for liquidation during final AFTER close (KST 06:50~07:00); USA DAY close is intermediate.
- Manual final-close handling runs before observation-mode virtual close.
- Version: server.py VERSION = "11.26.08".
