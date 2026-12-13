#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AFTER-HOURS -> KIS DAY MARKET backtest data collector and evaluator.

This is an isolated research utility. It does not change or call the live
Snowball trading engine.

Strategy:
  * Measure the SOXL after-hours move from the US regular-session close
    (16:00 America/New_York) to the after-hours close (20:00 America/New_York).
  * Positive move => buy SOXL in the following KIS US Day Market session.
  * Negative move => buy SOXS in the following KIS US Day Market session.
  * Enter at the first available Day Market 1-minute bar open and exit at
    the last available Day Market 1-minute bar close.
  * Skip signals whose absolute after-hours move is below --threshold-pct.
  * Report gross and cost-adjusted return metrics.

Data requirements:
  * Alpaca historical stock bars: regular + extended session bars for SOXL
    and SOXS; query SIP feed (or IEX if SIP is unavailable).
  * Alpaca BOATS feed for after-hours is not assumed available for SOXL/SOXS.
    The script first requests SIP extended-hours bars and validates that the
    16:00-20:00 NY window is actually populated.
  * KIS Day Market: Historical 1-minute DAY bars must be supplied as CSV.
    The script does not fabricate historic KIS DAY prices. CSV schema:
      datetime,ticker,open,high,low,close,volume
    datetime must be KST (e.g. 2026-10-30 10:00:00); ticker SOXL or SOXS.
    A CSV can contain multiple dates and both symbols.

Run from the repository root:
  python3 -m pip install -r scripts/backtests/requirements.txt
  python3 scripts/backtests/daymarket_afterhours_backtest.py --verify-data
  python3 scripts/backtests/daymarket_afterhours_backtest.py --collect-afterhours --days 100
  python3 scripts/backtests/daymarket_afterhours_backtest.py --daymarket-csv kis_csv_data/DAYMARKET_1MIN.csv --days 100

Credentials:
  ALPACA_API_KEY and ALPACA_API_SECRET in environment, or config.json
  keys ALPACA_API_KEY / ALPACA_API_SECRET.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

PROJECT_DIR = Path(__file__).resolve().parents[2]

import pandas as pd
import requests

NY = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")
ALPACA_URL = "https://data.alpaca.markets/v2/stocks"

DEFAULTS = {
    "data_dir": "kis_csv_data/afterhours_daymarket",
    "daymarket_csv": "kis_csv_data/DAYMARKET_1MIN.csv",
    "days": 100,
    "feed": "sip",
    "fallback_feed": "iex",
    "timeframe": "1Min",
    "adjustment": "raw",
    "request_limit": 10000,
    "pause_sec": 0.25,
    "retry_count": 4,
    "afterhours_start": "16:00",
    "afterhours_end": "20:00",
    "regular_close": "16:00",
    "threshold_pct": 0.0,
    "cost_bps": [0, 10, 20, 30],
    "daymarket_start_kst": "10:00",
    "daymarket_end_kst": "18:00",
}

def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)

def load_config(path: str | None) -> dict:
    cfg = dict(DEFAULTS)
    user = {}
    if path and Path(path).exists():
        with open(path, "r", encoding="utf-8") as f:
            user = json.load(f)
        cfg.update(user)
    cfg["api_key"] = (os.getenv("ALPACA_API_KEY") or user.get("ALPACA_API_KEY")
                      or user.get("alpaca_api_key") or "").strip()
    cfg["api_secret"] = (os.getenv("ALPACA_API_SECRET") or user.get("ALPACA_API_SECRET")
                         or user.get("alpaca_api_secret") or "").strip()
    return cfg

def hm_minutes(value: str) -> int:
    h, m = map(int, value.split(":"))
    return h * 60 + m

def auth_headers(cfg: dict) -> dict:
    if not cfg["api_key"] or not cfg["api_secret"]:
        raise RuntimeError("Alpaca API 키가 없습니다. 환경변수 또는 config.json을 확인하세요.")
    return {"APCA-API-KEY-ID": cfg["api_key"], "APCA-API-SECRET-KEY": cfg["api_secret"]}

