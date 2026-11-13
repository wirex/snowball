"""Persistent multi-timeframe trend context for Snowball.

The strategy consumes completed 1-minute KIS bars, archives them locally, and
rebuilds completed 15-minute and 60-minute candles after every process restart.
No network requests or order actions are performed in this module.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

_ARCHIVE_LOCK = threading.RLock()
_ARCHIVE_CACHE = {}
_ARCHIVE_MAX_ROWS = 40000


def _safe_float(value, default=0.0):
    try:
        number = float(value)
        return number if math.isfinite(number) else float(default)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _first_column(frame, candidates):
    return next((name for name in candidates if name in frame.columns), None)


def _parse_frame_rows(frame, mode):
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        return []

    raw = frame.copy()
    if "minute_key" in raw.columns:
        keys = raw["minute_key"].astype(str).str.replace(r"\\D", "", regex=True).str[:12]
    elif "stck_bsop_date" in raw.columns and "stck_cntg_hour" in raw.columns:
        keys = (
            raw["stck_bsop_date"].astype(str).str.replace(r"\\D", "", regex=True).str[:8]
            + raw["stck_cntg_hour"].astype(str).str.replace(r"\\D", "", regex=True).str[:4]
        )
    elif isinstance(raw.index, pd.DatetimeIndex):
        keys = pd.Series(
            [pd.Timestamp(value).strftime("%Y%m%d%H%M") for value in raw.index],
            index=raw.index,
        )
    elif "datetime" in raw.columns:
        parsed = pd.to_datetime(raw["datetime"], errors="coerce")
        keys = parsed.dt.strftime("%Y%m%d%H%M").fillna("")
    else:
        return []

    close_col = _first_column(raw, ("stck_prpr", "close", "Close", "last"))
    if not close_col:
        return []
    open_col = _first_column(raw, ("stck_oprc", "open", "Open"))
    high_col = _first_column(raw, ("stck_hgpr", "high", "High"))
    low_col = _first_column(raw, ("stck_lwpr", "low", "Low"))
    volume_col = _first_column(raw, ("cntg_vol", "evol", "volume", "Volume", "vol"))
    session_col = _first_column(raw, ("session", "market_session"))
    session_date_col = _first_column(raw, ("session_date", "market_date"))

    rows = []
    mode = str(mode or "KOR").upper().strip()
    for position, (_, row) in enumerate(raw.iterrows()):
        key = str(keys.iloc[position] if hasattr(keys, "iloc") else keys[position]).strip()
        if not re.fullmatch(r"\\d{12}", key):
            continue
        try:
            stamp = datetime.strptime(key, "%Y%m%d%H%M")
        except ValueError:
            continue

        close = _safe_float(row.get(close_col), 0.0)
        if close <= 0:
            continue
        open_price = _safe_float(row.get(open_col), close) if open_col else close
        high_price = _safe_float(row.get(high_col), max(open_price, close)) if high_col else max(open_price, close)
        low_price = _safe_float(row.get(low_col), min(open_price, close)) if low_col else min(open_price, close)
        volume = _safe_float(row.get(volume_col), 0.0) if volume_col else 0.0

        session = str(row.get(session_col) or "").upper().strip() if session_col else ""
        if mode == "KOR":
            session = "REGULAR"
        else:
            if session == "GAP":
                # The 07:00~10:00 KST gap has no fresh bars; KIS may return the
                # most recent AFTER candles. Treat those as AFTER for deduplication.
                session = "AFTER"
            if session not in ("DAY", "PRE", "PREMARKET", "REG", "REGULAR", "AFTER"):
                session = "UNKNOWN"
            if session == "PREMARKET":
                session = "PRE"
            if session == "REGULAR":
                session = "REG"

        supplied_date = (
            str(row.get(session_date_col) or "").strip()
            if session_date_col else ""
        )
        supplied_date = re.sub(r"\\D", "", supplied_date)[:8]
        if len(supplied_date) == 8:
            session_date = supplied_date
        elif mode == "USA" and session == "DAY":
            # DAY opens at KST 10:00: NY 21:00 in DST / 20:00 in standard time.
            ny_aware = stamp.replace(tzinfo=ZoneInfo("America/New_York"))
            day_open_ny_hour = 21 if bool(ny_aware.dst()) else 20
            session_date = (
                (stamp.date() + timedelta(days=1)).strftime("%Y%m%d")
                if stamp.hour >= day_open_ny_hour
                else stamp.strftime("%Y%m%d")
            )
        else:
            session_date = stamp.strftime("%Y%m%d")

        rows.append({
            "bar_key": key,
            "session_date": session_date,
            "session": session,
            "open": open_price,
            "high": max(high_price, open_price, close),
            "low": min(low_price, open_price, close),
            "close": close,
            "volume": max(0.0, volume),
        })
    return rows


def _archive_identity(record):
    return "|".join(str(record.get(key) or "") for key in (
        "session_date", "session", "bar_key"
    ))


def _load_archive(path):
    records = []
    if not os.path.isfile(path):
        return records
    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()[-_ARCHIVE_MAX_ROWS:]
        for line in lines:
            try:
                item = json.loads(line)
            except Exception:
                continue
            if isinstance(item, dict) and re.fullmatch(
                r"\\d{12}", str(item.get("bar_key") or "")
            ):
                records.append(item)
    except Exception:
        return []
    return records


def _get_archived_records(frame, mode, ticker, archive_dir):
    mode = str(mode or "KOR").upper().strip()
    ticker = re.sub(r"[^A-Z0-9_-]", "_", str(ticker or "UNKNOWN").upper().strip())
    cache_key = (mode, ticker)
    path = os.path.join(archive_dir, f"{mode}_{ticker}_1m.jsonl")

    with _ARCHIVE_LOCK:
        cache = _ARCHIVE_CACHE.get(cache_key)
        if not isinstance(cache, dict):
            records = _load_archive(path)
            cache = {
                "records": records,
                "keys": {_archive_identity(item) for item in records},
                "path": path,
            }
            _ARCHIVE_CACHE[cache_key] = cache

        new_rows = []
        for record in _parse_frame_rows(frame, mode):
            identity = _archive_identity(record)
            if identity in cache["keys"]:
                continue
            cache["keys"].add(identity)
            cache["records"].append(record)
            new_rows.append(record)

        if new_rows:
            try:
                os.makedirs(archive_dir, exist_ok=True)
                with open(path, "a", encoding="utf-8") as handle:
                    for record in new_rows:
                        handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\\n")
            except Exception:
                # Keep the current process usable, but a restart will need to warm up again.
                pass

        if len(cache["records"]) > _ARCHIVE_MAX_ROWS:
            cache["records"] = cache["records"][-_ARCHIVE_MAX_ROWS:]
            cache["keys"] = {_archive_identity(item) for item in cache["records"]}
            try:
                os.makedirs(archive_dir, exist_ok=True)
                with open(path, "w", encoding="utf-8") as handle:
                    for record in cache["records"]:
                        handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\\n")
            except Exception:
                pass

        return list(cache["records"])


def _aggregate_minutes(records, period_minutes):
    if not records:
        return pd.DataFrame()
    frame = pd.DataFrame(records)
    if frame.empty:
        return frame
    frame["_ts"] = pd.to_datetime(frame["bar_key"], format="%Y%m%d%H%M", errors="coerce")
    frame = frame.dropna(subset=["_ts", "close"])
    if frame.empty:
        return pd.DataFrame()
    frame["_bucket"] = frame["_ts"].dt.floor(f"{int(period_minutes)}min")

    grouped = frame.groupby(
        ["session_date", "session", "_bucket"],
        sort=True,
        dropna=False,
    ).agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        count=("close", "count"),
        last_ts=("_ts", "max"),
    ).reset_index()

    period = int(period_minutes)
    minimum_count = max(1, int(math.ceil(period * 0.80)))
    last_expected_minute = grouped["_bucket"] + pd.Timedelta(minutes=period - 1)
    # Only use bars that have enough one-minute observations and reached the
    # final two minutes of their interval. This excludes the currently forming HTF bar.
    grouped = grouped[
        (grouped["count"] >= minimum_count)
        & (grouped["last_ts"] >= (last_expected_minute - pd.Timedelta(minutes=2)))
    ].copy()
    return grouped.sort_values("_bucket").reset_index(drop=True)


def _ema_direction(frame, fast_span, slow_span, minimum_bars, slope_lookback=3):
    if frame is None or len(frame) < int(minimum_bars):
        return {
            "direction": "NEUTRAL",
            "ready": False,
            "fast_ema": None,
            "slow_ema": None,
            "slope_pct": None,
            "close": None,
            "bar_key": "",
        }
    close = pd.to_numeric(frame["close"], errors="coerce").dropna().reset_index(drop=True)
    if len(close) < int(minimum_bars):
        return {
            "direction": "NEUTRAL", "ready": False, "fast_ema": None,
            "slow_ema": None, "slope_pct": None, "close": None, "bar_key": "",
        }
    fast = close.ewm(span=int(fast_span), adjust=False).mean()
    slow = close.ewm(span=int(slow_span), adjust=False).mean()
    lookback = max(1, int(slope_lookback))
    base_index = max(0, len(slow) - 1 - lookback)
    base = float(slow.iloc[base_index])
    latest_fast = float(fast.iloc[-1])
    latest_slow = float(slow.iloc[-1])
    latest_close = float(close.iloc[-1])
    slope = ((latest_slow / base) - 1.0) * 100.0 if base > 0 else 0.0

    direction = "NEUTRAL"
    if latest_fast > latest_slow and latest_close > latest_slow and slope > 0:
        direction = "BULLISH"
    elif latest_fast < latest_slow and latest_close < latest_slow and slope < 0:
        direction = "BEARISH"

    bar_key = ""
    try:
        bar_key = pd.Timestamp(frame["_bucket"].iloc[-1]).strftime("%Y%m%d%H%M")
    except Exception:
        pass
    return {
        "direction": direction,
        "ready": True,
        "fast_ema": latest_fast,
        "slow_ema": latest_slow,
        "slope_pct": slope,
        "close": latest_close,
        "bar_key": bar_key,
    }


def evaluate_midterm_context(
    completed_1m_frame,
    *,
    mode,
    ticker,
    previous_direction="NEUTRAL",
    archive_dir=".",
    minimum_15m_bars=30,
    minimum_60m_bars=30,
    raw_1m_direction="NEUTRAL",
):
    """Build 15m/60m trend agreement and retain direction through countertrend noise."""
    mode = str(mode or "KOR").upper().strip()
    previous = str(previous_direction or "NEUTRAL").upper().strip()
    if previous not in ("BULLISH", "BEARISH"):
        previous = "NEUTRAL"
    raw_direction = str(raw_1m_direction or "NEUTRAL").upper().strip()
    if raw_direction not in ("BULLISH", "BEARISH"):
        raw_direction = "NEUTRAL"

    try:
        records = _get_archived_records(
            completed_1m_frame, mode, ticker, archive_dir
        )
        bars_15m = _aggregate_minutes(records, 15)
        bars_60m = _aggregate_minutes(records, 60)
        trend_15m = _ema_direction(
            bars_15m, fast_span=5, slow_span=20,
            minimum_bars=max(20, int(minimum_15m_bars or 30)),
        )
        trend_60m = _ema_direction(
            bars_60m, fast_span=20, slow_span=50,
            minimum_bars=max(30, int(minimum_60m_bars or 30)),
        )
        ready = bool(trend_15m["ready"] and trend_60m["ready"])
        agreement = bool(
            ready
            and trend_15m["direction"] in ("BULLISH", "BEARISH")
            and trend_15m["direction"] == trend_60m["direction"]
            and raw_direction == trend_15m["direction"]
        )

        accepted_direction = (
            trend_15m["direction"] if agreement else previous
        )
        changed = bool(
            accepted_direction in ("BULLISH", "BEARISH")
            and accepted_direction != previous
        )
        reason = (
            f"60m EMA20/50={trend_60m['direction']} ({len(bars_60m)}봉), "
            f"15m EMA5/20={trend_15m['direction']} ({len(bars_15m)}봉), "
            f"1m EMA5/20={raw_direction}; "
            + ("상위 시간봉 합의" if agreement else "합의 전 기존 방향 유지")
        )
        if not ready:
            reason = (
                f"중기 데이터 워밍업: 15m {len(bars_15m)}/{minimum_15m_bars}, "
                f"60m {len(bars_60m)}/{minimum_60m_bars}; 신규진입 대기"
            )

        return {
            "MIDTERM_READY": ready,
            "MIDTERM_ENTRY_ALLOWED": agreement,
            "MIDTERM_DIRECTION": accepted_direction,
            "MIDTERM_PREVIOUS_DIRECTION": previous,
            "MIDTERM_DIRECTION_CHANGED": changed,
            "MIDTERM_RAW_1M_DIRECTION": raw_direction,
            "MIDTERM_15M_DIRECTION": trend_15m["direction"],
            "MIDTERM_60M_DIRECTION": trend_60m["direction"],
            "MIDTERM_15M_BAR_COUNT": int(len(bars_15m)),
            "MIDTERM_60M_BAR_COUNT": int(len(bars_60m)),
            "MIDTERM_15M_BAR_KEY": trend_15m["bar_key"],
            "MIDTERM_60M_BAR_KEY": trend_60m["bar_key"],
            "MIDTERM_15M_EMA5": trend_15m["fast_ema"],
            "MIDTERM_15M_EMA20": trend_15m["slow_ema"],
            "MIDTERM_15M_EMA20_SLOPE_PCT": trend_15m["slope_pct"],
            "MIDTERM_60M_EMA20": trend_60m["fast_ema"],
            "MIDTERM_60M_EMA50": trend_60m["slow_ema"],
            "MIDTERM_60M_EMA20_SLOPE_PCT": trend_60m["slope_pct"],
            "MIDTERM_SIGNAL_BAR_KEY": trend_15m["bar_key"] or trend_60m["bar_key"],
            "MIDTERM_REASON": reason,
        }
    except Exception as exc:
        return {
            "MIDTERM_READY": False,
            "MIDTERM_ENTRY_ALLOWED": False,
            "MIDTERM_DIRECTION": previous,
            "MIDTERM_PREVIOUS_DIRECTION": previous,
            "MIDTERM_DIRECTION_CHANGED": False,
            "MIDTERM_RAW_1M_DIRECTION": raw_direction,
            "MIDTERM_15M_DIRECTION": "NEUTRAL",
            "MIDTERM_60M_DIRECTION": "NEUTRAL",
            "MIDTERM_15M_BAR_COUNT": 0,
            "MIDTERM_60M_BAR_COUNT": 0,
            "MIDTERM_15M_BAR_KEY": "",
            "MIDTERM_60M_BAR_KEY": "",
            "MIDTERM_15M_EMA5": None,
            "MIDTERM_15M_EMA20": None,
            "MIDTERM_15M_EMA20_SLOPE_PCT": None,
            "MIDTERM_60M_EMA20": None,
            "MIDTERM_60M_EMA50": None,
            "MIDTERM_60M_EMA20_SLOPE_PCT": None,
            "MIDTERM_SIGNAL_BAR_KEY": "",
            "MIDTERM_REASON": f"중기 시간봉 계산 실패 — 신규진입 대기 ({type(exc).__name__}: {exc})",
        }


def _reset_midterm_archive_cache_for_tests():
    """Test helper; intentionally not imported by the trading runtime."""
    with _ARCHIVE_LOCK:
        _ARCHIVE_CACHE.clear()
