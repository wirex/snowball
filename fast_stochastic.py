"""Completed 10-minute Fast Stochastic helper for SnowBall.

The indicator consumes KIS one-minute OHLC candles, aggregates only complete,
contiguous 10-minute candles, and calculates Fast %K(5) with Fast %D(3).
Signals are observation-only: BUY requires %K <= 20 and turning upward;
SELL requires %K >= 80 and turning downward.
"""
from __future__ import annotations

from datetime import datetime
import math
from zoneinfo import ZoneInfo
from typing import Any

import pandas as pd


def build_completed_10m_bars(
    minute_frame: Any,
    now: datetime | None = None,
    market: str = "USA",
    width_minutes: int = 10,
) -> pd.DataFrame:
    """Aggregate contiguous, completed 1m bars into 10m OHLCV bars.

    The minute_key is the source minute's opening timestamp. A source minute
    is complete only after minute_key + 1 minute <= the current local minute.
    Incomplete buckets, missing minutes, mixed sessions and mixed session dates
    are discarded to avoid fabricating stochastic inputs.
    """
    empty_columns = ["bar_key", "bucket_key", "open", "high", "low", "close", "volume"]
    if not isinstance(minute_frame, pd.DataFrame) or minute_frame.empty:
        return pd.DataFrame(columns=empty_columns)

    try:
        width = max(2, min(60, int(width_minutes)))
    except (TypeError, ValueError, OverflowError):
        width = 10

    attrs = getattr(minute_frame, "attrs", {}) or {}
    timezone_name = str(
        attrs.get("bar_timezone")
        or ("America/New_York" if str(market or "").upper() == "USA" else "Asia/Seoul")
    )
    try:
        source_tz = ZoneInfo(timezone_name)
    except Exception:
        timezone_name = "America/New_York" if str(market or "").upper() == "USA" else "Asia/Seoul"
        source_tz = ZoneInfo(timezone_name)

    try:
        if now is None:
            local_now = datetime.now(source_tz)
        elif now.tzinfo is None:
            local_now = now.replace(tzinfo=source_tz)
        else:
            local_now = now.astimezone(source_tz)
        now_floor = pd.Timestamp(local_now.replace(second=0, microsecond=0, tzinfo=None))
    except Exception:
        return pd.DataFrame(columns=empty_columns)

    frame = minute_frame.copy()
    if "minute_key" not in frame.columns:
        return pd.DataFrame(columns=empty_columns)

    frame["minute_key"] = frame["minute_key"].astype(str).str.strip()
    frame["_minute_dt"] = pd.to_datetime(
        frame["minute_key"], format="%Y%m%d%H%M", errors="coerce"
    )
    required = ("open", "high", "low", "close")
    if any(column not in frame.columns for column in required):
        return pd.DataFrame(columns=empty_columns)

    for column in (*required, "volume"):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        elif column == "volume":
            frame[column] = 0.0

    frame = frame.dropna(subset=["_minute_dt", "open", "high", "low", "close"]).copy()
    if frame.empty:
        return pd.DataFrame(columns=empty_columns)

    frame = frame[
        (frame["open"] > 0)
        & (frame["high"] > 0)
        & (frame["low"] > 0)
        & (frame["close"] > 0)
        & (frame["high"] >= frame["low"])
        & (frame["_minute_dt"] + pd.Timedelta(minutes=1) <= now_floor)
    ].copy()
    if frame.empty:
        return pd.DataFrame(columns=empty_columns)

    frame = frame.sort_values("_minute_dt").drop_duplicates(
        subset=["minute_key"], keep="last"
    )
    frame["_bucket"] = frame["_minute_dt"].dt.floor(f"{width}min")
    frame["_session"] = (
        frame["session"].fillna("").astype(str).str.upper().str.strip()
        if "session" in frame.columns else ""
    )
    frame["_session_date"] = (
        frame["session_date"].fillna("").astype(str).str.strip()
        if "session_date" in frame.columns else ""
    )
    frame["_session_date"] = frame["_session_date"].where(
        frame["_session_date"] != "", frame["_minute_dt"].dt.strftime("%Y%m%d")
    )

    result = []
    group_columns = ["_bucket", "_session", "_session_date"]
    for (bucket, session, session_date), group in frame.groupby(
        group_columns, sort=True, dropna=False
    ):
        actual = list(group["_minute_dt"].drop_duplicates().sort_values())
        expected = list(pd.date_range(start=bucket, periods=width, freq="min"))
        if actual != expected:
            continue
        if bucket + pd.Timedelta(minutes=width) > now_floor:
            continue
        group = group.sort_values("_minute_dt")
        result.append({
            "bar_key": (bucket + pd.Timedelta(minutes=width - 1)).strftime("%Y%m%d%H%M"),
            "bucket_key": bucket.strftime("%Y%m%d%H%M"),
            "session": str(session or ""),
            "session_date": str(session_date or ""),
            "open": float(group["open"].iloc[0]),
            "high": float(group["high"].max()),
            "low": float(group["low"].min()),
            "close": float(group["close"].iloc[-1]),
            "volume": float(group["volume"].fillna(0.0).sum()),
            "minute_count": int(group["_minute_dt"].nunique()),
        })

    if not result:
        return pd.DataFrame(columns=empty_columns)
    return pd.DataFrame(result).sort_values("bucket_key").reset_index(drop=True)


