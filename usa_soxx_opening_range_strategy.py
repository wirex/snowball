"""SOXX-led NY regular-session opening-range strategy.

This module is deliberately broker-agnostic. It only consumes completed KIS
SOXX one-minute candles and returns deterministic entry/add/exit events.
All timestamps in KIS minute_key are New York exchange wall-clock time.
"""
from __future__ import annotations

from datetime import datetime, time as dtime, timedelta
from math import isfinite
from typing import Any, Mapping, Optional
from zoneinfo import ZoneInfo

import pandas as pd


NEW_YORK = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")


# Officially scheduled U.S. macro events confirmed as of 2026-11-26.
# NVDA's next earnings date was not yet announced; enter it in the
# USA_SOXX_ORB_EVENT_BLACKOUTS Google Sheet setting when NVIDIA confirms it.
BUILTIN_EVENT_BLACKOUTS = [
    {"date": "2026-12-09", "time": "14:00", "name": "FOMC", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2027-01-27", "time": "14:00", "name": "FOMC", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2027-03-17", "time": "14:00", "name": "FOMC", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2027-04-28", "time": "14:00", "name": "FOMC", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2027-06-09", "time": "14:00", "name": "FOMC", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2027-07-28", "time": "14:00", "name": "FOMC", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2027-09-15", "time": "14:00", "name": "FOMC", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2027-10-27", "time": "14:00", "name": "FOMC STRATEGY SESSION", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2027-11-17", "time": "14:00", "name": "FOMC", "pre_minutes": 30, "post_minutes": 90},
    {"date": "2026-12-10", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-01-13", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-02-11", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-03-10", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-04-13", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-05-12", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-06-10", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-07-14", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-08-11", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-09-14", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-10-14", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-11-10", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
    {"date": "2027-12-10", "time": "08:30", "name": "CPI", "pre_minutes": 30, "post_minutes": 120},
]

DEFAULT_CONFIG = {
    "opening_range_minutes": 30,
    "ema_short": 20,
    "ema_long": 50,
    "ema20_min_bars": 20,
    "ema_slope_lookback": 3,
    "ema_slope_min_pct": 0.04,
    "breakout_buffer_pct": 0.05,
    "retest_tolerance_pct": 0.20,
    "retest_close_tolerance_pct": 0.10,
    "retest_max_bars": 6,
    "rvol_lookback": 6,
    "rvol_min_breakout": 1.20,
    "rvol_min_retest_break": 1.10,
    "bos_lookback": 3,
    "rvol_min_add": 1.20,
    "atr_period": 14,
    "stop_atr_multiple": 1.50,
    "min_risk_pct": 0.20,
    "take_profit_r": 1.50,
    "trailing_atr_multiple": 1.50,
    "max_data_age_minutes": 3.0,
    "entry_start": "10:00",
    "morning_entry_cutoff": "11:30",
    "afternoon_add_start": "11:30",
    "entry_cutoff": "15:15",
    "force_exit_time": "15:50",
    "max_daily_stops": 2,
    "stop_cooldown_minutes": 10,
    "event_blackout_enabled": True,
    "event_blackouts": [],
}


def default_state() -> dict:
    return {
        "version": 1,
        "session_date": "",
        "last_processed_5m_key": "",
        "last_action_key": "",
        "breakout": None,
        "active_trade": None,
        "daily_stop_count": 0,
        "cooldown_until": "",
        "risk_session_date": "",
        "stop_cooldown_until": "",
        "last_counted_stop_event_key": "",
        "daily_stop_shutdown": False,
    }


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(str(value).replace(",", "").strip())
        return result if isfinite(result) else float(default)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _normalize_event_blackouts(value: Any) -> list:
    """Accept a JSON list or an already parsed list of event dictionaries."""
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        try:
            value = __import__("json").loads(raw)
        except Exception:
            return []
    if not isinstance(value, (list, tuple)):
        return []
    events = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        event = dict(item)
        name = str(event.get("name") or event.get("event") or "US EVENT").strip()[:60]
        if event.get("start_at") and event.get("end_at"):
            events.append({
                "name": name,
                "start_at": str(event.get("start_at")).strip(),
                "end_at": str(event.get("end_at")).strip(),
            })
            continue
        date_text = str(event.get("date") or "").strip()
        time_text = str(event.get("time") or "").strip()
        try:
            datetime.strptime(date_text, "%Y-%m-%d")
            datetime.strptime(time_text, "%H:%M")
            pre_minutes = max(0, min(1440, int(_number(event.get("pre_minutes"), 30))))
            post_minutes = max(0, min(2880, int(_number(event.get("post_minutes"), 90))))
        except (TypeError, ValueError, OverflowError):
            continue
        events.append({
            "date": date_text,
            "time": time_text,
            "name": name,
            "pre_minutes": pre_minutes,
            "post_minutes": post_minutes,
        })
    return events


def _event_local_datetime(value: Any) -> Optional[datetime]:
    try:
        stamp = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        return stamp.replace(tzinfo=NEW_YORK) if stamp.tzinfo is None else stamp.astimezone(NEW_YORK)
    except (TypeError, ValueError, OverflowError):
        return None


def event_blackout_at(stamp: datetime, events: Any = None) -> Optional[dict]:
    """Return the active event window. Naive event times are interpreted as New York time."""
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=NEW_YORK)
    else:
        stamp = stamp.astimezone(NEW_YORK)
    for event in _normalize_event_blackouts(events):
        try:
            if event.get("start_at") and event.get("end_at"):
                start = _event_local_datetime(event["start_at"])
                end = _event_local_datetime(event["end_at"])
            else:
                event_time = datetime.strptime(
                    f"{event['date']} {event['time']}", "%Y-%m-%d %H:%M"
                ).replace(tzinfo=NEW_YORK)
                start = event_time - timedelta(minutes=int(event.get("pre_minutes", 30)))
                end = event_time + timedelta(minutes=int(event.get("post_minutes", 90)))
            if start is not None and end is not None and start <= stamp < end:
                return {
                    "name": str(event.get("name") or "US EVENT"),
                    "start": start.isoformat(timespec="minutes"),
                    "end": end.isoformat(timespec="minutes"),
                }
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return None


