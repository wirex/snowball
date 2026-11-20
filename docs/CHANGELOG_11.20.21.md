# SnowBall 11.20.21

## Separate session lifecycle Telegram messages

- USA/KOR session transitions now send the prior session END and next session START as separate Telegram messages.
- Each message contains its own session title, session time, and KST detection timestamp.
- The USA PREMARKET START message retains the SnowBall version line.
- Track successful delivery by transition part. If END succeeds but START fails (or vice versa), retry only the failed part after 30 seconds.
- Record each Telegram message independently in the TRADING sheet.
- Preserve session detection, session timing, direction state, trading, AUTO/session gates, order execution, and risk controls.
