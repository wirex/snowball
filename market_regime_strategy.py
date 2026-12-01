# -*- coding: utf-8 -*-
"""Market-regime scoring for SnowBall.

USA uses multi-horizon 5-minute OHLC structure and SOXX constituent breadth.
KOR retains its existing flow, FX, and blue-chip scoring path.
"""
from __future__ import annotations

import csv
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from usa_market_time import usa_session_from_kst
from urllib.parse import quote

import requests


# Latest verified issuer holdings snapshot; dynamically refreshed once per New York
# calendar day from BlackRock's official CSV. Fallback is the Nov. 27, 2026 snapshot.
# Source: https://www.ishares.com/us/products/239705/ishares-semiconductor-etf/latest-holdings.csv
SOXX_WEIGHTS_AS_OF = "2026-11-27"
SOXX_HOLDINGS_URL = "https://www.ishares.com/us/products/239705/ishares-semiconductor-etf/latest-holdings.csv"
SOXX_CONSTITUENTS = {
    "AMD": 9.10, "AVGO": 8.51, "NVDA": 6.88, "MU": 6.81, "INTC": 6.47,
    "TXN": 5.45, "QCOM": 5.31, "ADI": 4.82, "MPWR": 4.18, "NXPI": 4.13,
    "KLAC": 4.05, "AMAT": 3.54, "MRVL": 3.35, "TSM": 3.29, "LRCX": 3.22,
    "SNDK": 2.80, "TER": 2.41, "MCHP": 2.25, "ALAB": 2.05, "ON": 1.80,
    "ASML": 1.51, "ENTG": 1.44, "CRDO": 1.36, "MTSI": 1.04, "TSEM": 0.95,
    "ASX": 0.89, "CBRS": 0.64, "UMC": 0.52, "STM": 0.45, "ARM": 0.42,
}
_SOXX_HOLDINGS_CACHE = dict(SOXX_CONSTITUENTS)
_SOXX_HOLDINGS_CACHE_DATE = SOXX_WEIGHTS_AS_OF
_SOXX_HOLDINGS_CACHE_FETCH_DAY = ""
_SOXX_HOLDINGS_LAST_ERROR = ""

# USA: SOXX constituents 80 points; non-duplicative macro risk context 20 points.
USA_MACRO_WEIGHTS = {
    "US10Y": 10.0,
    "VIX": 5.0,
    "DXY": 3.0,
    "WTI": 2.0,
}
# V18 relative importance multipliers. Direction/sign remains SnowBall-specific.
USA_V18_CONSTITUENT_MULTIPLIERS = {"NVDA": 2.0, "MU": 1.5, "WDC": 1.0, "STX": 1.0}
USA_V18_MACRO_MULTIPLIERS = {"US10Y": 1.0, "VIX": 2.0, "DXY": 1.0, "WTI": 0.3}
KOR_V18_BLUECHIP_MULTIPLIERS = {"SAMSUNG": 1.5, "SK_HYNIX": 2.0}
# QQQ's 1.2 factor is represented by the available Nasdaq futures (NQ) feed.
KOR_V18_US_MARKET_MULTIPLIERS = {
    "SOXX": 2.5, "NQ": 1.2, "US10Y": 1.0, "VIX": 2.0,
}
KOR_V18_USDKRW_MULTIPLIER = 1.5
USA_SOXX_WEIGHT = 50.0
USA_TREND_MIN_COMPLETED_5M_BARS = 10
USA_CONSTITUENT_WEIGHT = 30.0
USA_BULLISH_THRESHOLD = 18.0
USA_BEARISH_THRESHOLD = -18.0
USA_MIN_COMPONENT_COVERAGE_PCT = 80.0
VIX_SPIKE_WARNING_DAILY_PCT = 15.0
VIX_SPIKE_CONFIRMED_DAILY_PCT = 25.0
VIX_SPIKE_INTRADAY_PCT = 15.0
VIX_SPIKE_MA10_DEVIATION_PCT = 15.0
VIX_SPIKE_HIGH_RETENTION_PCT = -5.0
VIX_SPIKE_TERM_RATIO = 1.0
USA_MIN_MACRO_WEIGHT_COVERAGE = 15.0
USA_REQUIRED_MACRO_KEYS = ("US10Y", "VIX")

# KOR also uses the previous US semiconductor session and live Nasdaq futures.
KOR_US_MARKET_WEIGHTS = {"SOX": 8.0, "SOXX": 4.0, "NQ": 4.0, "US10Y": 2.0, "VIX": 2.0}
KOR_US_MARKET_MAX_AGE_SEC = 259200.0
KOR_US_FUTURES_MAX_AGE_SEC = 180.0
KOR_MIN_US_MARKET_WEIGHT_COVERAGE = 6.0
YAHOO_CHART_BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"
YAHOO_CHART_BACKUP_BASE = "https://query2.finance.yahoo.com/v8/finance/chart/"
FRED_GRAPH_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
STOCKDATA_CHART_BASE = "https://api.stockdataapi.com/v8/finance/chart/"
CRITICAL_MACRO_FRED_SERIES = {"US10Y": "DGS10", "VIX": "VIXCLS"}  # Legacy helper only; live scoring uses IEF/VIXY ETFs.
CRITICAL_MACRO_DAILY_MAX_AGE_SEC = 604800.0
DATABENTO_TIMESERIES_URL = "https://hist.databento.com/v0/timeseries.get_range"
ALPACA_STOCK_BARS_URL = "https://data.alpaca.markets/v2/stocks"
TWELVE_DATA_TIMESERIES_URL = "https://api.twelvedata.com/time_series"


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


def _scaled(value, scale):
    if value is None or scale <= 0:
        return None
    # Smooth bounded score; linear near zero and resistant to outliers.
    return math.tanh(float(value) / float(scale))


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
    Daily FRED fallback uses 5/10/20/40-day returns and range progression.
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
        max_gap = max(interval_seconds * 1.5, 120.0)
        if target - prior["timestamp"] > max_gap:
            return None
        return _pct_change(latest, prior["close"])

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


def _extract_chart_snapshot(payload, now_ts=None, trend_analyzer=None):
    chart = (payload or {}).get("chart") or {}
    results = chart.get("result") or []
    if not results or not isinstance(results[0], dict):
        error = chart.get("error") or "empty chart result"
        raise ValueError(f"Yahoo chart data unavailable: {error}")

    result = results[0]
    meta = result.get("meta") or {}
    timestamps = result.get("timestamp") or []
    quote_rows = ((result.get("indicators") or {}).get("quote") or [{}])
    quote_row = quote_rows[0] if quote_rows and isinstance(quote_rows[0], dict) else {}
    closes = quote_row.get("close") or []
    volumes = quote_row.get("volume") or []
    highs = quote_row.get("high") or []
    lows = quote_row.get("low") or []

    now_ts = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    # Yahoo timestamps identify the minute's opening instant. Keep only candles
    # whose full one-minute interval has elapsed; never use a forming minute.
    bars = []
    for idx, stamp in enumerate(timestamps):
        if idx >= len(closes):
            continue
        close = _number(closes[idx])
        if close is None or close <= 0:
            continue
        try:
            stamp = float(stamp)
        except (TypeError, ValueError, OverflowError):
            continue
        if stamp + 60.0 > now_ts:
            continue
        volume = _number(volumes[idx] if idx < len(volumes) else None, 0.0) or 0.0
        high = _number(highs[idx] if idx < len(highs) else None, close)
        low = _number(lows[idx] if idx < len(lows) else None, close)
        bars.append((stamp, close, max(0.0, volume), max(close, high), min(close, low)))

    bars.sort(key=lambda item: item[0])
    if not bars:
        raise ValueError("Yahoo chart contains no completed one-minute candles")

    latest_ts, latest, latest_volume = bars[-1][:3]
    chart_meta_previous_close = _number(
        meta.get("chartPreviousClose")
        or meta.get("previousClose")
        or meta.get("regularMarketPreviousClose")
    )

    def _elapsed_change(minutes, max_gap_sec=120.0):
        target_ts = latest_ts - float(minutes) * 60.0
        prior_rows = [row for row in bars[:-1] if row[0] <= target_ts]
        if not prior_rows:
            return None
        prior = prior_rows[-1]
        if target_ts - prior[0] > max_gap_sec:
            return None
        return _pct_change(latest, prior[1])

    change_5m = _elapsed_change(5, max_gap_sec=120.0)
    change_15m = _elapsed_change(15, max_gap_sec=180.0)
    change_60m = _elapsed_change(60, max_gap_sec=300.0)
    change_120m = _elapsed_change(120, max_gap_sec=420.0)

    # Derive the daily reference from actual NY regular-session bars. Yahoo's
    # chartPreviousClose can point to the beginning of a multi-day request
    # (for example range=5d), which is not yesterday's close.
    latest_ny_datetime = datetime.fromtimestamp(
        latest_ts, timezone.utc
    ).astimezone(ZoneInfo("America/New_York"))
    latest_ny_date = latest_ny_datetime.date()
    regular_close_by_date = {}
    regular_session_bars = []
    for row in bars:
        row_ny = datetime.fromtimestamp(
            row[0], timezone.utc
        ).astimezone(ZoneInfo("America/New_York"))
        row_clock = (row_ny.hour, row_ny.minute)
        if (9, 30) <= row_clock < _usa_regular_close_clock(row_ny.date()):
            regular_close_by_date[row_ny.date()] = row
            if row_ny.date() == latest_ny_date:
                regular_session_bars.append(row)

    # During premarket/regular hours compare against the prior completed
    # regular-session close. During after-hours compare against today's close.
    if (latest_ny_datetime.hour, latest_ny_datetime.minute) >= _usa_regular_close_clock(latest_ny_date):
        reference_row = regular_close_by_date.get(latest_ny_date)
        previous_close_source = "same_session_regular_close"
    else:
        prior_regular_dates = [
            day for day in regular_close_by_date if day < latest_ny_date
        ]
        reference_row = (
            regular_close_by_date[max(prior_regular_dates)]
            if prior_regular_dates else None
        )
        previous_close_source = "previous_regular_session_close"

    previous_close = reference_row[1] if reference_row else chart_meta_previous_close
    if previous_close is None or previous_close <= 0:
        raise ValueError("Yahoo chart previous regular-session close unavailable")
    if reference_row is None:
        previous_close_source = "yahoo_chart_meta_fallback"

    session_high = max((row[3] for row in regular_session_bars), default=None)
    distance_from_session_high = (
        _pct_change(latest, session_high)
        if session_high is not None and session_high > 0 else None
    )
    day_change = _pct_change(latest, previous_close)

    prior_volumes = [
        row[2] for row in bars[-21:-1]
        if row[2] is not None and row[2] > 0
    ]
    average_volume_20 = (
        sum(prior_volumes) / len(prior_volumes)
        if prior_volumes else 0.0
    )
    volume_ratio_20 = (
        latest_volume / average_volume_20
        if average_volume_20 > 0 else None
    )

    analyzer = trend_analyzer or analyze_trend
    if analyzer is analyze_usa_trend:
        trend = analyzer([
            {
                "timestamp": row[0], "close": row[1],
                "volume": row[2], "high": row[3], "low": row[4],
            }
            for row in bars
        ])
    else:
        trend = analyzer([row[1] for row in bars])

    return {
        "last": latest,
        "previous_close": previous_close,
        "previous_close_source": previous_close_source,
        "day_change_pct": day_change,
        "source_frequency": "1m",
        "change_5m_pct": change_5m,
        "change_15m_pct": change_15m,
        "change_60m_pct": change_60m,
        "change_120m_pct": change_120m,
        "session_high": session_high,
        "distance_from_session_high_pct": distance_from_session_high,
        "volume": latest_volume,
        "average_volume_20": average_volume_20,
        "volume_ratio_20": volume_ratio_20,
        "timestamp": latest_ts,
        "age_sec": max(0.0, now_ts - (latest_ts + 60.0)),
        "completed_bars": len(bars),
        "trend": trend,
        "trend_score": trend.get("trend_score"),
        "trend_direction": trend.get("trend_direction"),
    }


def fetch_yahoo_intraday_snapshot(
    symbol, now_ts=None, timeout=(4, 9), range_period="1d", trend_analyzer=None
):
    """Fetch a fresh completed 1-minute snapshot from Yahoo Finance chart."""
    symbol = str(symbol or "").strip()
    if not symbol:
        raise ValueError("empty Yahoo symbol")
    url = YAHOO_CHART_BASE + quote(symbol, safe="^=.-")
    response = requests.get(
        url,
        params={
            "range": str(range_period or "1d"),
            "interval": "1m",
            "includePrePost": "true",
            "events": "history",
        },
        headers={"User-Agent": "Mozilla/5.0 SnowBall MarketRegime/1"},
        timeout=timeout,
    )
    response.raise_for_status()
    return _extract_chart_snapshot(
        response.json(), now_ts=now_ts, trend_analyzer=trend_analyzer
    )



def fetch_yahoo_daily_closes(symbol, now_ts=None, range_period="3mo", timeout=(4, 9)):
    """Fetch completed daily closes for VIX statistical reference bands."""
    symbol = str(symbol or "").strip()
    if not symbol:
        raise ValueError("empty Yahoo daily symbol")
    url = YAHOO_CHART_BASE + quote(symbol, safe="^=.-")
    response = requests.get(
        url,
        params={
            "range": str(range_period or "3mo"),
            "interval": "1d",
            "includePrePost": "true",
            "events": "history",
        },
        headers={"User-Agent": "Mozilla/5.0 SnowBall VIXDaily/1"},
        timeout=timeout,
    )
    response.raise_for_status()
    chart = (response.json() or {}).get("chart") or {}
    results = chart.get("result") or []
    if not results or not isinstance(results[0], dict):
        raise ValueError("Yahoo daily history unavailable")
    result = results[0]
    timestamps = result.get("timestamp") or []
    quote_rows = ((result.get("indicators") or {}).get("quote") or [{}])
    quote_row = quote_rows[0] if quote_rows and isinstance(quote_rows[0], dict) else {}
    closes = quote_row.get("close") or []
    now_dt = datetime.fromtimestamp(
        float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()),
        tz=timezone.utc,
    ).astimezone(ZoneInfo("America/New_York"))
    values = []
    for index, stamp in enumerate(timestamps):
        if index >= len(closes):
            continue
        close = _number(closes[index])
        if close is None or close <= 0:
            continue
        try:
            candle_date = datetime.fromtimestamp(float(stamp), timezone.utc).astimezone(
                ZoneInfo("America/New_York")
            ).date()
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        # Exclude today's still-forming daily candle; all references are prior closes.
        if candle_date >= now_dt.date():
            continue
        values.append((candle_date.isoformat(), float(close)))
    values.sort(key=lambda item: item[0])
    if len(values) < 20:
        raise ValueError(f"VIX 일봉 자료 부족({len(values)}/20)")
    return {
        "dates": [item[0] for item in values[-60:]],
        "closes": [item[1] for item in values[-60:]],
        "last_close_date": values[-1][0],
        "completed_bars": len(values),
        "source": "Yahoo Finance",
        "source_frequency": "1d",
    }

