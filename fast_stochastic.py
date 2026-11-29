"""Completed 5-minute Fast Stochastic helpers for SnowBall.

The standard defaults are Fast %K(14), Fast %D(3), oversold 20 and
informational overbought 80. The live server can override these four values
from the Google Sheets SETTING tab. Signals use contiguous, completed
5-minute candles only. BUY timing is a completed-bar Fast %K/%D bullish
crossover while Fast %K is at or below the configured oversold threshold.
Selling is determined separately by a completed 3-minute bearish BOS. This
module computes signals only and never submits orders.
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
    width_minutes: int = 5,
) -> pd.DataFrame:
    """Aggregate contiguous, completed 1m bars into OHLCV bars (5m for live signals).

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
    # KOR KIS minute feed uses stck_bsop_date/stck_cntg_hour and stck_* OHLC
    # fields; USA feed already has minute_key/open/high/low/close.
    if "minute_key" not in frame.columns:
        date_column = next(
            (name for name in ("stck_bsop_date", "xymd", "date") if name in frame.columns),
            None,
        )
        time_column = next(
            (name for name in ("stck_cntg_hour", "xhms", "time") if name in frame.columns),
            None,
        )
        if not date_column or not time_column:
            return pd.DataFrame(columns=empty_columns)

        def _digits(value: Any) -> str:
            return "".join(character for character in str(value or "") if character.isdigit())

        date_values = frame[date_column].map(lambda value: _digits(value)[:8])
        def _minute_hhmm(value: Any) -> str:
            digits = _digits(value)
            return digits[:4] if len(digits) >= 4 else digits.zfill(4)

        time_values = frame[time_column].map(_minute_hhmm)
        frame["minute_key"] = date_values + time_values

    aliases = {
        "open": ("stck_oprc", "oprc"),
        "high": ("stck_hgpr", "hgpr"),
        "low": ("stck_lwpr", "lwpr"),
        "close": ("stck_prpr", "last", "clos"),
        "volume": ("cntg_vol", "evol", "tvol"),
    }
    for target, candidates in aliases.items():
        if target not in frame.columns:
            source = next((name for name in candidates if name in frame.columns), None)
            if source:
                frame[target] = frame[source]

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
    k_period: int = 14,
    d_period: int = 3,
    oversold: float = 20.0,
    overbought: float = 80.0,
) -> dict:
    """Calculate Fast %K and display-only Fast %D from completed bars (5m live timeframe)."""
    try:
        k_length = max(2, min(50, int(k_period)))
    except (TypeError, ValueError, OverflowError):
        k_length = 14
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
    # A crossover requires both current and previous %D(3), therefore
    # K(14) needs 17 completed candles (not merely 16). 
    required_bars = k_length + d_length
    if len(clean) < required_bars:
        return {
            "ready": False, "signal_ready": False, "signal": "DATA_WAIT",
            "zone": "DATA_WAIT", "fast_k": None, "fast_d": None,
            "previous_fast_k": None, "previous_fast_d": None,
            "bullish_cross": False, "bar_key": latest_bar_key,
            "completed_bars": len(clean), "required_bars": required_bars,
            "k_period": k_length, "d_period": d_length,
            "reason": f"완료 10분봉 부족 ({len(clean)}/{required_bars})",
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
    previous_d = (
        sum(recent_k[-d_length - 1:-1]) / float(d_length)
        if len(recent_k) >= d_length + 1 else None
    )
    bullish_cross = bool(
        current_d is not None and previous_d is not None
        and previous_k is not None
        and previous_k <= previous_d
        and current_k > current_d
    )
    signal_ready = current_d is not None and previous_d is not None

    if bullish_cross and current_k <= float(oversold):
        zone, signal = "BUY_SETUP", "BUY"
        reason = (
            f"Fast %K가 %D 상향 돌파 "
            f"({previous_k:.2f}≤{previous_d:.2f} → {current_k:.2f}>{current_d:.2f}) "
            f"및 %K≤{float(oversold):.0f}"
        )
    elif current_k <= float(oversold):
        zone, signal = "OVERSOLD", "WAIT"
        reason = (
            f"과매도 구간(%K={current_k:.2f})이나 "
            "K/%D 상향 교차 미확정 — 매수 대기"
        )
    elif current_k >= float(overbought):
        zone, signal = "OVERBOUGHT", "WAIT"
        reason = (
            f"과매수 참고 구간(%K={current_k:.2f}) "
            "— Stochastic 매도는 사용하지 않고 BOS 청산을 대기"
        )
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
        "previous_fast_d": previous_d,
        "bullish_cross": bullish_cross,
        "bar_key": latest_bar_key,
        "completed_bars": len(clean),
        "required_bars": required_bars,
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
    k_period: int = 14,
    d_period: int = 3,
    oversold: float = 20.0,
    overbought: float = 80.0,
) -> dict:
    """Build complete 5m candles from 1m source data and evaluate Fast Stochastic."""
    bars = build_completed_10m_bars(
        minute_frame, now=now, market=market, width_minutes=5
    )
    result = calculate_fast_stochastic_10m(
        bars, k_period=k_period, d_period=d_period,
        oversold=oversold, overbought=overbought,
    )
    result["timeframe_minutes"] = 5
    result["source"] = "KIS_1M_AGGREGATED_COMPLETED_5M"
    result["source_1m_bars"] = int(len(minute_frame)) if isinstance(minute_frame, pd.DataFrame) else 0
    return result



