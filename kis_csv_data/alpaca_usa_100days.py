#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Alpaca USA 1분봉 100거래일 Collector

목적
----
USA Supertrend + RSI2 백테스트용 공통 1분봉 데이터를 생성한다.

수집 종목
----------
TRADE:
    SOXL, SOXS

CONTEXT:
    SOXX, NVDA, MU

주의
----
- Alpaca Historical Stock Bars API는 주식/ETF 데이터용입니다.
- NQ 선물은 이 collector에서 수집하지 않습니다.
- NQ는 추후 별도 futures 데이터 소스로 붙입니다.
- API 응답은 pagination(next_page_token)을 반드시 따라갑니다.
- 저장 형식은 기존 KIS/TwelveData CSV와 최대한 동일하게 유지합니다.
- 미국 정규장 09:30~16:00 America/New_York만 저장합니다.

설정
----
config.json에 다음 중 하나로 키를 넣을 수 있습니다.

{
    "ALPACA_API_KEY": "...",
    "ALPACA_API_SECRET": "..."
}

또는 환경변수:
    ALPACA_API_KEY
    ALPACA_API_SECRET

실행
----
1. API/심볼 확인
    python3 alpaca_usa_100days.py --verify

2. 컨텍스트만 수집
    python3 alpaca_usa_100days.py --context-only

3. SOXL/SOXS만 수집
    python3 alpaca_usa_100days.py --trade-only

4. 전체 수집
    python3 alpaca_usa_100days.py
