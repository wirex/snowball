# 11.26.19 — USA SOXX ORB stop, cooldown and event-risk controls

## Hard-stop controls
- A confirmed SOXX initial-risk stop (`EXIT_STOP`) is counted once per strategy-owned position, not once per repeated polling cycle or order retry.
- Default: `USA_SOXX_ORB_MAX_DAILY_STOPS=2`.
- After each hard stop, the engine blocks new entries and scale-ins for 10 minutes by default (`USA_SOXX_ORB_STOP_COOLDOWN_MINUTES=10`).
- After the second hard stop on the same New York trading date, `ENTRY_1`, `ADD_2`, and `ADD_3` remain locked until the next New York trading date.
- The daily stop counter and cooldown timestamp are saved in `usa_soxx_orb_state.json`, so a server restart does not clear them.
- The hard-stop lock only blocks new exposure. It does not block stop retries, partial exits, ATR trailing exits, structure exits, or the 15:50 ET forced close.

## Macro / earnings event blackout
- Built-in FOMC dates: 30 minutes before the 14:00 ET policy event through 90 minutes after (13:30–15:30 ET).
- Built-in CPI dates: 30 minutes before the 08:30 ET release through 120 minutes after (08:00–10:30 ET).
- Event windows block new entry and add signals. Existing positions continue to be risk-managed.
- Built-in official FOMC and BLS CPI dates currently cover the published schedule through 2027.
- NVIDIA's next earnings date was not yet published on its investor-relations earnings page as of 2026-11-26. The engine therefore does not guess a date; add it to the SETTING cell `USA_SOXX_ORB_EVENT_BLACKOUTS` once NVIDIA announces it.

### Google Sheet SETTING keys
| Key | Default | Meaning |
|---|---:|---|
| `USA_SOXX_ORB_MAX_DAILY_STOPS` | `2` | Hard stops allowed per NY trade date |
| `USA_SOXX_ORB_STOP_COOLDOWN_MINUTES` | `10` | New-entry pause after each hard stop |
| `USA_SOXX_ORB_EVENT_BLACKOUT_ENABLED` | `TRUE` | Enable/disable scheduled event windows |
| `USA_SOXX_ORB_EVENT_BLACKOUTS` | `[]` | Additional event windows as JSON array |

Example for an announced NVDA after-hours earnings release:

```json
[
  {
    "name": "NVDA_EARNINGS",
    "start_at": "2027-02-24T15:30:00",
    "end_at": "2027-02-25T10:00:00"
  }
]
```

Times without a UTC offset are interpreted as New York local time. Events may also use `date`, `time`, `pre_minutes`, and `post_minutes` fields.

## Safety and validation
- Deferred scale-in orders are rechecked against daily-stop, cooldown and event locks immediately before execution; stale queued adds are cancelled when a lock is active.
- Risk exits and forced closing are not suppressed by macro-event windows.
- Synthetic tests added for duplicate stop counting, cooldown expiry, next-session reset, built-in CPI/FOMC windows, overnight NVDA custom windows, and entry suppression during an event.
- No live KIS order or broker-fill test was performed.
- GitHub Actions currently reports failure with no job-step/log payload available from the connected GitHub endpoint; therefore this release is not marked CI-passed.

## Version
- `server.py`: `VERSION = "11.26.19"`
