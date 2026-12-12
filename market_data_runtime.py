"""KIS market-data adapters and KOR/USA completed-candle collection runtime."""
from __future__ import annotations

from server_runtime_binding import bind_server_function
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import threading
import time



def _symbol_market_db_number(value, default=None):
    try:
        if value in (None, ""):
            return default
        result = float(str(value).replace(",", "").strip())
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


def _symbol_market_db_connection(symbol):
    """Open that symbol's own persistent SQLite database file."""
    import os
    import sqlite3

    ticker = str(symbol or "").upper().strip()
    safe_ticker = "".join(
        char for char in ticker
        if char.isalnum() or char in ("_", "-", ".")
    )
    if not ticker or safe_ticker != ticker:
        raise ValueError(f"invalid market-data symbol: {symbol!r}")
    configured_dir = str(globals().get("SYMBOL_MARKET_DB_DIR") or "").strip()
    if not configured_dir:
        root = str(globals().get("SYS_DIR") or "").strip() or os.path.join(os.getcwd(), "data")
        configured_dir = os.path.join(root, "symbol_market_db")
    db_dir = os.path.abspath(os.path.expanduser(configured_dir))
    os.makedirs(db_dir, exist_ok=True)
    db_path = os.path.join(db_dir, f"{ticker}.sqlite3")
    connection = sqlite3.connect(db_path, timeout=8.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=8000")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS symbol_snapshot (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            symbol TEXT NOT NULL,
            snapshot_json TEXT,
            fetch_status TEXT NOT NULL DEFAULT 'NO_DATA',
            last_error TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            source_exchange TEXT NOT NULL DEFAULT '',
            session TEXT NOT NULL DEFAULT '',
            bar_timestamp REAL,
            updated_at REAL NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS symbol_bars (
            interval_minutes INTEGER NOT NULL,
            bar_timestamp REAL NOT NULL,
            source_exchange TEXT NOT NULL DEFAULT '',
            source_timezone TEXT NOT NULL DEFAULT '',
            source_session TEXT NOT NULL DEFAULT '',
            cycle_key TEXT NOT NULL DEFAULT '',
            raw_local_date TEXT NOT NULL DEFAULT '',
            raw_local_time TEXT NOT NULL DEFAULT '',
            raw_kst_date TEXT NOT NULL DEFAULT '',
            raw_kst_time TEXT NOT NULL DEFAULT '',
            open REAL,
            high REAL,
            low REAL,
            close REAL NOT NULL,
            volume REAL NOT NULL DEFAULT 0,
            fetched_at REAL NOT NULL,
            PRIMARY KEY (
                interval_minutes, bar_timestamp, source_exchange
            )
        );
        CREATE INDEX IF NOT EXISTS idx_symbol_bars_lookup
            ON symbol_bars(interval_minutes, bar_timestamp DESC);
        CREATE TABLE IF NOT EXISTS symbol_fetch_state (
            interval_minutes INTEGER NOT NULL,
            source_exchange TEXT NOT NULL,
            source_session TEXT NOT NULL,
            cycle_key TEXT NOT NULL,
            bucket_key TEXT NOT NULL,
            attempted_at REAL NOT NULL,
            success INTEGER NOT NULL DEFAULT 0,
            raw_rows INTEGER NOT NULL DEFAULT 0,
            parsed_rows INTEGER NOT NULL DEFAULT 0,
            output1_fields TEXT NOT NULL DEFAULT '[]',
            output2_fields TEXT NOT NULL DEFAULT '[]',
            message_code TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (
                interval_minutes, source_exchange, source_session, cycle_key
            )
        );
        """
    )
    # Upgrade databases created by early 12.02.15 previews in place.
    existing_columns = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(symbol_bars)")
    }
    migrations = (
        ("source_session", "TEXT NOT NULL DEFAULT ''"),
        ("cycle_key", "TEXT NOT NULL DEFAULT ''"),
        ("raw_local_date", "TEXT NOT NULL DEFAULT ''"),
        ("raw_local_time", "TEXT NOT NULL DEFAULT ''"),
        ("raw_kst_date", "TEXT NOT NULL DEFAULT ''"),
        ("raw_kst_time", "TEXT NOT NULL DEFAULT ''"),
    )
    for column, declaration in migrations:
        if column not in existing_columns:
            connection.execute(
                f"ALTER TABLE symbol_bars ADD COLUMN {column} {declaration}"
            )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_symbol_bars_cycle_lookup
        ON symbol_bars(interval_minutes, cycle_key, bar_timestamp DESC)
        """
    )
    connection.execute("PRAGMA user_version=2")
    return connection


