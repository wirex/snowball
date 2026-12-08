# -*- coding: utf-8 -*-
"""KIS ETF snapshot contract and completed-bar trend helpers for the SnowBall Decision Engine."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from usa_market_time import usa_session_from_kst




from forecast_engine import (
    USA_TREND_MIN_COMPLETED_5M_BARS,
    SIMPLE_KOR_WEIGHTS,
    SIMPLE_US_WEIGHTS,
    _aggregate_completed_five_minute_bars as _aggregate_usa_five_minute_bars,
    _normalize_native_five_minute_bars as _normalize_native_usa_five_minute_bars,
    analyze_completed_trend,
    score_kor_decision,
    score_usa_decision,
)

# Backward-compatible name for callers/tests; implementation is the shared engine.
analyze_usa_trend = analyze_completed_trend


def _number(value, default=None):
    try:
        if value is None:
            return default
        result = float(value)
        if not math.isfinite(result):
            return default
        return result
    except (TypeError, ValueError, OverflowError):
        return default



def analyze_completed_close_points(points, now_ts=None, input_interval_minutes=1):
    """Score close-only timestamped samples through the shared completed-bar engine.

    Yahoo KRW=X exposes minute closes rather than OHLC. Each completed source
    sample is therefore represented as a flat OHLC candle at its observed
    close. Real timestamps are preserved, the forming interval is excluded,
    and the common analyzer still rejects incomplete five-minute buckets.
    """
    now_value = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    interval = max(1, int(_number(input_interval_minutes, 1)))
    interval_seconds = interval * 60.0
    by_timestamp = {}
    for item in list(points or [])[-3000:]:
        if not isinstance(item, dict):
            continue
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or stamp <= 0 or close <= 0:
            continue
        if stamp + interval_seconds > now_value:
            continue
        by_timestamp[stamp] = {
            "timestamp": stamp,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
        }
    completed_rows = [by_timestamp[key] for key in sorted(by_timestamp)]
    result = analyze_usa_trend(
        completed_rows,
        input_interval_minutes=interval,
    )
    result["source_bar_type"] = "CLOSE_ONLY_FLAT_OHLC"
    result["completed_source_bars"] = len(completed_rows)
    return result



def _clamp(value, low=-1.0, high=1.0):
    value = _number(value, 0.0)
    return max(low, min(high, value))


def _pct_change(current, reference):
    current = _number(current)
    reference = _number(reference)
    if current is None or reference is None or reference <= 0:
        return None
    return (current / reference - 1.0) * 100.0



def usa_market_cycle_key(timestamp):
    """Return the KST trade-cycle key shared by DAY, PREMARKET, REGULAR, and AFTER.

    Regular/AFTER bars after KST midnight belong to the preceding KST
    DAYMARKET/PREMARKET cycle. GAP and CLOSED bars are excluded.
    """
    stamp = _number(timestamp)
    if stamp is None:
        return ""
    local_kst = datetime.fromtimestamp(
        stamp, timezone.utc
    ).astimezone(ZoneInfo("Asia/Seoul"))
    session = usa_session_from_kst(local_kst)
    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return ""
    trade_date = local_kst.date()
    if session in {"REGULAR", "AFTER"} and local_kst.hour < 10:
        trade_date -= timedelta(days=1)
    return trade_date.isoformat()


def merge_usa_market_session_bars(
    existing_bars, incoming_bars, now_ts=None, max_bars=240,
):
    """Merge completed 5m bars from one DAY→PREMARKET→REGULAR trading cycle.

    Exchange handoffs are joined by absolute timestamps. Real missing 5m
    buckets are deliberately preserved as gaps and are not synthesized.
    """
    now_value = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    target_key = usa_market_cycle_key(now_value)
    if not target_key:
        return []
    by_bucket = {}
    for source_rows in (existing_bars or [], incoming_bars or []):
        for item in list(source_rows or []):
            if not isinstance(item, dict):
                continue
            stamp = _number(item.get("timestamp"))
            close = _number(item.get("close"))
            if stamp is None or close is None or close <= 0:
                continue
            # Persist completed native 5m candles only.
            if stamp + 300.0 > now_value:
                continue
            if usa_market_cycle_key(stamp) != target_key:
                continue
            high = _number(item.get("high"), close)
            low = _number(item.get("low"), close)
            open_price = _number(item.get("open"), close)
            volume = _number(item.get("volume"), 0.0) or 0.0
            bucket = int(stamp // 300.0)
            by_bucket[bucket] = {
                "timestamp": stamp,
                "open": open_price if open_price is not None else close,
                "high": max(close, high if high is not None else close),
                "low": min(close, low if low is not None else close),
                "close": close,
                "volume": max(0.0, volume),
            }
    limit = max(49, int(_number(max_bars, 240) or 240))
    return [by_bucket[key] for key in sorted(by_bucket)][-limit:]


def _usa_regular_close_clock(session_date):
    """Known U.S. equity early closes; regular close otherwise defaults to 16:00 ET."""
    day = session_date.date() if isinstance(session_date, datetime) else session_date
    first_november = datetime(day.year, 11, 1)
    thanksgiving = first_november + timedelta(
        days=(3 - first_november.weekday()) % 7 + 21
    )
    black_friday = (thanksgiving + timedelta(days=1)).date()
    if day == black_friday:
        return (13, 0)
    # NYSE/Nasdaq Christmas Eve early close when Dec. 24 is a business weekday.
    if day.month == 12 and day.day == 24 and day.weekday() < 4:
        return (13, 0)
    return (16, 0)


def build_usa_intraday_snapshot_from_bars(
    bars, now_ts=None, bar_interval_minutes=1, source="KIS",
    trend_history_bars=None,
):
    """Build the Decision Engine snapshot contract from normalized KIS OHLC bars.

    Timestamp is the New York-local candle opening instant expressed as Unix time.
    Only fully elapsed candles are retained. KIS 5-minute bars bypass the 1m
    aggregation path but still require contiguous 5-minute buckets.
    """
    now_ts = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    interval_minutes = max(1, int(_number(bar_interval_minutes, 1)))
    interval_seconds = interval_minutes * 60.0
    normalized = []
    for item in list(bars or []):
        if not isinstance(item, dict):
            continue
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or close <= 0:
            continue
        if stamp + interval_seconds > now_ts:
            continue
        high = _number(item.get("high"), close)
        low = _number(item.get("low"), close)
        open_price = _number(item.get("open"), close)
        volume = _number(item.get("volume"), 0.0) or 0.0
        normalized.append({
            "timestamp": stamp,
            "open": open_price if open_price is not None else close,
            "high": max(close, high if high is not None else close),
            "low": min(close, low if low is not None else close),
            "close": close,
            "volume": max(0.0, volume),
        })
    normalized.sort(key=lambda row: row["timestamp"])
    by_timestamp = {row["timestamp"]: row for row in normalized}
    normalized = [by_timestamp[key] for key in sorted(by_timestamp)][-1200:]
    if not normalized:
        raise ValueError(f"{source} completed {interval_minutes}m candles unavailable")

    latest_row = normalized[-1]
    latest_ts = latest_row["timestamp"]
    latest = latest_row["close"]
    latest_ny = datetime.fromtimestamp(
        latest_ts, timezone.utc
    ).astimezone(ZoneInfo("America/New_York"))
    latest_date = latest_ny.date()
    regular_close_by_date = {}
    regular_today = []
    for row in normalized:
        row_ny = datetime.fromtimestamp(
            row["timestamp"], timezone.utc
        ).astimezone(ZoneInfo("America/New_York"))
        row_clock = (row_ny.hour, row_ny.minute)
        if (9, 30) <= row_clock < _usa_regular_close_clock(row_ny.date()):
            regular_close_by_date[row_ny.date()] = row
            if row_ny.date() == latest_date:
                regular_today.append(row)

    if (latest_ny.hour, latest_ny.minute) >= _usa_regular_close_clock(latest_date):
        reference_row = regular_close_by_date.get(latest_date)
        previous_close_source = "same_session_regular_close"
    else:
        prior_dates = [day for day in regular_close_by_date if day < latest_date]
        reference_row = (
            regular_close_by_date[max(prior_dates)] if prior_dates else None
        )
        previous_close_source = "previous_regular_session_close"
    previous_close = reference_row["close"] if reference_row is not None else None
    previous_close_source = (
        previous_close_source if reference_row is not None else "unavailable"
    )
    day_change = _pct_change(latest, previous_close)

    def _elapsed_change(minutes):
        target = latest_ts - float(minutes) * 60.0
        prior_rows = [row for row in normalized[:-1] if row["timestamp"] <= target]
        if not prior_rows:
            return None
        prior = prior_rows[-1]
        # Do not label a multi-minute gap as a one-minute return. The
        # completed source interval defines the maximum acceptable gap.
        max_gap = interval_seconds * 1.5
        if target - prior["timestamp"] > max_gap:
            return None
        return _pct_change(latest, prior["close"])

    change_1m = _elapsed_change(1)
    change_5m = _elapsed_change(5)
    change_15m = _elapsed_change(15)
    change_60m = _elapsed_change(60)
    change_120m = _elapsed_change(120)
    session_high = max((row["high"] for row in regular_today), default=None)
    distance_from_session_high = (
        _pct_change(latest, session_high)
        if session_high is not None and session_high > 0 else None
    )
    prior_volumes = [
        row["volume"] for row in normalized[-21:-1] if row["volume"] > 0
    ]
    average_volume_20 = (
        sum(prior_volumes) / len(prior_volumes) if prior_volumes else 0.0
    )
    latest_volume = latest_row["volume"]
    volume_ratio_20 = (
        latest_volume / average_volume_20 if average_volume_20 > 0 else None
    )

    trend_inputs = (
        list(trend_history_bars)
        if isinstance(trend_history_bars, (list, tuple))
        else normalized
    )
    trend = analyze_usa_trend(
        trend_inputs,
        input_interval_minutes=interval_minutes,
        structure_method="confirmed_swings",
    )
    return {
        "last": latest,
        "previous_close": previous_close,
        "previous_close_source": previous_close_source,
        "day_change_pct": day_change,
        "change_1m_pct": change_1m,
        "change_5m_pct": change_5m,
        "change_15m_pct": change_15m,
        "change_60m_pct": change_60m,
        "change_120m_pct": change_120m,
        "distance_from_session_high_pct": distance_from_session_high,
        "volume": latest_volume,
        "average_volume_20": average_volume_20,
        "volume_ratio_20": volume_ratio_20,
        "timestamp": latest_ts,
        "age_sec": max(0.0, now_ts - (latest_ts + interval_seconds)),
        "completed_bars": len(normalized),
        "trend_history_bars": trend.get("five_minute_bars"),
        "trend": trend,
        "trend_score": trend.get("trend_score"),
        "trend_direction": trend.get("trend_direction"),
        "source": str(source or "KIS"),
        "source_frequency": f"{interval_minutes}m",
    }


def fetch_simple_us_market_snapshot(
    now_ts=None, kis_snapshot_fetcher=None
):
    """Fetch the six USA Decision Engine ETFs from KIS OpenAPI only.

    Missing or incomplete KIS candles remain missing/partial so the
    Decision Engine can report DATA_WAIT/PARTIAL. USA scoring does not expire
    otherwise available snapshots based on their age. Yahoo, Alpaca, StockData,
    and any other external source must never replace an ETF input.
    """
    now_value = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    etf_keys = tuple(SIMPLE_US_WEIGHTS)
    result = {
        **{key: None for key in etf_keys},
        "errors": {},
        "fetched_at": now_value,
        "source": "KIS OpenAPI",
    }
    if not callable(kis_snapshot_fetcher):
        result["errors"]["KIS"] = "KIS ETF collector is not configured"
        for ticker in etf_keys:
            result["errors"].setdefault(
                ticker, f"{ticker} ETF KIS 데이터 수집 경로 없음"
            )
        return result

    try:
        kis_data = kis_snapshot_fetcher(now_ts=now_value)
        if not isinstance(kis_data, dict):
            raise ValueError("KIS ETF collector response is not a dictionary")
        root_source = str(kis_data.get("source") or "KIS OpenAPI")
        for ticker in etf_keys:
            row = kis_data.get(ticker)
            if not isinstance(row, dict):
                continue
            snapshot = dict(row)
            source_name = str(snapshot.get("source") or root_source)
            if not source_name.upper().startswith("KIS"):
                result["errors"][ticker] = (
                    f"{ticker} ETF 비KIS 데이터 거부: {source_name}"
                )
                continue
            snapshot.update({
                "source": source_name,
                "symbol": ticker,
                "source_symbol": ticker,
                "proxy_symbol": ticker,
                "proxy_for": ticker,
            })
            result[ticker] = snapshot

        if isinstance(kis_data.get("errors"), dict):
            for key, message in kis_data["errors"].items():
                result["errors"][str(key).upper()] = str(message)[:520]
    except Exception as exc:
        result["errors"]["KIS"] = (
            f"{type(exc).__name__}: {str(exc)[:180]}"
        )

    for ticker in etf_keys:
        if not isinstance(result.get(ticker), dict):
            result["errors"].setdefault(
                ticker, f"{ticker} ETF KIS 데이터 없음"
            )
    return result
