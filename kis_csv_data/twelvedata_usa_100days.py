
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Twelve Data USA 1-minute historical collector
==============================================

목적
----
KIS가 USA 1분봉 과거 데이터에서 2026-08-14 이전으로 내려가지 못하는 경우,
Twelve Data를 이용해 SOXL / SOXS의 실제 과거 1분봉을 수집하여
KAMA + ADX 최적화용 CSV를 만드는 전용 프로그램입니다.

중요
----
- 실전 주문/잔고 API는 전혀 호출하지 않습니다.
- 기본은 미국 정규장 09:30~16:00 ET만 저장합니다.
- 실제 거래일 기준으로 목표 N일을 채울 때까지 과거 방향으로 구간을 자동 분할합니다.
- Twelve Data time_series는 start_date + end_date로 범위를 지정할 수 있으며,
  한 요청 최대 5,000 records입니다.
- API 키는 config.json의 TWELVE_DATA_API_KEY / TWELVEDATA_API_KEY 중 하나를 읽습니다.

기본 경로
---------
/Users/wirex/src/trading/config.json
/Users/wirex/src/trading/kis_csv_data/

사용 예
--------
python3 twelvedata_usa_100days.py --ticker SOXL --days 100
python3 twelvedata_usa_100days.py --ticker SOXS --days 100
python3 twelvedata_usa_100days.py --days 100 --tickers SOXL,SOXS

저장
----
USA_SOXL_YYYYMMDD.csv
USA_SOXS_YYYYMMDD.csv
USA_TWELVEDATA_1MIN.csv
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, time as dtime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import pandas as pd
import requests


DEFAULT_SYSTEM_DIR = Path("/Users/wirex/src/trading")
SCRIPT_DIR = Path(__file__).resolve().parent

if (SCRIPT_DIR / "config.json").exists():
    CONFIG_PATH = SCRIPT_DIR / "config.json"
else:
    CONFIG_PATH = DEFAULT_SYSTEM_DIR / "config.json"

if (SCRIPT_DIR / "kis_csv_data").exists():
    DATA_DIR = SCRIPT_DIR / "kis_csv_data"
else:
    DATA_DIR = DEFAULT_SYSTEM_DIR / "kis_csv_data"

LOG_FILE = DATA_DIR / "twelvedata_usa_100days.log"
BASE_URL = "https://api.twelvedata.com/time_series"
EARLIEST_URL = "https://api.twelvedata.com/earliest_timestamp"

TIMEOUT = 30
MAX_RECORDS = 5000
REQUEST_PAUSE = 9.0  # 무료/저율 플랜의 분당 호출 제한을 고려한 안전값

SESSION_OPEN = dtime(9, 30)
SESSION_CLOSE = dtime(16, 0)

USA_TICKERS = ("SOXL", "SOXS")


def log(msg: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_config(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"config.json을 찾을 수 없습니다: {path}")

    with path.open("r", encoding="utf-8") as f:
        cfg = json.load(f)

    if not isinstance(cfg, dict):
        raise ValueError("config.json 최상위가 JSON object가 아닙니다.")

    return cfg


def get_api_key(cfg: Dict[str, Any]) -> str:
    candidates = (
        "TWELVE_DATA_API_KEY",
        "TWELVEDATA_API_KEY",
        "TWELVE_DATA_KEY",
        "TwelveData_API_KEY",
    )
    for k in candidates:
        v = str(cfg.get(k, "") or "").strip()
        if v:
            return v

    raise RuntimeError(
        "config.json에서 Twelve Data API 키를 찾지 못했습니다.\n"
        "다음 중 하나의 키를 사용하세요:\n"
        "  TWELVE_DATA_API_KEY"
    )


def api_get(api_key: str, params: Dict[str, Any]) -> Dict[str, Any]:
    q = dict(params)
    q["apikey"] = api_key

    try:
        r = requests.get(BASE_URL, params=q, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f"HTTP 요청 실패: {e}") from e

    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:500]}")

    try:
        data = r.json()
    except ValueError as e:
        raise RuntimeError(f"JSON 파싱 실패: {r.text[:500]}") from e

    if isinstance(data, dict) and data.get("status") == "error":
        raise RuntimeError(
            f"Twelve Data 오류: {data.get('code')} | {data.get('message')}"
        )

    if not isinstance(data, dict):
        raise RuntimeError("예상하지 못한 Twelve Data 응답 형식입니다.")

    return data


