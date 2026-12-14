# -*- coding: utf-8 -*-
"""Dedicated historical calibration storage for Market Regime ABCD.

Historical calibration bars are intentionally stored outside the live KIS
symbol-market databases. They are used only for rolling threshold estimation;
A/B/C regime and entry decisions continue to consume live completed KIS bars.
"""
from __future__ import annotations

VERSION = "12.14.19"

import csv
import sqlite3
import threading
from datetime import datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

_KST = ZoneInfo("Asia/Seoul")
_NY = ZoneInfo("America/New_York")
_DB_LOCK = threading.RLock()
_DEFAULT_DB_PATH = (
    Path(__file__).resolve().parent
    / "market_regime_calibration"
    / "calibration.sqlite3"
)

_SOURCE_PRIORITY = {
    "ALPACA_IEX": 10,
    "KIS_HISTORICAL": 20,
    "KIS_LIVE": 30,
}


def _market_settings(market):
    mode = str(market or "").upper().strip()
    if mode == "KOR":
        return "069500", _KST, dtime(9, 0), dtime(15, 30)
    if mode == "USA":
        return "SOXL", _NY, dtime(9, 30), dtime(16, 0)
    raise ValueError("market must be KOR or USA")


def _number(value, default=None):
    try:
        result = float(str(value).replace(",", "").strip())
        if result != result or abs(result) == float("inf"):
            return default
        return result
    except (TypeError, ValueError, OverflowError):
        return default


def _db_path(db_path=None):
    return Path(db_path).expanduser() if db_path is not None else _DEFAULT_DB_PATH