def _risk_session_reset(state: dict, session_date: str) -> None:
    if str(state.get("risk_session_date") or "") != str(session_date):
        state["risk_session_date"] = str(session_date)
        state["daily_stop_count"] = 0
        state["stop_cooldown_until"] = ""
        state["cooldown_until"] = ""
        state["last_counted_stop_event_key"] = ""
        state["daily_stop_shutdown"] = False
    state.setdefault("daily_stop_count", 0)
    state.setdefault("stop_cooldown_until", state.get("cooldown_until", ""))
    state.setdefault("last_counted_stop_event_key", "")
    state.setdefault("daily_stop_shutdown", False)


def record_daily_stop(
    state: dict,
    event_key: str,
    now: datetime,
    *,
    max_daily_stops: int = 2,
    cooldown_minutes: int = 10,
) -> bool:
    """Count each confirmed hard-stop event exactly once and persist a cooldown."""
    event_key = str(event_key or "").strip()
    if not event_key or event_key == str(state.get("last_counted_stop_event_key") or ""):
        return False
    if now.tzinfo is None:
        now = now.replace(tzinfo=NEW_YORK)
    else:
        now = now.astimezone(NEW_YORK)
    state["daily_stop_count"] = max(0, int(state.get("daily_stop_count", 0) or 0)) + 1
    state["last_counted_stop_event_key"] = event_key
    until = now + timedelta(minutes=max(0, int(cooldown_minutes)))
    state["stop_cooldown_until"] = until.isoformat(timespec="seconds")
    state["cooldown_until"] = state["stop_cooldown_until"]
    state["daily_stop_shutdown"] = (
        state["daily_stop_count"] >= max(1, int(max_daily_stops))
    )
    return True


