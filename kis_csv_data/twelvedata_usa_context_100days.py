#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
TWELVE DATA USA 1분봉 100거래일 수집기
- 매매 대상: SOXL, SOXS
- 시장 컨텍스트: NQ, SOXX, NVDA, MU
- 정규장: 09:30~16:00 America/New_York
- 저장: DATA_DIR/USA_<SYMBOL>_YYYYMMDD.csv
- 기존 CSV가 있으면 날짜별 병합/중복 제거
- 각 종목별 최근 TARGET_DAYS 거래일 확보
- 1분봉 수집 후 백테스트에서 5분봉으로 리샘플링

주의:
1) NQ 심볼은 Twelve Data 계정에서 실제 지원되는 심볼을 확인해야 합니다.
   기본값은 NQ=E-mini Nasdaq-100 선물 후보인 "NQ"입니다.
   계정에서 "NQ1!" 또는 다른 심볼을 사용한다면 config.json에서 수정하세요.
2) Twelve Data의 1분봉 historical 접근/크레딧은 요금제에 따라 달라질 수 있습니다.
3) 정규장 데이터만 저장합니다. prepost=false.
"""

import os
import sys
import json
import time
import math
import argparse
from pathlib import Path
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

import requests
import pandas as pd


BASE_URL = "https://api.twelvedata.com/time_series"
NY_TZ = ZoneInfo("America/New_York")

DEFAULT_CONFIG = {
    "api_key": "",
    "data_dir": "/Users/wirex/src/trading/kis_csv_data",

    # 매매 대상
    "trade_tickers": ["SOXL", "SOXS"],

    # 시장 컨텍스트
    # NQ는 계정에서 지원되는 실제 Twelve Data 심볼로 수정 가능
    "context_tickers": {
        "NQ": "NQ",
        "SOXX": "SOXX",
        "NVDA": "NVDA",
        "MU": "MU"
    },

    "target_days": 100,
    "interval": "1min",
    "session_start": "09:30",
    "session_end": "16:00",
    "timezone": "America/New_York",

    # Twelve Data 요청
    "outputsize": 5000,
    "request_pause_sec": 1.2,
    "retry_count": 4,
    "retry_backoff_sec": 3.0,

    # 너무 많은 호출을 방지하기 위해 한 번에 약 10거래일씩 요청
    "window_calendar_days": 14
}


def log(msg):
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def load_config(path):
    path = Path(path)

    if path.exists():
        with path.open("r", encoding="utf-8") as f:
            user_cfg = json.load(f)
    else:
        user_cfg = {}

    cfg = dict(DEFAULT_CONFIG)
    cfg.update(user_cfg)

    # 기존 config.json에서 TWELVE_DATA_API_KEY를 사용한다면 자동 지원
    if not cfg.get("api_key"):
        cfg["api_key"] = (
            os.getenv("TWELVE_DATA_API_KEY")
            or os.getenv("TWELVEDATA_API_KEY")
            or user_cfg.get("TWELVE_DATA_API_KEY", "")
            or user_cfg.get("TWELVEDATA_API_KEY", "")
        )

    return cfg


def parse_hm(hm):
    h, m = map(int, hm.split(":"))
    return h, m


def session_filter(df, start_hm="09:30", end_hm="16:00"):
    if df.empty:
        return df

    start_h, start_m = parse_hm(start_hm)
    end_h, end_m = parse_hm(end_hm)

    mins = df["datetime"].dt.hour * 60 + df["datetime"].dt.minute
    start = start_h * 60 + start_m
    end = end_h * 60 + end_m

    return df[(mins >= start) & (mins < end)].copy()


def normalize_values(values, symbol, cfg):
    if not values:
        return pd.DataFrame()

    rows = []
    for x in values:
        try:
            rows.append({
                "datetime": x["datetime"],
                "ticker": symbol,
                "open": float(x["open"]),
                "high": float(x["high"]),
                "low": float(x["low"]),
                "close": float(x["close"]),
                "volume": float(x.get("volume", 0) or 0),
            })
        except (KeyError, TypeError, ValueError):
            continue

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)

    df["datetime"] = pd.to_datetime(
        df["datetime"],
        errors="coerce"
    )

    df = df.dropna(subset=["datetime"])
    df = session_filter(
        df,
        cfg["session_start"],
        cfg["session_end"]
    )

    # 정규장 1분봉만 남김
    df = df.sort_values("datetime")
    df = df.drop_duplicates(
        subset=["datetime", "ticker"],
        keep="last"
    )

    return df


def request_time_series(symbol, start_date, end_date, cfg):
    params = {
        "symbol": symbol,
        "interval": cfg["interval"],
        "start_date": start_date,
        "end_date": end_date,
        "outputsize": cfg["outputsize"],
        "order": "asc",
        "timezone": cfg["timezone"],
        "prepost": "false",
        "format": "JSON",
        "apikey": cfg["api_key"],
    }

    last_error = None

    for attempt in range(1, cfg["retry_count"] + 1):
        try:
            r = requests.get(
                BASE_URL,
                params=params,
                timeout=30
            )

            if r.status_code != 200:
                last_error = f"HTTP {r.status_code}: {r.text[:300]}"
                raise RuntimeError(last_error)

            data = r.json()

            if data.get("status") == "error":
                message = data.get("message", "unknown error")
                code = data.get("code", "")
                last_error = f"{code} {message}".strip()

                # 심볼 오류 등 재시도 의미가 없는 경우
                if code in (401, 403, 400):
                    raise RuntimeError(last_error)

                raise RuntimeError(last_error)

            values = data.get("values", [])

            return normalize_values(
                values,
                symbol,
                cfg
            )

        except Exception as e:
            last_error = str(e)

            if attempt >= cfg["retry_count"]:
                break

            wait = cfg["retry_backoff_sec"] * attempt
            log(
                f"⚠️ [{symbol}] 요청 실패 "
                f"{attempt}/{cfg['retry_count']} | {last_error} "
                f"| {wait:.1f}s 후 재시도"
            )
            time.sleep(wait)

    raise RuntimeError(
        f"{symbol} {start_date}~{end_date} 실패: {last_error}"
    )


def existing_dates(data_dir, symbol):
    dates = set()

    for p in Path(data_dir).glob(f"USA_{symbol}_*.csv"):
        stem = p.stem
        suffix = stem.replace(f"USA_{symbol}_", "")

        if len(suffix) == 8 and suffix.isdigit():
            dates.add(suffix)

    return dates


def save_daily_files(df, data_dir, symbol):
    if df.empty:
        return 0

    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    saved = 0

    for d, day_df in df.groupby(df["datetime"].dt.strftime("%Y%m%d")):
        out = data_dir / f"USA_{symbol}_{d}.csv"

        day_df = (
            day_df[
                [
                    "datetime",
                    "ticker",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume"
                ]
            ]
            .sort_values("datetime")
            .drop_duplicates(
                subset=["datetime", "ticker"],
                keep="last"
            )
        )

        # 기존 파일이 있으면 병합
        if out.exists():
            try:
                old = pd.read_csv(out)
                old["datetime"] = pd.to_datetime(
                    old["datetime"],
                    errors="coerce"
                )
                old = old.dropna(subset=["datetime"])

                day_df = pd.concat(
                    [old, day_df],
                    ignore_index=True
                )

                day_df = (
                    day_df
                    .sort_values("datetime")
                    .drop_duplicates(
                        subset=["datetime", "ticker"],
                        keep="last"
                    )
                )
            except Exception as e:
                log(f"⚠️ [{symbol}] 기존 파일 읽기 실패: {out} | {e}")

        day_df.to_csv(
            out,
            index=False,
            encoding="utf-8-sig"
        )

        saved += 1
        log(
            f"💾 저장 {out.name} | rows={len(day_df)}"
        )

    return saved


def discover_recent_trading_dates(
    data_dir,
    symbol,
    target_days
):
    """
    기존 파일 날짜 + 평일 후보를 이용합니다.
    실제 거래일 여부는 Twelve Data 응답으로 확인합니다.
    """

    existing = existing_dates(
        data_dir,
        symbol
    )

    if len(existing) >= target_days:
        return sorted(existing)[-target_days:]

    return sorted(existing)


def collect_symbol(symbol, cfg):
    data_dir = Path(cfg["data_dir"])
    data_dir.mkdir(parents=True, exist_ok=True)

    target_days = int(cfg["target_days"])
    window_days = int(cfg["window_calendar_days"])

    existing = existing_dates(
        data_dir,
        symbol
    )

    log(
        f"🚀 [TDAYS] {symbol} 목표={target_days}거래일 "
        f"| 기존 CSV 날짜={len(existing)}"
    )

    # 오늘 포함 최근부터 과거 방향으로 수집.
    # 충분한 거래일을 확보하면 중단.
    today = datetime.now(NY_TZ).date()

    # 이미 100일 이상이면 가장 최근 날짜까지 갱신하는 것이 아니라
    # 최신 구간만 별도로 받아 기존 데이터와 병합.
    # 기본 동작은 최근 120 calendar days부터 시작.
    cursor_end = today
    collected_dates = set(existing)

    # 최근 구간부터 시작해서 과거로 내려감.
    window_no = 0
    max_windows = 40

    while len(collected_dates) < target_days and window_no < max_windows:
        window_no += 1

        cursor_start = cursor_end - timedelta(
            days=window_days - 1
        )

        start_s = cursor_start.strftime("%Y-%m-%d")
        end_s = cursor_end.strftime("%Y-%m-%d")

        log(
            f"📥 [TDAYS] {symbol} "
            f"window={window_no} "
            f"{start_s} ~ {end_s}"
        )

        try:
            df = request_time_series(
                symbol,
                start_s,
                end_s,
                cfg
            )
        except Exception as e:
            log(f"❌ [{symbol}] {e}")
            break

        if df.empty:
            log(
                f"⚠️ [TDAYS] {symbol} "
                f"{start_s}~{end_s} 데이터 없음"
            )
        else:
            dates = set(
                df["datetime"]
                .dt.strftime("%Y%m%d")
                .unique()
            )

            new_dates = dates - collected_dates
            collected_dates.update(dates)

            log(
                f"📊 [TDAYS] {symbol} "
                f"수신 rows={len(df)} "
                f"| 이번구간 거래일={len(dates)} "
                f"| 신규={len(new_dates)} "
                f"| 누적={len(collected_dates)}/{target_days} "
                f"| {min(dates)}~{max(dates)}"
            )

            save_daily_files(
                df,
                data_dir,
                symbol
            )

        # 다음 과거 구간
        cursor_end = cursor_start - timedelta(days=1)

        time.sleep(
            float(cfg["request_pause_sec"])
        )

    # 마지막으로 파일에서 실제 날짜를 다시 계산
    final_dates = existing_dates(
        data_dir,
        symbol
    )

    log(
        f"🏁 [TDAYS] {symbol} 완료 "
        f"| 거래일={min(len(final_dates), target_days)}/{target_days}"
        f"| 전체 CSV 날짜={len(final_dates)}"
    )

    return final_dates


def verify_symbols(cfg):
    """
    각 심볼을 아주 작은 요청으로 검사합니다.
    특히 NQ 심볼이 계정에서 실제 지원되는지 먼저 확인합니다.
    """
    symbols = list(cfg["trade_tickers"])
    symbols += list(cfg["context_tickers"].values())

    # 중복 제거
    symbols = list(dict.fromkeys(symbols))

    log("🔎 Twelve Data 심볼 확인 시작")

    end = datetime.now(NY_TZ).date()
    start = end - timedelta(days=3)

    for symbol in symbols:
        try:
            df = request_time_series(
                symbol,
                start.strftime("%Y-%m-%d"),
                end.strftime("%Y-%m-%d"),
                cfg
            )

            if df.empty:
                log(
                    f"⚠️ SYMBOL={symbol} "
                    f"| 지원 여부/기간을 확인하세요"
                )
            else:
                log(
                    f"✅ SYMBOL={symbol} "
                    f"| rows={len(df)} "
                    f"| {df['datetime'].min()} ~ "
                    f"{df['datetime'].max()}"
                )

        except Exception as e:
            log(
                f"❌ SYMBOL={symbol} "
                f"| 사용 불가 또는 요청 오류: {e}"
            )

        time.sleep(
            float(cfg["request_pause_sec"])
        )


def main():
    parser = argparse.ArgumentParser(
        description="Twelve Data USA 1분봉 100거래일 collector"
    )

    parser.add_argument(
        "--config",
        default="/Users/wirex/src/trading/config.json"
    )

    parser.add_argument(
        "--verify",
        action="store_true",
        help="심볼 지원 여부만 확인"
    )

    parser.add_argument(
        "--context-only",
        action="store_true",
        help="NQ/SOXX/NVDA/MU만 수집"
    )

    parser.add_argument(
        "--trade-only",
        action="store_true",
        help="SOXL/SOXS만 수집"
    )

    args = parser.parse_args()

    cfg = load_config(args.config)

    if not cfg["api_key"]:
        print(
            "❌ Twelve Data API KEY가 없습니다.\n"
            "config.json의 api_key 또는 "
            "TWELVE_DATA_API_KEY 환경변수를 설정하세요."
        )
        sys.exit(1)

    log("=" * 72)
    log("📥 TWELVE DATA USA 1분봉 100거래일 COLLECTOR")
    log(f"CONFIG={args.config}")
    log(f"DATA_DIR={cfg['data_dir']}")
    log(
        "TRADE_TICKERS="
        + ",".join(cfg["trade_tickers"])
    )
    log(
        "CONTEXT_TICKERS="
        + ",".join(
            f"{k}={v}"
            for k, v in cfg["context_tickers"].items()
        )
    )
    log(
        f"TARGET_DAYS={cfg['target_days']}"
    )
    log(
        f"SESSION="
        f"{cfg['session_start']}~{cfg['session_end']} "
        f"{cfg['timezone']}"
    )
    log("=" * 72)

    if args.verify:
        verify_symbols(cfg)
        return

    if args.context_only:
        symbols = list(cfg["context_tickers"].values())
    elif args.trade_only:
        symbols = list(cfg["trade_tickers"])
    else:
        symbols = (
            list(cfg["trade_tickers"])
            + list(cfg["context_tickers"].values())
        )

    # 중복 제거
    symbols = list(dict.fromkeys(symbols))

    all_results = {}

    for symbol in symbols:
        try:
            all_results[symbol] = collect_symbol(
                symbol,
                cfg
            )
        except KeyboardInterrupt:
            log("🛑 사용자 중단")
            raise
        except Exception as e:
            log(
                f"❌ [{symbol}] 수집 중 치명적 오류: {e}"
            )

    log("=" * 72)
    log("📋 수집 결과")
    for symbol, dates in all_results.items():
        log(
            f"  {symbol:<8} "
            f"{min(len(dates), cfg['target_days'])}"
            f"/{cfg['target_days']} 거래일 "
            f"| CSV={len(dates)}"
        )

    log("🏁 전체 수집 완료")


if __name__ == "__main__":
    main()