def calculate_fast_stochastic_10m(
    bars: Any,
    k_period: int = 5,
    d_period: int = 3,
    oversold: float = 20.0,
    overbought: float = 80.0,
) -> dict:
    """Calculate Fast %K and the display-only Fast %D from completed 10m bars."""
    try:
        k_length = max(2, min(50, int(k_period)))
    except (TypeError, ValueError, OverflowError):
        k_length = 5
    try:
        d_length = max(1, min(20, int(d_period)))
    except (TypeError, ValueError, OverflowError):
        d_length = 3

    if isinstance(bars, pd.DataFrame):
        rows = bars.to_dict("records")
    elif isinstance(bars, (list, tuple)):
        rows = list(bars)
    else:
        rows = []

    clean = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            high = float(row.get("high"))
            low = float(row.get("low"))
            close = float(row.get("close"))
        except (TypeError, ValueError, OverflowError):
            continue
        if not all(math.isfinite(value) and value > 0 for value in (high, low, close)):
            continue
        if high < low or close < low - 1e-9 or close > high + 1e-9:
            continue
        clean.append({
            "high": high,
            "low": low,
            "close": close,
            "bar_key": str(row.get("bar_key") or row.get("bucket_key") or ""),
        })

    latest_bar_key = clean[-1]["bar_key"] if clean else ""
    if len(clean) < k_length:
        return {
            "ready": False, "signal_ready": False, "signal": "DATA_WAIT",
            "zone": "DATA_WAIT", "fast_k": None, "fast_d": None,
            "previous_fast_k": None, "bar_key": latest_bar_key,
            "completed_bars": len(clean), "required_bars": k_length,
            "k_period": k_length, "d_period": d_length,
            "reason": f"완료 10분봉 부족 ({len(clean)}/{k_length})",
        }

    k_values: list[float | None] = [None] * len(clean)
    for index in range(k_length - 1, len(clean)):
        window = clean[index - k_length + 1:index + 1]
        highest = max(item["high"] for item in window)
        lowest = min(item["low"] for item in window)
        span = highest - lowest
        value = 50.0 if span <= 1e-12 else (
            100.0 * (clean[index]["close"] - lowest) / span
        )
        k_values[index] = max(0.0, min(100.0, float(value)))

    current_k = float(k_values[-1])
    previous_k = (
        float(k_values[-2])
        if len(k_values) >= 2 and k_values[-2] is not None else None
    )
    recent_k = [float(value) for value in k_values if value is not None]
    current_d = (
        sum(recent_k[-d_length:]) / float(d_length)
        if len(recent_k) >= d_length else None
    )
    signal_ready = previous_k is not None

    if not signal_ready:
        zone = "OVERSOLD" if current_k <= float(oversold) else (
            "OVERBOUGHT" if current_k >= float(overbought) else "NEUTRAL"
        )
        signal = "WARMUP"
        reason = "Fast %K 이전 완료봉 비교 대기"
    elif current_k <= float(oversold) and current_k > previous_k:
        zone, signal = "OVERSOLD", "BUY"
        reason = f"Fast %K {current_k:.2f} ≤ {float(oversold):.0f}, 과매도 구간 상향 전환"
    elif current_k >= float(overbought) and current_k < previous_k:
        zone, signal = "OVERBOUGHT", "SELL"
        reason = f"Fast %K {current_k:.2f} ≥ {float(overbought):.0f}, 과매수 구간 하향 전환"
    elif current_k <= float(oversold):
        zone, signal = "OVERSOLD", "WAIT"
        reason = f"Fast %K {current_k:.2f} 과매도 구간이나 하락/반전 미확인"
    elif current_k >= float(overbought):
        zone, signal = "OVERBOUGHT", "WAIT"
        reason = f"Fast %K {current_k:.2f} 과매수 구간이나 하락/반전 미확인"
    else:
        zone, signal = "NEUTRAL", "WAIT"
        reason = f"Fast %K {current_k:.2f} 중립 구간"

    return {
        "ready": True,
        "signal_ready": bool(signal_ready),
        "signal": signal,
        "zone": zone,
        "fast_k": current_k,
        "fast_d": current_d,
        "previous_fast_k": previous_k,
        "bar_key": latest_bar_key,
        "completed_bars": len(clean),
        "required_bars": k_length + 1,
        "k_period": k_length,
        "d_period": d_length,
        "oversold": float(oversold),
        "overbought": float(overbought),
        "reason": reason,
    }


def evaluate_fast_stochastic_10m(
    minute_frame: Any,
    now: datetime | None = None,
    market: str = "USA",
    k_period: int = 5,
    d_period: int = 3,
) -> dict:
    """Build complete 10m candles from 1m source data and evaluate Fast Stochastic."""
    bars = build_completed_10m_bars(
        minute_frame, now=now, market=market, width_minutes=10
    )
    result = calculate_fast_stochastic_10m(
        bars, k_period=k_period, d_period=d_period,
        oversold=20.0, overbought=80.0,
    )
    result["timeframe_minutes"] = 10
    result["source"] = "KIS_1M_AGGREGATED_COMPLETED_10M"
    result["source_1m_bars"] = int(len(minute_frame)) if isinstance(minute_frame, pd.DataFrame) else 0
    return result