def entry_lock_reason(
    state: Mapping[str, Any],
    now: datetime,
    *,
    max_daily_stops: int = 2,
) -> str:
    """Return the USA SOXX ORB entry lock reason, or an empty string."""
    count = max(0, int(_number(state.get("daily_stop_count"), 0)))
    limit = max(1, int(max_daily_stops))
    if count >= limit or bool(state.get("daily_stop_shutdown", False)):
        return f"당일 하드스탑 {count}/{limit}회 — 오늘 신규진입 중단"
    until = _event_local_datetime(
        state.get("stop_cooldown_until") or state.get("cooldown_until")
    ) if (state.get("stop_cooldown_until") or state.get("cooldown_until")) else None
    current = now.replace(tzinfo=NEW_YORK) if now.tzinfo is None else now.astimezone(NEW_YORK)
    if until is not None and current < until:
        remain = max(1, int((until - current).total_seconds() // 60) + 1)
        return f"하드스탑 후 재진입 대기 — {remain}분 남음"
    return ""


def _normal_session(value: Any) -> str:
    text = str(value or "").strip().upper()
    return {"REGULAR": "REG", "PREMARKET": "PRE", "PRE": "PRE"}.get(text, text)


def _parse_rows(source_df: Any, now_ny: datetime) -> pd.DataFrame:
    if source_df is None:
        return pd.DataFrame()
    try:
        raw = source_df.copy()
        if not isinstance(raw, pd.DataFrame) or raw.empty:
            return pd.DataFrame()
    except Exception:
        return pd.DataFrame()

    if "minute_key" not in raw.columns:
        return pd.DataFrame()

    rows = []
    for record in raw.to_dict("records"):
        key = "".join(ch for ch in str(record.get("minute_key") or "") if ch.isdigit())[:12]
        if len(key) != 12:
            continue
        try:
            stamp = datetime.strptime(key, "%Y%m%d%H%M").replace(tzinfo=NEW_YORK)
        except ValueError:
            continue
        # Never consume a still-forming minute.
        if stamp >= now_ny.replace(second=0, microsecond=0):
            continue
        close = _number(record.get("stck_prpr", record.get("close")))
        if close <= 0:
            continue
        opn = _number(record.get("stck_oprc", record.get("open")), close)
        high = _number(record.get("stck_hgpr", record.get("high")), max(opn, close))
        low = _number(record.get("stck_lwpr", record.get("low")), min(opn, close))
        volume = max(0.0, _number(record.get("volume", record.get("cntg_vol")), 0.0))
        session = _normal_session(record.get("session"))
        if session not in ("REG", "PRE", "DAY", "AFTER"):
            # A cached current-session KIS response carries the live session
            # label; for an exchange-clock timestamp we can safely infer REG.
            if dtime(9, 30) <= stamp.timetz().replace(tzinfo=None) < dtime(16, 0):
                session = "REG"
            else:
                session = ""
        rows.append({
            "minute_key": key,
            "ts": stamp,
            "session_date": str(record.get("session_date") or stamp.strftime("%Y%m%d")).replace("-", ""),
            "session": session,
            "open": opn,
            "high": max(high, opn, close),
            "low": min(low, opn, close),
            "close": close,
            "volume": volume,
        })
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    return (
        frame.sort_values("ts")
        .drop_duplicates("minute_key", keep="last")
        .reset_index(drop=True)
    )


def _aggregate_minutes(minutes: pd.DataFrame, width: int) -> pd.DataFrame:
    if minutes.empty:
        return pd.DataFrame()
    work = minutes.copy()
    work["_bucket"] = work["ts"].map(
        lambda stamp: stamp.replace(
            minute=(stamp.minute // width) * width,
            second=0,
            microsecond=0,
        )
    )
    group_columns = ["session_date", "session", "_bucket"]
    grouped = work.groupby(group_columns, sort=True, dropna=False)
    bars = grouped.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        count=("minute_key", "nunique"),
        first_ts=("ts", "min"),
        last_ts=("ts", "max"),
    ).reset_index()
    bars = bars[
        bars["count"].eq(width)
        & bars["first_ts"].map(lambda value: value.minute % width == 0 and value.second == 0)
        & bars["last_ts"].map(lambda value: value.minute % width == width - 1)
    ].copy()
    return bars.sort_values("_bucket").reset_index(drop=True)


def _atr(bars: pd.DataFrame, period: int) -> Optional[float]:
    if bars.empty:
        return None
    previous_close = bars["close"].shift(1)
    true_range = pd.concat(
        [
            bars["high"] - bars["low"],
            (bars["high"] - previous_close).abs(),
            (bars["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    # Do not use an overnight gap to inflate the first regular-session ATR.
    first_of_session = bars["session_date"].ne(bars["session_date"].shift(1))
    true_range.loc[first_of_session] = (
        bars.loc[first_of_session, "high"] - bars.loc[first_of_session, "low"]
    )
    values = true_range.dropna()
    if len(values) < max(3, min(period, 8)):
        return None
    result = float(values.tail(period).mean())
    return result if isfinite(result) and result > 0 else None


def _regime(bars15: pd.DataFrame, cfg: Mapping[str, Any]) -> dict:
    """Use EMA20 as the initial direction filter and EMA50 as later confirmation.

    ORB entry readiness must not depend on collecting 53 fifteen-minute bars.
    After the EMA20 minimum history (20 completed bars by default), publish a
    directional bias from price vs EMA20 and EMA20 slope. Once EMA50 has its
    own minimum history (50 completed bars by default), require EMA20/EMA50
    alignment as an additional trend confirmation. The actual ORB entry gates
    remain the opening range, 5m breakout/retest/continuation, RVOL and risk.
    """
    count = int(len(bars15))
    ema20_required = max(
        1,
        int(cfg["ema20_min_bars"]),
        int(cfg["ema_short"]),
        int(cfg["ema_slope_lookback"]) + 1,
        5,
    )
    ema50_required = max(int(cfg["ema_long"]), ema20_required)
    result = {
        "direction": "NEUTRAL",
        "reason": "15분 EMA20 초기 데이터 대기",
        "ema20": None,
        "ema50": None,
        "ema20_slope_pct": None,
        "bars": count,
        "warmup_mode": "WAIT",
        "ema20_ready": False,
        "ema50_confirmation_ready": False,
        "full_warmup_ready": False,
        "ema20_warmup_bars_required": ema20_required,
        "ema50_confirmation_bars_required": ema50_required,
        "full_warmup_bars_required": ema50_required,
    }
    close = pd.to_numeric(bars15["close"], errors="coerce").dropna()
    if len(close) < ema20_required:
        result["reason"] = (
            f"15분 EMA20 초기 워밍업 부족({len(close)}/{ema20_required})"
        )
        return result

    ema20 = close.ewm(span=int(cfg["ema_short"]), adjust=False).mean()
    lookback = max(1, int(cfg["ema_slope_lookback"]))
    if len(ema20) <= lookback:
        result["reason"] = "15분 EMA20 기울기 비교 데이터 대기"
        return result

    fast = _number(ema20.iloc[-1], 0.0)
    last_close = _number(close.iloc[-1], 0.0)
    prior_fast = _number(ema20.iloc[-1 - lookback], 0.0)
    slope = ((fast / prior_fast) - 1.0) * 100.0 if prior_fast > 0 else 0.0
    threshold = abs(float(cfg["ema_slope_min_pct"]))
    result.update({
        "ema20": fast,
        "ema20_slope_pct": slope,
        "close": last_close,
        "ema20_ready": True,
    })

    # EMA50 is optional while its own history is still accumulating.
    # A shortage of EMA50 bars must never suppress an otherwise valid EMA20
    # direction or an ORB setup.
    if len(close) < ema50_required:
        result["warmup_mode"] = "EMA20_ONLY"
        if last_close > fast and slope >= threshold:
            result["direction"] = "BULLISH"
            result["reason"] = (
                f"SOXX 15분 EMA20 상승 확인(EMA50 확인 데이터 대기 "
                f"{len(close)}/{ema50_required}) | close={last_close:.2f} "
                f"EMA20={fast:.2f} slope={slope:+.3f}%"
            )
        elif last_close < fast and slope <= -threshold:
            result["direction"] = "BEARISH"
            result["reason"] = (
                f"SOXX 15분 EMA20 하락 확인(EMA50 확인 데이터 대기 "
                f"{len(close)}/{ema50_required}) | close={last_close:.2f} "
                f"EMA20={fast:.2f} slope={slope:+.3f}%"
            )
        else:
            result["reason"] = (
                f"SOXX 15분 EMA20 중립 | EMA50 확인 데이터 대기 "
                f"{len(close)}/{ema50_required} | close={last_close:.2f} "
                f"EMA20={fast:.2f} slope={slope:+.3f}%"
            )
        return result

    # EMA50 becomes an additional confirmation only after 50 completed bars.
    ema50 = close.ewm(span=int(cfg["ema_long"]), adjust=False).mean()
    slow = _number(ema50.iloc[-1], 0.0)
    result.update({
        "ema50": slow,
        "warmup_mode": "EMA20_50_CONFIRM",
        "ema50_confirmation_ready": True,
        "full_warmup_ready": True,
    })
    if last_close > fast > slow and slope >= threshold:
        result["direction"] = "BULLISH"
        result["reason"] = "SOXX 15분 종가 > EMA20 > EMA50, EMA20 상승"
    elif last_close < fast < slow and slope <= -threshold:
        result["direction"] = "BEARISH"
        result["reason"] = "SOXX 15분 종가 < EMA20 < EMA50, EMA20 하락"
    else:
        result["reason"] = (
            f"SOXX 15분 EMA20/EMA50 확인 불일치 또는 기울기 중립 "
            f"| close={last_close:.2f} EMA20={fast:.2f} "
            f"EMA50={slow:.2f} slope={slope:+.3f}%"
        )
    return result

def evaluate(
    source_df: Any,
    *,
    now: Optional[datetime] = None,
    state: Optional[dict] = None,
    config: Optional[Mapping[str, Any]] = None,
) -> dict:
    """Return a single, de-duplicated event from completed SOXX bars.

    Actions: WAIT, ENTRY_1, ADD_2, EXIT_STOP, EXIT_TRAIL,
    EXIT_STRUCTURE, EXIT_TIME.
    """
    cfg = dict(DEFAULT_CONFIG)
    if isinstance(config, Mapping):
        for key, value in config.items():
            if key not in cfg:
                continue
            try:
                if key == "event_blackouts":
                    cfg[key] = _normalize_event_blackouts(value)
                elif isinstance(cfg[key], bool):
                    cfg[key] = (
                        value if isinstance(value, bool)
                        else str(value).strip().upper() in ("TRUE", "1", "Y", "YES", "ON")
                    )
                else:
                    cfg[key] = type(cfg[key])(value)
            except (TypeError, ValueError, OverflowError):
                pass
    cfg["max_daily_stops"] = max(1, int(_number(cfg.get("max_daily_stops"), 2)))
    cfg["stop_cooldown_minutes"] = max(0, int(_number(cfg.get("stop_cooldown_minutes"), 10)))
    cfg["event_blackouts"] = _normalize_event_blackouts(cfg.get("event_blackouts"))
    event_schedule = list(BUILTIN_EVENT_BLACKOUTS)
    event_schedule.extend(cfg["event_blackouts"])

    now_value = now or datetime.now(KST)
    if now_value.tzinfo is None:
        now_kst = now_value.replace(tzinfo=KST)
    else:
        now_kst = now_value.astimezone(KST)
    now_ny = now_kst.astimezone(NEW_YORK)

    current_state = dict(state) if isinstance(state, dict) else default_state()
    if not isinstance(current_state.get("active_trade"), dict):
        current_state["active_trade"] = None
    if not isinstance(current_state.get("breakout"), dict):
        current_state["breakout"] = None

    result = {
        "status": "WAIT",
        "action": "WAIT",
        "direction": "NEUTRAL",
        "reason": "SOXX 정규장 완료봉 대기",
        "session_date": now_ny.strftime("%Y%m%d"),
        "open_range_high": None,
        "open_range_low": None,
        "regime": {},
        "soxx_price": None,
        "atr_5m": None,
        "rvol": None,
        "event_key": "",
        "risk_distance": None,
        "event_blackout": None,
        "daily_stop_count": int(current_state.get("daily_stop_count", 0) or 0),
        "daily_stop_limit": int(cfg["max_daily_stops"]),
        "daily_stop_shutdown": bool(current_state.get("daily_stop_shutdown", False)),
        "stop_cooldown_until": str(
            current_state.get("stop_cooldown_until") or current_state.get("cooldown_until") or ""
        ),
        "state": current_state,
    }

    try:
        minutes = _parse_rows(source_df, now_ny)
        if minutes.empty:
            result["reason"] = "SOXX KIS 완료 1분봉 데이터 없음"
            return result

        # The 15m regime is built only from regular-session SOXX candles,
        # including prior archived regular sessions; PRE/DAY/AFTER never mix in.
        regular_history = minutes[minutes["session"].eq("REG")].copy()
        if regular_history.empty:
            result["reason"] = "SOXX 정규장 분봉 이력 없음"
            return result

        current_date = now_ny.strftime("%Y%m%d")
        _risk_session_reset(current_state, current_date)
        if str(current_state.get("session_date") or "") != current_date:
            # Reset only session-specific OR/breakout/replay markers. If an
            # unresolved live position survived a prior close, retain it for
            # exit-only recovery rather than forgetting its ownership.
            current_state["session_date"] = current_date
            current_state["last_processed_5m_key"] = ""
            current_state["breakout"] = None
        today_minutes = regular_history[
            regular_history["session_date"].eq(current_date)
            & regular_history["ts"].map(
                lambda stamp: dtime(9, 30) <= stamp.timetz().replace(tzinfo=None) < dtime(16, 0)
            )
        ].copy()
        if today_minutes.empty:
            result["reason"] = "오늘 NY 정규장 SOXX 1분봉 없음"
            return result

        latest_stamp = today_minutes["ts"].iloc[-1]
        age_minutes = max(0.0, (now_ny - latest_stamp).total_seconds() / 60.0)
        result["latest_bar_age_minutes"] = round(age_minutes, 2)
        result["soxx_price"] = float(today_minutes["close"].iloc[-1])
        if age_minutes > float(cfg["max_data_age_minutes"]):
            result["reason"] = (
                f"SOXX 완료봉 지연({age_minutes:.1f}분) "
                f"| 허용={float(cfg['max_data_age_minutes']):.1f}분"
            )
            return result

        bars15 = _aggregate_minutes(regular_history, 15)
        regime = _regime(bars15, cfg)
        result["regime"] = regime
        result["direction"] = regime["direction"]

        # Opening range: exactly 30 completed NY regular-session one-minute bars.
        or_minutes = today_minutes[
            today_minutes["ts"].map(
                lambda stamp: dtime(9, 30) <= stamp.timetz().replace(tzinfo=None) < dtime(10, 0)
            )
        ].sort_values("ts")
        expected_or_keys = {
            (datetime.combine(now_ny.date(), dtime(9, 30), tzinfo=NEW_YORK)
             + timedelta(minutes=index)).strftime("%Y%m%d%H%M")
            for index in range(int(cfg["opening_range_minutes"]))
        }
        actual_or_keys = set(or_minutes["minute_key"].astype(str))
        if len(expected_or_keys) != int(cfg["opening_range_minutes"]) or actual_or_keys != expected_or_keys:
            result["reason"] = (
                f"개장 레인지 데이터 부족/누락({len(actual_or_keys)}/"
                f"{int(cfg['opening_range_minutes'])} 완료 1분봉)"
            )
            return result
        or_high = float(or_minutes["high"].max())
        or_low = float(or_minutes["low"].min())
        or_mid = (or_high + or_low) / 2.0
        result.update({
            "open_range_high": or_high,
            "open_range_low": or_low,
            "open_range_mid": or_mid,
            "open_range_ready": True,
        })

        regime_direction_valid = regime["direction"] in ("BULLISH", "BEARISH")
        if not regime_direction_valid and not isinstance(current_state.get("active_trade"), dict):
            result["reason"] = regime["reason"]
            result["state"] = current_state
            return result

        all_bars5_today = _aggregate_minutes(today_minutes, 5)
        bars5_today = all_bars5_today[
            all_bars5_today["_bucket"].map(
                lambda stamp: stamp.timetz().replace(tzinfo=None) >= dtime(10, 0)
            )
        ].reset_index(drop=True)
        all_bars5 = _aggregate_minutes(regular_history, 5)
        atr5 = _atr(all_bars5, int(cfg["atr_period"]))
        result["atr_5m"] = atr5
        if bars5_today.empty:
            result["reason"] = "10:00 이후 SOXX 완료 5분봉 대기"
            return result

        # Use only a fresh bar for first-time recovery; never replay stale breakouts
        # from several bars ago after a restart.
        last_key = str(current_state.get("last_processed_5m_key") or "")
        if not last_key:
            # On first run/restart, rebuild a recent breakout -> retest sequence
            # from the latest completed bars rather than treating only the last
            # candle as a fresh standalone breakout.
            process_bars = bars5_today.tail(int(cfg["retest_max_bars"]) + 2)
        else:
            process_bars = bars5_today[
                bars5_today["_bucket"].map(lambda stamp: stamp.strftime("%Y%m%d%H%M") > last_key)
            ]
        action = "WAIT"
        action_reason = ""
        event_key = ""
        last_processed_key = last_key
        latest_completed_5m_bucket = bars5_today["_bucket"].iloc[-1]
        active_trade = current_state.get("active_trade")
        breakout = current_state.get("breakout")
        if not isinstance(breakout, dict):
            breakout = None

        for _, bar in process_bars.iterrows():
            bar_key = bar["_bucket"].strftime("%Y%m%d%H%M")
            last_processed_key = bar_key
            bar_event_blackout = (
                event_blackout_at(bar["_bucket"], event_schedule)
                if bool(cfg["event_blackout_enabled"]) else None
            )
            if bar_event_blackout:
                result["event_blackout"] = bar_event_blackout
                breakout = None
                if not active_trade:
                    action_reason = (
                        f"{bar_event_blackout['name']} 이벤트 블랙아웃 "
                        f"({bar_event_blackout['start']}~{bar_event_blackout['end']} ET) — 신규진입 대기"
                    )
                    continue
            close = float(bar["close"])
            high = float(bar["high"])
            low = float(bar["low"])
            opn = float(bar["open"])
            # Use the 09:30-09:59 opening-range bars as the RVOL baseline
            # for early post-10:00 breakouts, not only bars after 10:00.
            prior_today = all_bars5_today[
                all_bars5_today["_bucket"] < bar["_bucket"]
            ]
            prior_volumes = prior_today["volume"].tail(int(cfg["rvol_lookback"]))
            avg_volume = float(prior_volumes.mean()) if len(prior_volumes) else 0.0
            rvol = float(bar["volume"]) / avg_volume if avg_volume > 0 else 0.0
            result["rvol"] = rvol

            entry_cutoff = datetime.strptime(str(cfg["entry_cutoff"]), "%H:%M").time()
            if bar["_bucket"].timetz().replace(tzinfo=None) >= entry_cutoff:
                breakout = None
                if not active_trade:
                    action_reason = "신규 진입 마감(15:15 ET) 이후"
                    continue

            if active_trade:
                direction = str(active_trade.get("direction") or "").upper()
                entry = _number(active_trade.get("entry_soxx_price"))
                risk = _number(active_trade.get("risk_distance"))
                if entry <= 0 or risk <= 0:
                    action_reason = "보유 상태의 진입 기준/초기 위험값 미확인 — 신규추가 중단"
                    continue
                favourable = (close - entry) if direction == "BULLISH" else (entry - close)
                previous_best = _number(active_trade.get("max_favorable_price"), entry)
                active_trade["max_favorable_price"] = (
                    max(previous_best, close) if direction == "BULLISH"
                    else min(previous_best, close)
                )
                active_trade["last_soxx_price"] = close
                active_trade["last_bar_key"] = bar_key
                trailing_active = bool(
                    active_trade.get("trailing_active", active_trade.get("tp1_done", False))
                )
                active_trade["trailing_active"] = trailing_active

                prior_high = (
                    float(prior_today["high"].tail(int(cfg["bos_lookback"])).max())
                    if len(prior_today) >= int(cfg["bos_lookback"]) else 0.0
                )
                prior_low = (
                    float(prior_today["low"].tail(int(cfg["bos_lookback"])).min())
                    if len(prior_today) >= int(cfg["bos_lookback"]) else 0.0
                )
                structure_buffer = float(cfg["breakout_buffer_pct"]) / 100.0
                if direction == "BULLISH" and close <= entry - risk:
                    action, action_reason = "EXIT_STOP", "SOXX 초기 위험선 하향 이탈"
                elif direction == "BEARISH" and close >= entry + risk:
                    action, action_reason = "EXIT_STOP", "SOXX 초기 위험선 상향 이탈"
                elif (
                    direction == "BULLISH"
                    and prior_low > 0
                    and close < prior_low * (1.0 - structure_buffer)
                ):
                    action, action_reason = "EXIT_STRUCTURE", "완료 5분봉 하방 CHoCH — 직전 3봉 구조 저점 종가 이탈"
                elif (
                    direction == "BEARISH"
                    and prior_high > 0
                    and close > prior_high * (1.0 + structure_buffer)
                ):
                    action, action_reason = "EXIT_STRUCTURE", "완료 5분봉 상방 CHoCH — 직전 3봉 구조 고점 종가 돌파"
                elif not trailing_active and favourable >= float(cfg["take_profit_r"]) * risk:
                    # Profit threshold only arms the trailing exit. It never sells
                    # a partial quantity: both morning/afternoon tranches stay intact.
                    active_trade["trailing_active"] = True
                    trailing_active = True
                    action_reason = (
                        "SOXX +1.5R 도달 — 부분매도 없이 잔여 100% ATR 추적청산 활성"
                    )
                elif trailing_active and atr5:
                    best = _number(active_trade.get("max_favorable_price"), close)
                    trail_distance = max(
                        atr5 * float(cfg["trailing_atr_multiple"]),
                        risk,
                    )
                    trail = (
                        best - trail_distance if direction == "BULLISH"
                        else best + trail_distance
                    )
                    active_trade["trailing_stop_soxx"] = trail
                    if (direction == "BULLISH" and close <= trail) or (
                        direction == "BEARISH" and close >= trail
                    ):
                        action, action_reason = "EXIT_TRAIL", "SOXX ATR 추적청산선 이탈"
                if regime["direction"] != direction and regime["direction"] in ("BULLISH", "BEARISH"):
                    if action == "WAIT":
                        action, action_reason = "EXIT_STRUCTURE", "SOXX 15분 레짐 반전"
                if action != "WAIT":
                    event_key = f"{action}:{current_date}:{bar_key}:{direction}"
                    if action in ("EXIT_STOP", "EXIT_TRAIL", "EXIT_STRUCTURE", "EXIT_TIME"):
                        active_trade["exit_triggered"] = True
                    break

                stage_filled = int(active_trade.get("stage_filled", 1) or 1)
                afternoon_add_start = datetime.strptime(
                    str(cfg["afternoon_add_start"]), "%H:%M"
                ).time()
                if (
                    not bar_event_blackout
                    and regime_direction_valid
                    and stage_filled == 1
                    and bar["_bucket"] == latest_completed_5m_bucket
                    and bar["_bucket"].timetz().replace(tzinfo=None) >= afternoon_add_start
                    and regime["direction"] == direction
                ):
                    add_confirmed = (
                        close > prior_high * (1.0 + float(cfg["breakout_buffer_pct"]) / 100.0)
                        if direction == "BULLISH"
                        else close < prior_low * (1.0 - float(cfg["breakout_buffer_pct"]) / 100.0)
                    )
                    if add_confirmed and rvol >= float(cfg["rvol_min_add"]):
                        action = "ADD_2"
                        action_reason = (
                            f"NY 11:30 이후 오후 2차 50% 추가진입 — SOXX 추가 BOS 확정 "
                            f"| RVOL={rvol:.2f}"
                        )
                        event_key = f"{action}:{current_date}:{bar_key}:{direction}"
                        break
                continue

            # No position: neutral regimes never create a directional breakout.
            if not regime_direction_valid:
                breakout = None
                action_reason = regime.get("reason") or "15분 레짐 중립 — 신규진입 대기"
                continue
            if bar["_bucket"].timetz().replace(tzinfo=None) >= entry_cutoff:
                breakout = None
                action_reason = "신규 진입 마감(15:15 ET) 이후"
                continue
            # No position: allow a fresh breakout -> retest -> continuation cycle
            # throughout both the morning and afternoon entry windows. After 11:30,
            # this is a new first-stage entry, not a forced add to an old morning trade.
            if breakout is None:
                if regime["direction"] == "BULLISH":
                    broke = close > or_high * (1.0 + float(cfg["breakout_buffer_pct"]) / 100.0)
                else:
                    broke = close < or_low * (1.0 - float(cfg["breakout_buffer_pct"]) / 100.0)
                if broke and rvol >= float(cfg["rvol_min_breakout"]):
                    breakout = {
                        "direction": regime["direction"],
                        "level": or_high if regime["direction"] == "BULLISH" else or_low,
                        "bar_key": bar_key,
                        "bars_waited": 0,
                        "retest_bar_key": "",
                        "retest_high": None,
                        "retest_low": None,
                    }
                    action_reason = f"개장 레인지 돌파 감지 | RVOL={rvol:.2f} — 눌림/지지 확인 대기"
            else:
                breakout["bars_waited"] = int(breakout.get("bars_waited", 0) or 0) + 1
                direction = str(breakout.get("direction") or "")
                level = _number(breakout.get("level"))
                if direction != regime["direction"] or breakout["bars_waited"] > int(cfg["retest_max_bars"]):
                    breakout = None
                    action_reason = "레짐 불일치 또는 눌림 확인 제한 초과 — 돌파 후보 초기화"
                elif not breakout.get("retest_bar_key"):
                    tolerance = float(cfg["retest_tolerance_pct"]) / 100.0
                    close_tolerance = float(cfg["retest_close_tolerance_pct"]) / 100.0
                    if direction == "BULLISH":
                        retest = (
                            low <= level * (1.0 + tolerance)
                            and close >= level * (1.0 - close_tolerance)
                            and close > opn
                        )
                    else:
                        retest = (
                            high >= level * (1.0 - tolerance)
                            and close <= level * (1.0 + close_tolerance)
                            and close < opn
                        )
                    if retest:
                        breakout.update({
                            "retest_bar_key": bar_key,
                            "retest_high": high,
                            "retest_low": low,
                        })
                        action_reason = "개장 레인지 돌파선 리테스트 지지/저항 확인 — 재돌파 대기"
                    elif (
                        (direction == "BULLISH" and close < level * (1.0 - close_tolerance))
                        or (direction == "BEARISH" and close > level * (1.0 + close_tolerance))
                    ):
                        breakout = None
                        action_reason = "개장 레인지 돌파선 회복 실패 — 후보 취소"
                elif bar_key > str(breakout.get("retest_bar_key") or ""):
                    retest_high = _number(breakout.get("retest_high"))
                    retest_low = _number(breakout.get("retest_low"))
                    continued = (
                        close > retest_high and close > level
                        if direction == "BULLISH"
                        else close < retest_low and close < level
                    )
                    if continued and rvol >= float(cfg["rvol_min_retest_break"]):
                        risk_distance = max(
                            (atr5 or 0.0) * float(cfg["stop_atr_multiple"]),
                            close * float(cfg["min_risk_pct"]) / 100.0,
                        )
                        action = "ENTRY_1"
                        action_reason = (
                            f"SOXX 개장 레인지 돌파·리테스트·재돌파 확인 "
                            f"| 15m={direction} | RVOL={rvol:.2f}"
                        )
                        event_key = f"ENTRY_1:{current_date}:{bar_key}:{direction}"
                        result["risk_distance"] = risk_distance
                        breakout = None
                        break

        if last_processed_key:
            current_state["last_processed_5m_key"] = last_processed_key
        current_state["breakout"] = breakout

        # Exit/risk monitoring uses the latest fully completed one-minute SOXX close
        # between 5m closes. A full exit at 15:50 ET is mandatory for this intraday engine.
        active_trade = current_state.get("active_trade")
        if active_trade and action == "WAIT" and not bool(active_trade.get("exit_triggered", False)):
            latest_minute = today_minutes.iloc[-1]
            latest_price = float(latest_minute["close"])
            direction = str(active_trade.get("direction") or "").upper()
            entry = _number(active_trade.get("entry_soxx_price"))
            risk = _number(active_trade.get("risk_distance"))
            favorable = latest_price - entry if direction == "BULLISH" else entry - latest_price
            trailing_active = bool(
                active_trade.get("trailing_active", active_trade.get("tp1_done", False))
            )
            active_trade["trailing_active"] = trailing_active
            best = _number(active_trade.get("max_favorable_price"), entry)
            active_trade["max_favorable_price"] = (
                max(best, latest_price) if direction == "BULLISH"
                else min(best, latest_price)
            )
            active_trade["last_soxx_price"] = latest_price
            ny_clock = now_ny.timetz().replace(tzinfo=None)
            force_exit = ny_clock >= datetime.strptime(
                str(cfg["force_exit_time"]), "%H:%M"
            ).time()
            if force_exit:
                action, action_reason = "EXIT_TIME", "NY 15:50 — 정규장 마감 전 전량 정리"
                active_trade["exit_triggered"] = True
                event_key = f"EXIT_TIME:{current_date}:{latest_minute['minute_key']}:{direction}"
            elif risk > 0 and favorable <= -risk:
                action, action_reason = "EXIT_STOP", "SOXX 초기 위험선 터치"
                active_trade["exit_triggered"] = True
                event_key = f"EXIT_STOP:{current_date}:{latest_minute['minute_key']}:{direction}"
            elif risk > 0 and not trailing_active and favorable >= float(cfg["take_profit_r"]) * risk:
                active_trade["trailing_active"] = True
                trailing_active = True
                action_reason = (
                    "SOXX +1.5R 도달 — 부분매도 없이 잔여 100% ATR 추적청산 활성"
                )
            elif trailing_active and atr5:
                trail_distance = max(atr5 * float(cfg["trailing_atr_multiple"]), risk)
                trail = (
                    _number(active_trade.get("max_favorable_price"), latest_price) - trail_distance
                    if direction == "BULLISH"
                    else _number(active_trade.get("max_favorable_price"), latest_price) + trail_distance
                )
                active_trade["trailing_stop_soxx"] = trail
                if (direction == "BULLISH" and latest_price <= trail) or (
                    direction == "BEARISH" and latest_price >= trail
                ):
                    action, action_reason = "EXIT_TRAIL", "SOXX ATR 추적청산선 이탈"
                    active_trade["exit_triggered"] = True
                    event_key = f"EXIT_TRAIL:{current_date}:{latest_minute['minute_key']}:{direction}"

        current_state["active_trade"] = active_trade
        if event_key:
            if event_key == str(current_state.get("last_action_key") or ""):
                action = "WAIT"
                event_key = ""
            else:
                current_state["last_action_key"] = event_key

        # Count hard-stop triggers once per unique event, including observation-mode
        # simulations. A stop signal is a risk event even if a broker fill is pending.
        stop_counted = False
        if action == "EXIT_STOP" and event_key:
            stopped_trade = current_state.get("active_trade")
            already_counted_for_trade = (
                isinstance(stopped_trade, dict)
                and bool(stopped_trade.get("hard_stop_counted", False))
            )
            if not already_counted_for_trade:
                stop_counted = record_daily_stop(
                    current_state,
                    event_key,
                    now_ny,
                    max_daily_stops=int(cfg["max_daily_stops"]),
                    cooldown_minutes=int(cfg["stop_cooldown_minutes"]),
                )
                if isinstance(stopped_trade, dict):
                    # Mark the strategy position even when its stop event was
                    # already persisted before a restart; never count it twice.
                    stopped_trade["hard_stop_counted"] = True
                    current_state["active_trade"] = stopped_trade
            if stop_counted:
                # A stale deferred scale-in must never execute after a stop.
                current_state["pending_action"] = ""
                result["daily_stop_count"] = int(current_state.get("daily_stop_count", 0) or 0)
                result["stop_cooldown_until"] = str(current_state.get("stop_cooldown_until") or "")

        # Preserve a completed technical entry candidate separately from order permission.
        # AUTO, daily-stop cooldown and macro blackout must not erase the user's signal alert.
        signal_action = action if action in ("ENTRY_1", "ADD_2") else ""
        signal_reason = action_reason if signal_action else ""
        signal_event_key = event_key if signal_action else ""
        entry_block_reason = ""

        # Events block new exposure only; stop/TP/trailing/EOD management above remains live.
        current_event_blackout = (
            event_blackout_at(now_ny, event_schedule)
            if bool(cfg["event_blackout_enabled"]) else None
        )
        if current_event_blackout:
            result["event_blackout"] = current_event_blackout
        if action in ("ENTRY_1", "ADD_2"):
            lock_reason = entry_lock_reason(
                current_state, now_ny, max_daily_stops=int(cfg["max_daily_stops"])
            )
            if lock_reason:
                entry_block_reason = lock_reason
                action = "WAIT"
                action_reason = lock_reason
                event_key = ""
            elif current_event_blackout:
                entry_block_reason = (
                    f"{current_event_blackout['name']} 이벤트 블랙아웃 "
                    f"({current_event_blackout['start']}~{current_event_blackout['end']} ET)"
                )
                action = "WAIT"
                action_reason = entry_block_reason
                event_key = ""
            if action == "WAIT" and not active_trade:
                breakout = None
                current_state["breakout"] = None

        result.update({
            "action": action,
            "signal_action": signal_action,
            "signal_reason": signal_reason,
            "signal_event_key": signal_event_key,
            "entry_block_reason": entry_block_reason,
            "status": "SIGNAL" if action != "WAIT" else "WATCH",
            "reason": action_reason or (
                f"{regime['reason']} | ORH={or_high:.2f} ORL={or_low:.2f} "
                f"| 돌파·리테스트 대기"
            ),
            "event_key": event_key,
            "atr_5m": atr5,
            "daily_stop_count": int(current_state.get("daily_stop_count", 0) or 0),
            "daily_stop_limit": int(cfg["max_daily_stops"]),
            "daily_stop_shutdown": bool(current_state.get("daily_stop_shutdown", False)),
            "stop_counted": bool(stop_counted),
            "stop_cooldown_until": str(
                current_state.get("stop_cooldown_until") or current_state.get("cooldown_until") or ""
            ),
            "event_blackout": result.get("event_blackout"),
            "state": current_state,
        })
        return result
    except Exception as exc:
        result["reason"] = f"SOXX ORB 계산 오류: {type(exc).__name__}: {exc}"
        result["state"] = current_state
        return result