def build_completed_3m_bars(
    minute_frame: Any,
    now: datetime | None = None,
    market: str = "USA",
) -> pd.DataFrame:
    """Aggregate only complete, contiguous 1-minute inputs into 3-minute bars."""
    return build_completed_10m_bars(
        minute_frame, now=now, market=market, width_minutes=3
    )


def detect_bearish_bos_3m(
    bars: Any,
    lookback_bars: int = 30,
    swing_side_bars: int = 2,
) -> dict:
    """Detect a fresh completed-3m close below the latest confirmed swing low."""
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
        if not all(math.isfinite(v) and v > 0 for v in (high, low, close)):
            continue
        if high < low or close < low - 1e-9 or close > high + 1e-9:
            continue
        clean.append({
            "high": high, "low": low, "close": close,
            "bar_key": str(row.get("bar_key") or row.get("bucket_key") or ""),
        })

    side = max(1, min(5, int(swing_side_bars or 2)))
    lookback = max(7, min(200, int(lookback_bars or 30)))
    recent = clean[-lookback:]
    latest_key = recent[-1]["bar_key"] if recent else ""
    empty = {
        "ready": False, "event": False, "direction": "NEUTRAL",
        "bar_key": latest_key, "pivot_bar_key": "", "level": None,
        "close": recent[-1]["close"] if recent else None,
        "previous_close": recent[-2]["close"] if len(recent) >= 2 else None,
        "reason": "완료 3분봉 또는 확정 스윙저점 데이터 부족",
    }
    if len(recent) < side * 2 + 3:
        return empty

    current = recent[-1]
    previous = recent[-2]
    pivots = []
    # The last 'side' bars are right-side confirmation bars; the current bar
    # is tested only for the break and cannot itself become a confirmed pivot.
    for index in range(side, len(recent) - side - 1):
        candidate = recent[index]["low"]
        left = [recent[pos]["low"] for pos in range(index - side, index)]
        right = [recent[pos]["low"] for pos in range(index + 1, index + side + 1)]
        if candidate < min(left) and candidate < min(right):
            pivots.append((index, recent[index]))
    if not pivots:
        return {**empty, "ready": True, "reason": "확정된 3분봉 스윙저점 없음"}

    pivot_index, pivot = pivots[-1]
    level = float(pivot["low"])
    event = bool(previous["close"] >= level and current["close"] < level)
    return {
        "ready": True,
        "event": event,
        "direction": "BEARISH" if event else "NEUTRAL",
        "bar_key": current["bar_key"],
        "pivot_bar_key": pivot["bar_key"],
        "level": level,
        "close": float(current["close"]),
        "previous_close": float(previous["close"]),
        "pivot_index": pivot_index,
        "reason": (
            f"완료 3분봉 종가 {current['close']:.4f}가 "
            f"확정 스윙저점 {level:.4f} 하향 이탈"
            if event else "신규 Bearish BOS 없음"
        ),
    }


def summarize_nxt_premarket_quotes(
    quotes: Any,
    min_symbols: int = 3,
    direction_threshold_pct: float = 0.15,
    breadth_threshold: float = 0.60,
) -> dict:
    """Summarize current NXT premarket constituent quotes as KOR market context."""
    valid = []
    for quote in quotes if isinstance(quotes, (list, tuple)) else []:
        if not isinstance(quote, dict):
            continue
        try:
            change = float(quote.get("change_pct"))
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(change):
            continue
        valid.append({
            "ticker": str(quote.get("ticker") or ""),
            "change_pct": change,
        })

    count = len(valid)
    if count < max(1, int(min_symbols)):
        return {
            "ready": False, "direction": "UNKNOWN", "symbol_count": count,
            "average_change_pct": None, "advancing_ratio": None,
            "declining_ratio": None, "quotes": valid,
            "reason": f"NXT 유효 종목 부족 ({count}/{max(1, int(min_symbols))})",
        }

    average = sum(item["change_pct"] for item in valid) / count
    advancing = sum(1 for item in valid if item["change_pct"] > 0.0)
    declining = sum(1 for item in valid if item["change_pct"] < 0.0)
    advancing_ratio = advancing / count
    declining_ratio = declining / count
    if average >= abs(float(direction_threshold_pct)) and advancing_ratio >= float(breadth_threshold):
        direction = "BULLISH"
    elif average <= -abs(float(direction_threshold_pct)) and declining_ratio >= float(breadth_threshold):
        direction = "BEARISH"
    else:
        direction = "NEUTRAL"

    return {
        "ready": True, "direction": direction, "symbol_count": count,
        "average_change_pct": round(average, 4),
        "advancing_ratio": round(advancing_ratio, 4),
        "declining_ratio": round(declining_ratio, 4),
        "quotes": valid,
        "reason": (
            f"NXT {count}종목 평균 {average:+.3f}% "
            f"| 상승 {advancing}/{count} | 하락 {declining}/{count} "
            f"| 방향 {direction}"
        ),
    }
