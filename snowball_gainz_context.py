
"""Session-aware completed 5-minute context for the local GainzAlgo signal engine.

The 5-minute EMA is continuous across USA sessions so it can use prior completed
candles as indicator warm-up. Session VWAP is cumulative only within the current
session, preventing KIS DAY/AFTER prices from contaminating a fresh PREMARKET VWAP.
"""
from __future__ import annotations

import pandas as pd
from zoneinfo import ZoneInfo


_NEW_YORK = ZoneInfo("America/New_York")
_KST = ZoneInfo("Asia/Seoul")


def _empty_context() -> pd.DataFrame:
    return pd.DataFrame(
        columns=["open", "high", "low", "close", "volume", "session_key", "ema20", "vwap"]
    )


def should_release_first_session_direction(
    session_date: str,
    session: str,
    direction: str,
    last_alert_record,
    last_direction_notice_record=None,
) -> bool:
    """Allow one first-direction release in a new PREMARKET session.

    A successful [매매] alert or [시작 방향] notice both count as today's
    published direction. Both records are persisted with normal engine state.
    """
    session_date = str(session_date or "").strip()
    session = str(session or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if not session_date or session != "PREMARKET" or direction not in ("BULLISH", "BEARISH"):
        return False

    for record in (last_alert_record, last_direction_notice_record):
        record = record if isinstance(record, dict) else {}
        if (
            str(record.get("session_date") or "").strip() == session_date
            and str(record.get("session") or "").upper().strip() == "PREMARKET"
        ):
            return False
    return True


def build_completed_5m_context(
    bars: pd.DataFrame,
    signal_ts,
    current_session_key: str,
) -> pd.DataFrame:
    """Aggregate completed 1-minute bars into 5-minute candles by session.

    Returns every completed 5-minute candle for continuous EMA20 calculation.
    The last returned row must belong to the current session; otherwise the
    current session has not yet produced a fully completed 5-minute candle and
    the caller must wait rather than reusing a previous session's VWAP.
    """
    required = {"ts", "open", "high", "low", "close", "volume", "session_key"}
    if bars is None or not isinstance(bars, pd.DataFrame) or bars.empty:
        return _empty_context()
    if not required.issubset(bars.columns):
        return _empty_context()

    try:
        work = bars[list(required)].copy()
        source_times = pd.to_datetime(work["ts"], errors="coerce")
        if source_times.dt.tz is None:
            source_times_kst = (
                source_times.dt.tz_localize(
                    _NEW_YORK,
                    ambiguous="NaT",
                    nonexistent="shift_forward",
                )
                .dt.tz_convert(_KST)
            )
        else:
            source_times_kst = source_times.dt.tz_convert(_KST)
        work["ts"] = source_times_kst.dt.tz_localize(None)
        for column in ("open", "high", "low", "close", "volume"):
            work[column] = pd.to_numeric(work[column], errors="coerce")
        work = work.dropna(subset=["ts", "high", "low", "close"]).copy()
        if work.empty:
            return _empty_context()
        work["volume"] = work["volume"].fillna(0.0).clip(lower=0.0)
        work["session_key"] = work["session_key"].astype(str)
        work = work.sort_values("ts")

        pieces = []
        for session_key, group in work.groupby("session_key", sort=False):
            indexed = group.set_index("ts").sort_index()
            five = (
                indexed.resample("5min", label="left", closed="left")
                .agg(
                    open=("open", "first"),
                    high=("high", "max"),
                    low=("low", "min"),
                    close=("close", "last"),
                    volume=("volume", "sum"),
                )
                .dropna(subset=["close", "high", "low"])
            )
            if five.empty:
                continue
            five["session_key"] = str(session_key)
            pieces.append(five)

        if not pieces:
            return _empty_context()

        five = pd.concat(pieces).sort_index()
        signal_time = pd.Timestamp(signal_ts)
        if signal_time.tzinfo is None:
            signal_time = signal_time.tz_localize(
                _NEW_YORK,
                ambiguous="NaT",
                nonexistent="shift_forward",
            )
        signal_time = signal_time.tz_convert(_KST).tz_localize(None)
        completed_until = signal_time.floor("5min")
        completed = five[five.index < completed_until].copy()
        if completed.empty:
            return _empty_context()
        if str(completed.iloc[-1]["session_key"]) != str(current_session_key):
            return _empty_context()

        # EMA20 uses all prior completed 5-minute candles, including the previous
        # session, while VWAP is independently reset for each session key.
        completed["ema20"] = completed["close"].ewm(
            span=20, adjust=False, min_periods=20
        ).mean()
        typical_price = (
            completed["high"] + completed["low"] + completed["close"]
        ) / 3.0
        session_groups = completed["session_key"]
        cum_pv = (
            (typical_price * completed["volume"])
            .groupby(session_groups)
            .cumsum()
        )
        cum_volume = completed["volume"].groupby(session_groups).cumsum()
        completed["vwap"] = cum_pv / cum_volume.replace(0.0, float("nan"))
        return completed
    except Exception:
        return _empty_context()