def parse_values(data: Dict[str, Any], ticker: str) -> pd.DataFrame:
    values = data.get("values") or []
    if not isinstance(values, list):
        return pd.DataFrame()

    if not values:
        return pd.DataFrame()

    df = pd.DataFrame(values)

    # Twelve Data 응답은 일반적으로 datetime/open/high/low/close/volume
    # volume이 없는 경우에도 계산이 가능하도록 0으로 채웁니다.
    if "datetime" not in df.columns:
        return pd.DataFrame()

    df["datetime"] = pd.to_datetime(df["datetime"], errors="coerce")

    for col in ("open", "high", "low", "close", "volume"):
        if col not in df.columns:
            df[col] = 0.0
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["datetime", "close"]).copy()

    # Exchange timezone으로 요청하므로 naive datetime을 그대로 사용합니다.
    df = df[
        (df["datetime"].dt.time >= SESSION_OPEN)
        & (df["datetime"].dt.time <= SESSION_CLOSE)
    ].copy()

    if df.empty:
        return df

    df["ticker"] = ticker
    df["mode"] = "USA"
    df["name"] = ticker

    cols = [
        "datetime",
        "ticker",
        "mode",
        "name",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
    df = df[cols].sort_values("datetime").drop_duplicates(
        subset=["datetime", "ticker"], keep="last"
    )

    return df.reset_index(drop=True)


def existing_dates(ticker: str) -> Set[str]:
    dates: Set[str] = set()
    pattern = f"USA_{ticker}_*.csv"

    for p in DATA_DIR.glob(pattern):
        stem = p.stem
        prefix = f"USA_{ticker}_"
        if not stem.startswith(prefix):
            continue
        ds = stem[len(prefix):]
        if len(ds) == 8 and ds.isdigit():
            try:
                datetime.strptime(ds, "%Y%m%d")
                dates.add(ds)
            except ValueError:
                pass

    return dates


def fetch_range(
    api_key: str,
    ticker: str,
    start_day: date,
    end_day: date,
) -> pd.DataFrame:
    """
    start_day ~ end_day 범위 전체를 한 번에 요청.
    5,000 records 제한을 넘지 않도록 호출 범위를 약 12~13 거래일로 운용합니다.
    """
    params = {
        "symbol": ticker,
        "interval": "1min",
        "start_date": start_day.strftime("%Y-%m-%d 09:30:00"),
        "end_date": end_day.strftime("%Y-%m-%d 16:00:00"),
        "timezone": "America/New_York",
        "order": "asc",
        "outputsize": MAX_RECORDS,
        "adjust": "splits",
    }

    data = api_get(api_key, params)
    return parse_values(data, ticker)


def save_day(df: pd.DataFrame, ticker: str) -> None:
    if df.empty:
        return

    for day_str, day_df in df.groupby(df["datetime"].dt.strftime("%Y%m%d")):
        path = DATA_DIR / f"USA_{ticker}_{day_str}.csv"

        # 기존 파일이 있으면 합친 뒤 중복 제거.
        if path.exists():
            try:
                old = pd.read_csv(path, parse_dates=["datetime"])
                day_df = pd.concat([old, day_df], ignore_index=True)
            except Exception as e:
                log(f"⚠️ 기존 파일 읽기 실패 → 새 데이터 우선: {path.name} | {e}")

        day_df = day_df.drop_duplicates(
            subset=["datetime", "ticker"], keep="last"
        ).sort_values("datetime")

        day_df.to_csv(
            path,
            index=False,
            encoding="utf-8-sig",
            date_format="%Y-%m-%d %H:%M:%S",
        )

        log(f"💾 저장 {path.name} | rows={len(day_df)}")


def save_combined(df: pd.DataFrame, ticker: str) -> Path:
    path = DATA_DIR / f"USA_{ticker}_TWELVEDATA_1MIN.csv"

    if path.exists():
        try:
            old = pd.read_csv(path, parse_dates=["datetime"])
            df = pd.concat([old, df], ignore_index=True)
        except Exception as e:
            log(f"⚠️ 통합 기존 파일 읽기 실패: {e}")

    df = df.drop_duplicates(
        subset=["datetime", "ticker"], keep="last"
    ).sort_values("datetime")

    df.to_csv(
        path,
        index=False,
        encoding="utf-8-sig",
        date_format="%Y-%m-%d %H:%M:%S",
    )

    return path


def collect_ticker(
    api_key: str,
    ticker: str,
    target_days: int,
    end_day: date,
    max_windows: int = 20,
) -> pd.DataFrame:
    """
    실제 거래일 target_days를 확보할 때까지 과거 방향으로 윈도우를 이동합니다.

    하루 약 390 bars × 12일 ≈ 4680 bars이므로
    각 요청은 5000 records 제한에 충분히 들어옵니다.
    """
    if target_days < 1:
        target_days = 1

    have = existing_dates(ticker)
    log(
        f"🚀 [TDAYS] {ticker} 목표={target_days}거래일 | "
        f"기존 CSV 날짜={len(have)}"
    )

    collected: List[pd.DataFrame] = []
    all_dates: Set[str] = set(have)

    cursor = end_day
    # 12일 구간 + 주말/휴일 여유
    window_days = 12

    for window_no in range(1, max_windows + 1):
        if len(all_dates) >= target_days:
            break

        window_end = cursor
        window_start = cursor - timedelta(days=window_days)

        log(
            f"📥 [TDAYS] {ticker} window={window_no}/{max_windows} "
            f"{window_start:%Y-%m-%d} ~ {window_end:%Y-%m-%d}"
        )

        try:
            df = fetch_range(
                api_key=api_key,
                ticker=ticker,
                start_day=window_start,
                end_day=window_end,
            )
        except Exception as e:
            log(f"❌ [TDAYS] {ticker} API 오류 | {e}")
            raise

        if df.empty:
            log(
                f"⚠️ [TDAYS] {ticker} 빈 응답 | "
                f"{window_start:%Y-%m-%d}~{window_end:%Y-%m-%d}"
            )
            # 데이터가 없으면 한 번에 과거로 더 이동
            cursor = window_start - timedelta(days=1)
            time.sleep(REQUEST_PAUSE)
            continue

        day_strings = sorted(
            set(df["datetime"].dt.strftime("%Y%m%d").tolist())
        )

        new_dates = 0
        for ds in day_strings:
            if ds not in all_dates:
                all_dates.add(ds)
                new_dates += 1

        log(
            f"📊 [TDAYS] {ticker} 수신 rows={len(df)} "
            f"| 이번구간 거래일={len(day_strings)} "
            f"| 신규={new_dates} "
            f"| 누적={len(all_dates)}/{target_days} "
            f"| {day_strings[0]}~{day_strings[-1]}"
        )

        collected.append(df)
        for ds in day_strings:
            day_df = df[df["datetime"].dt.strftime("%Y%m%d") == ds].copy()
            save_day(day_df, ticker)

        oldest_dt = df["datetime"].min()
        cursor = oldest_dt.date() - timedelta(days=1)

        time.sleep(REQUEST_PAUSE)

    if len(all_dates) < target_days:
        raise RuntimeError(
            f"{ticker} 목표 미달: {len(all_dates)}/{target_days}거래일. "
            "Twelve Data의 해당 종목/1분봉 보관 범위를 확인하세요."
        )

    # 목표일수에 맞는 최근 target_days만 반환
    target_sorted = sorted(all_dates)[-target_days:]
    target_set = set(target_sorted)

    frames = []
    for df in collected:
        part = df[
            df["datetime"].dt.strftime("%Y%m%d").isin(target_set)
        ].copy()
        if not part.empty:
            frames.append(part)

    # 이미 존재하던 날짜도 통합 파일에 들어갈 수 있도록 다시 파일에서 읽기
    for ds in target_sorted:
        p = DATA_DIR / f"USA_{ticker}_{ds}.csv"
        if p.exists():
            try:
                d = pd.read_csv(p, parse_dates=["datetime"])
                d["ticker"] = ticker
                d["mode"] = "USA"
                d["name"] = ticker
                frames.append(d)
            except Exception:
                pass

    if frames:
        out = pd.concat(frames, ignore_index=True)
        out = out.drop_duplicates(
            subset=["datetime", "ticker"], keep="last"
        ).sort_values("datetime")
    else:
        out = pd.DataFrame()

    save_combined(out, ticker)

    log(
        f"🏁 [TDAYS] {ticker} 완료 | "
        f"거래일={len(target_sorted)}/{target_days} "
        f"| 기간={target_sorted[0]}~{target_sorted[-1]} "
        f"| rows={len(out)}"
    )

    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Twelve Data SOXL/SOXS 1분봉 100거래일 수집기"
    )
    p.add_argument(
        "--ticker",
        default=None,
        help="SOXL 또는 SOXS",
    )
    p.add_argument(
        "--tickers",
        default=None,
        help="쉼표 구분: SOXL,SOXS",
    )
    p.add_argument(
        "--days",
        type=int,
        default=100,
        help="실제 거래일 목표 수",
    )
    p.add_argument(
        "--end",
        default=None,
        help="종료일 YYYYMMDD (기본 오늘, ET 기준으로 사용)",
    )
    p.add_argument(
        "--config",
        default=None,
        help="config.json 경로",
    )
    return p


