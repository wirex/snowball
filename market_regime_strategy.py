# -*- coding: utf-8 -*-
"""KIS ETF snapshot contract and completed-bar trend helpers for the SnowBall Decision Engine."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from usa_market_time import usa_session_from_kst




USA_TREND_MIN_COMPLETED_5M_BARS = 10

SIMPLE_KOR_WEIGHTS = {
    "K200F": 40.0,
    "SAMSUNG": 20.0,
    "SK_HYNIX": 20.0,
    "US_MARKET": 20.0,
}
SIMPLE_US_WEIGHTS = {
    "QQQ": 30.0,
    "SOXX": 30.0,
    "VIXY": 12.0,
    "USO": 8.0,
    "IEF": 12.0,
    "UUP": 8.0,
}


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



def _clamp(value, low=-1.0, high=1.0):
    value = _number(value, 0.0)
    return max(low, min(high, value))


def _pct_change(current, reference):
    current = _number(current)
    reference = _number(reference)
    if current is None or reference is None or reference <= 0:
        return None
    return (current / reference - 1.0) * 100.0



def _ema_values(values, period):
    values = list(values or [])
    if not values:
        return []
    alpha = 2.0 / (float(period) + 1.0)
    output = [float(values[0])]
    for value in values[1:]:
        output.append(alpha * float(value) + (1.0 - alpha) * output[-1])
    return output


def analyze_trend(values):
    """Score completed-bar trend structure, not a raw price rise/fall."""
    closes = []
    for value in list(values or [])[-240:]:
        number = _number(value)
        if number is not None and number > 0:
            closes.append(float(number))
    if len(closes) < 55:
        return {"ready": False, "trend_score": None, "trend_direction": "WAIT"}
    ema20 = _ema_values(closes, 20)
    ema50 = _ema_values(closes, 50)
    spread = _pct_change(ema20[-1], ema50[-1])
    fast_slope = _pct_change(ema20[-1], ema20[-6])
    slow_slope = _pct_change(ema50[-1], ema50[-16])
    fast_turn = _pct_change(ema20[-1], ema20[-4])
    price_vs_ema20 = _pct_change(closes[-1], ema20[-1])
    alignment = 1.0 if spread > 0.04 else -1.0 if spread < -0.04 else 0.0
    score = (
        alignment * 30.0
        + 25.0 * math.tanh(fast_slope / 0.18)
        + 25.0 * math.tanh(slow_slope / 0.45)
        + 10.0 * math.tanh((fast_slope - slow_slope) / 0.25)
        + 10.0 * math.tanh(price_vs_ema20 / 0.45)
    )
    # A sharp EMA bend can reverse the trend score before EMA20/EMA50 cross.
    if alignment > 0 and fast_turn <= -0.28 and fast_slope < -0.12:
        score = min(score, -24.0)
    elif alignment < 0 and fast_turn >= 0.28 and fast_slope > 0.12:
        score = max(score, 24.0)
    score = max(-100.0, min(100.0, score))
    direction = "BULLISH" if score >= 22.0 else "BEARISH" if score <= -22.0 else "WAIT"
    return {
        "ready": True,
        "trend_score": round(score, 2),
        "trend_direction": direction,
        "ema20": round(ema20[-1], 6),
        "ema50": round(ema50[-1], 6),
        "ema20_ema50_spread_pct": round(spread, 4),
        "ema20_slope_5_pct": round(fast_slope, 4),
        "ema50_slope_15_pct": round(slow_slope, 4),
        "fast_turn_pct": round(fast_turn, 4),
        "price_vs_ema20_pct": round(price_vs_ema20, 4),
        "bars_used": len(closes),
    }


def _aggregate_usa_five_minute_bars(values):
    """Aggregate only five-minute buckets containing all five completed 1m candles."""
    grouped = []
    for index, item in enumerate(list(values or [])[-3000:]):
        if isinstance(item, dict):
            close = _number(item.get("close"))
            high = _number(item.get("high"), close)
            low = _number(item.get("low"), close)
            stamp = _number(item.get("timestamp"))
        else:
            close = _number(item)
            high = low = close
            stamp = None
        if close is None or close <= 0:
            continue
        high = max(close, high if high is not None else close)
        low = min(close, low if low is not None else close)
        bucket = int(stamp // 300.0) if stamp is not None else index // 5
        minute_offset = (
            int((int(stamp) % 300) // 60) if stamp is not None else index % 5
        )
        if grouped and grouped[-1]["bucket"] == bucket:
            grouped[-1]["high"] = max(grouped[-1]["high"], high)
            grouped[-1]["low"] = min(grouped[-1]["low"], low)
            grouped[-1]["close"] = close
            grouped[-1]["minute_count"] += 1
            grouped[-1]["minute_offsets"].add(minute_offset)
        else:
            grouped.append({
                "bucket": bucket,
                "timestamp": stamp,
                "high": high,
                "low": low,
                "close": close,
                "minute_count": 1,
                "minute_offsets": {minute_offset},
            })

    # A missing 1m source candle makes the whole 5m bucket incomplete.
    complete = []
    for candle in grouped:
        if candle["minute_offsets"] == {0, 1, 2, 3, 4}:
            candle.pop("minute_offsets", None)
            complete.append(candle)
    return complete[-120:]


def _normalize_native_usa_five_minute_bars(values):
    """Normalize KIS-native 5m OHLC candles without pretending they are 1m bars."""
    by_bucket = {}
    for item in list(values or [])[-1200:]:
        if not isinstance(item, dict):
            continue
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or close <= 0:
            continue
        high = _number(item.get("high"), close)
        low = _number(item.get("low"), close)
        bucket = int(stamp // 300.0)
        by_bucket[bucket] = {
            "bucket": bucket,
            "timestamp": stamp,
            "high": max(close, high if high is not None else close),
            "low": min(close, low if low is not None else close),
            "close": close,
            "minute_count": 5,
        }
    return [by_bucket[key] for key in sorted(by_bucket)][-120:]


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


def analyze_usa_trend(values, daily=False, input_interval_minutes=1):
    """Score USA trend from multi-horizon returns and HH/HL vs LH/LL structure.

    Intraday inputs may be completed 1-minute OHLC bars (strictly aggregated
    into complete 5-minute candles) or native KIS 5-minute OHLC bars. The score
    intentionally does not use EMA or a single daily percentage change.
    Daily ETF history uses 5/10/20/40-day returns and range progression.
    """
    if daily:
        closes = [
            _number(value.get("close") if isinstance(value, dict) else value)
            for value in list(values or [])[-220:]
        ]
        candles = [
            {"high": value, "low": value, "close": value}
            for value in closes if value is not None and value > 0
        ]
        horizons = (
            ("5d", 5, 0.8, 10.0),
            ("10d", 10, 1.5, 20.0),
            ("20d", 20, 3.0, 25.0),
            ("40d", 40, 6.0, 25.0),
        )
        minimum_bars = 55
        segment_width = 20
        bar_label = "daily"
    else:
        interval = max(1, int(_number(input_interval_minutes, 1)))
        candles = (
            _normalize_native_usa_five_minute_bars(values)
            if interval == 5 else _aggregate_usa_five_minute_bars(values)
        )
        # DAYMARKET -> PREMARKET -> REGULAR bars from the same trade cycle are
        # intentionally joined. Real missing buckets and excluded GAP/CLOSED
        # periods still break continuity; no synthetic bars are created.
        contiguous = []
        for candle in candles:
            if contiguous and candle["bucket"] != contiguous[-1]["bucket"] + 1:
                contiguous = []
            contiguous.append(candle)
        candles = contiguous[-96:]
        count = len(candles)
        minimum_bars = USA_TREND_MIN_COMPLETED_5M_BARS
        # Start scoring after 10 contiguous completed 5m candles. Expand the
        # lookback horizons as more bars arrive; never pretend unavailable
        # 1h/2h/4h history exists during the initial warm-up.
        if count >= 49:
            horizons = (
                ("15m", 3, 0.30, 10.0),
                ("1h", 12, 0.60, 20.0),
                ("2h", 24, 1.00, 25.0),
                ("4h", 48, 1.80, 25.0),
            )
        elif count >= 25:
            horizons = (
                ("15m", 3, 0.30, 10.0),
                ("30m", 6, 0.45, 15.0),
                ("1h", 12, 0.60, 20.0),
                ("2h", 24, 1.00, 35.0),
            )
        elif count >= 13:
            horizons = (
                ("15m", 3, 0.30, 20.0),
                ("30m", 6, 0.45, 25.0),
                ("1h", 12, 0.60, 35.0),
            )
        else:
            horizons = (
                ("15m", 3, 0.30, 20.0),
                ("30m", 6, 0.45, 25.0),
                ("45m", 9, 0.60, 35.0),
            )
        # Use three equal, populated structure blocks at every warm-up stage.
        segment_width = min(16, max(3, count // 3))
        bar_label = "5m"

    count = len(candles)
    if count < minimum_bars:
        return {
            "ready": False,
            "trend_score": None,
            "trend_direction": "WAIT",
            "basis": "USA_MULTI_HORIZON_STRUCTURE",
            "five_minute_bars": count if not daily else None,
            "daily_bars": count if daily else None,
            "required_bars": minimum_bars,
            "reason": f"{bar_label} 추세 분석 데이터 부족({count}/{minimum_bars})",
        }

    closes = [float(item["close"]) for item in candles]
    horizon_returns = {}
    horizon_score = 0.0
    for label, periods, scale_pct, weight in horizons:
        change = _pct_change(closes[-1], closes[-1 - periods])
        if change is None:
            return {
                "ready": False,
                "trend_score": None,
                "trend_direction": "WAIT",
                "basis": "USA_MULTI_HORIZON_STRUCTURE",
                "reason": f"{label} 추세 변화율 계산 불가",
            }
        horizon_returns[label] = round(change, 4)
        horizon_score += weight * math.tanh(change / scale_pct)

    # Compare the high and low ranges of three consecutive blocks. Rising
    # highs AND rising lows indicate HH/HL; falling highs AND lows indicate LH/LL.
    required_structure_bars = segment_width * 3
    structure_candles = candles[-required_structure_bars:]
    segments = [
        structure_candles[index:index + segment_width]
        for index in range(0, required_structure_bars, segment_width)
    ]
    segment_ranges = [
        {
            "high": max(item["high"] for item in segment),
            "low": min(item["low"] for item in segment),
        }
        for segment in segments
    ]

    def _step_direction(current, previous):
        delta = _pct_change(current, previous)
        if delta is None or abs(delta) < 0.05:
            return 0.0
        return 1.0 if delta > 0 else -1.0

    high_progression = (
        _step_direction(segment_ranges[1]["high"], segment_ranges[0]["high"])
        + _step_direction(segment_ranges[2]["high"], segment_ranges[1]["high"])
    ) / 2.0
    low_progression = (
        _step_direction(segment_ranges[1]["low"], segment_ranges[0]["low"])
        + _step_direction(segment_ranges[2]["low"], segment_ranges[1]["low"])
    ) / 2.0
    structure_score = (high_progression + low_progression) / 2.0
    score = horizon_score + structure_score * 20.0

    # A rapid counter-move changes the decision only when the broader one-hour
    # move and the high/low structure confirm it; a routine pullback is not a trend flip.
    if not daily:
        return_15m = horizon_returns.get("15m", 0.0)
        return_1h = horizon_returns.get("1h")
        # A 1h confirmation is unavailable during the 10–12 bar warm-up.
        # Never substitute a neutral zero for a horizon that has not formed.
        if return_1h is not None:
            if return_15m <= -0.65 and return_1h <= 0.05 and structure_score <= -0.35:
                score = min(score, -24.0)
            elif return_15m >= 0.65 and return_1h >= -0.05 and structure_score >= 0.35:
                score = max(score, 24.0)

    score = max(-100.0, min(100.0, score))
    direction = (
        "BULLISH" if score >= 18.0
        else "BEARISH" if score <= -18.0
        else "WAIT"
    )
    return {
        "ready": True,
        "trend_score": round(score, 2),
        "trend_direction": direction,
        "basis": "USA_MULTI_HORIZON_5M_OHLC_STRUCTURE",
        "horizon_returns_pct": horizon_returns,
        "high_progression": round(high_progression, 3),
        "low_progression": round(low_progression, 3),
        "structure_score": round(structure_score * 100.0, 2),
        "five_minute_bars": count if not daily else None,
        "daily_bars": count if daily else None,
        "bars_used": count,
        "required_bars": minimum_bars,
        "last_bar_timestamp": (
            candles[-1].get("timestamp") if not daily and candles else None
        ),
        "segment_ranges": segment_ranges,
    }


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

    Missing, stale, or incomplete KIS candles remain missing/partial so the
    Decision Engine can report DATA_WAIT/PARTIAL. Yahoo, Alpaca, StockData,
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


# 12.02.03: Restore the live KOR/USA Decision Engine score contract.

def _simple_factor_age_sec(snapshot, now_ts=None):
    """Return the reported age, deriving it from the observation timestamp when needed."""
    if not isinstance(snapshot, dict):
        return None
    age = _number(snapshot.get("age_sec"), None)
    if age is not None:
        return max(0.0, float(age))
    stamp = _number(snapshot.get("timestamp"), None)
    if stamp is None or stamp <= 0 or now_ts is None:
        return None
    return max(0.0, float(now_ts) - stamp)


def _simple_factor_score(snapshot, *, now_ts, max_age_sec):
    """Return a bounded completed-trend score only when its source is fresh."""
    if not isinstance(snapshot, dict):
        return None
    age = _simple_factor_age_sec(snapshot, now_ts=now_ts)
    if age is None or age > float(max_age_sec):
        return None
    trend = _number(snapshot.get("trend_score"), None)
    if trend is None:
        nested = snapshot.get("trend")
        if isinstance(nested, dict):
            trend = _number(nested.get("trend_score"), None)
    if trend is None:
        return None
    return _clamp(float(trend) / 100.0)


def _simple_directional_score(key, snapshot, *, now_ts, max_age_sec):
    raw = _simple_factor_score(
        snapshot, now_ts=now_ts, max_age_sec=max_age_sec
    )
    if raw is None:
        return None
    if key in {"VIXY", "USO", "UUP"}:
        return -raw
    if key == "IEF":
        # IEF rising means Treasury prices rising and yields falling.
        return raw
    return raw


def _usa_minute_momentum_score(key, snapshot, *, now_ts, max_age_sec):
    """Return a fresh, signed momentum score from completed 1m source candles."""
    if not isinstance(snapshot, dict):
        return None
    if str(snapshot.get("source_frequency") or "").lower() != "1m":
        return None
    age = _simple_factor_age_sec(snapshot, now_ts=now_ts)
    if age is None or age > float(max_age_sec):
        return None

    # The 5m/15m returns smooth isolated prints; the completed 1m return
    # allows each new minute to influence the decision before the next 5m bar.
    components = (
        ("change_1m_pct", 0.20, 0.12),
        ("change_5m_pct", 0.50, 0.35),
        ("change_15m_pct", 0.30, 0.75),
    )
    weighted = 0.0
    total_weight = 0.0
    for field, weight, scale_pct in components:
        change = _number(snapshot.get(field), None)
        if change is None:
            continue
        weighted += weight * math.tanh(float(change) / scale_pct)
        total_weight += weight
    if total_weight <= 0.0:
        return None

    score = weighted / total_weight
    if key in {"VIXY", "USO", "UUP"}:
        score = -score
    return _clamp(score)


def _simple_usa_directional_score(key, snapshot, *, now_ts, max_age_sec):
    """Blend 70% native 5m structure with 30% fresh minute momentum."""
    trend_score = _simple_directional_score(
        key, snapshot, now_ts=now_ts, max_age_sec=max_age_sec
    )
    if trend_score is None:
        return None
    momentum_score = _usa_minute_momentum_score(
        key, snapshot, now_ts=now_ts, max_age_sec=max_age_sec
    )
    if momentum_score is None:
        return trend_score
    return _clamp(0.70 * trend_score + 0.30 * momentum_score)


def _simple_factor_row(snapshot, score, *, now_ts=None, max_age_sec=None):
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    trend = snapshot.get("trend") if isinstance(snapshot.get("trend"), dict) else {}
    age_sec = _simple_factor_age_sec(snapshot, now_ts=now_ts)
    freshness_limit = (
        _number(max_age_sec, None) if max_age_sec is not None else None
    )
    freshness_ok = (
        age_sec <= freshness_limit
        if age_sec is not None and freshness_limit is not None else None
    )
    return {
        "score": round(score * 100.0, 2) if score is not None else None,
        "last_value": _number(snapshot.get("last"), None),
        "age_sec": age_sec,
        "freshness_limit_sec": freshness_limit,
        "freshness_ok": freshness_ok,
        "timestamp": _number(snapshot.get("timestamp"), None),
        "source": str(snapshot.get("source") or ""),
        "symbol": str(snapshot.get("symbol") or snapshot.get("source_symbol") or ""),
        "proxy_symbol": str(snapshot.get("proxy_symbol") or ""),
        "source_frequency": str(snapshot.get("source_frequency") or ""),
        "trend_ready": bool(trend.get("ready")),
        "trend_bars": int(_number(trend.get("five_minute_bars"), 0.0) or 0),
        "trend_required_bars": int(_number(trend.get("required_bars"), 10.0) or 10),
        "trend_reason": str(trend.get("reason") or ""),
    }


def _simple_weighted_score(values, weights):
    # Missing inputs contribute neutral zero; weights are never silently rescaled.
    return max(
        -1.0,
        min(1.0, sum(
            float(weights[key]) * float(value)
            for key, value in values.items()
            if value is not None and key in weights
        ) / 100.0),
    )


def _simple_data_key(*snapshots):
    return ":".join(
        str(int(_number((item or {}).get("timestamp"), 0.0) or 0) // 60)
        for item in snapshots
    )


def score_kor_decision(snapshot, now_ts=None):
    """KOR: KOSPI200 futures + Samsung + SK hynix + compact US context."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    off_session = bool(snapshot.get("off_session"))
    domestic_age = 86400.0 if off_session else 180.0
    # During KOR cash hours the latest completed U.S. ETF close is valid context.
    us_intraday_age = 86400.0
    us_cash_age = 604800.0

    futures = snapshot.get("futures")
    stocks = snapshot.get("stocks") if isinstance(snapshot.get("stocks"), dict) else {}
    us_market = snapshot.get("us_market") if isinstance(snapshot.get("us_market"), dict) else {}

    futures_score = _simple_factor_score(
        futures, now_ts=now_value, max_age_sec=domestic_age
    )
    if futures_score is None:
        return {
            "status": "DATA_WAIT", "score": None,
            "reason": "KIS 국내 KOSPI200 선물 완료봉 추세 데이터가 없어 국장 방향 판정을 보류합니다.",
            "component_scores": {"K200F": None, "SAMSUNG": None, "SK_HYNIX": None, "US_MARKET": None},
            "factor_weights": dict(SIMPLE_KOR_WEIGHTS),
            "factor_rows": {"K200F": _simple_factor_row(futures, None)},
            "us_market_scores": {}, "us_market_weights": dict(SIMPLE_US_WEIGHTS),
            "missing": ["KOSPI200 선물"],
        }

    samsung_score = _simple_factor_score(
        stocks.get("SAMSUNG"), now_ts=now_value, max_age_sec=domestic_age
    )
    hynix_score = _simple_factor_score(
        stocks.get("SK_HYNIX"), now_ts=now_value, max_age_sec=domestic_age
    )
    us_limits = {
        "QQQ": us_intraday_age, "SOXX": us_cash_age,
        "VIXY": us_intraday_age, "USO": us_intraday_age,
        "IEF": us_intraday_age, "UUP": us_intraday_age,
    }
    us_scores = {
        key: _simple_directional_score(
            key, us_market.get(key), now_ts=now_value,
            max_age_sec=us_limits[key],
        )
        for key in SIMPLE_US_WEIGHTS
    }
    us_group_score = _simple_weighted_score(us_scores, SIMPLE_US_WEIGHTS)

    factors = {
        "K200F": futures_score,
        "SAMSUNG": samsung_score,
        "SK_HYNIX": hynix_score,
        "US_MARKET": us_group_score,
    }
    score = round(_simple_weighted_score(factors, SIMPLE_KOR_WEIGHTS) * 100.0, 2)
    missing = [
        label for key, label in (
            ("SAMSUNG", "삼성전자"),
            ("SK_HYNIX", "SK하이닉스"),
        ) if factors[key] is None
    ]
    missing.extend(
        f"미국 {key}" for key in SIMPLE_US_WEIGHTS if us_scores[key] is None
    )
    complete = not missing
    return {
        "status": "READY" if complete else "PARTIAL",
        "score": score,
        "reason": (
            "국내 선물 추세를 주축으로 삼성전자·하이닉스·미국시장 추세를 반영"
            + ("" if complete else " | 일부 보조 입력 누락: " + ", ".join(missing))
        ),
        "component_scores": {
            key: round(value * 100.0, 2) if value is not None else None
            for key, value in factors.items()
        },
        "factor_weights": dict(SIMPLE_KOR_WEIGHTS),
        "factor_rows": {
            "K200F": _simple_factor_row(futures, futures_score),
            "SAMSUNG": _simple_factor_row(stocks.get("SAMSUNG"), samsung_score),
            "SK_HYNIX": _simple_factor_row(stocks.get("SK_HYNIX"), hynix_score),
        },
        "us_market_scores": {
            key: round(value * 100.0, 2) if value is not None else None
            for key, value in us_scores.items()
        },
        "us_market_weights": dict(SIMPLE_US_WEIGHTS),
        "us_market_rows": {
            key: _simple_factor_row(us_market.get(key), us_scores[key])
            for key in SIMPLE_US_WEIGHTS
        },
        "missing": missing,
        "data_key": _simple_data_key(
            futures, stocks.get("SAMSUNG"), stocks.get("SK_HYNIX"),
            *(us_market.get(key) for key in SIMPLE_US_WEIGHTS)
        ),
    }