def fetch_bars(symbol: str, start: datetime, end: datetime, cfg: dict, feed: str) -> pd.DataFrame:
    params = {
        "timeframe": cfg["timeframe"],
        "start": start.astimezone(ZoneInfo("UTC")).isoformat().replace("+00:00", "Z"),
        "end": end.astimezone(ZoneInfo("UTC")).isoformat().replace("+00:00", "Z"),
        "limit": int(cfg["request_limit"]),
        "adjustment": cfg["adjustment"],
        "feed": feed,
        "sort": "asc",
    }
    rows, page_token = [], None
    while True:
        if page_token:
            params["page_token"] = page_token
        else:
            params.pop("page_token", None)
        last_error = None
        for attempt in range(1, int(cfg["retry_count"]) + 1):
            try:
                r = requests.get(f"{ALPACA_URL}/{symbol}/bars", params=params,
                                 headers=auth_headers(cfg), timeout=45)
                if r.status_code == 429:
                    time.sleep(min(30, attempt * 3))
                    continue
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:250]}")
                payload = r.json()
                for b in payload.get("bars", []):
                    rows.append({"datetime": pd.to_datetime(b["t"], utc=True),
                                 "ticker": symbol, "open": float(b["o"]),
                                 "high": float(b["h"]), "low": float(b["l"]),
                                 "close": float(b["c"]), "volume": float(b.get("v", 0))})
                page_token = payload.get("next_page_token")
                last_error = None
                break
            except Exception as e:
                last_error = str(e)
                if attempt < int(cfg["retry_count"]):
                    time.sleep(attempt * 2)
        if last_error:
            raise RuntimeError(last_error)
        if not page_token:
            break
        time.sleep(float(cfg["pause_sec"]))
    return pd.DataFrame(rows)


def collect_afterhours(cfg: dict, days: int) -> pd.DataFrame:
    # Alpaca's free plan can query historical SIP only when the request end
    # is at least 15 minutes old. Keep a 20-minute safety margin.
    end = datetime.now(NY).replace(second=0, microsecond=0) - timedelta(minutes=20)
    start = end - timedelta(days=int(days * 1.7) + 14)
    all_frames = []

    for symbol in ("SOXL", "SOXS"):
        try:
            frame = fetch_bars(symbol, start, end, cfg, "sip")
        except Exception as exc:
            raise RuntimeError(
                f"{symbol} SIP 과거 데이터 조회 실패: {exc}. "
                "종료시각을 20분 이전으로 설정했는데도 실패하면 Alpaca 구독/데이터 접근 권한을 확인하세요. "
                "IEX로 대체하면 애프터마켓 20:00 종가가 누락될 수 있어 백테스트를 중단합니다."
            ) from exc

        if frame.empty:
            raise RuntimeError(f"{symbol} SIP 데이터가 비어 있습니다.")

        frame["datetime_ny"] = frame["datetime"].dt.tz_convert(NY)
        mins = frame["datetime_ny"].dt.hour * 60 + frame["datetime_ny"].dt.minute
        # Retain the final regular-session minutes and the full 16:00-19:59
        # after-hours window. SIP is needed because IEX alone is too sparse.
        frame = frame[(mins >= 15 * 60 + 55) & (mins < 20 * 60)].copy()
        frame["feed"] = "sip"
        if frame.empty:
            raise RuntimeError(f"{symbol} SIP에서 15:55~20:00 데이터가 없습니다.")
        all_frames.append(frame)

        by_day = frame.groupby(frame["datetime_ny"].dt.date)["datetime_ny"].max()
        full_days = sum(ts.hour == 19 and ts.minute >= 55 for ts in by_day)
        log(
            f"✅ {symbol} feed=SIP rows={len(frame)} "
            f"| 20:00 마감 근접 일수={full_days}/{len(by_day)} "
            f"| {frame['datetime_ny'].min()} ~ {frame['datetime_ny'].max()}"
        )

    out = pd.concat(all_frames, ignore_index=True)
    out["datetime_ny"] = out["datetime"].dt.tz_convert(NY)
    path = Path(cfg["data_dir"])
    path.mkdir(parents=True, exist_ok=True)
    out.to_csv(path / "ALPACA_AFTERHOURS_1MIN.csv", index=False)

    # Do not silently carry an IEX-only data set into the backtest.
    soxl = out[out["ticker"] == "SOXL"].copy()
    last_by_day = soxl.groupby(soxl["datetime_ny"].dt.date)["datetime_ny"].max()
    completed = [ts for ts in last_by_day if ts.hour == 19 and ts.minute >= 55]
    min_completed = max(5, int(days * 0.7))
    if len(completed) < min_completed:
        raise RuntimeError(
            f"20:00까지 확인되는 SOXL 애프터마켓 일수가 부족합니다: "
            f"{len(completed)}일 (최소 {min_completed}일 필요). "
            "불완전한 IEX 대체자료로 수익률을 계산하지 않습니다."
        )
    return out