def _connect(db_path=None):
    path = _db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=20.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=20000")
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS calibration_bars (
            market TEXT NOT NULL,
            symbol TEXT NOT NULL,
            bar_timestamp REAL NOT NULL,
            session_key TEXT NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL DEFAULT 0,
            source TEXT NOT NULL,
            source_priority INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL,
            PRIMARY KEY (market, symbol, bar_timestamp)
        )
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_calibration_bars_market_symbol_time
        ON calibration_bars(market, symbol, bar_timestamp)
        """
    )
    connection.commit()
    return connection


def _normalize_bar(raw, market, now_ts=None):
    if not isinstance(raw, dict):
        return None
    symbol, zone, session_open, session_close = _market_settings(market)
    stamp = _number(raw.get("timestamp"), None)
    close = _number(raw.get("close"), None)
    if stamp is None or close is None or close <= 0:
        return None
    if now_ts is not None and stamp + 60.0 > float(now_ts):
        return None
    local = datetime.fromtimestamp(stamp, zone)
    local_time = local.timetz().replace(tzinfo=None)
    if not (session_open <= local_time < session_close):
        return None
    open_price = _number(raw.get("open"), close)
    high = _number(raw.get("high"), max(close, open_price or close))
    low = _number(raw.get("low"), min(close, open_price or close))
    volume = _number(raw.get("volume"), 0.0) or 0.0
    if open_price is None or high is None or low is None or volume < 0:
        return None
    if min(open_price, high, low, close) <= 0:
        return None
    return {
        "market": str(market).upper(),
        "symbol": symbol,
        "timestamp": float(stamp),
        "session_key": local.strftime("%Y%m%d"),
        "open": float(open_price),
        "high": float(max(high, open_price, close)),
        "low": float(min(low, open_price, close)),
        "close": float(close),
        "volume": float(volume),
    }


def _upsert_rows(rows, market, source, db_path=None, now_ts=None):
    source_name = str(source or "UNKNOWN").upper().strip()
    priority = int(_SOURCE_PRIORITY.get(source_name, 0))
    if now_ts is None:
        now_ts = datetime.now(ZoneInfo("UTC")).timestamp()
    normalized = []
    symbol, _, _, _ = _market_settings(market)
    for raw in rows or []:
        bar = _normalize_bar(raw, market, now_ts=now_ts)
        if bar is None:
            continue
        normalized.append((
            bar["market"], symbol, bar["timestamp"], bar["session_key"],
            bar["open"], bar["high"], bar["low"], bar["close"],
            bar["volume"], source_name, priority, float(now_ts),
        ))
    if not normalized:
        return 0
    with _DB_LOCK:
        connection = _connect(db_path)
        try:
            connection.executemany(
                """
                INSERT INTO calibration_bars (
                    market, symbol, bar_timestamp, session_key,
                    open, high, low, close, volume, source,
                    source_priority, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(market, symbol, bar_timestamp) DO UPDATE SET
                    session_key=excluded.session_key,
                    open=excluded.open,
                    high=excluded.high,
                    low=excluded.low,
                    close=excluded.close,
                    volume=excluded.volume,
                    source=excluded.source,
                    source_priority=excluded.source_priority,
                    updated_at=excluded.updated_at
                WHERE excluded.source_priority >= calibration_bars.source_priority
                """,
                normalized,
            )
            connection.commit()
        finally:
            connection.close()
    return len(normalized)


def import_calibration_csv_directory(
    market, directory, source, db_path=None, now_ts=None,
):
    """Import date-partitioned CSV history into the calibration-only database."""
    mode = str(market or "").upper().strip()
    symbol, zone, session_open, session_close = _market_settings(mode)
    root = Path(directory).expanduser()
    if not root.is_dir():
        raise FileNotFoundError(f"calibration source directory not found: {root}")
    paths = sorted(root.glob(f"{mode}_{symbol}_*.csv"))
    if not paths:
        raise FileNotFoundError(f"no {mode}_{symbol}_YYYYMMDD.csv files in source")
    if now_ts is None:
        now_ts = datetime.now(ZoneInfo("UTC")).timestamp()
    rows = []
    for path in paths:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for record in csv.DictReader(handle):
                raw_datetime = str(record.get("datetime") or "").strip()
                if not raw_datetime:
                    continue
                try:
                    local = datetime.fromisoformat(raw_datetime)
                except ValueError:
                    continue
                if local.tzinfo is None:
                    local = local.replace(tzinfo=zone)
                else:
                    local = local.astimezone(zone)
                local_time = local.timetz().replace(tzinfo=None)
                if not (session_open <= local_time < session_close):
                    continue
                close = _number(record.get("close"), None)
                if close is None:
                    continue
                rows.append({
                    "timestamp": local.timestamp(),
                    "open": _number(record.get("open"), close),
                    "high": _number(record.get("high"), close),
                    "low": _number(record.get("low"), close),
                    "close": close,
                    "volume": _number(record.get("volume"), 0.0) or 0.0,
                })
    inserted = _upsert_rows(
        rows, mode, source, db_path=db_path, now_ts=now_ts,
    )
    return {
        "market": mode,
        "symbol": symbol,
        "source": str(source or "UNKNOWN").upper(),
        "files": len(paths),
        "rows_read": len(rows),
        "rows_upserted": inserted,
        "database": str(_db_path(db_path)),
    }


def upsert_market_regime_calibration_bars(
    symbol, market, bars, source="KIS_LIVE", db_path=None, now_ts=None,
):
    """Append current completed KIS RTH bars without altering signal history."""
    expected_symbol, _, _, _ = _market_settings(market)
    if str(symbol or "").upper().strip() != expected_symbol:
        raise ValueError(f"{market} calibration symbol must be {expected_symbol}")
    return _upsert_rows(
        bars, market, source, db_path=db_path, now_ts=now_ts,
    )


def get_market_regime_calibration_bars(
    symbol, market, max_bars=25000, db_path=None, now_ts=None,
):
    """Return the most recent completed regular-session bars, oldest first."""
    expected_symbol, _, _, _ = _market_settings(market)
    if str(symbol or "").upper().strip() != expected_symbol:
        raise ValueError(f"{market} calibration symbol must be {expected_symbol}")
    limit = max(1, int(max_bars))
    if now_ts is None:
        now_ts = datetime.now(ZoneInfo("UTC")).timestamp()
    with _DB_LOCK:
        connection = _connect(db_path)
        try:
            rows = connection.execute(
                """
                SELECT bar_timestamp, session_key, open, high, low, close,
                       volume, source
                FROM calibration_bars
                WHERE market=? AND symbol=? AND bar_timestamp + 60.0 <= ?
                ORDER BY bar_timestamp DESC
                LIMIT ?
                """,
                (str(market).upper(), expected_symbol, float(now_ts), limit),
            ).fetchall()
        finally:
            connection.close()
    result = []
    for row in reversed(rows):
        result.append({
            "timestamp": float(row["bar_timestamp"]),
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row["volume"]),
            "_calibration_source": str(row["source"]),
            "_calibration_session": str(row["session_key"]),
        })
    return result


def get_market_regime_calibration_status(
    symbol, market, max_bars=25000, db_path=None, now_ts=None,
):
    bars = get_market_regime_calibration_bars(
        symbol, market, max_bars=max_bars, db_path=db_path, now_ts=now_ts,
    )
    sessions = sorted({
        str(item.get("_calibration_session") or "")
        for item in bars if item.get("_calibration_session")
    })
    sources = {}
    for item in bars:
        source = str(item.get("_calibration_source") or "UNKNOWN")
        sources[source] = sources.get(source, 0) + 1
    latest_ts = float(bars[-1]["timestamp"]) if bars else None
    age_seconds = (
        max(0.0, float(now_ts if now_ts is not None else datetime.now(ZoneInfo("UTC")).timestamp())
            - (latest_ts + 60.0))
        if latest_ts is not None else None
    )
    return {
        "bar_count": len(bars),
        "session_count": len(sessions),
        "first_session": sessions[0] if sessions else "",
        "last_session": sessions[-1] if sessions else "",
        "latest_timestamp": latest_ts,
        "age_seconds": age_seconds,
        "source_counts": sources,
        "bars": bars,
    }


def install_market_regime_calibration_runtime(namespace):
    # Tests/embedded runtimes may provide an isolated database path. Production
    # leaves this unset and uses the project-local, Git-ignored SQLite store.
    db_path = namespace.get("MARKET_REGIME_CALIBRATION_DB_PATH")

    def _runtime_upsert_bars(*args, **kwargs):
        kwargs.setdefault("db_path", db_path)
        return upsert_market_regime_calibration_bars(*args, **kwargs)

    def _runtime_get_status(*args, **kwargs):
        kwargs.setdefault("db_path", db_path)
        return get_market_regime_calibration_status(*args, **kwargs)

    def _runtime_get_bars(*args, **kwargs):
        kwargs.setdefault("db_path", db_path)
        return get_market_regime_calibration_bars(*args, **kwargs)

    namespace.setdefault(
        "_market_regime_calibration_upsert_bars", _runtime_upsert_bars,
    )
    namespace.setdefault(
        "_market_regime_calibration_get_status", _runtime_get_status,
    )
    namespace.setdefault(
        "_market_regime_calibration_get_bars", _runtime_get_bars,
    )
    return {
        "_market_regime_calibration_upsert_bars": _runtime_upsert_bars,
        "_market_regime_calibration_get_status": _runtime_get_status,
        "_market_regime_calibration_get_bars": _runtime_get_bars,
        "import_market_regime_calibration_csv_directory": import_calibration_csv_directory,
    }
