"""SOX-first trend/pullback entry filter for the USA DAY trading session.

This module is intentionally pure: it does not submit orders or mutate trading state.
It consumes completed SOXL minute candles, the cached PHLX SOX context, and the
already-confirmed five-minute BOS direction. The caller owns event de-duplication.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Mapping, Optional
from zoneinfo import ZoneInfo

import pandas as pd


NY = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")

DEFAULT_CONFIG = {
    "sox_intraday_max_age_min": 10.0,
    "max_last_bar_age_min": 3.0,
    "sox_intraday_min_5m_pct": 0.08,
    "sox_intraday_min_15m_pct": 0.20,
    "sox_daily_min_change_pct": 0.50,
    "ema15_short": 20,
    "ema15_long": 50,
    "ema15_min_bars": 53,
    "ema15_min_slope_pct": 0.03,
    "ema5_period": 20,
    "ema5_min_bars": 25,
    "pullback_tolerance_pct": 0.20,
    "break_buffer_pct": 0.02,
    "rvol_lookback": 20,
    "rvol_min": 1.10,
}


def _safe_float(value: Any) -> Optional[float]:
    try:
        number = float(value)
        if pd.notna(number):
            return number
    except (TypeError, ValueError):
        pass
    return None


def _parse_minute_key(value: Any) -> pd.Timestamp:
    text = str(value or "").strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) >= 12:
        return pd.to_datetime(digits[:12], format="%Y%m%d%H%M", errors="coerce")
    return pd.NaT


def _prepare_minutes(source_df: pd.DataFrame, now: datetime) -> pd.DataFrame:
    raw = source_df.copy()
    if raw.empty:
        return pd.DataFrame()

    if "minute_key" in raw.columns:
        stamps = raw["minute_key"].map(_parse_minute_key)
    elif "ts_ny" in raw.columns:
        stamps = pd.to_datetime(raw["ts_ny"], errors="coerce")
    elif "datetime" in raw.columns:
        stamps = pd.to_datetime(raw["datetime"], errors="coerce")
    else:
        return pd.DataFrame()

    # KIS minute_key values are source-local New York wall time.
    # Convert every timestamp to KST before any recency/completion comparisons.
    if isinstance(stamps, pd.Series):
        stamps = pd.to_datetime(stamps, errors="coerce")
        try:
            if stamps.dt.tz is None:
                stamps = stamps.dt.tz_localize(
                    NY, ambiguous="NaT", nonexistent="shift_forward"
                )
            stamps = stamps.dt.tz_convert(KST).dt.tz_localize(None)
        except (AttributeError, TypeError, ValueError):
            return pd.DataFrame()

    out = pd.DataFrame(index=raw.index)
    out["_ts"] = stamps
    col_aliases = {
        "open": ("stck_oprc", "open", "Open"),
        "high": ("stck_hgpr", "high", "High"),
        "low": ("stck_lwpr", "low", "Low"),
        "close": ("stck_prpr", "close", "Close"),
        "volume": ("volume", "cntg_vol", "Volume", "tvol"),
    }
    for target, aliases in col_aliases.items():
        selected = next((name for name in aliases if name in raw.columns), None)
        out[target] = (
            pd.to_numeric(raw[selected].astype(str).str.replace(",", "", regex=False), errors="coerce")
            if selected else (0.0 if target == "volume" else float("nan"))
        )
    out["session"] = (
        raw["session"].astype(str).str.upper().str.strip()
        if "session" in raw.columns else ""
    )
    out["session_date"] = (
        raw["session_date"].astype(str).str.strip()
        if "session_date" in raw.columns else ""
    )
    out = out.dropna(subset=["_ts", "open", "high", "low", "close"]).copy()
    if out.empty:
        return out

    out["_ts"] = pd.to_datetime(out["_ts"], errors="coerce")
    out = out.dropna(subset=["_ts"])
    out["_ts"] = out["_ts"].dt.floor("min")
    out = out.sort_values("_ts").drop_duplicates("_ts", keep="last")

    now_ts = pd.Timestamp(now)
    if now_ts.tzinfo is not None:
        now_ts = now_ts.tz_convert(KST).tz_localize(None)
    # Naive caller timestamps are interpreted as KST; all bar timestamps above
    # have already been normalized to KST-naive values.
    now_minute = now_ts.floor("min")
    # Never use a currently-forming one-minute observation.
    out = out[out["_ts"] < now_minute]
    out["volume"] = pd.to_numeric(out["volume"], errors="coerce").fillna(0.0).clip(lower=0.0)
    return out.reset_index(drop=True)


def _aggregate_completed_bars(minutes: pd.DataFrame, width: int) -> pd.DataFrame:
    if minutes.empty:
        return pd.DataFrame()
    work = minutes.copy()
    work["_bucket"] = work["_ts"].dt.floor(f"{width}min")
    grouped = work.groupby(["session_date", "session", "_bucket"], sort=True, dropna=False)
    bars = grouped.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        count=("_ts", "nunique"),
        first_ts=("_ts", "min"),
        last_ts=("_ts", "max"),
    ).reset_index()
    expected_last = bars["_bucket"] + pd.to_timedelta(width - 1, unit="min")
    bars = bars[
        bars["count"].eq(width)
        & bars["first_ts"].eq(bars["_bucket"])
        & bars["last_ts"].eq(expected_last)
    ].copy()
    return bars.sort_values("_bucket").reset_index(drop=True)


def _sox_direction(
    metric: Mapping[str, Any],
    cfg: Mapping[str, Any],
) -> tuple[str, str, dict]:
    """Use fresh SOX 5/15m alignment when available; otherwise latest official daily close."""
    metric = metric if isinstance(metric, Mapping) else {}
    details = {}

    fresh = bool(metric.get("fresh", False))
    age = _safe_float(metric.get("age_minutes"))
    max_age = float(cfg["sox_intraday_max_age_min"])
    change_5m = _safe_float(metric.get("change_5m"))
    change_15m = _safe_float(metric.get("change_15m"))

    if (
        fresh
        and age is not None
        and age <= max_age
        and change_5m is not None
        and change_15m is not None
    ):
        details.update({
            "source": "SOX_INTRADAY_5_15M",
            "age_minutes": age,
            "change_5m_pct": change_5m,
            "change_15m_pct": change_15m,
        })
        min_5m = float(cfg["sox_intraday_min_5m_pct"])
        min_15m = float(cfg["sox_intraday_min_15m_pct"])
        if change_5m >= min_5m and change_15m >= min_15m:
            return "BULLISH", "최신 PHLX SOX 5분·15분 동반 상승", details
        if change_5m <= -min_5m and change_15m <= -min_15m:
            return "BEARISH", "최신 PHLX SOX 5분·15분 동반 하락", details
        return "NEUTRAL", "최신 PHLX SOX 5분·15분 방향 불일치 또는 강도 부족", details

    # USA DAY (KST daytime) commonly runs while the U.S. cash index is closed.
    # In that case, use the latest official SOX daily close as a directional bias,
    # and let the live SOXL day-market bars determine the actual entry timing.
    daily_fresh = bool(metric.get("daily_fresh", False))
    daily_change = _safe_float(metric.get("daily_change_pct"))
    daily_age_hours = _safe_float(metric.get("daily_age_hours"))
    daily_direction = _safe_float(metric.get("daily_raw_direction"))
    if (
        daily_fresh
        and daily_change is not None
        and daily_age_hours is not None
        and daily_age_hours <= 96.0
        and daily_direction in (-1.0, 0.0, 1.0)
    ):
        details.update({
            "source": "SOX_LAST_OFFICIAL_DAILY_CLOSE",
            "daily_change_pct": daily_change,
            "daily_age_hours": daily_age_hours,
            "daily_trade_date": str(metric.get("daily_trade_date") or ""),
        })
        threshold = float(cfg["sox_daily_min_change_pct"])
        if daily_direction > 0 and daily_change >= threshold:
            return "BULLISH", "최신 공식 PHLX SOX 일간 상승 방향", details
        if daily_direction < 0 and daily_change <= -threshold:
            return "BEARISH", "최신 공식 PHLX SOX 일간 하락 방향", details
        return "NEUTRAL", "최신 공식 PHLX SOX 일간 방향 중립", details

    return "NEUTRAL", "PHLX SOX 최신 방향 데이터 부족/지연", details


def evaluate_usa_sox_trend_pullback(
    source_df: pd.DataFrame,
    sox_metric: Mapping[str, Any],
    bos_status: Any,
    bos_direction: Any,
    *,
    now: Optional[datetime] = None,
    config: Optional[Mapping[str, Any]] = None,
    last_event_key: str = "",
) -> dict:
    """Evaluate one completed USA DAY pullback-and-break setup.

    Entry requirements:
      1. PHLX SOX directional bias is clear (fresh intraday 5/15m, or latest
         official daily close while the cash index is closed).
      2. Completed SOXL 15m EMA20/EMA50 stack and EMA20 slope agree.
      3. A completed 5m candle has pulled back to EMA20 or session VWAP and held.
      4. The next completed 5m candle closes through the pullback bar extreme.
      5. Trigger 5m relative volume reaches the configured minimum.
      6. The existing completed 5m BOS is confirmed in the same direction.
    """
    cfg = dict(DEFAULT_CONFIG)
    if isinstance(config, Mapping):
        for key, value in config.items():
            if key in cfg:
                try:
                    cfg[key] = float(value) if key != "ema15_min_bars" and key != "ema15_short" and key != "ema15_long" and key != "ema5_period" and key != "ema5_min_bars" and key != "rvol_lookback" else int(value)
                except (TypeError, ValueError):
                    pass

    result = {
        "status": "WAIT",
        "direction": "NEUTRAL",
        "event": None,
        "source": "SOX_TREND_PULLBACK",
        "reason": "SOX 추세·눌림목 조건 대기",
        "sox_direction": "NEUTRAL",
        "sox_source": "",
        "bos_status": str(bos_status or "WAIT").upper().strip(),
        "bos_direction": str(bos_direction or "NEUTRAL").upper().strip(),
    }
    if source_df is None or getattr(source_df, "empty", True):
        result["reason"] = "SOXL 분봉 데이터 없음"
        return result

    now_value = now or datetime.now(KST)
    try:
        minutes = _prepare_minutes(source_df, now_value)
        if minutes.empty:
            result["reason"] = "완료 1분봉 부족"
            return result

        # This strategy is exclusively for the KST USA DAY session.
        day_minutes = minutes[minutes["session"].eq("DAY")].copy()
        if day_minutes.empty:
            result["reason"] = "USA DAY 세션 완료봉 없음"
            return result
        now_ts = pd.Timestamp(now_value)
        if now_ts.tzinfo is not None:
            now_ts = now_ts.tz_convert(KST).tz_localize(None)
        latest_bar_age_min = (
            now_ts.floor("min") - pd.Timestamp(day_minutes["_ts"].iloc[-1])
        ).total_seconds() / 60.0
        if latest_bar_age_min > float(cfg["max_last_bar_age_min"]):
            result["reason"] = (
                f"SOXL 최신 완료 1분봉 지연({latest_bar_age_min:.1f}분) "
                f"| 허용={float(cfg['max_last_bar_age_min']):.1f}분"
            )
            return result
        current_session_date = str(day_minutes.iloc[-1]["session_date"] or "")
        day_minutes = day_minutes[
            day_minutes["session_date"].astype(str).eq(current_session_date)
        ].copy()
        if day_minutes.empty:
            result["reason"] = "현재 USA DAY 거래일 데이터 없음"
            return result

        sox_direction, sox_reason, sox_details = _sox_direction(sox_metric or {}, cfg)
        result.update({
            "sox_direction": sox_direction,
            "sox_source": sox_details.get("source", ""),
            "sox_details": sox_details,
        })
        if sox_direction not in ("BULLISH", "BEARISH"):
            result["reason"] = sox_reason
            return result

        bos_dir = str(bos_direction or "").upper().strip()
        bos_state = str(bos_status or "WAIT").upper().strip()
        if bos_state not in ("CONFIRMED", "ACTIVE") or bos_dir != sox_direction:
            result["reason"] = (
                f"SOX={sox_direction}, 5분 BOS={bos_dir}/{bos_state} — 같은 방향 BOS 확정 대기"
            )
            return result

        # Use all retained completed-session history for the 15m EMA stack.
        bars15 = _aggregate_completed_bars(minutes, 15)
        short_n = int(cfg["ema15_short"])
        long_n = int(cfg["ema15_long"])
        min_bars = max(int(cfg["ema15_min_bars"]), long_n + 3)
        if len(bars15) < min_bars:
            result["reason"] = f"15분봉 EMA 워밍업 부족({len(bars15)}/{min_bars})"
            return result
        latest_15m = bars15.iloc[-1]
        if (
            str(latest_15m.get("session") or "").upper().strip() != "DAY"
            or str(latest_15m.get("session_date") or "").strip() != current_session_date
        ):
            result["reason"] = "현재 USA DAY 세션의 완료 15분봉 대기"
            return result
        bars15["ema_short"] = bars15["close"].ewm(
            span=short_n, adjust=False, min_periods=long_n
        ).mean()
        bars15["ema_long"] = bars15["close"].ewm(
            span=long_n, adjust=False, min_periods=long_n
        ).mean()
        ema15_now = _safe_float(bars15["ema_short"].iloc[-1])
        ema15_prev = _safe_float(bars15["ema_short"].iloc[-4])
        ema15_long_now = _safe_float(bars15["ema_long"].iloc[-1])
        close15 = _safe_float(bars15["close"].iloc[-1])
        if None in (ema15_now, ema15_prev, ema15_long_now, close15) or ema15_prev <= 0:
            result["reason"] = "15분 EMA 계산 불가"
            return result
        ema15_slope_pct = (ema15_now / ema15_prev - 1.0) * 100.0
        min_slope = float(cfg["ema15_min_slope_pct"])
        if sox_direction == "BULLISH":
            trend15_ok = close15 > ema15_now > ema15_long_now and ema15_slope_pct >= min_slope
        else:
            trend15_ok = close15 < ema15_now < ema15_long_now and ema15_slope_pct <= -min_slope
        if not trend15_ok:
            result["reason"] = (
                f"15분 추세 불일치 | close={close15:.4f} EMA20={ema15_now:.4f} "
                f"EMA50={ema15_long_now:.4f} slope={ema15_slope_pct:+.3f}%"
            )
            return result

        bars5 = _aggregate_completed_bars(day_minutes, 5)
        ema5_n = int(cfg["ema5_period"])
        rvol_lookback = int(cfg["rvol_lookback"])
        min_5m_bars = max(int(cfg["ema5_min_bars"]), ema5_n + 2, rvol_lookback + 2)
        if len(bars5) < min_5m_bars:
            result["reason"] = f"USA DAY 완료 5분봉 부족({len(bars5)}/{min_5m_bars})"
            return result

        bars5["ema20"] = bars5["close"].ewm(
            span=ema5_n, adjust=False, min_periods=ema5_n
        ).mean()
        typical = (bars5["high"] + bars5["low"] + bars5["close"]) / 3.0
        cumulative_volume = bars5["volume"].cumsum()
        cumulative_value = (typical * bars5["volume"]).cumsum()
        bars5["vwap"] = cumulative_value / cumulative_volume.where(cumulative_volume > 0)

        previous = bars5.iloc[-2]
        trigger = bars5.iloc[-1]
        prev_ema = _safe_float(previous["ema20"])
        trigger_ema = _safe_float(trigger["ema20"])
        prev_vwap = _safe_float(previous["vwap"])
        trigger_vwap = _safe_float(trigger["vwap"])
        prev_close = _safe_float(previous["close"])
        prev_high = _safe_float(previous["high"])
        prev_low = _safe_float(previous["low"])
        trigger_close = _safe_float(trigger["close"])
        trigger_volume = _safe_float(trigger["volume"])
        prior_volumes = pd.to_numeric(
            bars5["volume"].iloc[-(rvol_lookback + 2):-2], errors="coerce"
        ).dropna()
        avg_volume = _safe_float(prior_volumes.mean()) if len(prior_volumes) else None

        if None in (
            prev_ema, trigger_ema, prev_vwap, trigger_vwap, prev_close,
            prev_high, prev_low, trigger_close, trigger_volume, avg_volume,
        ) or min(prev_vwap, trigger_vwap, avg_volume) <= 0:
            result["reason"] = "5분 EMA/VWAP/거래량 데이터 부족"
            return result
        rvol = trigger_volume / avg_volume if avg_volume > 0 else 0.0
        tolerance = float(cfg["pullback_tolerance_pct"]) / 100.0
        break_buffer = float(cfg["break_buffer_pct"]) / 100.0

        if sox_direction == "BULLISH":
            pullback_ema = (
                float(previous["low"]) <= prev_ema * (1.0 + tolerance)
                and prev_close >= prev_ema * (1.0 - tolerance)
            )
            pullback_vwap = (
                float(previous["low"]) <= prev_vwap * (1.0 + tolerance)
                and prev_close >= prev_vwap * (1.0 - tolerance)
            )
            pullback_ok = pullback_ema or pullback_vwap
            breakout_ok = (
                trigger_close > prev_high * (1.0 + break_buffer)
                and trigger_close > trigger_ema
                and trigger_close > trigger_vwap
            )
        else:
            pullback_ema = (
                float(previous["high"]) >= prev_ema * (1.0 - tolerance)
                and prev_close <= prev_ema * (1.0 + tolerance)
            )
            pullback_vwap = (
                float(previous["high"]) >= prev_vwap * (1.0 - tolerance)
                and prev_close <= prev_vwap * (1.0 + tolerance)
            )
            pullback_ok = pullback_ema or pullback_vwap
            breakout_ok = (
                trigger_close < prev_low * (1.0 - break_buffer)
                and trigger_close < trigger_ema
                and trigger_close < trigger_vwap
            )

        rvol_ok = rvol >= float(cfg["rvol_min"])
        bar_key = pd.Timestamp(trigger["_bucket"]).strftime("%Y%m%d%H%M")
        result.update({
            "bar_key": bar_key,
            "session_date": current_session_date,
            "price": trigger_close,
            "ema20_15m": ema15_now,
            "ema50_15m": ema15_long_now,
            "ema20_5m": trigger_ema,
            "vwap": trigger_vwap,
            "rvol": rvol,
            "pullback_ok": bool(pullback_ok),
            "breakout_ok": bool(breakout_ok),
            "volume_ok": bool(rvol_ok),
            "ema15_slope_pct": ema15_slope_pct,
            "reason": (
                f"SOX={sox_direction}({sox_details.get('source', 'N/A')}) "
                f"| 15m EMA20/50={ema15_now:.4f}/{ema15_long_now:.4f} "
                f"slope={ema15_slope_pct:+.3f}% "
                f"| 5m pullback={'OK' if pullback_ok else 'WAIT'} "
                f"breakout={'OK' if breakout_ok else 'WAIT'} "
                f"RVOL={rvol:.2f}({'OK' if rvol_ok else 'WAIT'}) "
                f"| BOS={bos_dir}/{bos_state}"
            ),
        })

        if not pullback_ok or not breakout_ok or not rvol_ok:
            return result

        if sox_direction not in ("BULLISH", "BEARISH") or bos_dir != sox_direction:
            result["reason"] = "SOX/BOS 방향 불일치 — 진입 보류"
            return result

        event_key = f"USA_DAY_SOX_TREND_PULLBACK|{current_session_date}|{bar_key}|{sox_direction}"
        if event_key == str(last_event_key or ""):
            result["reason"] = f"동일 완료 5분봉 중복 신호 방지 | {result['reason']}"
            return result

        # _bucket is KST-naive by construction after minute preparation.
        # Localize/convert to KST before deriving the event timestamp.
        bucket_ts_kst = pd.Timestamp(trigger["_bucket"])
        if bucket_ts_kst.tzinfo is None:
            bucket_ts_kst = bucket_ts_kst.tz_localize(KST)
        else:
            bucket_ts_kst = bucket_ts_kst.tz_convert(KST)
        close_ts_kst = bucket_ts_kst + pd.Timedelta(minutes=5)
        close_ms = int(close_ts_kst.timestamp() * 1000)
        event = {
            "market": "USA",
            "symbol": "SOXL",
            "signal": "BUY" if sox_direction == "BULLISH" else "SELL",
            "direction": sox_direction,
            "interval": "5",
            "price": trigger_close,
            "bar_close_time_ms": close_ms,
            "event_key": event_key,
            "source": "SOX_TREND_PULLBACK",
            "bar_key": bar_key,
            "session_date": current_session_date,
            "sox_source": sox_details.get("source", ""),
            "sox_change_5m_pct": sox_details.get("change_5m_pct"),
            "sox_change_15m_pct": sox_details.get("change_15m_pct"),
            "sox_daily_change_pct": sox_details.get("daily_change_pct"),
            "ema20_15m": ema15_now,
            "ema50_15m": ema15_long_now,
            "ema20_5m": trigger_ema,
            "vwap": trigger_vwap,
            "rvol": rvol,
            "reason": result["reason"],
        }
        result.update({
            "status": "SIGNAL",
            "direction": sox_direction,
            "event": event,
            "event_key": event_key,
            "reason": result["reason"],
        })
        return result

    except Exception as exc:
        result["reason"] = f"SOX 추세·눌림목 계산 오류: {type(exc).__name__}: {exc}"
        return result