def main() -> int:
    global CONFIG_PATH, DATA_DIR, LOG_FILE

    args = build_parser().parse_args()

    if args.config:
        CONFIG_PATH = Path(args.config).expanduser().resolve()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_FILE = DATA_DIR / "twelvedata_usa_100days.log"

    try:
        cfg = load_config(CONFIG_PATH)
        api_key = get_api_key(cfg)
    except Exception as e:
        log(f"❌ 설정 오류: {e}")
        return 1

    # 티커 결정
    tickers: List[str] = []

    if args.tickers:
        tickers.extend(
            t.strip().upper()
            for t in args.tickers.split(",")
            if t.strip()
        )

    if args.ticker:
        tickers.append(args.ticker.strip().upper())

    if not tickers:
        tickers = list(USA_TICKERS)

    # 허용 티커만
    tickers = [t for t in dict.fromkeys(tickers) if t in USA_TICKERS]

    if not tickers:
        log("❌ 사용할 티커가 없습니다. SOXL 또는 SOXS를 지정하세요.")
        return 1

    if args.days < 1:
        log("❌ --days는 1 이상이어야 합니다.")
        return 1

    if args.end:
        try:
            end_day = datetime.strptime(args.end, "%Y%m%d").date()
        except ValueError:
            log("❌ --end는 YYYYMMDD 형식이어야 합니다.")
            return 1
    else:
        # 한국시간 오늘이더라도 미국 거래소 기준 날짜를 명시적으로 사용하도록
        # 현재 실행일을 가져온 뒤 하루 여유를 둡니다.
        end_day = date.today()

    log("=" * 72)
    log("📥 TWELVE DATA USA 1분봉 COLLECTOR")
    log(f"CONFIG={CONFIG_PATH}")
    log(f"DATA_DIR={DATA_DIR}")
    log(f"TICKERS={','.join(tickers)}")
    log(f"TARGET_DAYS={args.days}")
    log(f"SESSION={SESSION_OPEN.strftime('%H:%M')}~{SESSION_CLOSE.strftime('%H:%M')} America/New_York")
    log("=" * 72)

    for ticker in tickers:
        try:
            collect_ticker(
                api_key=api_key,
                ticker=ticker,
                target_days=args.days,
                end_day=end_day,
            )
        except Exception as e:
            log(f"❌ {ticker} 수집 실패: {e}")
            return 1

    log("✅ 전체 수집 완료")
    return 0


if __name__ == "__main__":
    sys.exit(main())