def _symbol_market_db_upsert_snapshot(
    symbol, snapshot, fetch_status="READY", last_error="", now_ts=None,
):
    """Write one symbol's latest snapshot; an empty fetch never erases the last good row."""
    import json

    ticker = str(symbol or "").upper().strip()
    if not ticker:
        raise ValueError("symbol is required")
    updated_at = float(now_ts if now_ts is not None else time.time())
    status = str(fetch_status or ("READY" if isinstance(snapshot, dict) else "NO_DATA")).upper()
    error = str(last_error or "")[:500]
    snapshot_json = None
    source = ""
    source_exchange = ""
    session = ""
    bar_timestamp = None
    if isinstance(snapshot, dict):
        # Separate response receive time from the market candle timestamp.
        snapshot = dict(snapshot)
        if status == "READY":
            snapshot["received_at"] = updated_at
        snapshot_json = json.dumps(
            snapshot, ensure_ascii=False, separators=(",", ":"), default=str
        )
        source = str(snapshot.get("source") or "KIS OpenAPI")
        source_exchange = str(snapshot.get("source_exchange") or "")
        session = str(snapshot.get("session") or "")
        bar_timestamp = _symbol_market_db_number(snapshot.get("timestamp"), None)

    connection = _symbol_market_db_connection(ticker)
    try:
        connection.execute(
            """
            INSERT INTO symbol_snapshot (
                id, symbol, snapshot_json, fetch_status, last_error, source,
                source_exchange, session, bar_timestamp, updated_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                symbol = excluded.symbol,
                snapshot_json = COALESCE(excluded.snapshot_json, symbol_snapshot.snapshot_json),
                fetch_status = excluded.fetch_status,
                last_error = excluded.last_error,
                source = COALESCE(NULLIF(excluded.source, ''), symbol_snapshot.source),
                source_exchange = COALESCE(NULLIF(excluded.source_exchange, ''), symbol_snapshot.source_exchange),
                session = COALESCE(NULLIF(excluded.session, ''), symbol_snapshot.session),
                bar_timestamp = COALESCE(excluded.bar_timestamp, symbol_snapshot.bar_timestamp),
                updated_at = excluded.updated_at
            """,
            (
                ticker, snapshot_json, status, error, source, source_exchange,
                session, bar_timestamp, updated_at,
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return True


def _symbol_market_db_upsert_bars(
    symbol, interval_minutes, bars, source_exchange="",
    source_timezone="", fetched_at=None, max_rows=None,
    source_session="", cycle_key="",
):
    """Persist only fully completed bars in that symbol's own database."""
    ticker = str(symbol or "").upper().strip()
    interval = max(1, int(interval_minutes))
    exchange = str(source_exchange or "").upper().strip()
    zone = str(source_timezone or "").strip()
    fetched = float(fetched_at if fetched_at is not None else time.time())
    keep_rows = int(max_rows or (1200 if interval == 1 else 500))
    values = []
    for bar in list(bars or []):
        if not isinstance(bar, dict):
            continue
        stamp = _symbol_market_db_number(bar.get("timestamp"), None)
        close = _symbol_market_db_number(bar.get("close"), None)
        if stamp is None or close is None or close <= 0:
            continue
        if stamp + interval * 60.0 > fetched:
            continue
        open_price = _symbol_market_db_number(bar.get("open"), close)
        high = _symbol_market_db_number(bar.get("high"), max(close, open_price or close))
        low = _symbol_market_db_number(bar.get("low"), min(close, open_price or close))
        volume = _symbol_market_db_number(bar.get("volume"), 0.0) or 0.0
        values.append((
            interval, stamp, exchange,
            str(bar.get("_source_timezone") or zone),
            str(bar.get("_source_session") or source_session or "").upper(),
            str(bar.get("_cycle_key") or cycle_key or ""),
            str(bar.get("_raw_local_date") or ""),
            str(bar.get("_raw_local_time") or ""),
            str(bar.get("_raw_kst_date") or ""),
            str(bar.get("_raw_kst_time") or ""),
            open_price, max(close, high or close), min(close, low or close),
            close, max(0.0, volume), fetched,
        ))
    if not ticker or not values:
        return 0
    connection = _symbol_market_db_connection(ticker)
    try:
        connection.executemany(
            """
            INSERT OR REPLACE INTO symbol_bars (
                interval_minutes, bar_timestamp, source_exchange,
                source_timezone, source_session, cycle_key,
                raw_local_date, raw_local_time, raw_kst_date, raw_kst_time,
                open, high, low, close, volume, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            values,
        )
        connection.execute(
            """
            DELETE FROM symbol_bars
            WHERE interval_minutes = ?
              AND rowid NOT IN (
                  SELECT rowid FROM symbol_bars
                  WHERE interval_minutes = ?
                  ORDER BY bar_timestamp DESC LIMIT ?
              )
            """,
            (interval, interval, keep_rows),
        )
        connection.commit()
    finally:
        connection.close()
    return len(values)


def _symbol_market_db_get_bars(
    symbol, interval_minutes, max_bars=1200, now_ts=None,
    cycle_key=None, source_exchange=None, source_session=None,
):
    """Read one symbol's completed bars, oldest to newest."""
    ticker = str(symbol or "").upper().strip()
    interval = max(1, int(interval_minutes))
    limit = max(1, int(max_bars))
    connection = _symbol_market_db_connection(ticker)
    try:
        clauses = ["interval_minutes = ?"]
        params = [interval]
        if cycle_key is not None:
            clauses.append("cycle_key = ?")
            params.append(str(cycle_key))
        if source_exchange is not None:
            clauses.append("source_exchange = ?")
            params.append(str(source_exchange).upper().strip())
        if source_session is not None:
            clauses.append("source_session = ?")
            params.append(str(source_session).upper().strip())
        params.append(limit * 6)
        rows = connection.execute(
            "SELECT bar_timestamp, source_exchange, source_timezone, "
            "source_session, cycle_key, raw_local_date, raw_local_time, "
            "raw_kst_date, raw_kst_time, open, high, low, close, volume, fetched_at "
            "FROM symbol_bars WHERE "
            + " AND ".join(clauses)
            + " ORDER BY bar_timestamp DESC, fetched_at DESC LIMIT ?",
            tuple(params),
        ).fetchall()
    finally:
        connection.close()
    # Resolve duplicate timestamps returned by multiple exchanges using the
    # latest fetch. This preserves exchange handoffs without double-counting.
    selected = {}
    for row in rows:
        stamp = float(row["bar_timestamp"])
        prior = selected.get(stamp)
        if prior is None or float(row["fetched_at"]) > float(prior["fetched_at"]):
            selected[stamp] = row
    result = []
    for stamp in sorted(selected):
        row = selected[stamp]
        item = {
            "timestamp": stamp,
            "open": float(row["open"] or 0.0),
            "high": float(row["high"] or 0.0),
            "low": float(row["low"] or 0.0),
            "close": float(row["close"] or 0.0),
            "volume": float(row["volume"] or 0.0),
            "_source_timezone": str(row["source_timezone"] or ""),
            "_source_exchange": str(row["source_exchange"] or ""),
            "_source_session": str(row["source_session"] or ""),
            "_cycle_key": str(row["cycle_key"] or ""),
            "_raw_local_date": str(row["raw_local_date"] or ""),
            "_raw_local_time": str(row["raw_local_time"] or ""),
            "_raw_kst_date": str(row["raw_kst_date"] or ""),
            "_raw_kst_time": str(row["raw_kst_time"] or ""),
            "_fetched_at": float(row["fetched_at"]),
        }
        if now_ts is None or stamp + interval * 60.0 <= float(now_ts):
            result.append(item)
    return result[-limit:]





def _symbol_market_db_latest_cycle_key(
    symbol, interval_minutes=5, source_exchange=None, source_session=None,
):
    """Return the latest stored cycle, optionally restricted to one exchange."""
    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return ""
    clauses = ["interval_minutes=?", "cycle_key<>''"]
    params = [max(1, int(interval_minutes))]
    if source_exchange is not None:
        clauses.append("source_exchange=?")
        params.append(str(source_exchange or "").upper().strip())
    if source_session is not None:
        clauses.append("source_session=?")
        params.append(str(source_session or "").upper().strip())
    connection = _symbol_market_db_connection(ticker)
    try:
        row = connection.execute(
            "SELECT cycle_key FROM symbol_bars WHERE "
            + " AND ".join(clauses)
            + " GROUP BY cycle_key ORDER BY MAX(bar_timestamp) DESC LIMIT 1",
            tuple(params),
        ).fetchone()
    finally:
        connection.close()
    return str(row["cycle_key"] or "") if row else ""


def _symbol_market_db_get_fetch_state(
    symbol, interval_minutes, source_exchange, source_session, cycle_key,
):
    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return None
    connection = _symbol_market_db_connection(ticker)
    try:
        row = connection.execute(
            """
            SELECT * FROM symbol_fetch_state
            WHERE interval_minutes=? AND source_exchange=?
              AND source_session=? AND cycle_key=?
            """,
            (
                max(1, int(interval_minutes)),
                str(source_exchange or "").upper().strip(),
                str(source_session or "").upper().strip(),
                str(cycle_key or ""),
            ),
        ).fetchone()
    finally:
        connection.close()
    return dict(row) if row is not None else None


def _symbol_market_db_should_fetch(
    symbol, interval_minutes, source_exchange, source_session,
    cycle_key, bucket_key,
):
    state = _symbol_market_db_get_fetch_state(
        symbol, interval_minutes, source_exchange, source_session, cycle_key
    )
    return not state or str(state.get("bucket_key") or "") != str(bucket_key)


def _symbol_market_db_record_fetch(
    symbol, interval_minutes, source_exchange, source_session, cycle_key,
    bucket_key, attempted_at, success, raw_rows=0, parsed_rows=0,
    output1_fields=(), output2_fields=(), message_code="", message="",
):
    import json

    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return False
    connection = _symbol_market_db_connection(ticker)
    try:
        connection.execute(
            """
            INSERT INTO symbol_fetch_state (
                interval_minutes, source_exchange, source_session, cycle_key,
                bucket_key, attempted_at, success, raw_rows, parsed_rows,
                output1_fields, output2_fields, message_code, message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(interval_minutes, source_exchange, source_session, cycle_key)
            DO UPDATE SET
                bucket_key=excluded.bucket_key,
                attempted_at=excluded.attempted_at,
                success=excluded.success,
                raw_rows=excluded.raw_rows,
                parsed_rows=excluded.parsed_rows,
                output1_fields=excluded.output1_fields,
                output2_fields=excluded.output2_fields,
                message_code=excluded.message_code,
                message=excluded.message
            """,
            (
                max(1, int(interval_minutes)),
                str(source_exchange or "").upper().strip(),
                str(source_session or "").upper().strip(),
                str(cycle_key or ""),
                str(bucket_key or ""),
                float(attempted_at),
                1 if success else 0,
                max(0, int(raw_rows)),
                max(0, int(parsed_rows)),
                json.dumps(sorted({str(x) for x in output1_fields}), ensure_ascii=False),
                json.dumps(sorted({str(x) for x in output2_fields}), ensure_ascii=False),
                str(message_code or "")[:80],
                str(message or "")[:240],
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return True


def _symbol_market_db_get_snapshot(symbol, now_ts=None):
    """Look up one symbol's stored snapshot and recalculate age from its real bar timestamp."""
    import json

    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return None
    current_ts = float(now_ts if now_ts is not None else time.time())
    connection = _symbol_market_db_connection(ticker)
    try:
        row = connection.execute(
            "SELECT * FROM symbol_snapshot WHERE id = 1"
        ).fetchone()
    finally:
        connection.close()
    if row is None or not row["snapshot_json"]:
        return None
    try:
        snapshot = json.loads(row["snapshot_json"])
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(snapshot, dict):
        return None

    bar_timestamp = _symbol_market_db_number(row["bar_timestamp"], None)
    # Freshness for all symbols is based on successful response receive time.
    # Original candle timestamps remain untouched for trend/momentum analysis.
    received_at = _symbol_market_db_number(snapshot.get("received_at"), None)
    if (
        received_at is None
        and str(row["fetch_status"] or "").upper() == "READY"
    ):
        # Legacy snapshots written before received_at was added.
        received_at = _symbol_market_db_number(row["updated_at"], None)
    if received_at is not None:
        # On a failed fetch, keep aging from the last successful receipt;
        # never use the failed attempt's updated_at as a fresh quote time.
        snapshot["age_sec"] = max(0.0, current_ts - received_at)
        snapshot["price_age_basis"] = "successful_response_received_at"
    trend_received_at = _symbol_market_db_number(
        snapshot.get("trend_source_received_at"), None
    )
    if trend_received_at is not None:
        # Trend freshness is the time this completed-bar dataset was received
        # by the runtime, not the market candle's original timestamp.
        snapshot["trend_age_sec"] = max(
            0.0, current_ts - trend_received_at
        )
        snapshot["trend_age_basis"] = "successful_5m_data_received_at"
    else:
        # Compatibility for snapshots written before received_at was added.
        trend_timestamp = _symbol_market_db_number(
            snapshot.get("trend_source_timestamp"), None
        )
        if trend_timestamp is not None:
            snapshot["trend_age_sec"] = max(
                0.0, current_ts - (trend_timestamp + 300.0)
            )
            snapshot["trend_age_basis"] = "completed_5m_bar_timestamp_legacy"
    snapshot["symbol_db"] = {
        "symbol": ticker,
        "updated_at": float(row["updated_at"] or 0.0),
        "fetch_status": str(row["fetch_status"] or "NO_DATA"),
        "last_error": str(row["last_error"] or ""),
        "bar_timestamp": bar_timestamp,
    }
    return snapshot








def _symbol_market_db_get_snapshots(symbols, now_ts=None):
    """Read each requested symbol from its own SQLite database file."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    result = {}
    errors = {}
    for symbol in symbols:
        ticker = str(symbol).upper()
        snapshot = _symbol_market_db_get_snapshot(
            ticker, now_ts=current_ts
        )
        result[ticker] = snapshot
        database_state = (
            snapshot.get("symbol_db")
            if isinstance(snapshot, dict) else None
        )
        error = str((database_state or {}).get("last_error") or "")
        if error:
            errors[ticker] = error
    result["source"] = "KIS OpenAPI per-symbol database"
    result["errors"] = errors
    return result



def _market_data_runtime_default():
    """Create shared domestic and USA snapshot cache slots.

    U.S. ETF records live independently in per-symbol SQLite files;
    both market engines share the one USA aggregate read cache.
    """
    return {
        "KOR": {"snapshot": None, "fetched_at": 0.0},
        "USA": {"snapshot": None, "fetched_at": 0.0},
    }


def _market_data_cached_snapshot(
    mode,
    snapshot_key,
    fetched_at_key,
    ttl_sec,
    fetcher,
    force=False,
    allow_fetch=True,
    now_ts=None,
):
    """Get a cached market snapshot using one lock per market.

    KOR domestic and KOR U.S.-context snapshots retain separate cache slots but
    share the KOR fetch lock. USA snapshots use an independent lock. Source
    selection and cache lifetimes remain specific to each collector.
    """
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        raise ValueError(f"unsupported market data mode: {mode}")

    runtime = MARKET_DATA_RUNTIME.setdefault(mode, {})
    current_ts = float(now_ts if now_ts is not None else time.time())
    cached = runtime.get(snapshot_key)
    try:
        cached_at = float(runtime.get(fetched_at_key) or 0.0)
    except (TypeError, ValueError, OverflowError):
        cached_at = 0.0

    if not allow_fetch and isinstance(cached, dict):
        return cached
    if (
        not force
        and isinstance(cached, dict)
        and current_ts - cached_at < float(ttl_sec)
    ):
        return cached

    lock = MARKET_DATA_FETCH_LOCKS[mode]
    with lock:
        cached = runtime.get(snapshot_key)
        try:
            cached_at = float(runtime.get(fetched_at_key) or 0.0)
        except (TypeError, ValueError, OverflowError):
            cached_at = 0.0

        if not allow_fetch and isinstance(cached, dict):
            return cached
        if (
            not force
            and isinstance(cached, dict)
            and current_ts - cached_at < float(ttl_sec)
        ):
            return cached

        snapshot = fetcher(now_ts=current_ts)
        runtime[snapshot_key] = snapshot
        runtime[fetched_at_key] = current_ts
        return snapshot


def _kis_market_regime_pick(row, keys, default=None):
    if not isinstance(row, dict):
        return default
    lowered = {str(key).lower(): value for key, value in row.items()}
    for key in keys:
        value = lowered.get(str(key).lower())
        if value not in (None, ""):
            return value
    return default


def _kis_market_regime_float(row, keys, default=None):
    value = _kis_market_regime_pick(row, keys, None)
    if value in (None, ""):
        return default
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError, OverflowError):
        return default


def _kis_market_regime_parse_bars(
    payload, is_index=False, source_timezone="America/New_York",
    now_ts=None, session=None,
):
    """Normalize KIS OHLC rows using exchange-local time, or KST time if needed."""
    if not isinstance(payload, dict):
        return []
    raw_rows = payload.get("output2") or payload.get("output") or []
    if isinstance(raw_rows, dict):
        raw_rows = [raw_rows]
    if not isinstance(raw_rows, list):
        return []

    requested_zone = str(source_timezone or "America/New_York").strip()

    def _row_clock(raw):
        local_date = "".join(
            ch for ch in str(_kis_market_regime_pick(
                raw, ("xymd", "stck_bsop_date", "data_date", "date", "trade_date"), ""
            )) if ch.isdigit()
        )[:8]
        local_time = "".join(
            ch for ch in str(_kis_market_regime_pick(
                raw, ("xhms", "stck_cntg_hour", "data_time", "time", "trade_time"), ""
            )) if ch.isdigit()
        )
        kst_date = "".join(
            ch for ch in str(_kis_market_regime_pick(raw, ("kymd",), "")) if ch.isdigit()
        )[:8]
        kst_time = "".join(
            ch for ch in str(_kis_market_regime_pick(raw, ("khms",), "")) if ch.isdigit()
        )
        normalized_session = str(session or "").upper().strip()
        if (
            normalized_session == "DAY"
            and len(kst_date) == 8 and len(kst_time) >= 4
        ):
            return kst_date, kst_time, "Asia/Seoul", local_date, local_time, kst_date, kst_time
        if len(local_date) == 8 and len(local_time) >= 4:
            return local_date, local_time, requested_zone, local_date, local_time, kst_date, kst_time
        if len(kst_date) == 8 and len(kst_time) >= 4:
            return kst_date, kst_time, "Asia/Seoul", local_date, local_time, kst_date, kst_time
        return "", "", requested_zone, local_date, local_time, kst_date, kst_time

    if requested_zone.upper() == "AUTO":
        now_value = float(now_ts if now_ts is not None else time.time())
        latest_naive = None
        latest_zone = "America/New_York"
        for raw in raw_rows:
            if not isinstance(raw, dict):
                continue
            date_key, time_key, row_zone, *_ = _row_clock(raw)
            if len(date_key) != 8 or len(time_key) < 4:
                continue
            time_key = time_key[:6] if len(time_key) >= 6 else time_key[:4] + "00"
            try:
                candidate = datetime.strptime(
                    date_key + time_key, "%Y%m%d%H%M%S"
                )
            except ValueError:
                continue
            if latest_naive is None or candidate > latest_naive:
                latest_naive = candidate
                latest_zone = row_zone
        if latest_naive is None:
            return []
        if latest_zone == "Asia/Seoul":
            source_zone_name = "Asia/Seoul"
        else:
            zone_candidates = ("Asia/Seoul", "America/Chicago", "America/New_York")
            scored_zones = []
            for zone_name in zone_candidates:
                stamp = latest_naive.replace(tzinfo=ZoneInfo(zone_name)).timestamp()
                age = now_value - stamp
                if 0.0 <= age <= 36.0 * 3600.0:
                    rank = (0, age)
                elif -300.0 <= age < 0.0:
                    rank = (1, abs(age))
                else:
                    rank = (2, abs(age))
                scored_zones.append((rank, zone_name))
            source_zone_name = min(scored_zones, key=lambda item: item[0])[1]
    else:
        source_zone_name = requested_zone

    timezone_ny = ZoneInfo("America/New_York")
    rows = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        (
            date_key, time_key, row_zone_name,
            raw_local_date, raw_local_time, raw_kst_date, raw_kst_time,
        ) = _row_clock(raw)
        if len(date_key) != 8 or len(time_key) < 4:
            continue
        time_key = time_key[:6] if len(time_key) >= 6 else time_key[:4] + "00"
        if requested_zone.upper() == "AUTO" and row_zone_name != "Asia/Seoul":
            row_zone_name = source_zone_name
        try:
            local_bar_time = datetime.strptime(
                date_key + time_key, "%Y%m%d%H%M%S"
            ).replace(tzinfo=ZoneInfo(row_zone_name)).astimezone(timezone_ny)
            timestamp = local_bar_time.timestamp()
        except (TypeError, ValueError, OverflowError):
            continue

        if is_index:
            close_keys = ("ovrs_nmix_prpr", "last", "close", "stck_prpr")
            open_keys = ("ovrs_prod_oprc", "optn_oprc", "open", "stck_oprc")
            high_keys = ("ovrs_prod_hgpr", "optn_hgpr", "high", "stck_hgpr")
            low_keys = ("ovrs_prod_lwpr", "optn_lwpr", "low", "stck_lwpr")
            volume_keys = ("cntg_vol", "acml_vol", "volume")
        else:
            close_keys = ("last", "last_price", "close", "stck_prpr", "clos")
            open_keys = ("open", "open_price", "stck_oprc", "oprc")
            high_keys = ("high", "high_price", "stck_hgpr", "hgpr")
            low_keys = ("low", "low_price", "stck_lwpr", "lwpr")
            volume_keys = ("evol", "last_qntt", "vol", "cntg_vol", "volume", "tvol", "acml_vol")

        close = _kis_market_regime_float(raw, close_keys)
        if close is None or close <= 0:
            continue
        open_price = _kis_market_regime_float(raw, open_keys, close)
        high = _kis_market_regime_float(raw, high_keys, max(close, open_price or close))
        low = _kis_market_regime_float(raw, low_keys, min(close, open_price or close))
        volume = _kis_market_regime_float(raw, volume_keys, 0.0) or 0.0
        rows.append({
            "timestamp": timestamp,
            "open": open_price if open_price is not None else close,
            "high": max(close, high if high is not None else close),
            "low": min(close, low if low is not None else close),
            "close": close,
            "volume": max(0.0, volume),
            "_source_timezone": row_zone_name,
            "_raw_local_date": raw_local_date,
            "_raw_local_time": raw_local_time,
            "_raw_kst_date": raw_kst_date,
            "_raw_kst_time": raw_kst_time,
        })
    rows.sort(key=lambda row: row["timestamp"])
    deduplicated = {row["timestamp"]: row for row in rows}
    return [deduplicated[key] for key in sorted(deduplicated)]

def _kis_market_regime_api_get(path, tr_id, params, timeout=7, tr_cont=""):
    """Call KIS and retry once only when the response explicitly says token expired."""
    base_url = str(CONFIG.get("URL_BASE") or "").strip()
    path_text = str(path or "").strip()
    is_mock = "openapivts" in base_url.lower()

    if is_mock and "/overseas-price/" in path_text and path_text.endswith("/inquire-time-itemchartprice"):
        raise RuntimeError(
            "KIS VTS는 해외주식 ETF 분봉조회 미지원으로 확인되어 QQQ/SOXX/VIXY/USO/IEF 5분봉을 받을 수 없습니다. "
            "실전 URL/계좌에서는 재시도하고, VTS에서는 2차 시세 공급자를 사용합니다."
        )

    headers = build_headers(tr_id)
    if not headers:
        config = CONFIG if isinstance(CONFIG, dict) else {}
        missing = [
            key for key in ("URL_BASE", "APP_KEY", "APP_SECRET")
            if not str(config.get(key) or "").strip()
        ]
        last_error = str(globals().get("KIS_TOKEN_LAST_ERROR") or "").strip()
        try:
            retry_after = float(globals().get("KIS_TOKEN_RETRY_AFTER") or 0.0)
        except (TypeError, ValueError, OverflowError):
            retry_after = 0.0
        retry_seconds = max(0.0, retry_after - time.time())
        if missing:
            detail = f"인증 설정 누락: {','.join(missing)}"
        elif retry_seconds > 0:
            detail = f"AccessToken 재발급 대기 {retry_seconds:.0f}s"
        else:
            detail = "AccessToken 미확보"
        if last_error:
            detail += f" | 직전 발급 결과: {last_error[:180]}"
        raise RuntimeError(f"KIS 인증 헤더 생성 실패: {detail}")

    headers = dict(headers)
    headers["tr_cont"] = str(tr_cont or "").strip().upper()
    url = f"{base_url}{path_text}"

    def _decode_payload(response):
        if response is None:
            raise RuntimeError(f"KIS {tr_id} 응답 객체가 비어 있습니다.")
        raw_text = str(getattr(response, "text", "") or "")
        try:
            payload = response.json()
        except Exception as parse_exc:
            # Some gateways return a Python-dict representation rather than JSON.
            # literal_eval is restricted to Python literals and is not eval().
            try:
                payload = ast.literal_eval(raw_text)
            except Exception:
                try:
                    repaired_text = re.sub(r'""([^"]*?)""', r'"\1"', raw_text.strip())
                    repaired_text = re.sub(
                        r'([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:',
                        r'\1"\2":',
                        repaired_text,
                    )
                    payload = json.loads(repaired_text)
                except Exception:
                    response_headers = getattr(response, "headers", {}) or {}
                    content_type = (
                        response_headers.get("Content-Type")
                        or response_headers.get("content-type")
                        or "-"
                    )
                    body_preview = re.sub(r"\s+", " ", raw_text).strip()[:240]
                    status_code = getattr(response, "status_code", "?")
                    raise RuntimeError(
                        f"KIS HTTP {status_code} {tr_id} 응답 JSON 파싱 실패 "
                        f"| Content-Type={content_type} | body={body_preview or '<empty>'}"
                    ) from parse_exc

        if not isinstance(payload, dict):
            raise RuntimeError(
                f"KIS {tr_id} 응답 형식 오류: root={type(payload).__name__}"
            )
        return payload

    response = kis_request(
        "GET", url, headers=headers, params=params, timeout=timeout
    )
    payload = _decode_payload(response)

    if (
        str(payload.get("rt_cd") or "").strip() != "0"
        and str(payload.get("msg_cd") or "").strip().upper() == "EGW00123"
    ):
        authorization = str(headers.get("authorization") or headers.get("Authorization") or "")
        rejected_token = (
            authorization.split(None, 1)[1].strip()
            if authorization.lower().startswith("bearer ")
            else ""
        )
        token_getter = globals().get("get_access_token")
        replacement_token = None
        if callable(token_getter):
            try:
                replacement_token = token_getter(
                    force=True,
                    rejected_token=rejected_token,
                )
            except Exception as refresh_exc:
                logger = globals().get("log_to_file")
                if callable(logger):
                    logger(
                        "⚠️ [KIS AUTH] EGW00123 토큰 재발급 실패"
                        f" | {type(refresh_exc).__name__}: {str(refresh_exc)[:160]}"
                    )

        replacement_token = str(replacement_token or "").strip()
        if replacement_token and replacement_token != rejected_token:
            headers["authorization"] = f"Bearer {replacement_token}"
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"♻️ [KIS AUTH] {tr_id} EGW00123 확인 — AccessToken 갱신 후 읽기 요청 1회 재시도"
                )
            response = kis_request(
                "GET", url, headers=headers, params=params, timeout=timeout
            )
            payload = _decode_payload(response)
        else:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"⚠️ [KIS AUTH] {tr_id} EGW00123 — 새 AccessToken을 확보하지 못해 재시도 생략"
                )

    if str(payload.get("rt_cd") or "").strip() != "0":
        status_code = getattr(response, "status_code", "?")
        raise RuntimeError(
            f"KIS HTTP {status_code} {tr_id} "
            f"{payload.get('msg_cd') or '-'}: "
            f"{str(payload.get('msg1') or '응답 오류')[:180]}"
        )
    # KIS continuation state is carried in the HTTP response header, not
    # output1/output2. Preserve it so historical pages follow the official
    # NEXT/PINC/KEYB contract rather than silently stopping after 120 rows.
    response_headers = getattr(response, "headers", {}) or {}
    try:
        continuation = str(
            response_headers.get("tr_cont")
            or response_headers.get("TR_CONT")
            or ""
        ).strip().upper()
    except Exception:
        continuation = ""
    payload["_kis_tr_cont"] = continuation
    return payload


def _kis_market_data_request_with_timeout_retry(
    method, url, attempts=2, retry_delay=0.35, **kwargs
):
    """Retry a read-only market-data request once after a network timeout.

    This helper is deliberately not used for orders or other write requests.
    Non-timeout errors are surfaced immediately, and the final timeout is
    propagated so callers retain the normal DATA_WAIT/fail-closed behavior.
    """
    total_attempts = max(1, int(attempts))
    for attempt in range(total_attempts):
        try:
            return kis_request(method, url, **kwargs)
        except Exception as exc:
            exception_name = type(exc).__name__.lower()
            error_text = str(exc).lower()
            is_timeout = (
                "timeout" in exception_name
                or "timeout" in error_text
                or "timed out" in error_text
            )
            if not is_timeout or attempt + 1 >= total_attempts:
                raise
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"[KIS DATA] {method} timeout; retry {attempt + 2}/{total_attempts}: "
                    f"{str(exc)[:140]}"
                )
            time.sleep(max(0.0, float(retry_delay)))
    raise RuntimeError("KIS market-data retry loop ended unexpectedly")











def _usa_kis_pinc_for_session(session):
    """Use today's bars during live feeds; include prior day only off-session.

    KIS PINC=0 requests the current trading date. PINC=1 includes the prior
    trading date and is reserved for GAP/CLOSED, when no live bars are expected.
    All collector calls here are first-page requests (NEXT="").
    """
    normalized = str(session or "").upper().strip()
    return "0" if normalized in {"DAY", "PREMARKET", "REGULAR", "AFTER"} else "1"


# KIS chart EXCD values distinguish daytime routes (BAQ/BAY/BAA) from
# standard exchange routes (NAS/NYS/AMS). Before the new 21:00-03:55 ET
# overnight segment, DAY keeps using only its existing daytime route. During
# that segment, query the standard exchange route as well; each venue remains
# separately stored and duplicate completed-minute timestamps are de-duplicated.
_USA_KIS_EXCHANGE_ROUTES = {
    # Vertex V3 market data: SOXL 1m candles only.
    # SOXS is kept as a quote-routing fallback for manual orders, not as a signal input.
    "SOXL": {"DAY": ("BAA",), "STANDARD": ("AMS",)},
    "SOXS": {"DAY": ("BAA",), "STANDARD": ("AMS",)},
}


def _usa_kis_exchange_routes_for_symbol(symbol, session, now_ts=None):
    """Return KIS routes for the exchange session and its current DAY phase."""
    ticker = str(symbol or "").upper().strip()
    normalized = str(session or "").upper().strip()
    overnight_exchange_active = False
    if normalized == "DAY" and now_ts is not None:
        try:
            from datetime import datetime as _datetime, timezone as _timezone
            from zoneinfo import ZoneInfo as _ZoneInfo
            from usa_market_time import usa_overnight_exchange_session_active_kst

            current_kst = _datetime.fromtimestamp(
                float(now_ts), _timezone.utc
            ).astimezone(_ZoneInfo("Asia/Seoul"))
            overnight_exchange_active = usa_overnight_exchange_session_active_kst(
                current_kst
            )
        except (TypeError, ValueError, OverflowError, OSError):
            overnight_exchange_active = False

    profile = _USA_KIS_EXCHANGE_ROUTES.get(ticker)
    if isinstance(profile, dict):
        day_routes = tuple(profile.get("DAY") or ())
        if normalized == "DAY":
            if overnight_exchange_active:
                standard_routes = tuple(profile.get("STANDARD") or ())
                return tuple(dict.fromkeys(standard_routes + day_routes))
            return day_routes
        if normalized == "AFTER" and ticker in {"SOXL", "SOXS"}:
            # KIS's standard AMEX route can stop advancing before the end of
            # the extended session. Query the daytime route as a second
            # independent feed; SQLite merges/de-duplicates timestamps.
            standard_routes = tuple(profile.get("STANDARD") or ())
            return tuple(dict.fromkeys(standard_routes + day_routes))
        return tuple(profile.get("STANDARD") or ())

    # Account-ledger listing metadata covers non-ETF symbols. Unknown listings
    # fail closed during DAY; the old NASD fallback remains standard-session only.
    live_config = globals().get("LIVE_CONFIG")
    exchange_map = (
        live_config.get("_USA_TICKER_EXCHANGE_MAP") or {}
        if isinstance(live_config, dict) else {}
    )
    listing = str(exchange_map.get(ticker) or "").upper().strip()
    if listing not in {"NASD", "NYSE", "AMEX"}:
        if ticker in {"SOXL", "SOXS"}:
            listing = "AMEX"
        elif normalized != "DAY":
            listing = "NASD"
        else:
            return ()
    day_routes = {"NASD": "BAQ", "NYSE": "BAY", "AMEX": "BAA"}
    regular_routes = {"NASD": "NAS", "NYSE": "NYS", "AMEX": "AMS"}
    if normalized == "DAY":
        if overnight_exchange_active:
            return tuple(dict.fromkeys((
                regular_routes[listing], day_routes[listing]
            )))
        return (day_routes[listing],)
    value = regular_routes.get(listing)
    return (value,) if value else ()


def _fetch_kis_usa_instrument_snapshot(symbol, exchanges, now_ts, stock_path):
    """Collect KIS candles into one symbol DB, then calculate from DB reads."""
    import os
    from usa_market_data import (
        build_usa_intraday_snapshot_from_bars,
        usa_market_cycle_key,
    )

    ticker = str(symbol or "").upper().strip()
    if not ticker:
        return None, ["symbol is empty"]
    session = usa_session_from_kst(
        datetime.fromtimestamp(float(now_ts), timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    live_cycle_key = usa_market_cycle_key(now_ts) or ""
    pinc = _usa_kis_pinc_for_session(session)
    route_list = tuple(
        str(exchange).upper().strip()
        for exchange in (exchanges or ())
        if str(exchange or "").strip()
    )
    if not route_list:
        return None, []

    live_config = LIVE_CONFIG
    locks = live_config.setdefault("_SYMBOL_MARKET_DB_LOCKS", {})
    if not isinstance(locks, dict):
        locks = {}
        live_config["_SYMBOL_MARKET_DB_LOCKS"] = locks
    symbol_lock = locks.setdefault(ticker, threading.RLock())
    exchange_errors = []
    route_diagnostics = []

    def _rows(value):
        if isinstance(value, dict):
            return [value]
        return value if isinstance(value, list) else []

    def _field_names(value):
        if isinstance(value, dict):
            return sorted(str(key) for key in value)
        rows = _rows(value)
        if rows and isinstance(rows[0], dict):
            return sorted(str(key) for key in rows[0])
        return []

    with symbol_lock:
        effective_cycle_key = (
            live_cycle_key or _symbol_market_db_latest_cycle_key(ticker, 1) or ""
        )

        for exchange in route_list:
            route_state = {}
            for interval_minutes in (1,):
                bucket_seconds = 60
                bucket_key = (
                    f"{session}:{int(float(now_ts) // bucket_seconds)}"
                )
                state_cycle_key = (
                    live_cycle_key or effective_cycle_key or "NO_CYCLE"
                )
                fetch_state = _symbol_market_db_get_fetch_state(
                    ticker,
                    interval_minutes,
                    exchange,
                    session,
                    state_cycle_key,
                )
                needs_fetch = _symbol_market_db_should_fetch(
                    ticker,
                    interval_minutes,
                    exchange,
                    session,
                    state_cycle_key,
                    bucket_key,
                )
                if needs_fetch:
                    payload = None
                    raw_rows = []
                    parsed_bars = []
                    output1 = {}
                    error_text = ""
                    try:
                        payload = _kis_market_regime_api_get(
                            stock_path,
                            "HHDFS76950200",
                            {
                                "AUTH": "", "EXCD": exchange, "SYMB": ticker,
                                "NMIN": str(interval_minutes), "PINC": pinc,
                                "NEXT": "", "NREC": "120", "FILL": "", "KEYB": "",
                            },
                        )
                        raw_rows = _rows(
                            payload.get("output2") or payload.get("output") or []
                        )
                        output1 = payload.get("output1") or {}
                        parsed_bars = _kis_market_regime_parse_bars(
                            payload,
                            now_ts=now_ts,
                            session=session,
                            source_timezone=(
                                "AUTO"
                                if session == "AFTER" and exchange in {"BAQ", "BAY", "BAA"}
                                else "America/New_York"
                            ),
                        )
                        row_cycle = (
                            live_cycle_key or effective_cycle_key
                            or (
                                usa_market_cycle_key(parsed_bars[-1]["timestamp"])
                                if parsed_bars else ""
                            )
                        )
                        for bar in parsed_bars:
                            bar["_cycle_key"] = (
                                live_cycle_key
                                or usa_market_cycle_key(bar.get("timestamp"))
                                or row_cycle
                            )
                            bar["_source_session"] = session
                        stored_count = _symbol_market_db_upsert_bars(
                            ticker,
                            interval_minutes,
                            parsed_bars,
                            source_exchange=exchange,
                            source_session=session,
                            cycle_key=row_cycle or state_cycle_key,
                            fetched_at=now_ts,
                        )
                        actual_state_cycle = (
                            live_cycle_key
                            or _symbol_market_db_latest_cycle_key(ticker, 5)
                            or row_cycle
                            or state_cycle_key
                        )
                        message_code = str(payload.get("msg_cd") or "")
                        message = str(payload.get("msg1") or "")
                        # Fetch success describes a valid KIS response, not
                        # whether this response inserted a new completed bar.
                        response_success = bool(parsed_bars)
                        _symbol_market_db_record_fetch(
                            ticker,
                            interval_minutes,
                            exchange,
                            session,
                            actual_state_cycle,
                            bucket_key,
                            now_ts,
                            response_success,
                            raw_rows=len(raw_rows),
                            parsed_rows=len(parsed_bars),
                            output1_fields=_field_names(output1),
                            output2_fields=_field_names(raw_rows),
                            message_code=message_code,
                            # Preserve SQLite upsert count beside KIS response
                            # diagnostics, including rows rejected as incomplete.
                            message=(
                                f"{message} | stored_rows={stored_count}"
                                if message else f"stored_rows={stored_count}"
                            ),
                        )
                        state_cycle_key = actual_state_cycle
                        fetch_state = _symbol_market_db_get_fetch_state(
                            ticker,
                            interval_minutes,
                            exchange,
                            session,
                            state_cycle_key,
                        )
                        if not response_success:
                            error_text = (
                                f"{exchange}/{interval_minutes}m: KIS returned "
                                f"no valid parsed candles | rt_cd={payload.get('rt_cd') or '-'} "
                                f"msg_cd={message_code or '-'} msg1={message or '-'} "
                                f"| output2_rows={len(raw_rows)} "
                                f"parsed={len(parsed_bars)} stored={stored_count} "
                                f"| output1_fields={','.join(_field_names(output1)) or '-'} "
                                f"| output2_fields={','.join(_field_names(raw_rows)) or '-'}"
                            )
                    except Exception as exc:
                        error_text = (
                            f"{exchange}/{interval_minutes}m: "
                            f"{type(exc).__name__}: {str(exc)[:180]}"
                        )
                        try:
                            _symbol_market_db_record_fetch(
                                ticker,
                                interval_minutes,
                                exchange,
                                session,
                                state_cycle_key,
                                bucket_key,
                                now_ts,
                                False,
                                raw_rows=len(raw_rows),
                                parsed_rows=len(parsed_bars),
                                output1_fields=_field_names(output1),
                                output2_fields=_field_names(raw_rows),
                                message_code=str((payload or {}).get("msg_cd") or ""),
                                message=str((payload or {}).get("msg1") or error_text),
                            )
                            fetch_state = _symbol_market_db_get_fetch_state(
                                ticker,
                                interval_minutes,
                                exchange,
                                session,
                                state_cycle_key,
                            )
                        except Exception as record_exc:
                            error_text += (
                                f" | fetch-state DB write failed: "
                                f"{type(record_exc).__name__}: {str(record_exc)[:80]}"
                            )
                    if error_text:
                        exchange_errors.append(error_text)
                elif fetch_state and not bool(fetch_state.get("success")):
                    message = str(fetch_state.get("message") or "")
                    output_fields = str(fetch_state.get("output2_fields") or "[]")
                    exchange_errors.append(
                        f"{exchange}/{interval_minutes}m: previous bucket fetch "
                        f"empty/invalid | raw={fetch_state.get('raw_rows', 0)} "
                        f"parsed={fetch_state.get('parsed_rows', 0)} "
                        f"msg_cd={fetch_state.get('message_code') or '-'} "
                        f"msg1={message or '-'} fields={output_fields}"
                    )
                route_state[interval_minutes] = fetch_state

            route_diagnostics.append({
                "exchange": exchange,
                "minute_pinc": pinc,
                "requested_intervals": ["1m"],
                "one_minute_fetch": route_state.get(1) or {},
            })

        effective_cycle_key = (
            live_cycle_key
            or _symbol_market_db_latest_cycle_key(ticker, 1)
            or effective_cycle_key
        )
        # When this symbol has one configured venue, exclude rows written
        # under a previous exchange mapping from the V3 price input.
        source_exchange_filter = (
            route_list[0] if len(route_list) == 1 else None
        )
        minute_bars = _symbol_market_db_get_bars(
            ticker, 1, 1200, now_ts=now_ts,
            cycle_key=effective_cycle_key or None,
            source_exchange=source_exchange_filter,
        )

        # Vertex V3 consumes the stored completed 1m bars directly. No indicators,
        # trend scores, momentum scores or ETF-quality fallbacks are computed here.
        selected_rows = minute_bars
        selected_interval = 1
        selected_snapshot = None
        if selected_rows:
            selected_snapshot = build_usa_intraday_snapshot_from_bars(
                selected_rows,
                now_ts=now_ts,
                bar_interval_minutes=selected_interval,
                source="KIS OpenAPI per-symbol SQLite",
            )
            latest_bar = selected_rows[-1]
            selected_snapshot.update({
                "symbol": ticker,
                "source_symbol": ticker,
                "source_exchange": latest_bar.get("_source_exchange") or "",
                "source_session": latest_bar.get("_source_session") or session,
                "session": session,
                "request_pinc": pinc,
                "source_frequency": f"{selected_interval}m",
                "trend": {},
                "trend_score": None,
                "trend_direction": None,
                "trend_ready": False,
                "trend_bars": 0,
                "trend_reason": "Vertex V3 uses completed SOXL 1m pivots only",
                "exchange_diagnostics": route_diagnostics,
                "exchange_errors": list(exchange_errors),
                "symbol_db": {
                    "path": os.path.join(str(SYMBOL_MARKET_DB_DIR), f"{ticker}.sqlite3"),
                    "cycle_key": effective_cycle_key,
                    "one_minute_rows": len(minute_bars),
                    "five_minute_rows": 0,
                    "latest_completed_1m_timestamp": (
                        float(minute_bars[-1].get("timestamp") or 0.0) if minute_bars else None
                    ),
                    "latest_completed_1m_age_sec": (
                        max(0.0, float(now_ts) - (float(minute_bars[-1].get("timestamp") or 0.0) + 60.0))
                        if minute_bars else None
                    ),
                },
            })
    if isinstance(selected_snapshot, dict):
        # Reference the last completed bar from the prior NY REGULAR session.
        # Use the standard-session venue even when the live quote uses DAY ATS.
        try:
            from datetime import datetime as _datetime, timezone as _timezone
            from zoneinfo import ZoneInfo as _ZoneInfo
            from usa_market_time import usa_session_from_kst as _session_for_bar

            previous_close_routes = (
                _usa_kis_exchange_routes_for_symbol(ticker, "REGULAR")
                or route_list
            )
            previous_close_candidates = []
            for interval_minutes, max_bars in ((1, 1200),):
                for exchange in previous_close_routes:
                    prior_rows = _symbol_market_db_get_bars(
                        ticker,
                        interval_minutes,
                        max_bars=max_bars,
                        now_ts=now_ts,
                        cycle_key=None,
                        source_exchange=exchange,
                    )
                    for prior_row in prior_rows:
                        stamp = _symbol_market_db_number(
                            prior_row.get("timestamp"), None
                        )
                        close = _symbol_market_db_number(
                            prior_row.get("close"), None
                        )
                        if stamp is None or close is None or close <= 0:
                            continue
                        bar_cycle_key = str(
                            usa_market_cycle_key(stamp)
                            or prior_row.get("_cycle_key")
                            or ""
                        ).strip()
                        if not bar_cycle_key or (
                            effective_cycle_key
                            and bar_cycle_key >= effective_cycle_key
                        ):
                            continue
                        bar_kst = _datetime.fromtimestamp(
                            stamp, _timezone.utc
                        ).astimezone(_ZoneInfo("Asia/Seoul"))
                        if _session_for_bar(bar_kst) != "REGULAR":
                            continue
                        previous_close_candidates.append((
                            float(stamp),
                            1,
                            float(close),
                            bar_cycle_key,
                            exchange,
                            interval_minutes,
                        ))

            if previous_close_candidates:
                (
                    previous_stamp,
                    _,
                    previous_close,
                    previous_cycle,
                    previous_exchange,
                    previous_interval,
                ) = max(
                    previous_close_candidates,
                    key=lambda item: (item[0], item[1]),
                )
                selected_snapshot.update({
                    "previous_regular_close": previous_close,
                    "previous_regular_close_timestamp": previous_stamp,
                    "previous_regular_close_cycle_key": previous_cycle,
                    "previous_regular_close_exchange": previous_exchange,
                    "previous_regular_close_interval_minutes": previous_interval,
                })
            else:
                selected_snapshot["previous_regular_close"] = None
        except Exception as previous_close_exc:
            exchange_errors.append(
                "previous REGULAR close lookup: "
                f"{type(previous_close_exc).__name__}: "
                f"{str(previous_close_exc)[:120]}"
            )
        selected_snapshot["exchange_errors"] = list(exchange_errors)
        selected_snapshot.setdefault("session", session)
    return selected_snapshot, exchange_errors

















def _refresh_usa_symbol_market_db(now_ts=None):
    """Collect only SOXL KIS candles for the Vertex V3 observer and persist them."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    soxl_error = ""
    soxl_snapshot = None
    try:
        session = usa_session_from_kst(
            datetime.fromtimestamp(current_ts, timezone.utc).astimezone(ZoneInfo("Asia/Seoul"))
        )
        exchanges = _usa_kis_exchange_routes_for_symbol("SOXL", session, now_ts=current_ts)
        if not exchanges:
            soxl_error = f"KIS SOXL {session} 거래소 경로 미설정"
        else:
            soxl_snapshot, exchange_errors = _fetch_kis_usa_instrument_snapshot(
                "SOXL", exchanges, current_ts,
                "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice",
            )
            if exchange_errors:
                soxl_error = "; ".join(str(item) for item in exchange_errors)
    except Exception as exc:
        soxl_error = f"{type(exc).__name__}: {str(exc)[:180]}"
    _symbol_market_db_upsert_snapshot(
        "SOXL", soxl_snapshot if isinstance(soxl_snapshot, dict) else None,
        fetch_status="READY" if isinstance(soxl_snapshot, dict) and not soxl_snapshot.get("_diagnostic_only") else "NO_DATA",
        last_error=soxl_error, now_ts=current_ts,
    )
    if soxl_error:
        log_event_keepalive("SOXL_KIS_FEED_ERROR", f"⚠️ [SOXL KIS FEED] {soxl_error}", interval_sec=60)
    soxl_db = soxl_snapshot.get("symbol_db") if isinstance(soxl_snapshot, dict) and isinstance(soxl_snapshot.get("symbol_db"), dict) else {}
    routes = soxl_snapshot.get("exchange_diagnostics") if isinstance(soxl_snapshot, dict) and isinstance(soxl_snapshot.get("exchange_diagnostics"), list) else []
    route_parts = []
    for route in routes:
        if not isinstance(route, dict):
            continue
        exchange = str(route.get("exchange") or "?")
        for interval, key in ((1, "one_minute_fetch"),):
            fetch = route.get(key) if isinstance(route.get(key), dict) else {}
            if fetch:
                message = str(fetch.get("message") or "")
                route_parts.append(f"{exchange}/{interval}m raw={fetch.get('raw_rows', 0)} parsed={fetch.get('parsed_rows', 0)} msg={message[:90] or '-'}")
    log_event_keepalive(
        "SOXL_KIS_FEED_DIAGNOSTICS",
        f"📡 [SOXL KIS FEED] session={soxl_snapshot.get('session') if isinstance(soxl_snapshot, dict) else 'N/A'} "
        f"DB_1m={soxl_db.get('one_minute_rows', 0)} "
        f"latest_1m={soxl_db.get('latest_completed_1m_timestamp') or '-'} "
        f"| {'; '.join(route_parts) if route_parts else 'route diagnostics unavailable'}",
        interval_sec=60,
    )
    rows = _symbol_market_db_get_snapshots(("SOXL",), now_ts=current_ts)
    rows["source"] = "KIS OpenAPI SOXL per-symbol database"
    rows["errors"] = {"SOXL": soxl_error} if soxl_error else {}
    return rows



def _market_regime_read_usa_symbol_db_snapshot(now_ts=None):
    """Read only the SOXL observer quote; Vertex V3 direction uses SOXL 1m bars."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    rows = _symbol_market_db_get_snapshots(("SOXL",), now_ts=current_ts)
    return {"SOXL": rows.get("SOXL"), "source": "KIS OpenAPI SOXL per-symbol database", "errors": {}}



def _market_regime_fetch_shared_usa_snapshot(force=False, allow_fetch=True, now_ts=None):
    """Throttle and refresh the single SOXL KIS data feed, then reread SQLite."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    _market_data_cached_snapshot(
        "USA", "snapshot", "fetched_at", 55.0,
        lambda now_ts: _refresh_usa_symbol_market_db(now_ts=now_ts),
        force=force, allow_fetch=allow_fetch, now_ts=current_ts,
    )
    return _market_regime_read_usa_symbol_db_snapshot(now_ts=current_ts)












def _market_regime_fetch_usa_snapshot(force=False, allow_fetch=True, range_period="1d", now_ts=None):
    """Return the SOXL quote metadata needed by the Vertex V3 1m data pipeline."""
    return _market_regime_fetch_shared_usa_snapshot(force=force, allow_fetch=allow_fetch, now_ts=now_ts)










# ==============================================================================



def _refresh_kor_symbol_market_db(now_ts=None):
    """Collect completed KRX KODEX 200 1-minute bars into its symbol DB."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    current_kst = datetime.fromtimestamp(current_ts, timezone.utc).astimezone(ZoneInfo("Asia/Seoul"))
    ticker = "069500"
    cycle_key = current_kst.strftime("%Y%m%d")
    session = "REGULAR"
    exchange = "KRX"
    errors = []
    raw_rows = []
    parsed_bars = []
    payload = None
    bucket_key = f"{cycle_key}:{int(current_ts // 60)}"

    # The official domestic intraday API is same-day data. Do not poll outside
    # the KRX cash session and never roll prior-session candles into today's run.
    is_regular = (current_kst.weekday() < 5 and
                  (current_kst.hour, current_kst.minute) >= (9, 0) and
                  (current_kst.hour, current_kst.minute) < (15, 30))
    if is_regular and _symbol_market_db_should_fetch(
        ticker, 1, exchange, session, cycle_key, bucket_key
    ):
        try:
            payload = _kis_market_regime_api_get(
                "/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice",
                "FHKST03010200",
                {
                    "FID_COND_MRKT_DIV_CODE": "J",
                    "FID_INPUT_ISCD": ticker,
                    "FID_INPUT_HOUR_1": current_kst.strftime("%H%M%S"),
                    "FID_PW_DATA_INCU_YN": "N",
                    "FID_ETC_CLS_CODE": "",
                },
            )
            raw = payload.get("output2") or payload.get("output") or []
            raw_rows = [raw] if isinstance(raw, dict) else raw if isinstance(raw, list) else []
            parsed_bars = _kis_market_regime_parse_bars(
                payload, source_timezone="Asia/Seoul", now_ts=current_ts, session="REGULAR"
            )
            parsed_bars = [
                row for row in parsed_bars
                if str(row.get("_raw_local_date") or row.get("_raw_kst_date") or "") == cycle_key
            ]
            for row in parsed_bars:
                row["_cycle_key"] = cycle_key
                row["_source_session"] = session
            stored = _symbol_market_db_upsert_bars(
                ticker, 1, parsed_bars, source_exchange=exchange,
                source_timezone="Asia/Seoul", source_session=session,
                cycle_key=cycle_key, fetched_at=current_ts, max_rows=1200,
            )
            output1 = payload.get("output1") or {}
            first = raw_rows[0] if raw_rows and isinstance(raw_rows[0], dict) else {}
            success = bool(parsed_bars)
            _symbol_market_db_record_fetch(
                ticker, 1, exchange, session, cycle_key, bucket_key, current_ts, success,
                raw_rows=len(raw_rows), parsed_rows=len(parsed_bars),
                output1_fields=output1.keys() if isinstance(output1, dict) else (),
                output2_fields=first.keys(),
                message_code=str(payload.get("msg_cd") or ""),
                message=f"{str(payload.get('msg1') or '')[:150]} | stored_rows={stored}",
            )
            if not success:
                errors.append(
                    f"KOR 1m bars empty | msg_cd={payload.get('msg_cd') or '-'} "
                    f"msg1={payload.get('msg1') or '-'} raw={len(raw_rows)}"
                )
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {str(exc)[:180]}")
            _symbol_market_db_record_fetch(
                ticker, 1, exchange, session, cycle_key, bucket_key, current_ts, False,
                raw_rows=len(raw_rows), parsed_rows=len(parsed_bars),
                message=str(exc)[:220],
            )
    elif not is_regular:
        errors.append("KOR market is outside the regular KRX session")

    bars = _symbol_market_db_get_bars(
        ticker, 1, max_bars=1200, now_ts=current_ts, cycle_key=cycle_key,
        source_exchange=exchange, source_session=session,
    ) if is_regular else []
    latest = bars[-1] if bars else {}
    latest_close = _symbol_market_db_number(latest.get("close"), None)
    latest_stamp = _symbol_market_db_number(latest.get("timestamp"), None)
    snapshot = None
    if latest_close is not None and latest_close > 0 and latest_stamp is not None:
        snapshot = {
            "symbol": ticker, "last": latest_close, "price": latest_close,
            "timestamp": latest_stamp, "source": "KIS OpenAPI KRX completed 1m bars",
            "source_exchange": exchange, "session": session,
            "completed_1m_count": len(bars),
            "latest_completed_1m_timestamp": latest_stamp,
            "latest_completed_1m_age_sec": max(0.0, current_ts - (latest_stamp + 60.0)),
        }
    _symbol_market_db_upsert_snapshot(
        ticker, snapshot, fetch_status="READY" if snapshot else "NO_DATA",
        last_error="; ".join(errors), now_ts=current_ts,
    )
    logger = globals().get("log_event_keepalive")
    if callable(logger):
        logger(
            "KOR_KODEX200_KIS_FEED",
            f"📡 [KOR KIS FEED] KRX 069500 1m | bars={len(bars)} "
            f"latest={latest_stamp or '-'} age={snapshot.get('latest_completed_1m_age_sec') if snapshot else '-'} "
            f"| {'; '.join(errors) if errors else 'READY'}",
            interval_sec=60,
        )
    rows = _symbol_market_db_get_snapshots((ticker,), now_ts=current_ts)
    rows["source"] = "KIS OpenAPI KRX KODEX 200 per-symbol database"
    rows["errors"] = {ticker: "; ".join(errors)} if errors else {}
    return rows


def _market_regime_fetch_kor_snapshot(force=False, allow_fetch=True, now_ts=None):
    """Throttle the KRX KODEX 200 1-minute feed and reread its SQLite snapshot."""
    current_ts = float(now_ts if now_ts is not None else time.time())
    _market_data_cached_snapshot(
        "KOR", "snapshot", "fetched_at", 55.0,
        lambda now_ts: _refresh_kor_symbol_market_db(now_ts=now_ts),
        force=force, allow_fetch=allow_fetch, now_ts=current_ts,
    )
    return _symbol_market_db_get_snapshots(("069500",), now_ts=current_ts)


def install_market_data_runtime(namespace):
    """Install market-data collectors and shared state into server.py."""
    namespace.setdefault("__builtins__", __builtins__)
    runtime = namespace.setdefault("MARKET_DATA_RUNTIME", _market_data_runtime_default())
    if not isinstance(runtime, dict):
        raise TypeError("MARKET_DATA_RUNTIME must be a dictionary")
    for mode, mode_state in _market_data_runtime_default().items():
        current = runtime.setdefault(mode, {})
        if not isinstance(current, dict):
            raise TypeError(f"MARKET_DATA_RUNTIME[{mode!r}] must be a dictionary")
        for key, value in mode_state.items():
            current.setdefault(key, value)

    locks = namespace.setdefault(
        "MARKET_DATA_FETCH_LOCKS",
        {"KOR": threading.Lock(), "USA": threading.Lock()},
    )
    if not isinstance(locks, dict):
        raise TypeError("MARKET_DATA_FETCH_LOCKS must be a dictionary")
    locks.setdefault("KOR", threading.Lock())
    locks.setdefault("USA", threading.Lock())

    names = (
        "_market_data_cached_snapshot",
        "_symbol_market_db_number",
        "_symbol_market_db_connection",
        "_symbol_market_db_upsert_snapshot",
        "_symbol_market_db_upsert_bars",
        "_symbol_market_db_get_bars",
        "_symbol_market_db_latest_cycle_key",
        "_symbol_market_db_get_fetch_state",
        "_symbol_market_db_should_fetch",
        "_symbol_market_db_record_fetch",
        "_symbol_market_db_get_snapshot",
        "_symbol_market_db_get_snapshots",
        "_refresh_usa_symbol_market_db",
        "_refresh_kor_symbol_market_db",
        "_market_regime_fetch_kor_snapshot",
        "_market_regime_fetch_shared_usa_snapshot",
        "_market_regime_read_usa_symbol_db_snapshot",
        "_kis_market_regime_pick",
        "_kis_market_regime_float",
        "_kis_market_regime_parse_bars",
        "_kis_market_regime_api_get",
        "_kis_market_data_request_with_timeout_retry",
        "_usa_kis_pinc_for_session",
        "_usa_kis_exchange_routes_for_symbol",
        "_fetch_kis_usa_instrument_snapshot",
        "_market_regime_fetch_usa_snapshot",
    )
    # The rebound route helper executes in server.py's shared namespace,
    # so publish its immutable route table alongside the installed functions.
    namespace["_USA_KIS_EXCHANGE_ROUTES"] = _USA_KIS_EXCHANGE_ROUTES
    return {
        name: bind_server_function(globals()[name], namespace)
        for name in names
    }