"""

import os
import sys
import json
import time
import argparse
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
import pandas as pd


BASE_URL = "https://data.alpaca.markets/v2/stocks/bars"
NY_TZ = ZoneInfo("America/New_York")

DEFAULT_CONFIG = {
    "data_dir": "/Users/wirex/src/trading/kis_csv_data",

    "trade_tickers": [
        "SOXL",
        "SOXS",
    ],

    "context_tickers": [
        "SOXX",
        "NVDA",
        "MU",
    ],

    "target_days": 100,

    # Alpaca supports 1Min, 5Min, etc.
    # 1Min is intentionally used here because the existing
    # backtest pipeline will create the 5-minute bars itself.
    "timeframe": "1Min",

    "session_start": "09:30",
    "session_end": "16:00",

    # SIP is preferred when the account/feed permits it.
    # If the subscription only permits IEX, change to "iex".
    "feed": "iex",

    "adjustment": "raw",

    # API limit is max 10000.
    "limit": 10000,

    "request_pause_sec": 0.25,
    "retry_count": 5,
    "retry_backoff_sec": 2.0,

    # We deliberately request manageable date windows.
    # 10 calendar days is ~7 trading days.
    "window_calendar_days": 10,
}


def log(msg):
    print(
        f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] "
        f"{msg}",
        flush=True,
    )


def load_config(path):
    path = Path(path)

    user_cfg = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as f:
            user_cfg = json.load(f)

    cfg = dict(DEFAULT_CONFIG)
    cfg.update(user_cfg)

    # 인증키는 환경변수를 최우선으로 사용합니다.
    # config.json에 예시값("...", "...")이 들어 있어도
    # 환경변수의 실제 키가 반드시 우선하도록 합니다.
    env_key = os.getenv("ALPACA_API_KEY", "").strip()
    env_secret = os.getenv("ALPACA_API_SECRET", "").strip()

    cfg_key = str(
        user_cfg.get("ALPACA_API_KEY")
        or user_cfg.get("alpaca_api_key")
        or ""
    ).strip()

    cfg_secret = str(
        user_cfg.get("ALPACA_API_SECRET")
        or user_cfg.get("alpaca_api_secret")
        or ""
    ).strip()

    if env_key:
        cfg["ALPACA_API_KEY"] = env_key
    elif cfg_key and cfg_key not in ("...", "YOUR_API_KEY"):
        cfg["ALPACA_API_KEY"] = cfg_key
    else:
        cfg["ALPACA_API_KEY"] = ""

    if env_secret:
        cfg["ALPACA_API_SECRET"] = env_secret
    elif cfg_secret and cfg_secret not in (
        "...",
        "YOUR_API_SECRET",
    ):
        cfg["ALPACA_API_SECRET"] = cfg_secret
    else:
        cfg["ALPACA_API_SECRET"] = ""

    return cfg


def auth_headers(cfg):
    return {
        "APCA-API-KEY-ID": cfg["ALPACA_API_KEY"],
        "APCA-API-SECRET-KEY": cfg["ALPACA_API_SECRET"],
    }


def parse_hm(hm):
    h, m = map(int, hm.split(":"))
    return h * 60 + m


def filter_regular_session(df, cfg):
    if df.empty:
        return df

    start_min = parse_hm(cfg["session_start"])
    end_min = parse_hm(cfg["session_end"])

    local = df["datetime"].dt.tz_convert(NY_TZ)

    mins = local.dt.hour * 60 + local.dt.minute

    mask = (
        (mins >= start_min)
        & (mins < end_min)
    )

    out = df.loc[mask].copy()

    # Store timezone-naive NY local timestamps to remain compatible
    # with the existing CSV/backtest pipeline.
    out["datetime"] = (
        out["datetime"]
        .dt.tz_convert(NY_TZ)
        .dt.tz_localize(None)
    )

    return out


def request_bars(
    symbols,
    start_date,
    end_date,
    cfg,
):
    params = {
        "symbols": ",".join(symbols),
        "timeframe": cfg["timeframe"],
        "start": start_date,
        "end": end_date,
        "limit": cfg["limit"],
        "adjustment": cfg["adjustment"],
        "feed": cfg["feed"],
        "sort": "asc",
    }

    headers = auth_headers(cfg)

    all_rows = []
    page_token = None

    while True:
        if page_token:
            params["page_token"] = page_token
        else:
            params.pop("page_token", None)

        last_error = None

        for attempt in range(
            1,
            int(cfg["retry_count"]) + 1,
        ):
            try:
                response = requests.get(
                    BASE_URL,
                    headers=headers,
                    params=params,
                    timeout=45,
                )

                if response.status_code == 429:
                    last_error = (
                        "HTTP 429 rate limit"
                    )
                    wait = (
                        float(cfg["retry_backoff_sec"])
                        * attempt
                    )
                    log(
                        f"⚠️ Alpaca 429 "
                        f"{attempt}/{cfg['retry_count']} "
                        f"| {wait:.1f}s 대기"
                    )
                    time.sleep(wait)
                    continue

                if response.status_code != 200:
                    last_error = (
                        f"HTTP {response.status_code}: "
                        f"{response.text[:500]}"
                    )
                    raise RuntimeError(last_error)

                payload = response.json()

                if "message" in payload and not payload.get(
                    "bars"
                ):
                    raise RuntimeError(
                        payload["message"]
                    )

                bars = payload.get("bars", {})

                for symbol, symbol_bars in bars.items():
                    for b in symbol_bars:
                        try:
                            all_rows.append(
                                {
                                    "datetime": b["t"],
                                    "ticker": symbol,
                                    "open": float(b["o"]),
                                    "high": float(b["h"]),
                                    "low": float(b["l"]),
                                    "close": float(b["c"]),
                                    "volume": float(
                                        b.get("v", 0) or 0
                                    ),
                                }
                            )
                        except (
                            KeyError,
                            TypeError,
                            ValueError,
                        ):
                            continue

                page_token = payload.get(
                    "next_page_token"
                )

                # Successful request.
                last_error = None
                break

            except Exception as e:
                last_error = str(e)

                if attempt >= int(
                    cfg["retry_count"]
                ):
                    break

                wait = (
                    float(cfg["retry_backoff_sec"])
                    * attempt
                )

                log(
                    f"⚠️ 요청 실패 "
                    f"{attempt}/{cfg['retry_count']} "
                    f"| {last_error} "
                    f"| {wait:.1f}s 후 재시도"
                )

                time.sleep(wait)

        if last_error:
            raise RuntimeError(
                f"Alpaca 요청 실패: {last_error}"
            )

        if not page_token:
            break

        time.sleep(
            float(cfg["request_pause_sec"])
        )

    if not all_rows:
        return pd.DataFrame(
            columns=[
                "datetime",
                "ticker",
                "open",
                "high",
                "low",
                "close",
                "volume",
            ]
        )

    df = pd.DataFrame(all_rows)

    df["datetime"] = pd.to_datetime(
        df["datetime"],
        utc=True,
        errors="coerce",
    )

    df = df.dropna(
        subset=["datetime"]
    )

    df = filter_regular_session(
        df,
        cfg,
    )

    if df.empty:
        return df

    df = (
        df.sort_values(
            ["ticker", "datetime"]
        )
        .drop_duplicates(
            subset=["ticker", "datetime"],
            keep="last",
        )
        .reset_index(drop=True)
    )

    return df


def existing_dates(
    data_dir,
    symbol,
):
    data_dir = Path(data_dir)

    dates = set()

    for path in data_dir.glob(
        f"USA_{symbol}_*.csv"
    ):
        suffix = path.stem.replace(
            f"USA_{symbol}_",
            "",
        )

        if (
            len(suffix) == 8
            and suffix.isdigit()
        ):
            dates.add(suffix)

    return dates


def save_daily_files(
    df,
    data_dir,
):
    if df.empty:
        return 0

    data_dir = Path(data_dir)
    data_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    saved = 0

    for symbol, symbol_df in df.groupby(
        "ticker"
    ):
        for day, day_df in symbol_df.groupby(
            symbol_df["datetime"]
            .dt.strftime("%Y%m%d")
        ):
            out = (
                data_dir
                / f"USA_{symbol}_{day}.csv"
            )

            day_df = day_df[
                [
                    "datetime",
                    "ticker",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                ]
            ].copy()

            if out.exists():
                try:
                    old = pd.read_csv(
                        out
                    )

                    old["datetime"] = pd.to_datetime(
                        old["datetime"],
                        errors="coerce",
                    )

                    old = old.dropna(
                        subset=["datetime"]
                    )

                    day_df = pd.concat(
                        [old, day_df],
                        ignore_index=True,
                    )

                except Exception as e:
                    log(
                        f"⚠️ 기존 파일 읽기 실패 "
                        f"{out.name} | {e}"
                    )

            day_df = (
                day_df
                .sort_values("datetime")
                .drop_duplicates(
                    subset=[
                        "datetime",
                        "ticker",
                    ],
                    keep="last",
                )
            )

            day_df.to_csv(
                out,
                index=False,
                encoding="utf-8-sig",
            )

            saved += 1

            log(
                f"💾 저장 {out.name} "
                f"| rows={len(day_df)}"
            )

    return saved


def collect_symbols(
    symbols,
    cfg,
):
    """
    종목별로 부족한 거래일만 과거 방향으로 내려가며 수집합니다.

    예:
        SOXL 102/100 -> 추가 수집하지 않음
        SOXS 102/100 -> 추가 수집하지 않음
        SOXX   0/100 -> SOXX만 과거로 내려가며 100일 수집
        NVDA   0/100 -> NVDA만 과거로 내려가며 100일 수집
        MU     0/100 -> MU만 과거로 내려가며 100일 수집

    이렇게 해야 이미 보유한 SOXL/SOXS 데이터 때문에
    컨텍스트 종목 수집이 불필요하게 방해받지 않습니다.
    """

    data_dir = Path(cfg["data_dir"])
    data_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    target_days = int(cfg["target_days"])

    for symbol in symbols:
        current_dates = existing_dates(
            data_dir,
            symbol,
        )

        log(
            f"📊 [{symbol}] 기존 거래일 "
            f"{len(current_dates)}/{target_days}"
        )

        if len(current_dates) >= target_days:
            log(
                f"⏭️ [{symbol}] 이미 "
                f"{target_days}거래일 이상 확보 "
                f"→ 추가 과거수집 생략"
            )
            continue

        cursor_end = datetime.now(
            NY_TZ
        ).date()

        window_no = 0
        max_windows = 60

        while (
            len(current_dates) < target_days
            and window_no < max_windows
        ):
            window_no += 1

            window_days = int(
                cfg["window_calendar_days"]
            )

            cursor_start = (
                cursor_end
                - timedelta(
                    days=window_days - 1
                )
            )

            start_s = cursor_start.strftime(
                "%Y-%m-%d"
            )
            end_s = cursor_end.strftime(
                "%Y-%m-%d"
            )

            log(
                f"📥 [TDAYS] {symbol} "
                f"window={window_no} "
                f"{start_s} ~ {end_s}"
            )

            try:
                df = request_bars(
                    [symbol],
                    start_s,
                    end_s,
                    cfg,
                )
            except Exception as e:
                log(
                    f"❌ [{symbol}] "
                    f"WINDOW 실패 | {e}"
                )
                break

            if df.empty:
                log(
                    f"⚠️ [{symbol}] "
                    f"{start_s}~{end_s} "
                    f"데이터 없음"
                )
            else:
                sub = df[
                    df["ticker"] == symbol
                ].copy()

                if not sub.empty:
                    found_dates = set(
                        sub["datetime"]
                        .dt.strftime("%Y%m%d")
                        .unique()
                    )

                    before = len(
                        current_dates
                    )

                    new_dates = (
                        found_dates
                        - current_dates
                    )

                    current_dates.update(
                        found_dates
                    )

                    log(
                        f"📊 [TDAYS] {symbol} "
                        f"수신 rows={len(sub)} "
                        f"| 이번구간 거래일="
                        f"{len(found_dates)} "
                        f"| 신규={len(new_dates)} "
                        f"| 누적="
                        f"{min(len(current_dates), target_days)}"
                        f"/{target_days} "
                        f"| {min(found_dates)}~"
                        f"{max(found_dates)}"
                    )

                    save_daily_files(
                        sub,
                        data_dir,
                    )

                    if len(current_dates) == before:
                        log(
                            f"ℹ️ [{symbol}] "
                            "새로운 거래일 없음"
                        )

            # 다음에는 더 과거로 이동
            cursor_end = (
                cursor_start
                - timedelta(days=1)
            )

            time.sleep(
                float(
                    cfg["request_pause_sec"]
                )
            )

        final_dates = sorted(
            existing_dates(
                data_dir,
                symbol,
            )
        )

        log(
            f"🏁 [TDAYS] {symbol} 완료 "
            f"| 거래일="
            f"{min(len(final_dates), target_days)}"
            f"/{target_days} "
            f"| 전체 CSV={len(final_dates)}"
        )

    log("=" * 72)
    log("📋 전체 수집 결과")

    for symbol in symbols:
        final_dates = sorted(
            existing_dates(
                data_dir,
                symbol,
            )
        )

        log(
            f"  {symbol:<8} "
            f"{min(len(final_dates), target_days)}"
            f"/{target_days} 거래일 "
            f"| CSV={len(final_dates)}"
        )

    log("=" * 72)
    log("🏁 전체 수집 완료")

    return {
        symbol: existing_dates(
            data_dir,
            symbol,
        )
        for symbol in symbols
    }

def verify_symbols(
    symbols,
    cfg,
):
    """
    최근 2~3일만 조회하여
    API key / feed / ticker 지원 여부를 확인합니다.
    """

    end = datetime.now(
        NY_TZ
    ).date()

    start = end - timedelta(
        days=3
    )

    log(
        "🔎 Alpaca 심볼/API 확인"
    )

    for symbol in symbols:
        try:
            df = request_bars(
                [symbol],
                start.strftime(
                    "%Y-%m-%d"
                ),
                end.strftime(
                    "%Y-%m-%d"
                ),
                cfg,
            )

            if df.empty:
                log(
                    f"⚠️ {symbol}: "
                    "데이터 없음 "
                    "(심볼/feed/권한 확인)"
                )
            else:
                log(
                    f"✅ {symbol}: "
                    f"rows={len(df)} "
                    f"| "
                    f"{df['datetime'].min()} ~ "
                    f"{df['datetime'].max()}"
                )

        except Exception as e:
            log(
                f"❌ {symbol}: {e}"
            )

        time.sleep(
            float(
                cfg["request_pause_sec"]
            )
        )


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Alpaca USA 1분봉 "
            "100거래일 Collector"
        )
    )

    parser.add_argument(
        "--config",
        default=(
            "/Users/wirex/src/trading/"
            "config.json"
        ),
    )

    parser.add_argument(
        "--verify",
        action="store_true",
        help="API/심볼 확인",
    )

    parser.add_argument(
        "--context-only",
        action="store_true",
        help=(
            "SOXX/NVDA/MU만 수집"
        ),
    )

    parser.add_argument(
        "--trade-only",
        action="store_true",
        help=(
            "SOXL/SOXS만 수집"
        ),
    )

    args = parser.parse_args()

    cfg = load_config(
        args.config
    )

    if not cfg["ALPACA_API_KEY"]:
        print(
            "❌ ALPACA_API_KEY가 없습니다."
        )
        print(
            "config.json 또는 환경변수에 "
            "ALPACA_API_KEY를 설정하세요."
        )
        sys.exit(1)

    if not cfg["ALPACA_API_SECRET"]:
        print(
            "❌ ALPACA_API_SECRET가 없습니다."
        )
        print(
            "config.json 또는 환경변수에 "
            "ALPACA_API_SECRET를 설정하세요."
        )
        sys.exit(1)

    trade = list(
        cfg["trade_tickers"]
    )

    context = list(
        cfg["context_tickers"]
    )

    all_symbols = list(
        dict.fromkeys(
            trade + context
        )
    )

    log("=" * 72)
    log(
        "📥 ALPACA USA 1분봉 "
        "100거래일 COLLECTOR"
    )
    log(
        f"CONFIG={args.config}"
    )
    log(
        f"DATA_DIR={cfg['data_dir']}"
    )
    log(
        f"TRADE={','.join(trade)}"
    )
    log(
        f"CONTEXT={','.join(context)}"
    )
    log(
        f"TARGET_DAYS={cfg['target_days']}"
    )
    log(
        f"TIMEFRAME={cfg['timeframe']}"
    )
    log(
        f"SESSION="
        f"{cfg['session_start']}~"
        f"{cfg['session_end']} "
        "America/New_York"
    )
    log(
        f"FEED={cfg['feed']}"
    )
    log(
        "AUTH="
        f"ENV_KEY={'OK' if os.getenv('ALPACA_API_KEY', '').strip() else 'NO'} "
        f"ENV_SECRET={'OK' if os.getenv('ALPACA_API_SECRET', '').strip() else 'NO'} "
        f"| KEY_LEN={len(cfg['ALPACA_API_KEY'])} "
        f"SECRET_LEN={len(cfg['ALPACA_API_SECRET'])}"
    )
    log("=" * 72)

    if args.verify:
        verify_symbols(
            all_symbols,
            cfg,
        )
        return

    if args.context_only:
        symbols = context
    elif args.trade_only:
        symbols = trade
    else:
        symbols = all_symbols

    collect_symbols(
        symbols,
        cfg,
    )


if __name__ == "__main__":
    main()
