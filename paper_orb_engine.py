"""Paper-only 5-minute ORB rules from Zarattini & Aziz (2023; revised 2025).

This module contains pure strategy calculations. It never connects to a broker or
submits orders. Fills are simulated from observed one-minute OHLC bars.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any, Iterable


PAPER_ORB_RISK_FRACTION = 0.01
PAPER_ORB_MAX_LEVERAGE = 4.0
PAPER_ORB_REWARD_R = 10.0
PAPER_ORB_COMMISSION_PER_SHARE = 0.0005


def _finite_number(value: Any) -> float | None:
    try:
        result = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _row_value(row: dict, *keys: str) -> float | None:
    for key in keys:
        value = _finite_number(row.get(key))
        if value is not None:
            return value
    return None


def normalize_minute_rows(
    rows: Iterable[dict], trade_date: str | None = None
) -> list[dict]:
    """Normalize KIS minute rows keyed by YYYYMMDDHHMM (New York exchange time)."""
    selected: dict[str, dict] = {}
    for raw in rows or ():
        if not isinstance(raw, dict):
            continue
        key = "".join(ch for ch in str(raw.get("minute_key") or "") if ch.isdigit())
        if len(key) != 12:
            continue
        if trade_date and key[:8] != str(trade_date):
            continue
        open_price = _row_value(raw, "open", "stck_oprc", "oprc")
        high_price = _row_value(raw, "high", "stck_hgpr", "hgpr")
        low_price = _row_value(raw, "low", "stck_lwpr", "lwpr")
        close_price = _row_value(raw, "close", "stck_prpr", "last")
        if None in (open_price, high_price, low_price, close_price):
            continue
        if min(open_price, high_price, low_price, close_price) <= 0:
            continue
        selected[key] = {
            "minute_key": key,
            "open": open_price,
            "high": max(high_price, open_price, close_price),
            "low": min(low_price, open_price, close_price),
            "close": close_price,
            "volume": max(0.0, _row_value(raw, "volume", "evol", "tvol") or 0.0),
        }
    return [selected[key] for key in sorted(selected)]


def build_opening_range(
    rows: Iterable[dict], trade_date: str, now_ny: datetime
) -> tuple[dict | None, str]:
    """Build the exact 09:30–09:34 ET first five-minute candle."""
    normalized = normalize_minute_rows(rows, trade_date)
    by_hhmm = {row["minute_key"][8:12]: row for row in normalized}
    expected = ("0930", "0931", "0932", "0933", "0934")
    opening_minutes = []
    for hhmm in expected:
        row = by_hhmm.get(hhmm)
        if row is None:
            return None, "OPENING_RANGE_DATA_WAIT"
        bar_start = datetime.strptime(
            f"{trade_date}{hhmm}", "%Y%m%d%H%M"
        ).replace(tzinfo=now_ny.tzinfo)
        if bar_start + timedelta(minutes=1) > now_ny:
            return None, "OPENING_RANGE_NOT_COMPLETE"
        opening_minutes.append(row)

    first_open = opening_minutes[0]["open"]
    first_close = opening_minutes[-1]["close"]
    direction = 1 if first_close > first_open else -1 if first_close < first_open else 0
    opening_range = {
        "trade_date": str(trade_date),
        "start_et": "09:30",
        "end_et": "09:35",
        "open": first_open,
        "high": max(row["high"] for row in opening_minutes),
        "low": min(row["low"] for row in opening_minutes),
        "close": first_close,
        "direction": direction,
        "minute_count": 5,
    }
    return opening_range, ""


def create_position(
    symbol: str,
    opening_range: dict,
    rows: Iterable[dict],
    account_equity: float,
    risk_fraction: float = PAPER_ORB_RISK_FRACTION,
    max_leverage: float = PAPER_ORB_MAX_LEVERAGE,
    reward_r: float = PAPER_ORB_REWARD_R,
    signal_direction: int = 1,
) -> tuple[dict | None, str]:
    """Create a long ETF position from an already selected QQQ direction.

    The market signal is supplied by QQQ. The traded ETF's own opening-range
    low defines long-position risk for both TQQQ and SQQQ. No short sale is
    represented or submitted by this strategy.
    """
    if not isinstance(opening_range, dict):
        return None, "OPENING_RANGE_MISSING"

    normalized = normalize_minute_rows(rows, str(opening_range["trade_date"]))
    entry_bar = next(
        (row for row in normalized if row["minute_key"][8:12] == "0935"),
        None,
    )
    if entry_bar is None:
        return None, "SECOND_CANDLE_OPEN_WAIT"

    equity = _finite_number(account_equity)
    entry_price = _finite_number(entry_bar.get("open"))
    stop_price = _finite_number(opening_range.get("low"))
    if equity is None or equity <= 0 or entry_price is None or entry_price <= 0:
        return None, "INVALID_ACCOUNT_OR_ENTRY_PRICE"
    if stop_price is None or stop_price <= 0:
        return None, "INVALID_STOP_PRICE"

    # TQQQ and SQQQ are both bought long; the QQQ direction only selects which
    # ETF is purchased. The selected ETF's first-candle low is the protective stop.
    risk_per_share = entry_price - stop_price
    if risk_per_share <= 0:
        return None, "NON_POSITIVE_RISK_DISTANCE"

    risk_budget = equity * float(risk_fraction)
    risk_shares = math.floor(risk_budget / risk_per_share)
    leverage_shares = math.floor((equity * float(max_leverage)) / entry_price)
    shares = max(0, min(risk_shares, leverage_shares))
    if shares < 1:
        return None, "POSITION_SIZE_ZERO"

    target_price = entry_price + float(reward_r) * risk_per_share
    if target_price <= 0:
        return None, "INVALID_TARGET_PRICE"

    selected_signal = int(signal_direction or 0)
    position = {
        "symbol": str(symbol).upper(),
        "trade_date": str(opening_range["trade_date"]),
        "side": "LONG",
        "side_sign": 1,
        "signal_direction": selected_signal,
        "signal_source": "QQQ",
        "entry_minute_key": entry_bar["minute_key"],
        "entry_time_et": "09:35",
        "entry_price": float(entry_price),
        "stop_price": float(stop_price),
        "target_price": float(target_price),
        "risk_per_share": float(risk_per_share),
        "reward_r": float(reward_r),
        "shares": int(shares),
        "equity_before": float(equity),
        "risk_budget": float(risk_budget),
        "gross_exposure": float(shares * entry_price),
        "max_leverage": float(max_leverage),
        "risk_fraction": float(risk_fraction),
        "opening_range": dict(opening_range),
        "last_processed_minute": "0934",
    }
    return position, ""


def _minute_is_complete(minute_key: str, now_ny: datetime) -> bool:
    try:
        bar_start = datetime.strptime(minute_key, "%Y%m%d%H%M").replace(
            tzinfo=now_ny.tzinfo
        )
    except (TypeError, ValueError):
        return False
    return bar_start + timedelta(minutes=1) <= now_ny


def find_exit(
    position: dict, rows: Iterable[dict], now_ny: datetime
) -> tuple[dict | None, str]:
    """Find the first stop/10R/EOD exit from completed one-minute bars.

    When stop and target are both touched inside the same 1-minute candle, the
    stop is assumed to execute first (conservative ordering).
    """
    trade_date = str(position.get("trade_date") or "")
    normalized = normalize_minute_rows(rows, trade_date)
    last_processed = str(position.get("last_processed_minute") or "0934")
    side = int(position.get("side_sign") or 0)
    entry_key = str(position.get("entry_minute_key") or "")
    entry_price = float(position["entry_price"])
    stop_price = float(position["stop_price"])
    target_price = float(position["target_price"])

    for bar in normalized:
        key = bar["minute_key"]
        hhmm = key[8:12]
        if key < entry_key or hhmm > "1559" or hhmm <= last_processed:
            continue
        if not _minute_is_complete(key, now_ny):
            continue

        open_price = bar["open"]
        high_price = bar["high"]
        low_price = bar["low"]
        exit_price = None
        reason = ""

        if side > 0:
            if open_price <= stop_price:
                exit_price, reason = open_price, "STOP_GAP"
            elif open_price >= target_price:
                exit_price, reason = open_price, "TARGET_GAP"
            elif low_price <= stop_price:
                exit_price, reason = stop_price, "STOP"
            elif high_price >= target_price:
                exit_price, reason = target_price, "TARGET"
        elif side < 0:
            if open_price >= stop_price:
                exit_price, reason = open_price, "STOP_GAP"
            elif open_price <= target_price:
                exit_price, reason = open_price, "TARGET_GAP"
            elif high_price >= stop_price:
                exit_price, reason = stop_price, "STOP"
            elif low_price <= target_price:
                exit_price, reason = target_price, "TARGET"

        if exit_price is not None:
            return {
                "minute_key": key,
                "time_et": f"{hhmm[:2]}:{hhmm[2:]}",
                "price": float(exit_price),
                "reason": reason,
                "last_processed_minute": key[8:12],
            }, key[8:12]

        last_processed = hhmm
        if hhmm == "1559" and now_ny.strftime("%H%M") >= "1600":
            return {
                "minute_key": key,
                "time_et": "16:00",
                "price": float(bar["close"]),
                "reason": "EOD",
                "last_processed_minute": hhmm,
            }, hhmm

    return None, last_processed


def realize_trade(
    position: dict,
    exit_info: dict,
    commission_per_share: float = PAPER_ORB_COMMISSION_PER_SHARE,
) -> dict:
    """Calculate realized paper P&L with commission on entry and exit shares."""
    side = int(position["side_sign"])
    shares = int(position["shares"])
    entry_price = float(position["entry_price"])
    exit_price = float(exit_info["price"])
    gross_pnl = side * (exit_price - entry_price) * shares
    commission = shares * float(commission_per_share) * 2.0
    net_pnl = gross_pnl - commission
    risk_dollars = float(position["risk_per_share"]) * shares
    equity_before = float(position["equity_before"])
    return {
        "symbol": str(position["symbol"]),
        "trade_date": str(position["trade_date"]),
        "side": str(position["side"]),
        "entry_price": entry_price,
        "exit_price": exit_price,
        "stop_price": float(position["stop_price"]),
        "target_price": float(position["target_price"]),
        "risk_per_share": float(position["risk_per_share"]),
        "shares": shares,
        "gross_exposure": float(position["gross_exposure"]),
        "gross_pnl": gross_pnl,
        "commission": commission,
        "net_pnl": net_pnl,
        "r_multiple": gross_pnl / risk_dollars if risk_dollars > 0 else 0.0,
        "equity_before": equity_before,
        "equity_after": equity_before + net_pnl,
        "exit_reason": str(exit_info["reason"]),
        "exit_time_et": str(exit_info["time_et"]),
        "exit_minute_key": str(exit_info["minute_key"]),
    }