def score_usa_decision(snapshot, now_ts=None):
    """USA: QQQ 30, SOXX 30, VIXY 12, USO 8, IEF 12, and UUP 8."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    off_session = bool(snapshot.get("off_session"))
    # SOXX is a listed ETF, but an old prior-session candle is not a live
    # direction input. Match its score gate to the intraday collector gate:
    # 180s for 1m data, plus 120s only for a completed 5m candle, and any
    # explicitly reported provider delay.
    soxx_snapshot = snapshot.get("SOXX")
    soxx_frequency = str(
        (soxx_snapshot or {}).get("source_frequency") or "1m"
    ).lower() if isinstance(soxx_snapshot, dict) else "1m"
    soxx_delay_sec = max(
        0.0,
        _number((soxx_snapshot or {}).get("source_delay_minutes"), 0.0)
        if isinstance(soxx_snapshot, dict) else 0.0,
    ) * 60.0
    soxx_completion_grace = 120.0 if soxx_frequency == "5m" else 0.0
    soxx_max_age_sec = 180.0 + soxx_delay_sec + soxx_completion_grace
    limits = {
        "QQQ": 7200.0 if off_session else 180.0,
        "SOXX": soxx_max_age_sec,
        "VIXY": 86400.0 if off_session else 180.0,
        "USO": 86400.0 if off_session else 180.0,
        "IEF": 86400.0 if off_session else 180.0,
        "UUP": 86400.0 if off_session else 180.0,
    }
    values = {
        key: _simple_usa_directional_score(
            key, snapshot.get(key), now_ts=now_value,
            max_age_sec=limits[key],
        )
        for key in SIMPLE_US_WEIGHTS
    }
    # Require the two primary market anchors and at least one of the risk inputs.
    available = sum(value is not None for value in values.values())
    primary_ready = values.get("QQQ") is not None and values.get("SOXX") is not None
    if not primary_ready or available < 3:
        missing = [key for key, value in values.items() if value is None]
        return {
            "status": "DATA_WAIT", "score": None,
            "reason": "QQQ와 SOXX, 그리고 VIXY·USO·IEF·UUP 보조지표 1개 이상이 필요합니다: " + ", ".join(missing),
            "component_scores": {
                key: round(value * 100.0, 2) if value is not None else None
                for key, value in values.items()
            },
            "factor_weights": dict(SIMPLE_US_WEIGHTS),
            "factor_rows": {
                key: _simple_factor_row(
                    snapshot.get(key), values[key],
                    now_ts=now_value, max_age_sec=limits[key],
                )
                for key in SIMPLE_US_WEIGHTS
            },
            "missing": missing,
            "source_errors": dict(snapshot.get("errors") or {}),
        }
    score = round(_simple_weighted_score(values, SIMPLE_US_WEIGHTS) * 100.0, 2)
    missing = [key for key, value in values.items() if value is None]
    labels = {
        "QQQ": "QQQ", "SOXX": "SOXX", "VIXY": "VIXY",
        "USO": "원유 USO ETF", "IEF": "미국채 IEF", "UUP": "달러 UUP ETF",
    }
    return {
        "status": "READY" if not missing else "PARTIAL",
        "score": score,
        "reason": (
            "QQQ·SOXX·VIXY·USO·IEF·UUP 완료 5분 추세구조 70% + 1분 모멘텀 30% 종합"
            + ("" if not missing else " | 미수신: " + ", ".join(labels[key] for key in missing))
        ),
        "component_scores": {
            key: round(value * 100.0, 2) if value is not None else None
            for key, value in values.items()
        },
        "factor_weights": dict(SIMPLE_US_WEIGHTS),
        "factor_rows": {
            key: _simple_factor_row(
                    snapshot.get(key), values[key],
                    now_ts=now_value, max_age_sec=limits[key],
                )
            for key in SIMPLE_US_WEIGHTS
        },
        "missing": missing,
        "source_errors": dict(snapshot.get("errors") or {}),
        "data_key": _simple_data_key(*(snapshot.get(key) for key in SIMPLE_US_WEIGHTS)),
    }