def collect_daymarket_boats(cfg: dict, days: int) -> pd.DataFrame:
    """Collect Blue Ocean (BOATS) overnight bars and isolate KIS Day Market hours.

    This is a historical proxy, not a full KIS smart-order-routing composite:
    KIS may route orders across multiple ATS venues.
    """
    end = datetime.now(NY).replace(second=0, microsecond=0) - timedelta(minutes=20)
    start = end - timedelta(days=int(days * 1.7) + 14)
    frames = []

    for symbol in ("SOXL", "SOXS"):
        try:
            frame = fetch_bars(symbol, start, end, cfg, "boats")
        except Exception as exc:
            raise RuntimeError(
                f"{symbol} BOATS 야간 과거 데이터 조회 실패: {exc}. "
                "Alpaca의 historical BOATS 권한과 심볼 지원 여부를 확인하세요."
            ) from exc

        if frame.empty:
            raise RuntimeError(
                f"{symbol} BOATS 데이터가 없습니다. 해당 종목의 야간거래 데이터 제공 여부를 확인하세요."
            )

        frame["datetime_ny"] = frame["datetime"].dt.tz_convert(NY)
        frame["datetime_kst"] = frame["datetime"].dt.tz_convert(KST)

        kst_minutes = frame["datetime_kst"].dt.hour * 60 + frame["datetime_kst"].dt.minute
        # KIS US Day Market: 10:00-17:00 KST during US daylight time,
        # 10:00-18:00 KST during US standard time.
        is_dst = frame["datetime_ny"].map(lambda x: bool(x.dst()))
        end_minutes = is_dst.map(lambda active: 17 * 60 if active else 18 * 60)
        keep = (kst_minutes >= 10 * 60) & (kst_minutes < end_minutes)
        frame = frame.loc[keep].copy()

        if frame.empty:
            raise RuntimeError(
                f"{symbol} BOATS에서 KIS Day Market 시간대(한국시간 10시 이후) 데이터가 없습니다."
            )

        frame["datetime"] = frame["datetime_kst"].dt.strftime("%Y-%m-%d %H:%M:%S%z")
        frame["data_source"] = "ALPACA_BOATS_BLUE_OCEAN_PROXY"
        frames.append(frame[["datetime", "ticker", "open", "high", "low", "close", "volume", "data_source"]])

        dates = sorted(frame["datetime_kst"].dt.date.unique())
        log(
            f"✅ {symbol} feed=BOATS rows={len(frame)} "
            f"| Day Market 날짜={len(dates)} "
            f"| {dates[0] if dates else '-'} ~ {dates[-1] if dates else '-'}"
        )

    out = pd.concat(frames, ignore_index=True)
    path = Path(cfg["data_dir"])
    path.mkdir(parents=True, exist_ok=True)
    out.to_csv(path / "ALPACA_BOATS_DAYMARKET_1MIN.csv", index=False)
    return out