def _fetch_yahoo_backup_intraday_snapshot(
    symbol, now_ts=None, timeout=(4, 9), range_period="1d", trend_analyzer=None
):
    """Retry Yahoo's chart feed through its secondary host."""
    symbol = str(symbol or "").strip()
    if not symbol:
        raise ValueError("empty Yahoo symbol")
    url = YAHOO_CHART_BACKUP_BASE + quote(symbol, safe="^=.-")
    response = requests.get(
        url,
        params={
            "range": str(range_period or "1d"),
            "interval": "1m",
            "includePrePost": "true",
            "events": "history",
        },
        headers={"User-Agent": "Mozilla/5.0 SnowBall MarketRegimeBackup/1"},
        timeout=timeout,
    )
    response.raise_for_status()
    return _extract_chart_snapshot(
        response.json(), now_ts=now_ts, trend_analyzer=trend_analyzer
    )


def _fetch_stockdata_intraday_snapshot(
    symbol, api_key, key, now_ts=None, timeout=(4, 9), range_period="1d",
    trend_analyzer=None,
):
    """Fetch USA equity/index intraday bars from StockData/API when a user key is configured."""
    api_key = str(api_key or "").strip()
    if not api_key:
        raise ValueError("STOCKDATA_API_KEY 미설정")
    symbol = str(symbol or "").strip()
    if not symbol:
        raise ValueError("empty StockData/API symbol")
    url = STOCKDATA_CHART_BASE + quote(symbol, safe="^=.-")
    response = requests.get(
        url,
        params={
            "range": str(range_period or "1d"),
            "interval": "1m",
            "includePrePost": "true",
            "events": "history",
        },
        headers={
            "x-api-key": api_key,
            "User-Agent": "Mozilla/5.0 SnowBall MacroBackup/1",
        },
        timeout=timeout,
    )
    response.raise_for_status()
    snapshot = _extract_chart_snapshot(
        response.json(), now_ts=now_ts, trend_analyzer=trend_analyzer
    )
    snapshot["source"] = "StockData/API"
    snapshot["source_frequency"] = "1m"
    # StockData/API documents a 15-minute source delay for the VIX index.
    snapshot["source_delay_minutes"] = 15 if str(key).upper() == "VIX" else 0
    return snapshot



def _market_data_timestamp_epoch(value):
    """Normalize provider timestamps (ISO-8601 or Unix s/ms/us/ns) to UTC seconds."""
    numeric = _number(value, None)
    if numeric is not None:
        magnitude = abs(numeric)
        if magnitude >= 1e18:
            return numeric / 1e9
        if magnitude >= 1e15:
            return numeric / 1e6
        if magnitude >= 1e12:
            return numeric / 1e3
        return numeric
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def _provider_rows_to_snapshot(
    rows, symbol, source, now_ts=None, trend_analyzer=None, proxy_key=None
):
    """Convert provider OHLCV rows into the shared completed-minute snapshot model."""
    now_value = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    bars = []
    for row in list(rows or []):
        if not isinstance(row, dict):
            continue
        lower = {str(key).lower(): value for key, value in row.items()}
        stamp = _market_data_timestamp_epoch(
            lower.get("timestamp") or lower.get("t") or lower.get("ts_event")
            or lower.get("datetime") or lower.get("time")
        )
        close = _number(lower.get("close") or lower.get("c"))
        if stamp is None or close is None or close <= 0 or stamp + 60.0 > now_value:
            continue
        high = _number(lower.get("high") or lower.get("h"), close)
        low = _number(lower.get("low") or lower.get("l"), close)
        volume = _number(lower.get("volume") or lower.get("v"), 0.0) or 0.0
        bars.append({
            "timestamp": float(stamp),
            "open": _number(lower.get("open") or lower.get("o"), close),
            "high": max(close, high if high is not None else close),
            "low": min(close, low if low is not None else close),
            "close": close,
            "volume": max(0.0, volume),
        })
    bars.sort(key=lambda item: item["timestamp"])
    if not bars:
        raise ValueError(f"{source} {symbol}: 완료된 1분봉 없음")

    latest_ts = bars[-1]["timestamp"]
    latest_ny = datetime.fromtimestamp(
        latest_ts, timezone.utc
    ).astimezone(ZoneInfo("America/New_York"))
    close_by_date = {}
    for bar in bars:
        local = datetime.fromtimestamp(
            bar["timestamp"], timezone.utc
        ).astimezone(ZoneInfo("America/New_York"))
        clock = (local.hour, local.minute)
        if (9, 30) <= clock < _usa_regular_close_clock(local.date()):
            close_by_date[local.date()] = bar["close"]
    if (latest_ny.hour, latest_ny.minute) >= _usa_regular_close_clock(latest_ny.date()):
        previous_close = close_by_date.get(latest_ny.date())
        if previous_close is None:
            previous_dates = [day for day in close_by_date if day < latest_ny.date()]
            previous_close = close_by_date[max(previous_dates)] if previous_dates else None
    else:
        previous_dates = [day for day in close_by_date if day < latest_ny.date()]
        previous_close = close_by_date[max(previous_dates)] if previous_dates else None

    payload = {
        "chart": {
            "result": [{
                "meta": {"chartPreviousClose": previous_close},
                "timestamp": [int(item["timestamp"]) for item in bars],
                "indicators": {
                    "quote": [{
                        "open": [item["open"] for item in bars],
                        "high": [item["high"] for item in bars],
                        "low": [item["low"] for item in bars],
                        "close": [item["close"] for item in bars],
                        "volume": [item["volume"] for item in bars],
                    }]
                },
            }],
            "error": None,
        }
    }
    snapshot = _extract_chart_snapshot(
        payload, now_ts=now_value,
        trend_analyzer=trend_analyzer or analyze_usa_trend,
    )
    snapshot["source"] = str(source)
    snapshot["source_frequency"] = "1m"
    snapshot["symbol"] = str(symbol).upper()
    snapshot["source_symbol"] = str(symbol).upper()
    if proxy_key:
        snapshot["proxy_symbol"] = str(symbol).upper()
        snapshot["proxy_for"] = str(proxy_key).upper()
    return snapshot


def _fetch_databento_intraday_snapshot(
    symbol, api_key, key, now_ts=None, range_period="5d",
    dataset="EQUS.MINI", timeout=(5, 18), trend_analyzer=None,
):
    """Fetch consolidated US-equity ETF minute bars from Databento Historical."""
    api_key = str(api_key or "").strip()
    if not api_key:
        raise ValueError("DATABENTO_API_KEY 미설정")
    symbol = str(symbol or "").strip().upper()
    if not symbol:
        raise ValueError("empty Databento symbol")
    now_value = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    period_text = str(range_period or "5d").lower().strip()
    try:
        days = int(period_text[:-1]) if period_text.endswith("d") else 5
    except (TypeError, ValueError):
        days = 5
    start_dt = datetime.fromtimestamp(now_value, timezone.utc) - timedelta(days=max(5, min(days + 2, 14)))
    end_dt = datetime.fromtimestamp(now_value, timezone.utc)
    params = {
        "dataset": str(dataset or "EQUS.MINI").strip(),
        "symbols": symbol,
        "schema": "ohlcv-1m",
        "start": start_dt.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "end": end_dt.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "stype_in": "raw_symbol",
        "stype_out": "raw_symbol",
        "encoding": "csv",
        "compression": "none",
        "pretty_px": "true",
        "pretty_ts": "true",
        "map_symbols": "true",
    }
    response = requests.get(
        DATABENTO_TIMESERIES_URL,
        params=params,
        auth=(api_key, ""),
        headers={"User-Agent": "Mozilla/5.0 SnowBall Databento/1"},
        timeout=timeout,
    )
    response.raise_for_status()
    content = str(response.text or "").strip()
    if not content:
        raise ValueError("Databento CSV 응답이 비어 있습니다")
    rows = list(csv.DictReader(content.splitlines()))
    if not rows:
        raise ValueError("Databento OHLCV-1m 레코드가 없습니다")
    return _provider_rows_to_snapshot(
        rows, symbol, "Databento", now_ts=now_value,
        trend_analyzer=trend_analyzer, proxy_key=key,
    )


