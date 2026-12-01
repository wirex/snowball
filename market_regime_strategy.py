# -*- coding: utf-8 -*-
"""KIS ETF snapshot contract and completed-bar trend helpers for the SnowBall Decision Engine."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from usa_market_time import usa_session_from_kst



SOXX_CONSTITUENTS = {
    "AMD": 9.10, "AVGO": 8.51, "NVDA": 6.88, "MU": 6.81, "INTC": 6.47,
    "TXN": 5.45, "QCOM": 5.31, "ADI": 4.82, "MPWR": 4.18, "NXPI": 4.13,
    "KLAC": 4.05, "AMAT": 3.54, "MRVL": 3.35, "TSM": 3.29, "LRCX": 3.22,
    "SNDK": 2.80, "TER": 2.41, "MCHP": 2.25, "ALAB": 2.05, "ON": 1.80,
    "ASML": 1.51, "ENTG": 1.44, "CRDO": 1.36, "MTSI": 1.04, "TSEM": 0.95,
    "ASX": 0.89, "CBRS": 0.64, "UMC": 0.52, "STM": 0.45, "ARM": 0.42,
}

USA_TREND_MIN_COMPLETED_5M_BARS = 10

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
    now_ts=None, max_workers=6, provider_keys=None, kis_snapshot_fetcher=None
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