def make_after_signal(bars: pd.DataFrame, threshold_pct: float) -> pd.DataFrame:
    if bars.empty:
        return pd.DataFrame()
    x = bars.copy()
    x["date_ny"] = x["datetime_ny"].dt.date
    rows = []
    for (symbol, d), g in x.groupby(["ticker", "date_ny"]):
        g = g.sort_values("datetime_ny")
        regular = g[g["datetime_ny"].dt.hour * 60 + g["datetime_ny"].dt.minute < 16 * 60]
        after = g[g["datetime_ny"].dt.hour * 60 + g["datetime_ny"].dt.minute >= 16 * 60]
        if regular.empty or after.empty:
            continue
        # Avoid treating incomplete after-hours as a completed 20:00 close.
        last_ny = after["datetime_ny"].iloc[-1]
        if last_ny.hour != 19 or last_ny.minute < 55:
            continue
        reg_close = float(regular.iloc[-1]["close"])
        ah_close = float(after.iloc[-1]["close"])
        if reg_close <= 0:
            continue
        move = (ah_close / reg_close - 1.0) * 100.0
        if abs(move) < threshold_pct:
            choice = "SKIP"
        else:
            choice = "SOXL" if move > 0 else "SOXS"
        rows.append({"date_ny": d.isoformat(), "after_symbol": symbol,
                     "regular_close": reg_close, "after_close": ah_close,
                     "after_move_pct": move, "signal": choice,
                     "after_last_ny": last_ny.isoformat()})
    sig = pd.DataFrame(rows)
    if sig.empty:
        return sig
    # Only SOXL AH move determines direction once per US trading date.
    sig = sig[sig["after_symbol"] == "SOXL"].copy()
    return sig.sort_values("date_ny").reset_index(drop=True)


def load_daymarket_csv(path: str, cfg: dict) -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(
            f"Day Market CSV 파일이 없습니다: {p}\n"
            "실제 KIS CSV가 없다면 --collect-afterhours로 BOATS 대용 데이터를 먼저 수집하세요."
        )
    df = pd.read_csv(p)
    required = {"datetime", "ticker", "open", "high", "low", "close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Day Market CSV 필수 열 누락: {sorted(missing)}")
    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")
    if df["datetime"].dt.tz is None:
        df["datetime"] = df["datetime"].dt.tz_localize(KST)
    else:
        df["datetime"] = df["datetime"].dt.tz_convert(KST)
    df = df.dropna(subset=["datetime"])
    df["ticker"] = df["ticker"].astype(str).str.upper()
    df = df[df["ticker"].isin(["SOXL", "SOXS"])].copy()

    ny_times = df["datetime"].dt.tz_convert(NY)
    is_dst = ny_times.map(lambda x: bool(x.dst()))
    start = hm_minutes(cfg["daymarket_start_kst"])
    end_minutes = is_dst.map(lambda active: 17 * 60 if active else 18 * 60)
    minutes = df["datetime"].dt.hour * 60 + df["datetime"].dt.minute
    df = df[(minutes >= start) & (minutes < end_minutes)].copy()
    df["date_kst"] = df["datetime"].dt.date
    return df.sort_values(["date_kst", "ticker", "datetime"])

def calc_metrics(values: list[float]) -> dict:
    if not values:
        return {"trades": 0, "win_rate_pct": None, "avg_return_pct": None,
                "compound_return_pct": None, "max_drawdown_pct": None}
    s = pd.Series(values, dtype=float)
    equity = (1 + s / 100).cumprod()
    dd = equity / equity.cummax() - 1
    return {"trades": len(values), "win_rate_pct": float((s > 0).mean() * 100),
            "avg_return_pct": float(s.mean()),
            "compound_return_pct": float((equity.iloc[-1] - 1) * 100),
            "max_drawdown_pct": float(dd.min() * 100)}


