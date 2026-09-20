# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Overview

The current production entry point is `server.py`. The system combines market-data analysis, Supertrend-based signal generation, risk controls, order execution, execution verification, Google Sheets configuration/logging, Telegram control, and AI-assisted trade decisions.

## Supported Markets

| Market | Long / Leveraged | Inverse |
|---|---|---|
| KOR | KODEX 200 (`069500`) | KODEX Inverse 2X (`114800`) |
| USA | SOXL | SOXS |

## Main Components

### Quant / Signal Engine
- KOR / USA market engines
- Supertrend-based trend detection
- Completed-bar confirmation
- RSI2 as a supplementary filter
- KAMA / ADX and MA20 filters
- Early bearish detection
- Automatic support / resistance assistance
- Market-specific parameters

### Risk & Execution
- Hard / soft stop controls
- Trend-exit confirmation
- Daily loss protection
- Consecutive-loss protection
- Stop-loss cooldown
- Split-buy execution
- Order-fill verification and reconciliation
- KIS API request protection
- Access-token cooldown protection

### AI BRAIN

AI BRAIN is used as a verification and risk-control layer around the quantitative decision.

- Quant direction and AI direction are evaluated together
- Opposing AI/Quant directions can block a trade
- Confidence and entry-quality thresholds are applied
- AI-only entry is disabled by default
- Gemini is used for AI analysis where configured
- Trade Journal and AI Trade Review provide historical execution context

### Integrations

- Korea Investment Securities (KIS) Open API
- Google Sheets
  - `SETTING` for live configuration
  - `TRADING` for trading logs
- Telegram Bot
- Gemini API

## Repository Structure

```text
snowball/
├── server.py                 # Current production source
├── README.md                 # Project overview
├── docs/                     # Documentation and CHANGELOG files
├── old/                      # Archived previous server sources
└── ...
```

The `old/` directory contains historical source snapshots and is not the production entry point.

## Current Version

**9.20.7**

The current release adds a centralized Trade Intent → Pre-flight → Risk Gate layer before execution, while retaining the existing KIS fill verification/reconciliation flow. Google Sheets 429 protection and KIS AccessToken request cooldown protection remain included.

See the version history in `docs/`.

## Runtime

The production server is designed to run in the user's local trading environment and uses local configuration/state files such as:

- `config.json`
- `service_account.json`
- `trading_state.json`
- `trading_history.db`
- `trade_journal.json`
- `ai_trade_review.json`

Credentials and local runtime state should not be committed to the repository.

## Important

This project is an automated trading system. Trading involves the risk of loss. Configuration changes should be tested before being used with live orders.

## Development

Before starting the server locally:

```bash
cd /Users/wirex/src/trading
git pull --ff-only origin main
python3 -m py_compile server.py
python3 -u server.py
```