def _fetch_alpaca_intraday_snapshot(
    symbol, api_key, api_secret, key, now_ts=None, range_period="5d",
    feed="iex", timeout=(5, 12), trend_analyzer=None,
):
    """Fetch Alpaca stock minute bars; default to IEX unless SIP is explicitly configured."""
    api_key = str(api_key or "").strip()
    api_secret = str(api_secret or "").strip()
    if not api_key or not api_secret:
        raise ValueError("ALPACA_API_KEY 또는 ALPACA_API_SECRET 미설정")
    symbol = str(symbol or "").strip().upper()
    if not symbol:
        raise ValueError("empty Alpaca symbol")
    now_value = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    period_text = str(range_period or "5d").lower().strip()
    try:
        days = int(period_text[:-1]) if period_text.endswith("d") else 5
    except (TypeError, ValueError):
        days = 5
    start_dt = datetime.fromtimestamp(now_value, timezone.utc) - timedelta(days=max(5, min(days + 2, 14)))
    end_dt = datetime.fromtimestamp(now_value, timezone.utc) - timedelta(seconds=60)
    url = f"{ALPACA_STOCK_BARS_URL}/{quote(symbol, safe='')}/bars"
    params = {
        "timeframe": "1Min",
        "start": start_dt.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "end": end_dt.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "limit": 10000,
        "feed": str(feed or "iex").lower().strip(),
        "adjustment": "raw",
        "sort": "asc",
    }
    response = requests.get(
        url, params=params,
        headers={
            "APCA-API-KEY-ID": api_key,
            "APCA-API-SECRET-KEY": api_secret,
            "User-Agent": "SnowBall/1",
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json() if response is not None else {}
    rows = payload.get("bars") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        message = payload.get("message") if isinstance(payload, dict) else ""
        raise ValueError(f"Alpaca bars 없음: {message or 'empty bars'}")
    return _provider_rows_to_snapshot(
        rows, symbol, f"Alpaca/{str(feed or 'iex').upper()}",
        now_ts=now_value, trend_analyzer=trend_analyzer, proxy_key=key,
    )


def _fetch_twelvedata_intraday_snapshot(
    symbol, api_key, key, now_ts=None, timeout=(5, 12),
    trend_analyzer=None,
):
    """Fetch Twelve Data 1-minute bars including pre/post-market where the plan allows it."""
    api_key = str(api_key or "").strip()
    if not api_key:
        raise ValueError("TWELVE_DATA_API_KEY 미설정")
    symbol = str(symbol or "").strip().upper()
    if not symbol:
        raise ValueError("empty Twelve Data symbol")
    now_value = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    response = requests.get(
        TWELVE_DATA_TIMESERIES_URL,
        params={
            "symbol": symbol,
            "interval": "1min",
            "outputsize": 5000,
            "order": "asc",
            "timezone": "UTC",
            "prepost": "true",
            "format": "JSON",
            "apikey": api_key,
        },
        headers={"User-Agent": "Mozilla/5.0 SnowBall TwelveData/1"},
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json() if response is not None else {}
    if not isinstance(payload, dict) or str(payload.get("status") or "").lower() == "error":
        message = payload.get("message") if isinstance(payload, dict) else "invalid response"
        code = payload.get("code") if isinstance(payload, dict) else ""
        raise ValueError(f"Twelve Data {code}: {message or 'invalid response'}")
    rows = payload.get("values")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Twelve Data time_series 값 없음")
    return _provider_rows_to_snapshot(
        rows, symbol, "Twelve Data", now_ts=now_value,
        trend_analyzer=trend_analyzer, proxy_key=key,
    )

def _intraday_snapshot_quality_issue(
    snapshot, now_ts=None, max_age_sec=180.0, key=None
):
    """Match provider freshness checks to the scoring gate before accepting a source."""
    if not isinstance(snapshot, dict):
        return "시세 응답 없음"
    trend = snapshot.get("trend") if isinstance(snapshot.get("trend"), dict) else {}
    trend_score = _number(snapshot.get("trend_score"), None)
    if trend_score is None:
        trend_score = _number(trend.get("trend_score"), None)
    if not bool(trend.get("ready")) or trend_score is None:
        used = _number(trend.get("five_minute_bars"), 0.0)
        required = _number(trend.get("required_bars"), 10.0)
        reason = str(trend.get("reason") or "").strip()
        return reason or f"5분 추세 분석 데이터 부족({int(used)}/{int(required)})"
    age_sec = _number(snapshot.get("age_sec"), 1e9)
    source_delay = max(0.0, _number(snapshot.get("source_delay_minutes"), 0.0))
    frequency = str(snapshot.get("source_frequency") or "1m").lower()
    macro_keys = {"SOX", "US10Y", "VIX", "VIX3M", "DXY", "WTI", "NQ"}
    completion_grace = 120.0 if frequency == "5m" or str(key or "").upper() in macro_keys else 0.0
    allowed_age = (
        max(1.0, _number(max_age_sec, 180.0))
        + source_delay * 60.0
        + completion_grace
    )
    if age_sec > allowed_age:
        return f"데이터 노후({age_sec:.0f}s, 허용 {allowed_age:.0f}s)"
    return ""


def _intraday_snapshot_progress(
    snapshot, *, now_ts=None, max_age_sec=180.0, key=None
):
    """Prefer fresh quotes first, then completed-bar history and age."""
    if not isinstance(snapshot, dict):
        return (0, -1, -1e12)
    trend = snapshot.get("trend") if isinstance(snapshot.get("trend"), dict) else {}
    bars = int(_number(trend.get("five_minute_bars"), 0.0) or 0)
    age_sec = _number(snapshot.get("age_sec"), None)
    if age_sec is None:
        stamp = _number(snapshot.get("timestamp"), None)
        if stamp is not None and stamp > 0 and now_ts is not None:
            age_sec = max(0.0, float(now_ts) - stamp)
    if age_sec is not None:
        age_sec = max(0.0, float(age_sec))
    source_delay = max(
        0.0, _number(snapshot.get("source_delay_minutes"), 0.0)
    ) * 60.0
    frequency = str(snapshot.get("source_frequency") or "1m").lower()
    macro_keys = {"SOX", "SOXX", "US10Y", "VIX", "VIX3M", "DXY", "WTI", "NQ"}
    completion_grace = (
        120.0 if frequency == "5m" or str(key or "").upper() in macro_keys else 0.0
    )
    allowed_age = (
        max(1.0, _number(max_age_sec, 180.0))
        + source_delay + completion_grace
    )
    freshness_ok = int(age_sec is not None and age_sec <= allowed_age)
    age_rank = -age_sec if age_sec is not None else -1e12
    return (freshness_ok, bars, age_rank)


def _fetch_intraday_snapshot_with_fallbacks(
    symbol, key, now_ts=None, range_period="5d", provider_api_key=None,
    trend_analyzer=None, max_age_sec=180.0, prior_snapshot=None, provider_keys=None,
):
    """Try configured market-data APIs first, then Yahoo; retain the best partial source."""
    errors = []
    candidates = []
    key_text = str(key or "").strip().upper()
    if isinstance(prior_snapshot, dict):
        prior = dict(prior_snapshot)
        prior_source = str(prior.get("source") or "기존 공급자")
        prior_issue = _intraday_snapshot_quality_issue(
            prior, now_ts=now_ts, max_age_sec=max_age_sec, key=key
        )
        if not prior_issue:
            return prior
        errors.append(f"{prior_source}: {prior_issue}")
        if prior_source.upper().startswith("KIS"):
            prior["original_source"] = prior_source
            prior["source"] = "KIS OpenAPI (partial)"
        candidates.append(prior)
    provider_keys = provider_keys if isinstance(provider_keys, dict) else {}
    # KIS is preferred via prior_snapshot; when it is absent or stale,
    # continue through the configured external providers as explicit fallbacks.

    attempts = []
    # Alpaca and Twelve Data stock endpoints must not be called for index,
    # futures, or FX symbols (e.g. ^SOX, NQ=F, DX-Y.NYB).
    stock_or_etf_symbol = bool(symbol) and all(
        character.isalnum() or character == "."
        for character in str(symbol).upper().strip()
    )
    alpaca_key = str(provider_keys.get("alpaca_api_key") or "").strip()
    alpaca_secret = str(provider_keys.get("alpaca_api_secret") or "").strip()
    if stock_or_etf_symbol and alpaca_key and alpaca_secret:
        attempts.append((
            "Alpaca",
            lambda: _fetch_alpaca_intraday_snapshot(
                symbol, alpaca_key, alpaca_secret, key,
                now_ts=now_ts, range_period=range_period,
                feed=provider_keys.get("alpaca_data_feed") or "iex",
                timeout=(5, 12),
                trend_analyzer=trend_analyzer or analyze_usa_trend,
            ),
        ))
    twelve_key = str(provider_keys.get("twelve_data_api_key") or "").strip()
    if stock_or_etf_symbol and twelve_key:
        attempts.append((
            "Twelve Data",
            lambda: _fetch_twelvedata_intraday_snapshot(
                symbol, twelve_key, key, now_ts=now_ts,
                timeout=(5, 12),
                trend_analyzer=trend_analyzer or analyze_usa_trend,
            ),
        ))
    # Backward compatibility only. Live runtime no longer reads StockData keys.
    if str(provider_api_key or "").strip():
        attempts.append((
            "StockData/API (legacy)",
            lambda: _fetch_stockdata_intraday_snapshot(
                symbol, provider_api_key, key, now_ts=now_ts,
                timeout=(4, 9), range_period=range_period,
                trend_analyzer=trend_analyzer or analyze_usa_trend,
            ),
        ))
    attempts.extend([
        (
            "Yahoo Finance",
            lambda: fetch_yahoo_intraday_snapshot(
                symbol, now_ts=now_ts, timeout=(4, 9),
                range_period=range_period,
                trend_analyzer=trend_analyzer or analyze_usa_trend,
            ),
        ),
        (
            "Yahoo Finance backup",
            lambda: _fetch_yahoo_backup_intraday_snapshot(
                symbol, now_ts=now_ts, timeout=(4, 9),
                range_period=range_period,
                trend_analyzer=trend_analyzer or analyze_usa_trend,
            ),
        ),
    ])

    for source_name, fetcher in attempts:
        try:
            snapshot = fetcher()
            if not isinstance(snapshot, dict):
                raise ValueError("공급자 응답 형식 오류")
            snapshot = dict(snapshot)
            snapshot.setdefault("source", source_name)
            snapshot.setdefault("source_frequency", "1m")
            proxy_symbols = {
                "US10Y": "IEF", "VIX": "VIXY", "WTI": "USO", "OIL": "USO",
            }
            if str(key).upper() in proxy_symbols:
                proxy_symbol = proxy_symbols[str(key).upper()]
                snapshot.setdefault("symbol", str(symbol).upper())
                snapshot.setdefault("source_symbol", str(symbol).upper())
                snapshot.setdefault("proxy_symbol", proxy_symbol)
                snapshot.setdefault("proxy_for", str(key).upper())
            issue = _intraday_snapshot_quality_issue(
                snapshot, now_ts=now_ts, max_age_sec=max_age_sec, key=key
            )
            if issue:
                errors.append(f"{source_name}: {issue}")
                candidates.append(snapshot)
                continue
            if errors:
                snapshot["fallback_reason"] = " | ".join(errors)[:1200]
            return snapshot
        except Exception as exc:
            errors.append(f"{source_name}: {type(exc).__name__}: {str(exc)[:160]}")

    if candidates:
        best = max(
            candidates,
            key=lambda item: _intraday_snapshot_progress(
                item, now_ts=now_ts, max_age_sec=max_age_sec, key=key
            ),
        )
        best["fallback_reason"] = " | ".join(errors)[:1200]
        return best
    raise RuntimeError(
        f"{key or symbol} 모든 실시간 공급자 실패: " + " || ".join(errors)
    )


def _fetch_fred_daily_snapshot(
    series_id, now_ts=None, lookback_days=220, timeout=(4, 12), trend_analyzer=None
):
    """Build a clearly labelled daily-close trend snapshot from FRED CSV."""
    now_dt = datetime.fromtimestamp(
        float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()),
        tz=timezone.utc,
    )
    start_date = (now_dt.date() - timedelta(days=max(120, int(lookback_days)))).isoformat()
    end_date = now_dt.date().isoformat()
    response = requests.get(
        FRED_GRAPH_CSV_URL,
        params={"id": str(series_id).upper(), "cosd": start_date, "coed": end_date},
        headers={"User-Agent": "Mozilla/5.0 SnowBall MacroBackup/1"},
        timeout=timeout,
    )
    response.raise_for_status()
    reader = csv.DictReader(str(response.text or "").splitlines())
    values = []
    for row in reader:
        observation_date = str(
            row.get("observation_date") or row.get("DATE") or row.get("date") or ""
        ).strip()
        value = _number(row.get(str(series_id).upper()))
        if value is None or value <= 0:
            continue
        try:
            parsed_date = datetime.strptime(observation_date, "%Y-%m-%d").date()
        except ValueError:
            continue
        values.append((parsed_date, float(value)))

    if len(values) < 55:
        raise ValueError(
            f"FRED {series_id} 유효 일별 데이터 부족: {len(values)}개 (최소 55개 필요)"
        )
    values.sort(key=lambda item: item[0])
    last_date, last_value = values[-1]
    analyzer = trend_analyzer or analyze_trend
    if analyzer is analyze_usa_trend:
        trend = analyzer([value for _, value in values], daily=True)
    else:
        trend = analyzer([value for _, value in values])
    if not trend.get("ready") or trend.get("trend_score") is None:
        raise ValueError(f"FRED {series_id} 일별 추세 계산 실패")

    # FRED/CBOE observations are daily closes; make their frequency and age explicit.
    close_dt = datetime.combine(last_date, datetime.min.time()).replace(
        hour=16, tzinfo=ZoneInfo("America/New_York")
    )
    close_ts = close_dt.timestamp()
    previous_value = values[-2][1] if len(values) >= 2 else None
    return {
        "last": last_value,
        "previous_close": previous_value,
        "day_change_pct": _pct_change(last_value, previous_value),
        "change_5m_pct": None,
        "change_15m_pct": None,
        "timestamp": close_ts,
        "age_sec": max(0.0, float(now_dt.timestamp()) - close_ts),
        "completed_bars": len(values),
        "trend": trend,
        "trend_score": trend.get("trend_score"),
        "trend_direction": trend.get("trend_direction"),
        "source": f"FRED/{series_id}",
        "source_frequency": "1d",
        "data_date": last_date.isoformat(),
    }


def _fetch_critical_macro_snapshot(
    key, symbol, now_ts=None, range_period="1d", provider_api_key=None,
    trend_analyzer=None, prior_snapshot=None,
):
    """Use fresh StockData/Yahoo intraday data; FRED daily is off-session reference only."""
    errors = []
    try:
        snapshot = _fetch_intraday_snapshot_with_fallbacks(
            symbol,
            key,
            now_ts=now_ts,
            range_period=range_period,
            provider_api_key=provider_api_key,
            trend_analyzer=trend_analyzer or analyze_usa_trend,
            max_age_sec=180.0,
            prior_snapshot=prior_snapshot,
        )
        issue = _intraday_snapshot_quality_issue(
            snapshot, now_ts=now_ts, max_age_sec=180.0, key=key
        )
        if not issue:
            return snapshot
        errors.append(
            str(snapshot.get("fallback_reason") or f"실시간 공급자 데이터 부적합: {issue}")
        )
    except Exception as exc:
        errors.append(f"실시간 공급자: {type(exc).__name__}: {str(exc)[:500]}")

    series_id = CRITICAL_MACRO_FRED_SERIES.get(str(key).upper())
    if not series_id:
        raise ValueError(f"critical macro FRED series not configured: {key}")
    try:
        snapshot = _fetch_fred_daily_snapshot(
            series_id, now_ts=now_ts, trend_analyzer=trend_analyzer or analyze_usa_trend
        )
        snapshot["fallback_reason"] = " | ".join(errors)[:1200]
        return snapshot
    except Exception as exc:
        errors.append(f"FRED/{series_id}: {type(exc).__name__}: {str(exc)[:180]}")
        raise RuntimeError(
            f"{key} 모든 데이터 공급자 실패: " + " || ".join(errors)
        ) from exc


def _vix_daily_reference_metrics(daily_closes):
    """Calculate VIX's 10-day SMA and 20-day two-sigma upper Bollinger band."""
    values = [
        float(value) for value in list(daily_closes or [])
        if _number(value) is not None and float(value) > 0
    ]
    if len(values) < 20:
        return {
            "ready": False,
            "daily_bars": len(values),
            "required_bars": 20,
            "sma10": None,
            "bollinger_upper20": None,
        }
    recent10 = values[-10:]
    recent20 = values[-20:]
    mean20 = sum(recent20) / 20.0
    variance20 = sum((value - mean20) ** 2 for value in recent20) / 20.0
    std20 = math.sqrt(max(0.0, variance20))
    return {
        "ready": True,
        "daily_bars": len(values),
        "sma10": round(sum(recent10) / 10.0, 4),
        "bollinger_middle20": round(mean20, 4),
        "bollinger_std20": round(std20, 4),
        "bollinger_upper20": round(mean20 + 2.0 * std20, 4),
    }


def analyze_vix_risk(vix_snapshot, vix3m_snapshot, params=None):
    """Classify spot VIX risk; VIXY proxy data is trend-only, not spot term structure."""
    params = params if isinstance(params, dict) else {}
    vix = vix_snapshot if isinstance(vix_snapshot, dict) else {}
    vix3m = vix3m_snapshot if isinstance(vix3m_snapshot, dict) else {}
    proxy_symbol = str(
        vix.get("proxy_symbol") or vix.get("source_symbol") or vix.get("symbol") or ""
    ).upper()
    if proxy_symbol == "VIXY":
        max_age_sec = max(30.0, _number(params.get("max_age_sec"), 180.0))
        if bool(params.get("off_session")):
            max_age_sec = max(
                max_age_sec,
                _number(params.get("off_session_max_age_sec"), 900.0),
            )
        age_sec = _number(vix.get("age_sec"), 1e9)
        last_value = _number(vix.get("last"))
        available = bool(last_value is not None and last_value > 0 and age_sec <= max_age_sec + 120.0)
        return {
            "available": available,
            "level": "PROXY_ONLY" if available else "UNAVAILABLE",
            "warning": False,
            "confirmed": False,
            "risk_off": False,
            "reason": (
                "VIXY ETF 추세는 VIX 거시 점수에만 반영; 현물 VIX/VIX3M 기간구조와 "
                "현물 VIX 급등 임계치는 VIXY 가격에 적용하지 않음"
                if available else "VIXY ETF 자료가 없거나 오래되어 변동성 방향 판단 불가"
            ),
            "vix_last": last_value,
            "vix_age_sec": round(age_sec, 1),
            "vix3m_last": None,
            "vix3m_age_sec": None,
            "term_data_available": False,
            "term_inverted": False,
            "vix_vix3m_ratio": None,
            "proxy_symbol": "VIXY",
        }
    max_age_sec = max(30.0, _number(params.get("max_age_sec"), 180.0))
    max_term_age_sec = max(
        max_age_sec,
        _number(params.get("max_term_age_sec"), 1200.0),
    )
    daily_warning = _number(
        params.get("daily_warning_pct"), VIX_SPIKE_WARNING_DAILY_PCT
    )
    daily_confirmed = _number(
        params.get("daily_confirmed_pct"), VIX_SPIKE_CONFIRMED_DAILY_PCT
    )
    intraday_threshold = _number(
        params.get("intraday_pct"), VIX_SPIKE_INTRADAY_PCT
    )
    ma10_threshold = _number(
        params.get("ma10_deviation_pct"), VIX_SPIKE_MA10_DEVIATION_PCT
    )
    retained_floor = _number(
        params.get("high_retention_pct"), VIX_SPIKE_HIGH_RETENTION_PCT
    )
    ratio_threshold = _number(
        params.get("term_ratio"), VIX_SPIKE_TERM_RATIO
    )

    vix_source_delay = max(
        0.0, _number(vix.get("source_delay_minutes"), 0.0)
    )
    if bool(params.get("off_session")):
        max_age_sec = max(
            max_age_sec,
            _number(params.get("off_session_max_age_sec"), 900.0),
        )
    if vix_source_delay > 0:
        max_age_sec += vix_source_delay * 60.0 + 120.0
    vix_age = _number(vix.get("age_sec"), 1e9)
    vix3m_age = _number(vix3m.get("age_sec"), 1e9)
    vix_last = _number(vix.get("last"))
    vix3m_last = _number(vix3m.get("last"))
    if vix_last is None or vix_last <= 0 or vix_age > max_age_sec:
        return {
            "available": False,
            "level": "UNAVAILABLE",
            "warning": False,
            "confirmed": False,
            "risk_off": False,
            "reason": "VIX 실시간 데이터가 없거나 오래되어 위험 전환 판단 불가",
            "vix_age_sec": vix_age,
        }

    daily_change = _number(vix.get("day_change_pct"))
    change_60m = _number(vix.get("change_60m_pct"))
    change_120m = _number(vix.get("change_120m_pct"))
    retained = _number(vix.get("distance_from_session_high_pct"))
    daily_metrics = vix.get("daily_reference") if isinstance(vix.get("daily_reference"), dict) else {}
    sma10 = _number(daily_metrics.get("sma10"))
    bb_upper = _number(daily_metrics.get("bollinger_upper20"))
    sma_deviation = _pct_change(vix_last, sma10) if sma10 is not None and sma10 > 0 else None
    bb_break = bool(bb_upper is not None and vix_last > bb_upper)
    term_data_available = bool(
        vix3m_last is not None and vix3m_last > 0 and vix3m_age <= max_term_age_sec
    )
    ratio = vix_last / vix3m_last if term_data_available else None
    term_inverted = bool(ratio is not None and ratio > ratio_threshold)

    daily_warning_hit = bool(daily_change is not None and daily_change >= daily_warning)
    daily_spike_hit = bool(daily_change is not None and daily_change >= daily_confirmed)
    ma_warning_hit = bool(sma_deviation is not None and sma_deviation >= ma10_threshold)
    intraday_60m_hit = bool(
        change_60m is not None and change_60m >= intraday_threshold
        and retained is not None and retained >= retained_floor
    )
    intraday_120m_hit = bool(
        change_120m is not None and change_120m >= intraday_threshold
        and retained is not None and retained >= retained_floor
    )
    intraday_spike_hit = intraday_60m_hit or intraday_120m_hit
    intraday_acceleration_hit = bool(
        (change_60m is not None and change_60m >= intraday_threshold)
        or (change_120m is not None and change_120m >= intraday_threshold)
    )
    intraday_faded_hit = bool(
        intraday_acceleration_hit
        and retained is not None
        and retained < retained_floor
    )
    warning_reasons = []
    if daily_warning_hit:
        warning_reasons.append(f"전일 종가 대비 +{daily_change:.1f}%")
    if ma_warning_hit:
        warning_reasons.append(f"10일 평균 대비 +{sma_deviation:.1f}%")
    if bb_break:
        warning_reasons.append("20일 볼린저 상단 돌파")
    if intraday_60m_hit:
        warning_reasons.append(f"1시간 +{change_60m:.1f}% / 고점 유지 {retained:.1f}%")
    if intraday_120m_hit:
        warning_reasons.append(f"2시간 +{change_120m:.1f}% / 고점 유지 {retained:.1f}%")
    if intraday_faded_hit:
        warning_reasons.append(
            f"장중 급등 후 고점 대비 {retained:.1f}% 되돌림 — 구조적 급등 미확정"
        )

    daily_faded_hit = bool(
        daily_spike_hit
        and retained is not None
        and retained < retained_floor
    )
    if daily_faded_hit:
        warning_reasons.append(
            f"일간 +{daily_change:.1f}% 급등 후 고점 대비 {retained:.1f}% 되돌림 — 종가형 급등 미확정"
        )

    # Daily +25% counts as a structural spike only while VIX stays within
    # 5% of the session high and spot is above VIX3M. A sustained 1-2h +15%
    # move uses the same high-retention and backwardation confirmation.
    daily_confirmed_hit = (
        daily_spike_hit
        and term_inverted
        and retained is not None
        and retained >= retained_floor
    )
    intraday_confirmed_hit = intraday_spike_hit and term_inverted
    confirmed = daily_confirmed_hit or intraday_confirmed_hit
    warning = bool(warning_reasons)
    level = (
        "SPIKE_CONFIRMED" if confirmed
        else "WARNING" if warning and term_data_available
        else "PARTIAL" if not term_data_available
        else "NORMAL"
    )
    reason = (
        "VIX 급등 + 기간구조 역전 확인: " + ", ".join(warning_reasons)
        if confirmed else
        "VIX 급등 경계: " + ", ".join(warning_reasons)
        if warning and term_data_available else
        "VIX3M 기간구조 자료가 없거나 노후 — "
        + (
            "VIX 단독 경계 감지: " + ", ".join(warning_reasons)
            if warning else "VIX NORMAL 판정 보류"
        )
        if not term_data_available else
        "VIX 급등 조건 미충족"
    )
    return {
        "available": True,
        "level": level,
        "warning": warning,
        "confirmed": confirmed,
        "risk_off": confirmed,
        "reason": reason,
        "vix_last": round(vix_last, 4),
        "vix3m_last": round(vix3m_last, 4) if vix3m_last is not None else None,
        "vix_age_sec": round(vix_age, 1),
        "vix3m_age_sec": round(vix3m_age, 1),
        "daily_change_pct": round(daily_change, 3) if daily_change is not None else None,
        "change_60m_pct": round(change_60m, 3) if change_60m is not None else None,
        "change_120m_pct": round(change_120m, 3) if change_120m is not None else None,
        "distance_from_session_high_pct": round(retained, 3) if retained is not None else None,
        "sma10": sma10,
        "sma10_deviation_pct": round(sma_deviation, 3) if sma_deviation is not None else None,
        "bollinger_upper20": bb_upper,
        "bollinger_break": bb_break,
        "vix_vix3m_ratio": round(ratio, 4) if ratio is not None else None,
        "term_data_available": term_data_available,
        "term_inverted": term_inverted,
        "daily_spike_hit": daily_spike_hit,
        "daily_faded_hit": daily_faded_hit,
        "intraday_spike_hit": intraday_spike_hit,
        "intraday_faded_hit": intraday_faded_hit,
        "warning_reasons": warning_reasons,
        "daily_reference_ready": bool(daily_metrics.get("ready")),
    }

def _apply_sndk_substitution(weights):
    """Replace SK hynix ADR (SKHY) with Sandisk (SNDK) in the USA model basket."""
    normalized = {
        str(ticker).upper().strip(): float(weight)
        for ticker, weight in (weights or {}).items()
        if str(ticker).strip() and _number(weight, 0.0) > 0
    }
    skhy_weight = normalized.pop("SKHY", None)
    # On 2026-11-27 the SOXX SKHY row was 2.80%; use that as the custom
    # proxy weight when the live holdings file no longer contains either ticker.
    if "SNDK" not in normalized:
        normalized["SNDK"] = _number(skhy_weight, 2.80)
    return normalized


def fetch_soxx_constituents(timeout=(4, 12)):
    """Refresh issuer holdings once per NY day; surface failures while using cached weights."""
    global _SOXX_HOLDINGS_CACHE, _SOXX_HOLDINGS_CACHE_DATE, _SOXX_HOLDINGS_CACHE_FETCH_DAY, _SOXX_HOLDINGS_LAST_ERROR
    ny_date = datetime.now(timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("America/New_York")
    ).date().isoformat()
    if _SOXX_HOLDINGS_CACHE and _SOXX_HOLDINGS_CACHE_FETCH_DAY == ny_date:
        return dict(_SOXX_HOLDINGS_CACHE), _SOXX_HOLDINGS_CACHE_DATE
    try:
        response = requests.get(
            SOXX_HOLDINGS_URL,
            headers={"User-Agent": "Mozilla/5.0 SnowBall SOXX Holdings"},
            timeout=timeout,
        )
        response.raise_for_status()
        lines = str(response.text or "").splitlines()
        header_index = next(
            index for index, line in enumerate(lines)
            if line.startswith("Ticker,Name,Sector,Asset Class,")
        )
        reader = __import__("csv").DictReader(lines[header_index:])
        refreshed = {}
        for row in reader:
            ticker = str(row.get("Ticker") or "").strip().upper()
            asset_class = str(row.get("Asset Class") or "").strip().upper()
            weight = _number(row.get("Weight (%)"))
            if not ticker or asset_class != "EQUITY" or weight is None or weight <= 0:
                continue
            refreshed[ticker] = float(weight)
        if len(refreshed) < 20:
            raise ValueError(f"issuer holdings incomplete: {len(refreshed)} equity rows")
        # SnowBall model override: substitute Sandisk for the SKHY constituent.
        refreshed = _apply_sndk_substitution(refreshed)
        date_line = next((line for line in lines if line.startswith('Fund Holdings as of,')), "")
        as_of = date_line.split(",", 1)[1].strip().strip('"') if date_line else ny_date
        _SOXX_HOLDINGS_CACHE = refreshed
        _SOXX_HOLDINGS_CACHE_DATE = as_of
        _SOXX_HOLDINGS_CACHE_FETCH_DAY = ny_date
        _SOXX_HOLDINGS_LAST_ERROR = ""
    except Exception as exc:
        _SOXX_HOLDINGS_LAST_ERROR = f"{type(exc).__name__}: {str(exc)[:220]}"
        # Keep the known-good cached basket, but expose this refresh failure in diagnostics.
        if not _SOXX_HOLDINGS_CACHE:
            _SOXX_HOLDINGS_CACHE = dict(SOXX_CONSTITUENTS)
            _SOXX_HOLDINGS_CACHE_DATE = SOXX_WEIGHTS_AS_OF
        _SOXX_HOLDINGS_CACHE_FETCH_DAY = ny_date
    return dict(_SOXX_HOLDINGS_CACHE), _SOXX_HOLDINGS_CACHE_DATE


def fetch_usa_market_snapshot(
    now_ts=None, max_workers=10, range_period="5d", provider_api_key=None,
    kis_snapshot_fetcher=None, provider_keys=None,
):
    """Fetch KIS-first equity data; retry each missing/stale symbol with quality-checked external providers."""
    now_value = float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )
    constituents, holdings_as_of = fetch_soxx_constituents()
    provider_keys = provider_keys if isinstance(provider_keys, dict) else {}
    snapshots = {
        "components": {}, "reference": {}, "macro": {}, "errors": {},
        "kis_errors": {}, "weights": constituents, "weights_as_of": holdings_as_of,
        "proxy_symbols": {"US10Y": "IEF", "VIX": "VIXY"},
    }
    if _SOXX_HOLDINGS_LAST_ERROR:
        snapshots["errors"]["SOXX_HOLDINGS"] = _SOXX_HOLDINGS_LAST_ERROR

    if callable(kis_snapshot_fetcher):
        try:
            kis_data = kis_snapshot_fetcher(
                now_ts=now_value, constituents=dict(constituents)
            )
            if isinstance(kis_data, dict):
                for section in ("components", "reference", "macro"):
                    values = kis_data.get(section)
                    if isinstance(values, dict):
                        snapshots[section].update({
                            str(key).upper(): value
                            for key, value in values.items()
                            if isinstance(value, dict)
                        })
                if isinstance(kis_data.get("errors"), dict):
                    snapshots["kis_errors"].update(kis_data["errors"])
        except Exception as exc:
            snapshots["kis_errors"]["KIS_COLLECTOR"] = (
                f"{type(exc).__name__}: {str(exc)[:180]}"
            )

    def _trend_ready(item, key=None):
        return not _intraday_snapshot_quality_issue(
            item, now_ts=now_value, max_age_sec=180.0, key=key
        )

    def _record_kis_fallback(section, key):
        item = snapshots[section].get(key)
        if isinstance(item, dict) and _trend_ready(item, key):
            return
        if not isinstance(item, dict):
            expected_symbol = {"US10Y": "IEF", "VIX": "VIXY"}.get(key, key)
            source_error = str(
                snapshots["kis_errors"].get(key)
                or snapshots["kis_errors"].get(expected_symbol)
                or snapshots["kis_errors"].get(f"ETF:{expected_symbol}")
                or ""
            ).strip()
            reason = f"KIS 자료 없음 ({source_error[:220]})" if source_error else "KIS 자료 없음"
        else:
            age_sec = _number(item.get("age_sec"), 1e9)
            trend = item.get("trend") if isinstance(item.get("trend"), dict) else {}
            if age_sec > 900.0:
                reason = f"KIS 자료 노후({age_sec:.0f}s, 허용 900s)"
            else:
                reason = str(
                    trend.get("reason")
                    or f"KIS 완성 5분봉 부족({trend.get('five_minute_bars', 0)}/10)"
                )
        snapshots["kis_errors"][f"FALLBACK:{key}"] = reason

    # KIS feeds are preferred only when they provide a usable completed-bar trend.
    # Missing, stale or too-short KIS history falls back to the established Yahoo path.
    symbols = {}
    for ticker in constituents:
        if not _trend_ready(snapshots["components"].get(ticker), ticker):
            _record_kis_fallback("components", ticker)
            symbols[ticker] = ticker
    if not _trend_ready(snapshots["reference"].get("SOXX"), "SOXX"):
        _record_kis_fallback("reference", "SOXX")
        symbols["SOXX"] = "SOXX"
    # Never reuse native-yield or spot-index values as the requested ETF proxies.
    for macro_key, expected_proxy in (("US10Y", "IEF"), ("VIX", "VIXY")):
        prior_macro = snapshots["macro"].get(macro_key)
        if isinstance(prior_macro, dict):
            observed_proxy = str(
                prior_macro.get("proxy_symbol") or prior_macro.get("symbol")
                or prior_macro.get("source_symbol") or ""
            ).upper()
            if observed_proxy != expected_proxy:
                snapshots["macro"].pop(macro_key, None)
        if not _trend_ready(snapshots["macro"].get(macro_key), macro_key):
            # Keep the financial instrument identical: IEF can only be replaced
            # by IEF and VIXY only by VIXY, never by a raw yield or spot-VIX feed.
            # Secondary 1m feeds are aggregated into complete 5m candles and
            # accepted only after the same freshness + 10-bar quality gate.
            _record_kis_fallback("macro", macro_key)
            symbols[macro_key] = expected_proxy
    if not _trend_ready(snapshots["reference"].get("SOX"), "SOX"):
        _record_kis_fallback("reference", "SOX")
        symbols["SOX"] = "^SOX"
    external_symbols = {
        "DXY": "DX-Y.NYB",
        "WTI": "USO",
        "NQ": "NQ=F",
    }
    for key, symbol in external_symbols.items():
        if not _trend_ready(snapshots["macro"].get(key), key):
            symbols[key] = symbol

    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
        future_map = {}
        for key, symbol in symbols.items():
            prior_snapshot = (
                snapshots["components"].get(key)
                if key in constituents
                else snapshots["reference"].get(key)
                if key in ("SOXX", "SOX")
                else snapshots["macro"].get(key)
            )
            future = pool.submit(
                _fetch_intraday_snapshot_with_fallbacks,
                symbol,
                key,
                now_ts=now_value,
                range_period=range_period,
                provider_api_key=provider_api_key,
                provider_keys=provider_keys,
                trend_analyzer=analyze_usa_trend,
                max_age_sec=180.0,
                prior_snapshot=prior_snapshot,
            )
            future_map[future] = (key, symbol)
        for future in as_completed(future_map):
            key, symbol = future_map[future]
            try:
                snap = future.result()
                frequency = str(snap.get("source_frequency") or "1m").lower()
                issue = (
                    ""
                    if frequency in {"1d", "daily"}
                    else _intraday_snapshot_quality_issue(
                        snap, now_ts=now_value, max_age_sec=180.0, key=key
                    )
                )
                if issue:
                    snapshots["errors"][key] = str(
                        snap.get("fallback_reason") or issue
                    )[:1200]
                if key in constituents:
                    snapshots["components"][key] = snap
                elif key == "SOXX":
                    snapshots["reference"]["SOXX"] = snap
                elif key == "SOX":
                    snapshots["reference"]["SOX"] = snap
                else:
                    snapshots["macro"][key] = snap
            except Exception as exc:
                snapshots["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"

    # Do not mix spot-VIX or FRED daily observations with the VIXY/IEF ETF proxies.
    provider_counts = {}
    for section_name in ("components", "reference", "macro"):
        section_values = snapshots.get(section_name)
        if not isinstance(section_values, dict):
            continue
        for item in section_values.values():
            if not isinstance(item, dict):
                continue
            source_name = str(item.get("source") or "출처 미확인")
            provider_counts[source_name] = provider_counts.get(source_name, 0) + 1

    source_health = {
        "provider_counts": provider_counts,
        "databento_api_key_configured": bool(str(provider_keys.get("databento_api_key") or "").strip()),
        "alpaca_api_configured": bool(
            str(provider_keys.get("alpaca_api_key") or "").strip()
            and str(provider_keys.get("alpaca_api_secret") or "").strip()
        ),
        "alpaca_data_feed": str(provider_keys.get("alpaca_data_feed") or "iex").lower(),
        "twelve_data_api_key_configured": bool(str(provider_keys.get("twelve_data_api_key") or "").strip()),
        "kis_component_count": sum(
            1 for ticker, item in snapshots["components"].items()
            if str((item or {}).get("source") or "").upper() == "KIS OPENAPI"
            and _trend_ready(item, ticker)
        ),
        "expected_component_count": len(constituents),
        "kis_soxx": (
            str((snapshots["reference"].get("SOXX") or {}).get("source") or "").upper() == "KIS OPENAPI"
            and _trend_ready(snapshots["reference"].get("SOXX"), "SOXX")
        ),
        "kis_sox": (
            str((snapshots["reference"].get("SOX") or {}).get("source") or "").upper() == "KIS OPENAPI"
            and _trend_ready(snapshots["reference"].get("SOX"), "SOX")
        ),
        "kis_ief_source": str((snapshots["macro"].get("US10Y") or {}).get("source") or ""),
        "kis_vix_source": str((snapshots["macro"].get("VIX") or {}).get("source") or ""),
        # The selected partial provider is still KIS data; completeness is a separate flag.
        "kis_ief": str((snapshots["macro"].get("US10Y") or {}).get("source") or "").upper().startswith("KIS"),
        "kis_vix": str((snapshots["macro"].get("VIX") or {}).get("source") or "").upper().startswith("KIS"),
        "kis_ief_last": _number((snapshots["macro"].get("US10Y") or {}).get("last")),
        "kis_vix_last": _number((snapshots["macro"].get("VIX") or {}).get("last")),
        "kis_ief_symbol": str(
            (snapshots["macro"].get("US10Y") or {}).get("symbol")
            or (snapshots["macro"].get("US10Y") or {}).get("proxy_symbol") or "IEF"
        ),
        "kis_vix_symbol": str(
            (snapshots["macro"].get("VIX") or {}).get("symbol")
            or (snapshots["macro"].get("VIX") or {}).get("proxy_symbol") or "VIXY"
        ),
        "kis_ief_exchange": str((snapshots["macro"].get("US10Y") or {}).get("source_exchange") or ""),
        "kis_vix_exchange": str((snapshots["macro"].get("VIX") or {}).get("source_exchange") or ""),
        "kis_ief_frequency": str((snapshots["macro"].get("US10Y") or {}).get("source_frequency") or ""),
        "kis_vix_frequency": str((snapshots["macro"].get("VIX") or {}).get("source_frequency") or ""),
        "kis_ief_trend_ready": _trend_ready(snapshots["macro"].get("US10Y"), "US10Y"),
        "kis_vix_trend_ready": _trend_ready(snapshots["macro"].get("VIX"), "VIX"),
        "kis_ief_bars": _number(
            (((snapshots["macro"].get("US10Y") or {}).get("trend") or {}).get("five_minute_bars")), 0.0
        ),
        "kis_vix_bars": _number(
            (((snapshots["macro"].get("VIX") or {}).get("trend") or {}).get("five_minute_bars")), 0.0
        ),
        "kis_ief_required_bars": _number(
            (((snapshots["macro"].get("US10Y") or {}).get("trend") or {}).get("required_bars")), 10.0
        ),
        "kis_vix_required_bars": _number(
            (((snapshots["macro"].get("VIX") or {}).get("trend") or {}).get("required_bars")), 10.0
        ),
        "kis_nq": str((snapshots["macro"].get("NQ") or {}).get("source") or "").upper().startswith("KIS"),
        "kis_wti": str((snapshots["macro"].get("WTI") or {}).get("source") or "").upper().startswith("KIS"),
        "kis_fallback_count": sum(
            1 for key in snapshots["kis_errors"] if str(key).startswith("FALLBACK:")
        ),
        "kis_error_count": len(snapshots["kis_errors"]),
    }
    snapshots["source_health"] = source_health
    snapshots["fetched_at"] = now_value
    return snapshots


def fetch_kor_us_market_snapshot(
    now_ts=None, max_workers=3, provider_api_key=None, provider_keys=None,
    kis_macro_snapshot_fetcher=None,
):
    """Fetch US semiconductor, Nasdaq futures, Treasury-yield and VIX context.

    SOX, SOXX, US10Y and VIX use a five-day 1-minute window so the previous
    completed US cash session remains available during Korean daytime/weekends.
    Nasdaq futures use a one-day window and must be fresh at scoring time.
    """
    provider_keys = provider_keys if isinstance(provider_keys, dict) else {}
    symbols = {
        "SOX": ("^SOX", "5d"),
        "SOXX": ("SOXX", "5d"),
        "NQ": ("NQ=F", "1d"),
    }
    now_value = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    result = {"errors": {}, "fetched_at": now_value}
    if callable(kis_macro_snapshot_fetcher):
        try:
            kis_macro = kis_macro_snapshot_fetcher(now_ts=now_value)
            if isinstance(kis_macro, dict):
                result.update(kis_macro.get("macro") or {})
                result["errors"].update(kis_macro.get("errors") or {})
        except Exception as exc:
            result["errors"]["KIS_ETF"] = f"{type(exc).__name__}: {str(exc)[:180]}"
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
        future_map = {}
        for key, (symbol, range_period) in symbols.items():
            future = pool.submit(
                _fetch_intraday_snapshot_with_fallbacks,
                symbol,
                key,
                now_ts=now_ts,
                range_period=range_period,
                provider_api_key=provider_api_key,
                provider_keys=provider_keys,
                trend_analyzer=analyze_usa_trend,
                max_age_sec=180.0,
            )
            future_map[future] = (key, symbol)
        for future in as_completed(future_map):
            key, symbol = future_map[future]
            try:
                result[key] = future.result()
            except Exception as exc:
                result["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return result


def _component_score(snapshot):
    if not isinstance(snapshot, dict):
        return None
    trend_details = snapshot.get("trend")
    if isinstance(trend_details, dict) and trend_details.get("ready") is False:
        return None
    trend = _number(snapshot.get("trend_score"))
    if trend is None and isinstance(trend_details, dict):
        trend = _number(trend_details.get("trend_score"))
    return _clamp(trend / 100.0) if trend is not None else None


def _macro_score(key, snapshot):
    """Use the completed USA multi-horizon trend score of the macro instrument."""
    if not isinstance(snapshot, dict):
        return None
    trend_details = snapshot.get("trend")
    if isinstance(trend_details, dict) and trend_details.get("ready") is False:
        return None
    trend = _number(snapshot.get("trend_score"))
    if trend is None and isinstance(trend_details, dict):
        trend = _number(trend_details.get("trend_score"))
    if trend is None:
        return None
    normalized = _clamp(trend / 100.0)
    proxy_symbol = str(
        snapshot.get("proxy_symbol") or snapshot.get("source_symbol")
        or snapshot.get("symbol") or ""
    ).upper()
    if key == "US10Y":
        # IEF price rises when intermediate Treasury yields fall; that is
        # the risk-supportive direction, opposite to the raw 10Y yield series.
        return normalized if proxy_symbol == "IEF" else -normalized
    if key in ("DXY", "VIX"):
        # VIXY price rises when short-term volatility futures rise (risk-off).
        return -normalized
    if key == "WTI":
        return _clamp(-0.55 * normalized)
    if key == "NQ":
        return normalized
    return None


def score_usa_market_regime(snapshot, params=None):
    """Score the USA basket and impute missing members from the available weighted mean.

    Missing individual constituents and optional macro indicators do not stop
    scoring. A DATA_WAIT is reserved for a completely unavailable constituent
    score set or missing required macro inputs; all such gaps are diagnosed.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    params = params if isinstance(params, dict) else {}
    macro_weights = params.get("macro_weights")
    if not isinstance(macro_weights, dict):
        macro_weights = USA_MACRO_WEIGHTS
    base_macro_weights = {
        str(key).upper(): max(0.0, _number(value, 0.0) or 0.0)
        for key, value in macro_weights.items()
    }
    macro_weight_multipliers = params.get("macro_weight_multipliers")
    if not isinstance(macro_weight_multipliers, dict):
        macro_weight_multipliers = USA_V18_MACRO_MULTIPLIERS
    macro_weight_multipliers = {
        key: max(0.0, _number(macro_weight_multipliers.get(key), 1.0) or 0.0)
        for key in base_macro_weights
    }
    tilted_macro_weights = {
        key: weight * macro_weight_multipliers.get(key, 1.0)
        for key, weight in base_macro_weights.items()
    }
    base_macro_total = sum(base_macro_weights.values())
    tilted_macro_total = sum(tilted_macro_weights.values())
    macro_scale = (
        base_macro_total / tilted_macro_total
        if base_macro_total > 0 and tilted_macro_total > 0 else 1.0
    )
    # Keep the existing macro group budget while changing only its internal ratio.
    macro_weights = {
        key: value * macro_scale for key, value in tilted_macro_weights.items()
    }
    soxx_weight = max(0.0, min(100.0, _number(params.get("soxx_weight"), USA_SOXX_WEIGHT)))
    constituent_weight = max(
        0.0,
        min(
            100.0 - soxx_weight,
            _number(params.get("constituent_weight"), USA_CONSTITUENT_WEIGHT),
        ),
    )
    macro_portfolio_weight = max(0.0, 100.0 - soxx_weight - constituent_weight)
    bullish_threshold = _number(params.get("bullish_threshold"), USA_BULLISH_THRESHOLD)
    bearish_threshold = _number(params.get("bearish_threshold"), USA_BEARISH_THRESHOLD)
    min_macro_weight_coverage = max(
        0.0, _number(params.get("min_macro_weight_coverage"), USA_MIN_MACRO_WEIGHT_COVERAGE)
    )
    min_component_coverage_pct = _number(
        params.get("min_component_coverage"), USA_MIN_COMPONENT_COVERAGE_PCT
    )
    if 0.0 < min_component_coverage_pct <= 1.0:
        min_component_coverage_pct *= 100.0
    min_component_coverage_pct = max(0.0, min(100.0, min_component_coverage_pct))
    max_data_age_sec = max(1.0, _number(params.get("max_data_age_sec"), 180.0))
    off_session = bool(snapshot.get("off_session"))
    # One-minute quotes used for live/pre-market direction must be recent.
    # Daily FRED observations remain a separate, explicitly-labelled context.
    off_session_intraday_max_age_sec = max(
        max_data_age_sec,
        _number(params.get("off_session_intraday_max_age_sec"), 900.0),
    )
    off_session_daily_max_age_sec = max(
        max_data_age_sec,
        _number(
            params.get(
                "off_session_daily_max_age_sec",
                params.get("fallback_daily_max_age_sec", CRITICAL_MACRO_DAILY_MAX_AGE_SEC),
            ),
            CRITICAL_MACRO_DAILY_MAX_AGE_SEC,
        ),
    )
    intraday_max_age_sec = (
        off_session_intraday_max_age_sec if off_session else max_data_age_sec
    )
    required_macro_keys = tuple(
        str(key).upper()
        for key in (params.get("required_macro_keys") or USA_REQUIRED_MACRO_KEYS)
    )
    components = snapshot.get("components") if isinstance(snapshot.get("components"), dict) else {}
    macro = snapshot.get("macro") if isinstance(snapshot.get("macro"), dict) else {}
    errors = snapshot.get("errors") if isinstance(snapshot.get("errors"), dict) else {}

    source_weights = snapshot.get("weights") if isinstance(snapshot.get("weights"), dict) else SOXX_CONSTITUENTS
    source_weights = {str(k).upper(): _number(v, 0.0) or 0.0 for k, v in source_weights.items()}
    source_weights = {k: v for k, v in source_weights.items() if v > 0}
    constituent_weight_multipliers = params.get("constituent_weight_multipliers")
    if not isinstance(constituent_weight_multipliers, dict):
        constituent_weight_multipliers = USA_V18_CONSTITUENT_MULTIPLIERS
    constituent_weight_multipliers = {
        ticker: max(0.0, _number(constituent_weight_multipliers.get(ticker), 1.0) or 0.0)
        for ticker in source_weights
    }
    tilted_source_weights = {
        ticker: weight * constituent_weight_multipliers.get(ticker, 1.0)
        for ticker, weight in source_weights.items()
    }
    source_weight_total = sum(source_weights.values())
    tilted_weight_total = sum(tilted_source_weights.values())
    constituent_scale = (
        source_weight_total / tilted_weight_total
        if source_weight_total > 0 and tilted_weight_total > 0 else 1.0
    )
    # Preserve the original constituent basket budget after applying V18 tilts.
    weights = {
        ticker: value * constituent_scale
        for ticker, value in tilted_source_weights.items()
    }
    total_component_weight = sum(weights.values())
    weighted_component_total = 0.0
    available_component_weight = 0.0
    available_source_component_weight = 0.0
    advancing_weight = 0.0
    declining_weight = 0.0
    component_rows = []
    component_missing_details = []
    available_component_tickers = set()

    for ticker, weight in weights.items():
        snap = components.get(ticker)
        score = _component_score(snap)
        age_sec = _number((snap or {}).get("age_sec"), 1e9) if isinstance(snap, dict) else 1e9
        source_frequency = str((snap or {}).get("source_frequency") or "1m").lower()
        # KIS native 5m bars can naturally be up to five minutes old after close.
        item_max_age_sec = intraday_max_age_sec + (120.0 if source_frequency == "5m" else 0.0)
        issue = None
        if not isinstance(snap, dict):
            issue = "시세 응답 없음"
        elif age_sec > item_max_age_sec:
            issue = f"데이터 노후({age_sec:.0f}s, 허용 {item_max_age_sec:.0f}s)"
        elif score is None:
            trend_details = snap.get("trend") if isinstance(snap.get("trend"), dict) else {}
            used_bars = _number(trend_details.get("five_minute_bars"), None)
            required_bars = _number(trend_details.get("required_bars"), 72)
            issue = (
                f"5분 추세 분석봉 부족({int(used_bars)}/{int(required_bars)})"
                if used_bars is not None and required_bars is not None
                else str(trend_details.get("reason") or "USA 추세 구조 점수 없음")
            )

        if issue:
            component_missing_details.append({
                "ticker": ticker,
                "reason": issue,
                "fetch_error": str(errors.get(ticker) or "")[:180],
            })
            continue

        available_component_tickers.add(ticker)
        available_component_weight += weight
        available_source_component_weight += source_weights.get(ticker, weight)
        weighted_component_total += weight * score
        if score > 0.10:
            advancing_weight += weight
        elif score < -0.10:
            declining_weight += weight
        component_rows.append({
            "ticker": ticker,
            "weight_pct": weight,
            "base_weight_pct": source_weights.get(ticker, 0.0),
            "v18_multiplier": constituent_weight_multipliers.get(ticker, 1.0),
            "score": round(score, 4),
            "day_change_pct": _number(snap.get("day_change_pct")),
            "change_15m_pct": _number(snap.get("change_15m_pct")),
            "imputed": False,
        })

    # Readiness coverage stays on the official holdings weights; V18 tilts
    # affect score contribution only, not how much real data must be present.
    component_coverage = (
        available_source_component_weight / source_weight_total
        if source_weight_total > 0 else 0.0
    )
    effective_component_coverage = (
        available_component_weight / total_component_weight
        if total_component_weight > 0 else 0.0
    )
    component_mean_score = (
        weighted_component_total / available_component_weight
        if available_component_weight > 0 else None
    )
    imputed_component_tickers = [
        ticker for ticker in weights if ticker not in available_component_tickers
    ]

    component_strength_score = None
    component_breadth_score = None
    if component_mean_score is not None and available_component_weight > 0:
        # Strength is constituent-weighted; breadth uses only genuinely observed
        # names. Missing/stale quotes are never guessed as advancing or declining.
        for ticker in imputed_component_tickers:
            weight = weights[ticker]
            snap = components.get(ticker) if isinstance(components.get(ticker), dict) else {}
            component_rows.append({
                "ticker": ticker,
                "weight_pct": weight,
                "base_weight_pct": source_weights.get(ticker, 0.0),
                "v18_multiplier": constituent_weight_multipliers.get(ticker, 1.0),
                "score": round(component_mean_score, 4),
                "day_change_pct": _number(snap.get("day_change_pct")),
                "change_15m_pct": _number(snap.get("change_15m_pct")),
                "imputed": True,
            })

        weighted_score = component_mean_score
        breadth_score = (
            (advancing_weight - declining_weight) / available_component_weight
        )
        component_strength_score = _clamp(weighted_score)
        component_breadth_score = _clamp(breadth_score)
        component_score = _clamp(
            0.70 * component_strength_score + 0.30 * component_breadth_score
        )
    else:
        component_score = 0.0

    macro_weighted_total = 0.0
    available_macro_weight = 0.0
    macro_scores = {}
    macro_rows = {}
    macro_missing_details = []
    available_macro_keys = set()

    for key, weight in macro_weights.items():
        snap = macro.get(key)
        value = _macro_score(key, snap)
        age_sec = _number((snap or {}).get("age_sec"), 1e9) if isinstance(snap, dict) else 1e9
        source_frequency = str((snap or {}).get("source_frequency") or "1m").lower()
        source_delay_minutes = max(0.0, _number((snap or {}).get("source_delay_minutes"), 0.0))
        allowed_age_sec = (
            off_session_daily_max_age_sec
            if source_frequency in {"1d", "daily"}
            else intraday_max_age_sec
            + source_delay_minutes * 60.0 + 120.0
        )
        issue = None
        if not isinstance(snap, dict):
            issue = "거시 시세 응답 없음"
        elif age_sec > allowed_age_sec:
            issue = f"데이터 노후({age_sec:.0f}s, 허용 {allowed_age_sec:.0f}s)"
        elif value is None:
            trend_details = snap.get("trend") if isinstance(snap.get("trend"), dict) else {}
            used_bars = _number(trend_details.get("five_minute_bars"), None)
            required_bars = _number(trend_details.get("required_bars"), 72)
            issue = (
                f"5분 거시 추세 분석봉 부족({int(used_bars)}/{int(required_bars)})"
                if used_bars is not None and required_bars is not None
                else str(trend_details.get("reason") or "거시 추세 구조 점수 없음")
            )

        if issue:
            macro_missing_details.append({
                "key": key,
                "reason": issue,
                "fetch_error": str(errors.get(key) or "")[:180],
            })
            # Keep the actual KIS ETF quote visible even when 10-bar readiness
            # blocks scoring; this metadata does not authorize a score.
            macro_rows[key] = {
                "last_value": _number((snap or {}).get("last")),
                "symbol": str((snap or {}).get("symbol") or (snap or {}).get("source_symbol") or ""),
                "proxy_symbol": str((snap or {}).get("proxy_symbol") or ""),
                "day_change_pct": _number((snap or {}).get("day_change_pct")),
                "change_15m_pct": _number((snap or {}).get("change_15m_pct")),
                "age_sec": age_sec if isinstance(snap, dict) else None,
                "imputed": False,
                "scoring_ready": False,
                "source": str((snap or {}).get("source") or ""),
                "source_frequency": source_frequency if isinstance(snap, dict) else "",
                "source_exchange": str((snap or {}).get("source_exchange") or ""),
                "five_minute_bars": _number(
                    (((snap or {}).get("trend") or {}).get("five_minute_bars"))
                ) if isinstance(snap, dict) else None,
                "required_bars": _number(
                    (((snap or {}).get("trend") or {}).get("required_bars"))
                ) if isinstance(snap, dict) else None,
                "source_delay_minutes": source_delay_minutes,
                "data_date": str((snap or {}).get("data_date") or ""),
                "fallback_reason": str((snap or {}).get("fallback_reason") or ""),
            }
            continue

        available_macro_keys.add(key)
        macro_weighted_total += weight * value
        available_macro_weight += weight
        macro_scores[key] = round(value, 4)
        macro_rows[key] = {
            "last_value": _number(snap.get("last")),
            "symbol": str(snap.get("symbol") or snap.get("source_symbol") or ""),
            "proxy_symbol": str(snap.get("proxy_symbol") or ""),
            "day_change_pct": _number(snap.get("day_change_pct")),
            "change_15m_pct": _number(snap.get("change_15m_pct")),
            "age_sec": age_sec,
            "imputed": False,
            "source": str(snap.get("source") or "Yahoo Finance"),
            "source_frequency": source_frequency,
            "source_delay_minutes": source_delay_minutes,
            "data_date": str(snap.get("data_date") or ""),
            "fallback_reason": str(snap.get("fallback_reason") or ""),
            "source_exchange": str(snap.get("source_exchange") or ""),
            "five_minute_bars": _number(((snap.get("trend") or {}).get("five_minute_bars"))),
            "required_bars": _number(((snap.get("trend") or {}).get("required_bars"))),
            "scoring_ready": True,
        }

    macro_mean_score = (
        macro_weighted_total / available_macro_weight
        if available_macro_weight > 0 else None
    )
    imputed_macro_keys = []
    if macro_mean_score is not None:
        for key, weight in macro_weights.items():
            if key in available_macro_keys:
                continue
            snap = macro.get(key) if isinstance(macro.get(key), dict) else {}
            macro_scores[key] = round(macro_mean_score, 4)
            macro_rows[key] = {
                "last_value": _number(snap.get("last")),
                "symbol": str(snap.get("symbol") or snap.get("source_symbol") or ""),
                "proxy_symbol": str(snap.get("proxy_symbol") or ""),
                "day_change_pct": _number(snap.get("day_change_pct")),
                "change_15m_pct": _number(snap.get("change_15m_pct")),
                "age_sec": _number(snap.get("age_sec")),
                "imputed": True,
                "source": str(snap.get("source") or ""),
                "source_frequency": str(snap.get("source_frequency") or ""),
                "source_delay_minutes": _number(snap.get("source_delay_minutes"), 0.0),
                "data_date": str(snap.get("data_date") or ""),
                "fallback_reason": str(snap.get("fallback_reason") or ""),
                "source_exchange": str(snap.get("source_exchange") or ""),
                "five_minute_bars": _number(((snap.get("trend") or {}).get("five_minute_bars"))),
                "required_bars": _number(((snap.get("trend") or {}).get("required_bars"))),
                "scoring_ready": False,
            }
            imputed_macro_keys.append(key)

    macro_coverage = available_macro_weight
    required_macro_missing = []
    for key in required_macro_keys:
        if key not in available_macro_keys:
            required_macro_missing.append(key)
            continue
        source_frequency = str(
            (macro.get(key) or {}).get("source_frequency") or "1m"
        ).lower()
        # FRED daily close is an acceptable off-session reference, but it must
        # never authorize regular-session direction/order decisions as if live.
        if not bool(snapshot.get("off_session")) and source_frequency in {"1d", "daily"}:
            required_macro_missing.append(f"{key}(정규장 실시간 자료 필요)")
    required_macro = not required_macro_missing
    configured_macro_weight = sum(macro_weights.values())
    macro_score = (
        sum(weight * macro_scores.get(key, 0.0) for key, weight in macro_weights.items())
        / configured_macro_weight
        if configured_macro_weight > 0 else 0.0
    )

    # Nasdaq futures remain visible as a market reference, but are not scored twice.
    reference_macro_scores = {}
    reference_macro = {}
    for key in ("NQ",):
        snap = macro.get(key)
        reference_score = _macro_score(key, snap)
        reference_delay = max(
            0.0, _number((snap or {}).get("source_delay_minutes"), 0.0)
        )
        if (
            reference_score is not None
            and isinstance(snap, dict)
            and _number(snap.get("age_sec"), 1e9)
            <= intraday_max_age_sec + reference_delay * 60.0 + 120.0
        ):
            reference_macro_scores[key] = round(reference_score, 4)
            reference_macro[key] = {
                "day_change_pct": _number(snap.get("day_change_pct")),
                "change_15m_pct": _number(snap.get("change_15m_pct")),
                "age_sec": _number(snap.get("age_sec")),
            }

    reference = snapshot.get("reference") if isinstance(snapshot.get("reference"), dict) else {}
    soxx_snapshot = reference.get("SOXX") if isinstance(reference.get("SOXX"), dict) else {}
    soxx_score = _component_score(soxx_snapshot)
    soxx_age = _number(soxx_snapshot.get("age_sec"), 1e9)
    soxx_frequency = str(soxx_snapshot.get("source_frequency") or "1m").lower()
    soxx_max_age = intraday_max_age_sec + (120.0 if soxx_frequency == "5m" else 0.0)
    soxx_ready = bool(
        soxx_snapshot
        and soxx_score is not None
        and soxx_age <= soxx_max_age
    )
    soxx_trend = soxx_snapshot.get("trend") if isinstance(soxx_snapshot.get("trend"), dict) else {}
    vix_spike_params = params.get("vix_spike_parameters")
    if not isinstance(vix_spike_params, dict):
        vix_spike_params = {}
    vix_spike_params = dict(vix_spike_params)
    vix_spike_params.setdefault("off_session", off_session)
    vix_spike_params.setdefault(
        "off_session_max_age_sec", off_session_intraday_max_age_sec
    )
    vix_risk = analyze_vix_risk(
        macro.get("VIX"), macro.get("VIX3M"), params=vix_spike_params
    )

    composite_score = (
        (soxx_score or 0.0) * soxx_weight
        + component_score * constituent_weight
        + macro_score * macro_portfolio_weight
    )

    min_component_count = max(
        1, int(_number(params.get("min_component_count"), 1) or 1)
    )
    component_ready = (
        component_mean_score is not None
        and total_component_weight > 0
        and len(available_component_tickers) >= min_component_count
        and component_coverage * 100.0 >= min_component_coverage_pct
    )
    macro_ready = (
        macro_coverage >= min_macro_weight_coverage
        and required_macro
    )
    vix_spike_override = bool(vix_risk.get("risk_off"))
    ready = (soxx_ready and component_ready and macro_ready) or vix_spike_override

    if vix_spike_override:
        direction = "BEARISH"
        status = "READY"
        composite_score = min(composite_score, -35.0)
        reason = "VIX 급등·기간구조 역전 Risk-Off 강제 전환: " + str(vix_risk.get("reason") or "")
    elif not soxx_ready:
        direction = "WAIT"
        status = "DATA_WAIT"
        reason = (
            "SOXX 직접 추세 데이터 부족 또는 노후 — 구성종목 평균으로 대체하지 않고 방향 판정 보류"
        )
    elif not component_ready:
        direction = "WAIT"
        status = "DATA_WAIT"
        reason = (
            f"SOXX 구성종목 실제 수집 {len(available_component_tickers)}/{len(weights)}개 "
            f"({component_coverage * 100.0:.1f}% 가중 커버리지; "
            f"최소 {min_component_count}개 및 {min_component_coverage_pct:.0f}% 필요) — "
            "누락 종목은 참고용 평균 보정만 하고 방향 판정은 보류"
        )
    elif not macro_ready:
        direction = "WAIT"
        status = "DATA_WAIT"
        missing_text = (
            "필수 거시지표 실시간 기준 미충족: " + ", ".join(required_macro_missing)
            if required_macro_missing else
            f"거시 데이터 유효 가중치 {macro_coverage:.1f}/{configured_macro_weight:.1f} "
            f"(최소 {min_macro_weight_coverage:.1f})"
        )
        reason = missing_text
    elif composite_score >= bullish_threshold and not bool(vix_risk.get("warning")):
        direction = "BULLISH"
        status = "READY"
        direction_text = "SOXX 직접 추세와 주요 구성종목 흐름이 상승 우위"
        reason = direction_text
    elif composite_score >= bullish_threshold and bool(vix_risk.get("warning")):
        direction = "WAIT"
        status = "READY"
        reason = "VIX 급등 경계 구간 — 신규 SOXL 진입 보류, 급등 확정 조건 확인 중"
    elif composite_score <= bearish_threshold:
        direction = "BEARISH"
        status = "READY"
        reason = "SOXX 직접 추세와 주요 구성종목 흐름이 하락 우위"
    else:
        direction = "WAIT"
        status = "READY"
        reason = "구성종목과 거시지표의 우위가 충분히 벌어지지 않음"

    if imputed_component_tickers:
        if component_mean_score is not None:
            reason += (
                f" | 구성종목 누락 {len(imputed_component_tickers)}개는 "
                f"참고용 가용 종목 가중평균 {component_mean_score * 100.0:+.1f}점으로 대체"
            )
        else:
            reason += (
                f" | 구성종목 누락 {len(imputed_component_tickers)}개 — "
                "유효 종목 데이터가 없어 참고 평균 산출 불가"
            )
    if imputed_macro_keys:
        reason += " | 누락 거시항목 " + ", ".join(imputed_macro_keys) + " 참고용 평균 대체"

    nq_reference = reference_macro.get("NQ")
    if nq_reference:
        reason += (
            f" | NQ 참고 {nq_reference.get('day_change_pct', 0.0):+.2f}%"
            f"/15분 {nq_reference.get('change_15m_pct', 0.0):+.2f}%"
            " (별도 가중치 미적용)"
        )

    component_rows.sort(
        key=lambda row: abs(row["score"] * row["weight_pct"]), reverse=True
    )
    source_minutes = []
    for item in list(components.values()) + list(macro.values()) + list(reference.values()):
        if not isinstance(item, dict):
            continue
        frequency = str(item.get("source_frequency") or "1m").lower()
        age_sec = _number(item.get("age_sec"), 1e9)
        delay_minutes = max(0.0, _number(item.get("source_delay_minutes"), 0.0))
        allowed_age = (
            off_session_daily_max_age_sec
            if frequency in {"1d", "daily"}
            else intraday_max_age_sec + delay_minutes * 60.0 + 120.0
        )
        timestamp = _number(item.get("timestamp"), 0.0)
        if timestamp > 0 and age_sec <= allowed_age:
            source_minutes.append(int(timestamp) // 60)
    source_minutes.sort()
    source_minute = source_minutes[-1] if source_minutes else 0

    return {
        "direction": direction,
        "status": status,
        "score": round(composite_score, 2) if ready else None,
        "provisional_score": round(composite_score, 2),
        "trend_basis": "Direct SOXX trend 50% + weighted SOXX constituents 30% + macro 20%",
        "soxx_score": round(soxx_score * 100.0, 2) if soxx_score is not None else None,
        "soxx_data": {
            "last": _number(soxx_snapshot.get("last")),
            "previous_close": _number(soxx_snapshot.get("previous_close")),
            "previous_close_source": str(soxx_snapshot.get("previous_close_source") or ""),
            "day_change_pct": _number(soxx_snapshot.get("day_change_pct")),
            "change_15m_pct": _number(soxx_snapshot.get("change_15m_pct")),
            "change_60m_pct": _number(soxx_snapshot.get("change_60m_pct")),
            "trend_score": _number(soxx_snapshot.get("trend_score")),
            "age_sec": soxx_age,
            "trend": soxx_trend,
            "ready": soxx_ready,
        },
        "soxx_weight": soxx_weight,
        "constituent_weight": constituent_weight,
        "macro_portfolio_weight": macro_portfolio_weight,
        "vix_risk": vix_risk,
        "vix_spike_override": vix_spike_override,
        "component_score": round(component_score * 100.0, 2),
        "component_strength_score": (
            round(component_strength_score * 100.0, 2)
            if component_strength_score is not None else None
        ),
        "component_breadth_score": (
            round(component_breadth_score * 100.0, 2)
            if component_breadth_score is not None else None
        ),
        "macro_score": round(macro_score * 100.0, 2),
        "component_coverage_pct": round(component_coverage * 100.0, 1),
        "macro_coverage_points": round(macro_coverage, 1),
        "required_macro_ready": required_macro,
        "reason": reason,
        "macro_scores": macro_scores,
        "macro": macro_rows,
        "macro_effective_weights": {
            key: round(value, 4) for key, value in macro_weights.items()
        },
        "macro_weight_multipliers": dict(macro_weight_multipliers),
        "constituent_weight_multipliers": dict(constituent_weight_multipliers),
        "reference_macro_scores": reference_macro_scores,
        "reference_macro": reference_macro,
        "top_component_contributors": component_rows[:8],
        "component_scores_by_ticker": [
            {
                "ticker": row["ticker"],
                "score": round(row["score"] * 100.0, 2),
                "weight_pct": round(row["weight_pct"], 2),
                "issuer_weight_pct": round(row.get("base_weight_pct", 0.0), 2),
                "v18_multiplier": round(row.get("v18_multiplier", 1.0), 2),
                "day_change_pct": row.get("day_change_pct"),
                "change_15m_pct": row.get("change_15m_pct"),
                "imputed": bool(row.get("imputed")),
            }
            for row in component_rows
        ],
        "data_diagnostics": {
            "component": {
                "available_count": len(available_component_tickers),
                "expected_count": len(weights),
                "min_required_count": min_component_count,
                "coverage_pct": round(component_coverage * 100.0, 1),
                "effective_weight_coverage_pct": round(effective_component_coverage * 100.0, 1),
                "imputed_count": len(imputed_component_tickers) if component_mean_score is not None else 0,
                "imputed_tickers": imputed_component_tickers if component_mean_score is not None else [],
                "imputed_mean_score": (
                    round(component_mean_score * 100.0, 2)
                    if component_mean_score is not None else None
                ),
                "missing_details": component_missing_details,
            },
            "macro": {
                "available_keys": sorted(available_macro_keys),
                "coverage_points": round(macro_coverage, 1),
                "imputed_keys": imputed_macro_keys,
                "imputed_mean_score": (
                    round(macro_mean_score * 100.0, 2)
                    if macro_mean_score is not None else None
                ),
                "missing_details": macro_missing_details,
                # Keep the raw quote/provider payload independently of scoring rows.
                # A short KIS history is visible for diagnosis but never score-eligible.
                "raw_rows": {key: dict(value) for key, value in macro_rows.items()},
                "required_missing": required_macro_missing,
            },
            "freshness": {
                "off_session": off_session,
                "intraday_max_age_sec": intraday_max_age_sec,
                "daily_reference_max_age_sec": off_session_daily_max_age_sec,
            },
            "fetch_errors": errors,
        },
        "errors": errors,
        "source_health": snapshot.get("source_health") if isinstance(snapshot.get("source_health"), dict) else {},
        "kis_errors": snapshot.get("kis_errors") if isinstance(snapshot.get("kis_errors"), dict) else {},
        "weights_as_of": snapshot.get("weights_as_of") or SOXX_WEIGHTS_AS_OF,
        "data_key": str(source_minute),
    }

def fetch_kor_bluechip_snapshots(now_ts=None, max_workers=2, range_period="1d"):
    """Fetch completed one-minute Samsung Electronics and SK hynix quotes."""
    symbols = {
        "SAMSUNG": "005930.KS",
        "SK_HYNIX": "000660.KS",
    }
    result = {"components": {}, "errors": {}, "fetched_at": float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )}
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
        futures = {
            pool.submit(
                fetch_yahoo_intraday_snapshot, symbol, now_ts, (4, 9), range_period
            ): key
            for key, symbol in symbols.items()
        }
        for future in as_completed(futures):
            key = futures[future]
            try:
                result["components"][key] = future.result()
            except Exception as exc:
                result["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return result


def _kor_bluechip_score(snapshot, max_data_age_sec=180.0):
    """Use EMA trend structure, not a raw daily or intraday percentage change."""
    if not isinstance(snapshot, dict):
        return None
    if _number(snapshot.get("age_sec"), 1e9) > max_data_age_sec:
        return None
    trend = _number(snapshot.get("trend_score"))
    if trend is None:
        trend = _number((snapshot.get("trend") or {}).get("trend_score"))
    return _clamp(trend / 100.0) if trend is not None else None


def score_kor_market_regime(market, current_flow, previous_flow, fx, bluechips, params=None):
    """Score KOR domestic flow/leaders with US SOX, SOXX, NQ, US10Y and VIX context."""
    params = params if isinstance(params, dict) else {}
    flow_weight = max(0.0, _number(params.get("flow_context_weight"), 40.0))
    samsung_weight = max(0.0, _number(params.get("samsung_weight"), 20.0))
    hynix_weight = max(0.0, _number(params.get("hynix_weight"), 20.0))
    us_market_weight = max(0.0, _number(params.get("us_market_weight"), 20.0))
    us_market_weights = params.get("us_market_weights")
    if not isinstance(us_market_weights, dict):
        us_market_weights = KOR_US_MARKET_WEIGHTS
    us_market_weights = {
        str(key).upper(): max(0.0, _number(value, 0.0) or 0.0)
        for key, value in us_market_weights.items()
    }
    base_bluechip_weight = samsung_weight + hynix_weight
    bluechip_weight_multipliers = params.get("bluechip_weight_multipliers")
    if not isinstance(bluechip_weight_multipliers, dict):
        bluechip_weight_multipliers = KOR_V18_BLUECHIP_MULTIPLIERS
    samsung_multiplier = max(0.0, _number(bluechip_weight_multipliers.get("SAMSUNG"), 1.0) or 0.0)
    hynix_multiplier = max(0.0, _number(bluechip_weight_multipliers.get("SK_HYNIX"), 1.0) or 0.0)
    tilted_samsung = samsung_weight * samsung_multiplier
    tilted_hynix = hynix_weight * hynix_multiplier
    tilted_bluechip_total = tilted_samsung + tilted_hynix
    if base_bluechip_weight > 0 and tilted_bluechip_total > 0:
        samsung_weight = base_bluechip_weight * tilted_samsung / tilted_bluechip_total
        hynix_weight = base_bluechip_weight * tilted_hynix / tilted_bluechip_total

    base_us_market_weights = dict(us_market_weights)
    us_market_weight_multipliers = params.get("us_market_weight_multipliers")
    if not isinstance(us_market_weight_multipliers, dict):
        us_market_weight_multipliers = KOR_V18_US_MARKET_MULTIPLIERS
    us_market_weight_multipliers = {
        key: max(0.0, _number(us_market_weight_multipliers.get(key), 1.0) or 0.0)
        for key in base_us_market_weights
    }
    tilted_us_weights = {
        key: value * us_market_weight_multipliers.get(key, 1.0)
        for key, value in base_us_market_weights.items()
    }
    base_us_total = sum(base_us_market_weights.values())
    tilted_us_total = sum(tilted_us_weights.values())
    us_scale = (
        base_us_total / tilted_us_total
        if base_us_total > 0 and tilted_us_total > 0 else 1.0
    )
    us_market_weights = {
        key: value * us_scale for key, value in tilted_us_weights.items()
    }
    fx_trend_weight_multiplier = max(
        0.0, _number(params.get("fx_trend_weight_multiplier"), KOR_V18_USDKRW_MULTIPLIER) or 0.0
    )
    total_weight = flow_weight + samsung_weight + hynix_weight + us_market_weight
    if total_weight <= 0:
        flow_weight, samsung_weight, hynix_weight, us_market_weight = 40.0, 20.0, 20.0, 20.0
        total_weight = 100.0

    bullish_threshold = _number(params.get("bullish_threshold"), 18.0)
    bearish_threshold = _number(params.get("bearish_threshold"), -18.0)
    max_data_age_sec = max(1.0, _number(params.get("max_data_age_sec"), 180.0))
    if bool(market.get("off_session")):
        max_data_age_sec = max(
            max_data_age_sec,
            _number(params.get("off_session_max_data_age_sec"), 604800.0),
        )
    us_market_max_age_sec = max(
        60.0, _number(params.get("us_market_max_age_sec"), KOR_US_MARKET_MAX_AGE_SEC)
    )
    if bool(market.get("off_session")):
        us_market_max_age_sec = max(us_market_max_age_sec, 604800.0)
    us_futures_max_age_sec = max(
        60.0, _number(params.get("us_futures_max_age_sec"), KOR_US_FUTURES_MAX_AGE_SEC)
    )
    min_us_market_weight_coverage = max(
        0.0,
        _number(
            params.get("min_us_market_weight_coverage"),
            KOR_MIN_US_MARKET_WEIGHT_COVERAGE,
        ),
    )

    market = market if isinstance(market, dict) else {}
    current_flow = current_flow if isinstance(current_flow, dict) else {}
    previous_flow = previous_flow if isinstance(previous_flow, dict) else {}
    fx = fx if isinstance(fx, dict) else {}
    bluechips = bluechips if isinstance(bluechips, dict) else {}
    components = bluechips.get("components") if isinstance(bluechips.get("components"), dict) else {}
    us_market = bluechips.get("us_market") if isinstance(bluechips.get("us_market"), dict) else {}

    samsung = components.get("SAMSUNG")
    hynix = components.get("SK_HYNIX")
    samsung_score = _kor_bluechip_score(samsung, max_data_age_sec=max_data_age_sec)
    hynix_score = _kor_bluechip_score(hynix, max_data_age_sec=max_data_age_sec)

    required_flow_ok = (
        bool(market.get("ready"))
        and bool(current_flow.get("futures_ok"))
        and bool(current_flow.get("spot_ok"))
        and _number(current_flow.get("timestamp"), 0.0) > 0
        and _number(previous_flow.get("timestamp"), 0.0) > 0
        and fx.get("status") == "READY"
    )
    if not required_flow_ok or samsung_score is None or hynix_score is None:
        missing = []
        if not required_flow_ok:
            missing.append("선물·현물 수급/VWAP/환율")
        if samsung_score is None:
            missing.append("삼성전자")
        if hynix_score is None:
            missing.append("SK하이닉스")
        return {
            "direction": "WAIT",
            "score": 0.0,
            "status": "DATA_WAIT",
            "reason": "필수 평가 데이터 부족: " + ", ".join(missing),
            "bull_score": 0.0,
            "bear_score": 0.0,
            "data_key": "",
            "component_scores": {
                "FLOW_FX_PRICE": None,
                "SAMSUNG": round(samsung_score * 100.0, 2) if samsung_score is not None else None,
                "SK_HYNIX": round(hynix_score * 100.0, 2) if hynix_score is not None else None,
                "US_MARKET": None,
            },
            "components": {
                "FLOW_FX_PRICE": None,
                "SAMSUNG": samsung_score,
                "SK_HYNIX": hynix_score,
                "US_MARKET": None,
            },
        }

    us_market_scores = {}
    us_market_rows = {}
    us_market_weighted_total = 0.0
    available_us_market_weight = 0.0
    available_base_us_market_weight = 0.0
    for key, weight in us_market_weights.items():
        snap = us_market.get(key)
        max_age = us_futures_max_age_sec if key == "NQ" else us_market_max_age_sec
        if not isinstance(snap, dict):
            continue
        if str(snap.get("source_frequency") or "").lower() in {"1d", "daily"}:
            max_age = max(max_age, CRITICAL_MACRO_DAILY_MAX_AGE_SEC)
        if _number(snap.get("age_sec"), 1e9) > max_age:
            continue
        value = (
            _macro_score(key, snap)
            if key in ("NQ", "US10Y", "VIX")
            else _component_score(snap)
        )
        if value is None:
            continue
        us_market_scores[key] = round(value * 100.0, 2)
        us_market_weighted_total += weight * value
        available_us_market_weight += weight
        available_base_us_market_weight += base_us_market_weights.get(key, weight)
        us_market_rows[key] = {
            "last_value": _number(snap.get("last")),
            "day_change_pct": _number(snap.get("day_change_pct")),
            "change_15m_pct": _number(snap.get("change_15m_pct")),
            "age_sec": _number(snap.get("age_sec")),
            "weight": weight,
            "base_weight": base_us_market_weights.get(key, weight),
            "v18_multiplier": us_market_weight_multipliers.get(key, 1.0),
            "source": str(snap.get("source") or "Yahoo Finance"),
            "source_frequency": str(snap.get("source_frequency") or "1m"),
            "data_date": str(snap.get("data_date") or ""),
            "fallback_reason": str(snap.get("fallback_reason") or ""),
        }

    has_us_semiconductor_source = any(
        key in us_market_scores for key in ("SOX", "SOXX")
    )
    if (
        not has_us_semiconductor_source
        or available_base_us_market_weight < min_us_market_weight_coverage
    ):
        return {
            "direction": "WAIT",
            "score": 0.0,
            "status": "DATA_WAIT",
            "reason": (
                "미국 시장자료 부족: SOX 또는 SOXX의 직전 정규장 데이터와 "
                "최소 미국시장 비중 커버리지가 필요"
            ),
            "bull_score": 0.0,
            "bear_score": 0.0,
            "data_key": "",
            "component_scores": {
                "FLOW_FX_PRICE": None,
                "SAMSUNG": round(samsung_score * 100.0, 2),
                "SK_HYNIX": round(hynix_score * 100.0, 2),
                "US_MARKET": None,
            },
            "components": {
                "FLOW_FX_PRICE": None,
                "SAMSUNG": round(samsung_score, 4),
                "SK_HYNIX": round(hynix_score, 4),
                "US_MARKET": None,
            },
            "us_market_coverage_points": round(available_base_us_market_weight, 1),
            "effective_us_market_coverage_points": round(available_us_market_weight, 1),
            "us_market_scores": us_market_scores,
        }

    bull = 0.0
    bear = 0.0
    reasons = []

    def add_signed(value, bull_points=1.0, bear_points=1.0):
        nonlocal bull, bear
        if value is None or value == 0:
            return
        if value > 0:
            bull += bull_points
        else:
            bear += bear_points

    # Cumulative positioning and its one-minute change both matter.
    for key, weight in (
        ("futures_foreign_net_qty", 2.0),
        ("futures_institution_net_qty", 1.0),
        ("spot_foreign_net_qty", 1.0),
        ("spot_institution_net_qty", 1.0),
        ("program_net_buy_amt", 1.0),
    ):
        current = _number(current_flow.get(key))
        previous = _number(previous_flow.get(key))
        if current is not None:
            add_signed(current, weight, weight)
        if current is not None and previous is not None:
            add_signed(current - previous, 0.75, 0.75)

    fx_values = [
        _number(item.get("close"))
        for item in (fx.get("points") or [])
        if isinstance(item, dict) and _number(item.get("close")) is not None
    ]
    fx_trend = analyze_trend(fx_values) if len(fx_values) >= 55 else {}
    fx_trend_score = _number(fx.get("trend_score"))
    if fx_trend_score is None:
        fx_trend_score = _number(fx_trend.get("trend_score"))
    if fx_trend_score is not None and abs(fx_trend_score) >= 15.0:
        # USD/KRW rising is a headwind for Korean risk assets.
        add_signed(
            -fx_trend_score / 100.0,
            fx_trend_weight_multiplier,
            fx_trend_weight_multiplier,
        )
        reasons.append(
            f"USD/KRW EMA 추세점수 {fx_trend_score:+.1f} "
            f"(역방향·V18 가중 {fx_trend_weight_multiplier:.1f}배)"
        )

    flow_context_score = _clamp(
        (bull - bear) / max(1.0, bull + bear)
    ) * 100.0
    samsung_component_score = samsung_score * 100.0
    hynix_component_score = hynix_score * 100.0
    configured_us_market_weight = sum(us_market_weights.values())
    # A missing SOX/SOXX/NQ source leaves only its own share neutral; it does
    # not inflate the weight of the remaining US-market inputs.
    us_market_score = (
        us_market_weighted_total / configured_us_market_weight
        if configured_us_market_weight > 0 else 0.0
    ) * 100.0

    score = (
        flow_context_score * (flow_weight / total_weight)
        + samsung_component_score * (samsung_weight / total_weight)
        + hynix_component_score * (hynix_weight / total_weight)
        + us_market_score * (us_market_weight / total_weight)
    )
    score = max(-100.0, min(100.0, score))

    if score >= bullish_threshold:
        direction = "BULLISH"
    elif score <= bearish_threshold:
        direction = "BEARISH"
    else:
        direction = "WAIT"

    samsung_day = _number((samsung or {}).get("day_change_pct"))
    samsung_15m = _number((samsung or {}).get("change_15m_pct"))
    if samsung_15m is None:
        samsung_15m = _number((samsung or {}).get("change_5m_pct"))
    hynix_day = _number((hynix or {}).get("day_change_pct"))
    hynix_15m = _number((hynix or {}).get("change_15m_pct"))
    if hynix_15m is None:
        hynix_15m = _number((hynix or {}).get("change_5m_pct"))
    samsung_vol = _number((samsung or {}).get("volume_ratio_20"))
    hynix_vol = _number((hynix or {}).get("volume_ratio_20"))
    reasons.extend([
        f"삼성전자 EMA 추세점수 {samsung_component_score:+.1f}",
        f"SK하이닉스 EMA 추세점수 {hynix_component_score:+.1f}",
    ])
    if samsung_vol is not None:
        reasons.append(f"삼성전자 거래량/최근20분 {samsung_vol:.2f}배")
    if hynix_vol is not None:
        reasons.append(f"하이닉스 거래량/최근20분 {hynix_vol:.2f}배")
    us_parts = []
    for key in ("SOX", "SOXX", "NQ", "US10Y", "VIX"):
        snap = us_market.get(key)
        if key in us_market_scores and isinstance(snap, dict):
            us_parts.append(f"{key} EMA 추세점수 {us_market_scores[key]:+.1f}")
    if us_parts:
        reasons.insert(0, "미국시장 " + " | ".join(us_parts))

    flow_ts = int(_number(current_flow.get("timestamp"), 0.0) or 0)
    fx_points = fx.get("points") or []
    fx_ts = (
        int(_number(fx_points[-1].get("timestamp"), 0.0) or 0)
        if fx_points and isinstance(fx_points[-1], dict) else 0
    )
    samsung_ts = int(_number((samsung or {}).get("timestamp"), 0.0) or 0)
    hynix_ts = int(_number((hynix or {}).get("timestamp"), 0.0) or 0)
    us_keys = ":".join(
        f"{key}={int(_number((us_market.get(key) or {}).get('timestamp'), 0.0) or 0) // 60}"
        for key in ("SOX", "SOXX", "NQ", "US10Y", "VIX")
    )
    bar_key = str(market.get("last_three_minute_bar_key") or market.get("last_bar_key") or "")
    data_key = (
        f"{flow_ts // 60}:{fx_ts // 60}:"
        f"{samsung_ts // 60}:{hynix_ts // 60}:{bar_key}:US:{us_keys}"
    )
    return {
        "direction": direction,
        "score": round(score, 2),
        "status": "READY",
        "reason": " / ".join(reasons) if reasons else "국내 수급·미국 시장 방향 우위 불충분",
        "bull_score": round(bull, 2),
        "bear_score": round(bear, 2),
        "data_key": data_key,
        "component_scores": {
            "FLOW_FX_PRICE": round(flow_context_score, 2),
            "SAMSUNG": round(samsung_component_score, 2),
            "SK_HYNIX": round(hynix_component_score, 2),
            "US_MARKET": round(us_market_score, 2),
        },
        "us_market_coverage_points": round(available_base_us_market_weight, 1),
        "effective_us_market_coverage_points": round(available_us_market_weight, 1),
        "us_market_scores": us_market_scores,
        "us_market_rows": us_market_rows,
        "effective_factor_weights": {
            "FLOW_FX_PRICE": round(flow_weight, 2),
            "SAMSUNG": round(samsung_weight, 2),
            "SK_HYNIX": round(hynix_weight, 2),
            "US_MARKET": round(us_market_weight, 2),
        },
        "effective_us_market_weights": {
            key: round(value, 4) for key, value in us_market_weights.items()
        },
        "v18_weighting": {
            "bluechip_multipliers": {
                "SAMSUNG": samsung_multiplier,
                "SK_HYNIX": hynix_multiplier,
            },
            "us_market_multipliers": dict(us_market_weight_multipliers),
            "usdkrw_multiplier": fx_trend_weight_multiplier,
        },
        "us_market_errors": (
            us_market.get("errors") if isinstance(us_market.get("errors"), dict) else {}
        ),
        "details": {
            "flow_context_score": round(flow_context_score, 2),
            "fx_trend_score": round(fx_trend_score, 2) if fx_trend_score is not None else None,
            "flow_inputs": {
                key: _number(current_flow.get(key))
                for key in (
                    "futures_foreign_net_qty",
                    "futures_institution_net_qty",
                    "spot_foreign_net_qty",
                    "spot_institution_net_qty",
                    "program_net_buy_amt",
                )
            },
            "samsung_day_change_pct": samsung_day,
            "samsung_15m_change_pct": samsung_15m,
            "samsung_volume_ratio_20": samsung_vol,
            "hynix_day_change_pct": hynix_day,
            "hynix_15m_change_pct": hynix_15m,
            "hynix_volume_ratio_20": hynix_vol,
            "us_market_scores": us_market_scores,
            "us_market_rows": us_market_rows,
            "us_market_errors": (
                us_market.get("errors") if isinstance(us_market.get("errors"), dict) else {}
            ),
            "us_market_coverage_points": round(available_base_us_market_weight, 1),
            "effective_us_market_coverage_points": round(available_us_market_weight, 1),
        },
    }


# =============================================================================
# 12.01.10 — Compact Decision Engine inputs and scoring.
# KOR: KOSPI200 futures 40 / Samsung 20 / SK hynix 20 / US context 20.
# USA: Nasdaq futures 30 / SOXX 30 / VIX 15 / crude oil 10 / 10Y yields 15.
# VIX/USO/TNX are contrarian risk factors; VIXY, USO and IEF are ETF proxies.
# =============================================================================

SIMPLE_KOR_WEIGHTS = {
    "K200F": 40.0,
    "SAMSUNG": 20.0,
    "SK_HYNIX": 20.0,
    "US_MARKET": 20.0,
}
SIMPLE_US_WEIGHTS = {
    "NQ": 30.0,
    "SOXX": 30.0,
    "VIX": 15.0,
    "OIL": 10.0,
    "TNX": 15.0,
}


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
    proxy = str(
        (snapshot or {}).get("proxy_symbol")
        or (snapshot or {}).get("symbol")
        or (snapshot or {}).get("source_symbol")
        or ""
    ).upper()
    if key in {"VIX", "OIL"}:
        return -raw
    if key == "TNX":
        # TNX rising means yields rising (normally negative for risk assets).
        # IEF rising means Treasury prices rising/yields falling (positive).
        return raw if proxy == "IEF" else -raw
    return raw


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
    # During KOR cash hours the latest US cash-market close is a valid context;
    # Nasdaq futures remain the fresher continuously-traded input.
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
        "NQ": us_intraday_age, "SOXX": us_cash_age,
        "VIX": us_intraday_age, "OIL": us_intraday_age, "TNX": us_intraday_age,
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
    """USA: Nasdaq futures 30, SOXX 30, VIX 15, crude oil 10, US10Y 15."""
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
        "NQ": 7200.0 if off_session else 180.0,
        "SOXX": soxx_max_age_sec,
        "VIX": 86400.0 if off_session else 180.0,
        "OIL": 86400.0 if off_session else 180.0,
        "TNX": 86400.0 if off_session else 180.0,
    }
    values = {
        key: _simple_directional_score(
            key, snapshot.get(key), now_ts=now_value,
            max_age_sec=limits[key],
        )
        for key in SIMPLE_US_WEIGHTS
    }
    # Require the two primary market anchors and at least one of the risk inputs.
    available = sum(value is not None for value in values.values())
    primary_ready = values.get("NQ") is not None and values.get("SOXX") is not None
    if not primary_ready or available < 3:
        missing = [key for key, value in values.items() if value is None]
        return {
            "status": "DATA_WAIT", "score": None,
            "reason": "나스닥 선물과 SOXX, 그리고 위험·금리 보조지표 1개 이상이 필요합니다: " + ", ".join(missing),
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
        "NQ": "나스닥 선물", "SOXX": "SOXX", "VIX": "VIX/VIXY",
        "OIL": "원유 USO ETF", "TNX": "미국 10년물 TNX/IEF",
    }
    return {
        "status": "READY" if not missing else "PARTIAL",
        "score": score,
        "reason": (
            "나스닥 선물·SOXX·변동성·원유·미국 10년물 추세 종합"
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


def fetch_simple_us_market_snapshot(
    now_ts=None, max_workers=6, provider_keys=None, kis_snapshot_fetcher=None
):
    """KIS-first: use KIS NQ/SOXX/USO/VIXY/IEF; fall back only on missing/stale inputs."""
    now_value = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    provider_keys = provider_keys if isinstance(provider_keys, dict) else {}
    result = {
        "NQ": None, "SOXX": None, "VIX": None, "OIL": None, "TNX": None,
        "errors": {}, "fetched_at": now_value,
    }

    def _proxy_snapshot(snapshot, symbol, proxy_for):
        if not isinstance(snapshot, dict):
            return None
        proxy = dict(snapshot)
        proxy.update({
            "symbol": symbol,
            "source_symbol": symbol,
            "proxy_symbol": symbol,
            "proxy_for": proxy_for,
        })
        return proxy

    # KIS is always queried first. A healthy KIS candle is returned directly by
    # _fetch_intraday_snapshot_with_fallbacks without contacting external vendors.
    if callable(kis_snapshot_fetcher):
        try:
            kis_data = kis_snapshot_fetcher(now_ts=now_value)
            if isinstance(kis_data, dict):
                for key in ("NQ", "SOXX", "OIL"):
                    if isinstance(kis_data.get(key), dict):
                        result[key] = dict(kis_data[key])
                # KIS provides ETF proxies for VIX and the 10-year yield.
                result["_VIXY"] = _proxy_snapshot(kis_data.get("VIXY"), "VIXY", "VIX")
                result["_IEF"] = _proxy_snapshot(kis_data.get("IEF"), "IEF", "TNX")
                direct_vix = kis_data.get("VIX")
                direct_tnx = kis_data.get("TNX")
                result["VIX"] = (
                    dict(direct_vix) if isinstance(direct_vix, dict)
                    else result["_VIXY"]
                )
                result["TNX"] = (
                    dict(direct_tnx) if isinstance(direct_tnx, dict)
                    else result["_IEF"]
                )
                if isinstance(kis_data.get("errors"), dict):
                    result["errors"].update(kis_data["errors"])
        except Exception as exc:
            result["errors"]["KIS"] = f"{type(exc).__name__}: {str(exc)[:180]}"

    specs = {
        "NQ": ("NQ=F", "1d"),
        "VIX": ("^VIX", "5d"),
        "OIL": ("USO", "5d"),
        "TNX": ("^TNX", "5d"),
        "SOXX": ("SOXX", "5d"),
    }
    # Run freshness checks for every factor. Valid KIS snapshots short-circuit
    # immediately; only missing/stale KIS values reach Alpaca/TwelveData/Yahoo.
    fetch_keys = tuple(specs.keys())
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
        future_map = {
            pool.submit(
                _fetch_intraday_snapshot_with_fallbacks,
                specs[key][0], key,
                now_ts=now_value,
                range_period=specs[key][1],
                provider_keys=provider_keys,
                trend_analyzer=analyze_usa_trend,
                max_age_sec=180.0,
                prior_snapshot=result.get(key),
            ): key
            for key in fetch_keys
        }
        for future in as_completed(future_map):
            key = future_map[future]
            try:
                result[key] = future.result()
            except Exception as exc:
                result["errors"][key] = f"{type(exc).__name__}: {str(exc)[:240]}"

    # Preserve the reason a KIS value was rejected when a secondary provider
    # eventually supplied a snapshot; otherwise the published source hides it.
    for factor_key in ("NQ", "SOXX", "VIX", "OIL", "TNX"):
        snapshot = result.get(factor_key)
        fallback_reason = (
            str(snapshot.get("fallback_reason") or "").strip()
            if isinstance(snapshot, dict) else ""
        )
        if fallback_reason:
            detail = f"KIS→2차 공급자 전환: {fallback_reason[:260]}"
            existing = str(result["errors"].get(factor_key) or "").strip()
            result["errors"][factor_key] = (
                f"{existing} | {detail}" if existing else detail
            )[:520]

    # Keep the proxy fallback explicit in the published symbol/source fields.
    vix_score_ready = _simple_factor_score(
        result.get("VIX"), now_ts=now_value, max_age_sec=86400.0
    ) is not None
    if not vix_score_ready:
        vixy = result.get("_VIXY")
        if _simple_factor_score(
            vixy, now_ts=now_value, max_age_sec=86400.0
        ) is not None:
            result["VIX"] = dict(vixy)
    tnx_score_ready = _simple_factor_score(
        result.get("TNX"), now_ts=now_value, max_age_sec=86400.0
    ) is not None
    if not tnx_score_ready:
        ief = result.get("_IEF")
        if _simple_factor_score(
            ief, now_ts=now_value, max_age_sec=86400.0
        ) is not None:
            result["TNX"] = dict(ief)

    for key, label in (
        ("NQ", "나스닥 선물 NQ=F"), ("SOXX", "SOXX"),
        ("VIX", "VIX/VIXY"), ("OIL", "원유 USO ETF"),
        ("TNX", "10년물 TNX/IEF"),
    ):
        if not isinstance(result.get(key), dict):
            result["errors"].setdefault(key, f"{label} 데이터 없음")
    return result