def run_backtest(ah: pd.DataFrame, day: pd.DataFrame, cfg: dict,
                 days: int, threshold_pct: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    signals = make_after_signal(ah, threshold_pct)
    if signals.empty or day.empty:
        return signals, pd.DataFrame()

    # Limit the test to the latest requested completed after-hours sessions.
    signals = signals.tail(int(days)).reset_index(drop=True)
    day["date_kst"] = pd.to_datetime(day["date_kst"]).dt.date
    day_dates = sorted(day["date_kst"].unique())
    rows = []

    for _, sig in signals.iterrows():
        ny_date = date.fromisoformat(sig["date_ny"])
        candidate_dates = [d for d in day_dates if d > ny_date]
        if not candidate_dates:
            continue
        kst_date = candidate_dates[0]
        if (kst_date - ny_date).days > 3:
            continue

        chosen = sig["signal"]
        if chosen == "SKIP":
            continue

        g = day[day["date_kst"] == kst_date]
        g = g[g["ticker"] == chosen].sort_values("datetime")
        if g.empty or len(g) < 30:
            continue

        # During US standard time, KIS Day Market opens at 10:00 KST,
        # exactly when the US 20:00 ET overnight session begins and the
        # 16:00-20:00 ET after-hours signal becomes final. Avoid look-ahead:
        # enter no earlier than the 10:01 KST bar in standard time.
        first_market_ts = g.iloc[0]["datetime"]
        ny_local = first_market_ts.tz_convert(NY)
        is_us_dst = bool(ny_local.dst())
        entry_minute = 10 * 60 if is_us_dst else 10 * 60 + 1
        day_minutes = g["datetime"].dt.hour * 60 + g["datetime"].dt.minute
        g = g.loc[day_minutes >= entry_minute].copy()
        if g.empty or len(g) < 30:
            continue

        first_ts = g.iloc[0]["datetime"]
        last_ts = g.iloc[-1]["datetime"]
        first_min = first_ts.hour * 60 + first_ts.minute
        last_min = last_ts.hour * 60 + last_ts.minute
        expected_end = 17 * 60 if is_us_dst else 18 * 60
        # Reject partial Day Market sessions so the exit is not accidentally early.
        if first_min > entry_minute + 5 or last_min < expected_end - 5:
            continue

        entry = float(g.iloc[0]["open"])
        exit_price = float(g.iloc[-1]["close"])
        if entry <= 0:
            continue
        gross = (exit_price / entry - 1.0) * 100.0
        rows.append({
            "after_ny_date": ny_date.isoformat(),
            "daymarket_kst_date": kst_date.isoformat(),
            "after_move_pct": float(sig["after_move_pct"]),
            "ticker": chosen,
            "entry_time_kst": first_ts.isoformat(),
            "exit_time_kst": last_ts.isoformat(),
            "entry_price": entry,
            "exit_price": exit_price,
            "gross_return_pct": gross,
        })

    trades = pd.DataFrame(rows)
    if trades.empty:
        return pd.DataFrame(), trades

    data_source = "KIS_DAYMARKET_CSV"
    if "data_source" in day.columns:
        sources = day["data_source"].dropna().astype(str).unique().tolist()
        if sources:
            data_source = ",".join(sources)

    trades["data_source"] = data_source
    cost_results = []
    for bps in cfg["cost_bps"]:
        net = trades["gross_return_pct"] - float(bps) / 100.0
        trades[f"net_return_{int(bps)}bps_pct"] = net
        metrics = calc_metrics(net.tolist())
        cost_results.append({
            "data_source": data_source,
            "round_trip_cost_bps": int(bps),
            "SOXL_trades": int((trades["ticker"] == "SOXL").sum()),
            "SOXS_trades": int((trades["ticker"] == "SOXS").sum()),
            **metrics,
        })

    summary = pd.DataFrame(cost_results)
    out = Path(cfg["data_dir"])
    out.mkdir(parents=True, exist_ok=True)
    trades.to_csv(out / "AFTERHOURS_TO_DAYMARKET_TRADES.csv", index=False)
    summary.to_csv(out / "AFTERHOURS_TO_DAYMARKET_SUMMARY.csv", index=False)
    return summary, trades


def main() -> int:
    parser = argparse.ArgumentParser(
        description="After-hours direction -> KIS US Day Market backtest"
    )
    parser.add_argument("--config", default=str(PROJECT_DIR / "config.json"))
    parser.add_argument("--days", type=int, default=None)
    parser.add_argument(
        "--collect-afterhours", action="store_true",
        help="Collect historical SIP after-hours plus BOATS Day Market proxy bars"
    )
    parser.add_argument("--daymarket-csv", default=None,
                        help="Optional actual KIS Day Market CSV; otherwise use collected BOATS proxy")
    parser.add_argument("--threshold-pct", type=float, default=None)
    parser.add_argument("--verify-data", action="store_true")
    args = parser.parse_args()

    cfg = load_config(args.config)
    days = int(args.days or cfg["days"])
    threshold = float(cfg["threshold_pct"] if args.threshold_pct is None else args.threshold_pct)
    cache_dir = Path(cfg["data_dir"])
    ah_cache = cache_dir / "ALPACA_AFTERHOURS_1MIN.csv"
    boats_cache = cache_dir / "ALPACA_BOATS_DAYMARKET_1MIN.csv"
    kis_csv = Path(args.daymarket_csv or cfg["daymarket_csv"])

    if args.verify_data:
        log(f"Alpaca key={'OK' if cfg['api_key'] else 'MISSING'} | secret={'OK' if cfg['api_secret'] else 'MISSING'}")
        log(f"Actual KIS Day Market CSV={'FOUND' if kis_csv.exists() else 'MISSING'} | {kis_csv}")
        log(f"Alpaca BOATS Day Market proxy={'FOUND' if boats_cache.exists() else 'MISSING'} | {boats_cache}")
        log(f"After-hours SIP cache={'FOUND' if ah_cache.exists() else 'MISSING'} | {ah_cache}")
        return 0

    if args.collect_afterhours:
        ah = collect_afterhours(cfg, days)
        if args.daymarket_csv:
            if not kis_csv.exists():
                raise FileNotFoundError(f"지정한 KIS Day Market CSV가 없습니다: {kis_csv}")
            day_path = kis_csv
        elif Path(cfg["daymarket_csv"]).exists():
            day_path = Path(cfg["daymarket_csv"])
        else:
            collect_daymarket_boats(cfg, days)
            day_path = boats_cache
            log("ℹ️ Day Market 가격은 Alpaca BOATS(Blue Ocean) 대용 자료로 계산합니다. KIS의 Bruce/Moon 체결은 포함되지 않습니다.")
        if day_path != boats_cache:
            log(f"✅ 실제 KIS CSV 사용: {day_path}")
    else:
        if not ah_cache.exists():
            raise FileNotFoundError(f"{ah_cache} 없음. --collect-afterhours로 먼저 수집하세요.")
        ah = pd.read_csv(ah_cache)
        ah["datetime"] = pd.to_datetime(ah["datetime"], utc=True)
        ah["datetime_ny"] = ah["datetime"].dt.tz_convert(NY)
        if args.daymarket_csv:
            day_path = Path(args.daymarket_csv)
        elif kis_csv.exists():
            day_path = kis_csv
        else:
            day_path = boats_cache
        if not day_path.exists():
            raise FileNotFoundError(
                f"Day Market CSV가 없습니다: {day_path}. "
                "--collect-afterhours로 SIP + BOATS 과거 데이터를 먼저 수집하세요."
            )

    day = load_daymarket_csv(str(day_path), cfg)
    summary, trades = run_backtest(ah, day, cfg, days, threshold)
    if summary.empty:
        log(
            "⚠️ 매칭 가능한 완전한 거래가 없습니다. "
            "SIP 20:00 마감 데이터와 BOATS/KIS Day Market 세션의 기간·시간대·커버리지를 확인하세요."
        )
        return 2

    log("===== AFTER-HOURS -> DAY MARKET BACKTEST =====")
    log(f"거래 수={len(trades)} | 거래일={trades['daymarket_kst_date'].min()}~{trades['daymarket_kst_date'].max()}")
    log(f"가격 데이터 파일={day_path}")
    print(summary.to_string(index=False))
    log(f"결과 저장: {cache_dir.resolve()}")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        log(f"❌ {exc}")
        raise SystemExit(1)
