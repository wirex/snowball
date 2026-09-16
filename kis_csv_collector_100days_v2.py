# -*- coding: utf-8 -*-
"""
KIS CSV Collector
=================

한국투자증권(KIS) REST API 전용 1분봉 수집기입니다.

목적
----
실전 자동매매(server.py)와 완전히 분리하여
KIS에서 KOR / USA 1분봉을 받아 CSV로 저장합니다.

수집 대상
----------
KOR
    069500  KODEX 200
    114800  KODEX 인버스

USA
    SOXL
    SOXS

중요
----
- 주문 API를 호출하지 않습니다.
- 잔고 API를 호출하지 않습니다.
- 매수/매도/주문 기능이 없습니다.
- 이 프로그램은 시세 수집만 합니다.

config.json
-----------
기존 server.py와 같은 config.json을 사용합니다.
필수:
    URL_BASE
    APP_KEY
    APP_SECRET

기본 경로:
    /Users/wirex/src/trading/config.json

CSV 저장
--------
기본:
    /Users/wirex/src/trading/kis_csv_data/

종목별:
    KOR_069500_YYYYMMDD.csv
    KOR_114800_YYYYMMDD.csv
    USA_SOXL_YYYYMMDD.csv
    USA_SOXS_YYYYMMDD.csv

통합:
    KIS_1MIN_ALL.csv

사용 예
--------
1) 현재 날짜의 국내 + 미국 데이터 1회 수집
    python3 kis_csv_collector.py --once

2) 실시간 수집 모드
    python3 kis_csv_collector.py --loop --interval 30

3) 특정 국내 날짜 수집
    python3 kis_csv_collector.py --mode KOR --date 20260828

4) 미국 최근 분봉을 페이지 기준으로 수집
    python3 kis_csv_collector.py --mode USA --ticker SOXL --pages 10

5) 미국 실제 거래일 100일 수집 (권장)
    python3 kis_csv_collector.py --mode USA --ticker SOXL --days 100

6) 미국 데이터를 특정 날짜까지 내려가며 실제 거래일 기준 수집
    python3 kis_csv_collector.py --mode USA --ticker SOXL --days 100 --until 20260401

7) 국내 특정 종목의 과거 거래일 100일 수집
    python3 kis_csv_collector.py --mode KOR --ticker 069500 --pages 100

주의
----
KIS 공식 API 기준으로 국내 주식 일별분봉조회는 1회 최대 120건이며,
과거 날짜 조회가 가능합니다. 미국 해외주식 분봉조회는 1회 최대 120건이며
NEXT/KEYB를 이용한 연속조회가 가능합니다. KIS가 제공하는 보관 범위 및
계좌/시세 권한에 따라 실제 반환 범위는 달라질 수 있습니다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pandas as pd
import requests


# ================================================================
# 기본 설정
# ================================================================

DEFAULT_SYSTEM_DIR = Path("/Users/wirex/src/trading")

# 이 파일을 다른 컴퓨터로 옮겨도 동작하도록
# 같은 폴더의 config.json을 우선 사용하고,
# 없으면 기존 서버 경로를 사용합니다.
SCRIPT_DIR = Path(__file__).resolve().parent

if (SCRIPT_DIR / "config.json").exists():
    CONFIG_PATH = SCRIPT_DIR / "config.json"
else:
    CONFIG_PATH = DEFAULT_SYSTEM_DIR / "config.json"

if (SCRIPT_DIR / "kis_csv_data").exists() or not DEFAULT_SYSTEM_DIR.exists():
    DATA_DIR = SCRIPT_DIR / "kis_csv_data"
else:
    DATA_DIR = DEFAULT_SYSTEM_DIR / "kis_csv_data"

LOG_FILE = DATA_DIR / "kis_csv_collector.log"

KOR_TICKERS = {
    "069500": "KODEX200",
    "114800": "KODEX_INVERSE",
}

USA_TICKERS = {
    "SOXL": "SOXL",
    "SOXS": "SOXS",
}

# KIS API 호출 간 최소 간격.
# 기존 실전 프로그램의 안전한 0.5초 간격을 그대로 사용.
KIS_MIN_REQUEST_INTERVAL = 0.5
REQUEST_TIMEOUT = 10

ACCESS_TOKEN = ""
TOKEN_EXPIRE_TIME = 0.0

KIS_API_LOCK = threading.Lock()
KIS_LAST_REQUEST_TIME = 0.0
KIS_REQUEST_COUNT = 0


# ================================================================
# 로그
# ================================================================

def log(msg: str) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ================================================================
# config
# ================================================================

def load_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"config.json을 찾을 수 없습니다: {CONFIG_PATH}"
        )

    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        config = json.load(f)

    required = ["URL_BASE", "APP_KEY", "APP_SECRET"]
    missing = [k for k in required if not str(config.get(k, "")).strip()]

    if missing:
        raise ValueError(
            "config.json 필수 항목이 없습니다: " + ", ".join(missing)
        )

    return config


CONFIG = load_config()


# ================================================================
# 안전한 숫자 변환
# ================================================================

def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or str(value).strip() == "":
            return default
        return float(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or str(value).strip() == "":
            return default
        return int(float(str(value).replace(",", "").strip()))
    except (ValueError, TypeError):
        return default


# ================================================================
# KIS REST 공통 호출
# ================================================================

def kis_request(method: str, url: str, **kwargs: Any) -> requests.Response:
    global KIS_LAST_REQUEST_TIME, KIS_REQUEST_COUNT

    method = method.upper()

    if "timeout" not in kwargs:
        kwargs["timeout"] = REQUEST_TIMEOUT

    with KIS_API_LOCK:
        now = time.monotonic()
        elapsed = now - KIS_LAST_REQUEST_TIME

        if elapsed < KIS_MIN_REQUEST_INTERVAL:
            time.sleep(KIS_MIN_REQUEST_INTERVAL - elapsed)

        try:
            response = requests.request(method, url, **kwargs)
            KIS_LAST_REQUEST_TIME = time.monotonic()
            KIS_REQUEST_COUNT += 1
            return response
        except Exception:
            KIS_LAST_REQUEST_TIME = time.monotonic()
            raise


# ================================================================
# Access Token
# ================================================================

def get_access_token(force: bool = False) -> Optional[str]:
    global ACCESS_TOKEN, TOKEN_EXPIRE_TIME

    if (
        not force
        and ACCESS_TOKEN
        and time.time() < TOKEN_EXPIRE_TIME - 600
    ):
        return ACCESS_TOKEN

    url = f"{CONFIG['URL_BASE'].rstrip('/')}/oauth2/tokenP"

    body = {
        "grant_type": "client_credentials",
        "appkey": CONFIG["APP_KEY"],
        "appsecret": CONFIG["APP_SECRET"],
    }

    try:
        response = kis_request(
            "POST",
            url,
            json=body,
            timeout=REQUEST_TIMEOUT,
        )

        if response.status_code != 200:
            log(
                f"❌ [AUTH] HTTP {response.status_code} | "
                f"{response.text[:500]}"
            )
            return None

        data = response.json()
        token = data.get("access_token")

        if not token:
            log(
                f"❌ [AUTH] access_token 없음 | "
                f"msg={data.get('msg1', '')}"
            )
            return None

        ACCESS_TOKEN = str(token)
        TOKEN_EXPIRE_TIME = time.time() + safe_int(
            data.get("expires_in"),
            86400,
        )

        log("🔑 [AUTH] KIS AccessToken 발급 완료")
        return ACCESS_TOKEN

    except Exception as e:
        log(f"❌ [AUTH] 토큰 발급 오류: {e}")
        return None


# ================================================================
# Headers
# ================================================================

def build_headers(tr_id: str) -> Optional[Dict[str, str]]:
    token = get_access_token()

    if not token:
        return None

    return {
        "content-type": "application/json; charset=utf-8",
        "authorization": f"Bearer {token}",
        "appkey": str(CONFIG["APP_KEY"]),
        "appsecret": str(CONFIG["APP_SECRET"]),
        "tr_id": tr_id,
        "custtype": "P",
    }


# ================================================================
# API 응답 공통 확인
# ================================================================

def parse_json_response(response: requests.Response) -> Optional[Dict[str, Any]]:
    try:
        data = response.json()
    except Exception:
        log(
            f"❌ [KIS] JSON 파싱 실패 | "
            f"HTTP={response.status_code} | "
            f"body={response.text[:500]}"
        )
        return None

    if data.get("rt_cd") != "0":
        log(
            f"⚠️ [KIS] API 실패 | "
            f"msg_cd={data.get('msg_cd')} | "
            f"msg={data.get('msg1')}"
        )
        return None

    return data


# ================================================================
# 국내 1분봉
# ================================================================

def fetch_kor_minute_bars(
    ticker: str,
    date_yyyymmdd: Optional[str] = None,
    input_time: str = "235959",
) -> pd.DataFrame:
    """
    KIS 국내주식 일별분봉조회.

    TR_ID:
        FHKST03010230

    API:
        /uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice

    최대 120건을 반환하므로 필요하면 호출 시점을 바꿔 여러 번
    수집할 수 있지만, 기본적으로 한 호출의 결과를 반환한다.
    """

    ticker = str(ticker).strip()
    date_yyyymmdd = date_yyyymmdd or datetime.now().strftime("%Y%m%d")

    if len(date_yyyymmdd) != 8 or not date_yyyymmdd.isdigit():
        raise ValueError("date는 YYYYMMDD 형식이어야 합니다.")

    headers = build_headers("FHKST03010230")
    if not headers:
        return pd.DataFrame()

    url = (
        f"{CONFIG['URL_BASE'].rstrip('/')}/"
        "uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice"
    )

    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": ticker,
        "FID_INPUT_DATE_1": date_yyyymmdd,
        "FID_INPUT_HOUR_1": input_time,
        "FID_PW_DATA_INCU_YN": "Y",
        "FID_FAKE_TICK_INCU_YN": "N",
    }

    try:
        response = kis_request(
            "GET",
            url,
            headers=headers,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )

        data = parse_json_response(response)
        if not data:
            return pd.DataFrame()

        rows = data.get("output2") or []
        if not isinstance(rows, list):
            return pd.DataFrame()

        df = pd.DataFrame(rows)
        if df.empty:
            return df

        # 최신 -> 과거로 내려오는 응답일 수 있으므로 시간순 정렬.
        date_col = "stck_bsop_date"
        time_col = "stck_cntg_hour"

        if date_col in df.columns and time_col in df.columns:
            df["datetime"] = (
                df[date_col].astype(str).str.zfill(8)
                + df[time_col].astype(str).str.zfill(6)
            )
            df["datetime"] = pd.to_datetime(
                df["datetime"],
                format="%Y%m%d%H%M%S",
                errors="coerce",
            )

        df["ticker"] = ticker
        df["mode"] = "KOR"
        df["name"] = KOR_TICKERS.get(ticker, ticker)

        # KIS 원본 필드 -> 공통 OHLCV 필드.
        df["open"] = df.get("stck_oprc", 0).map(safe_float)
        df["high"] = df.get("stck_hgpr", 0).map(safe_float)
        df["low"] = df.get("stck_lwpr", 0).map(safe_float)
        df["close"] = df.get("stck_prpr", 0).map(safe_float)
        df["volume"] = df.get("cntg_vol", 0).map(safe_int)

        keep = [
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

        for col in keep:
            if col not in df.columns:
                df[col] = 0

        df = df[keep].copy()
        df = df.dropna(subset=["datetime"])
        df = df.sort_values("datetime")
        df = df.drop_duplicates(subset=["datetime", "ticker"])
        df = df.reset_index(drop=True)

        log(
            f"📊 [KOR] {ticker} {date_yyyymmdd} "
            f"1분봉={len(df)}건"
        )

        return df

    except Exception as e:
        log(f"❌ [KOR] {ticker} 분봉 조회 오류: {e}")
        return pd.DataFrame()

# ================================================================
# 국내 하루 전체 1분봉 수집 (KOR)
# ================================================================

def fetch_kor_full_day(
    ticker: str,
    date_yyyymmdd: str,
) -> pd.DataFrame:
    """
    KOR 1거래일 전체 1분봉을 120건 단위로 여러 시점에서 수집한다.

    KIS 국내 일별분봉 API는 1회 최대 120건이므로
    09:00~15:30 전체를 얻기 위해 서로 겹치는 4개 조회시점을 사용한다.
    같은 timestamp는 마지막 응답을 남기고 중복 제거한다.
    """
    date_yyyymmdd = str(date_yyyymmdd).strip()
    if len(date_yyyymmdd) != 8 or not date_yyyymmdd.isdigit():
        raise ValueError("date는 YYYYMMDD 형식이어야 합니다.")

    window_times = ["103000", "123000", "143000", "153000"]
    frames: List[pd.DataFrame] = []

    for input_time in window_times:
        df = fetch_kor_minute_bars(
            ticker,
            date_yyyymmdd=date_yyyymmdd,
            input_time=input_time,
        )
        if not df.empty:
            frames.append(df)

    if not frames:
        log(
            f"⚠️ [KOR_FULL_DAY] {ticker} {date_yyyymmdd} "
            "데이터 없음"
        )
        return pd.DataFrame()

    df = pd.concat(frames, ignore_index=True)
    df = df.drop_duplicates(
        subset=["datetime", "ticker"],
        keep="last",
    )
    df = df.sort_values("datetime").reset_index(drop=True)

    market_open = datetime.strptime("09:00:00", "%H:%M:%S").time()
    market_close = datetime.strptime("15:30:00", "%H:%M:%S").time()

    df = df[
        (df["datetime"].dt.strftime("%Y%m%d") == date_yyyymmdd)
        & (df["datetime"].dt.time >= market_open)
        & (df["datetime"].dt.time <= market_close)
    ].copy()

    df = df.drop_duplicates(
        subset=["datetime", "ticker"],
        keep="last",
    )
    df = df.sort_values("datetime").reset_index(drop=True)

    log(
        f"📊 [KOR_FULL_DAY] {ticker} {date_yyyymmdd} "
        f"1분봉={len(df)}건 | windows={len(window_times)}"
    )

    return df


def collect_kor_pages(
    pages: int = 1,
    ticker: Optional[str] = None,
    end_date: Optional[str] = None,
) -> List[pd.DataFrame]:
    """
    KOR에서 pages를 '과거 거래일 수'로 해석해 수집한다.

    예:
        --mode KOR --ticker 069500 --pages 100

    → 종료일(기본 오늘)부터 과거 방향으로 내려가며
      실제 데이터가 있는 거래일 100일을 수집한다.
    """
    try:
        pages = max(1, int(pages))
    except (TypeError, ValueError):
        pages = 1

    if end_date:
        if len(str(end_date)) != 8 or not str(end_date).isdigit():
            raise ValueError("end_date는 YYYYMMDD 형식이어야 합니다.")
        current = datetime.strptime(str(end_date), "%Y%m%d")
    else:
        current = datetime.now()

    target_ticker = (ticker or "").strip().upper() or None
    tickers = [target_ticker] if target_ticker else list(KOR_TICKERS.keys())
    frames: List[pd.DataFrame] = []

    for code in tickers:
        collected_days = 0
        day_cursor = current
        scanned_days = 0
        safety_days = pages * 3 + 30

        log(
            f"🇰🇷 [KOR_PAGES] {code} 목표={pages}거래일 "
            f"시작일={day_cursor:%Y%m%d}"
        )

        while collected_days < pages and scanned_days < safety_days:
            if day_cursor.weekday() < 5:
                date_str = day_cursor.strftime("%Y%m%d")

                try:
                    day_df = fetch_kor_full_day(code, date_str)
                    if not day_df.empty:
                        save_ticker_csv(day_df)
                        frames.append(day_df)
                        collected_days += 1
                        log(
                            f"✅ [KOR_PAGES] {code} "
                            f"{collected_days}/{pages} 거래일 완료 "
                            f"({date_str}, {len(day_df)}봉)"
                        )
                except Exception as e:
                    log(
                        f"❌ [KOR_PAGES] {date_str} {code} 오류: {e}"
                    )

            day_cursor -= timedelta(days=1)
            scanned_days += 1

        log(
            f"🏁 [KOR_PAGES] {code} 완료 | "
            f"수집={collected_days}거래일 / 목표={pages}"
        )

    return frames


# ================================================================
# 미국 1분봉
# ================================================================

def _usa_exchange_code(ticker: str) -> str:
    # SOXL/SOXS는 AMEX.
    if ticker.upper() in {"SOXL", "SOXS"}:
        return "AMS"
    return "NAS"


def _first_existing(row: Dict[str, Any], names: Iterable[str], default: Any = "") -> Any:
    for name in names:
        if name in row and row[name] not in (None, ""):
            return row[name]
    return default


def _parse_usa_rows_to_df(
    all_rows: List[Dict[str, Any]],
    ticker: str,
    exchange: str,
) -> pd.DataFrame:
    """KIS 해외주식 분봉 응답을 표준 OHLCV DataFrame으로 변환."""
    if not all_rows:
        return pd.DataFrame()

    raw = pd.DataFrame(all_rows)

    def get_series(names: List[str], default: Any = 0) -> pd.Series:
        for name in names:
            if name in raw.columns:
                return raw[name]
        return pd.Series(default, index=raw.index)

    date_s = get_series([
        "xymd", "xymd1", "stck_bsop_date", "date"
    ], "")
    time_s = get_series([
        "xhms", "khms", "stck_cntg_hour", "time"
    ], "")

    date_s = (
        date_s.astype(str)
        .str.replace(r"\D", "", regex=True)
        .str.zfill(8)
    )
    time_s = (
        time_s.astype(str)
        .str.replace(r"\D", "", regex=True)
        .str.zfill(6)
    )

    raw["datetime"] = pd.to_datetime(
        date_s + time_s,
        format="%Y%m%d%H%M%S",
        errors="coerce",
    )

    raw["ticker"] = ticker
    raw["mode"] = "USA"
    raw["name"] = USA_TICKERS.get(ticker, ticker)

    raw["open"] = get_series([
        "open", "open1", "stck_oprc"
    ], 0).map(safe_float)
    raw["high"] = get_series([
        "high", "high1", "stck_hgpr"
    ], 0).map(safe_float)
    raw["low"] = get_series([
        "low", "low1", "stck_lwpr"
    ], 0).map(safe_float)
    raw["close"] = get_series([
        "last", "clos", "close", "stck_prpr"
    ], 0).map(safe_float)
    raw["volume"] = get_series([
        "tvol", "volume", "cntg_vol", "acml_vol"
    ], 0).map(safe_int)

    keep = [
        "datetime", "ticker", "mode", "name",
        "open", "high", "low", "close", "volume",
    ]
    for col in keep:
        if col not in raw.columns:
            raw[col] = 0

    df = raw[keep].copy()
    df = df.dropna(subset=["datetime"])
    df = df.sort_values("datetime")
    df = df.drop_duplicates(subset=["datetime", "ticker"], keep="last")
    df = df.reset_index(drop=True)

    return df


def fetch_usa_minute_bars(
    ticker: str,
    pages: int = 1,
    until_date: Optional[str] = None,
) -> pd.DataFrame:
    """
    KIS 해외주식 1분봉 조회.

    pages는 '120봉 페이지 수'입니다.
    실제 '거래일 수'가 필요하면 fetch_usa_trading_days()를 사용합니다.
    """
    ticker = str(ticker).strip().upper()
    if not ticker or ticker.isdigit():
        return pd.DataFrame()

    try:
        pages = max(1, int(pages))
    except (ValueError, TypeError):
        pages = 1

    if until_date and (
        len(until_date) != 8 or not until_date.isdigit()
    ):
        raise ValueError("until은 YYYYMMDD 형식이어야 합니다.")

    headers = build_headers("HHDFS76950200")
    if not headers:
        return pd.DataFrame()

    url = (
        f"{CONFIG['URL_BASE'].rstrip('/')}/"
        "uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    )
    exchange = _usa_exchange_code(ticker)

    all_rows: List[Dict[str, Any]] = []
    next_flag = ""
    keyb = ""
    pinc = "0"

    for page in range(1, pages + 1):
        params = {
            "AUTH": "",
            "EXCD": exchange,
            "SYMB": ticker,
            "NMIN": "1",
            "PINC": pinc,
            "NEXT": next_flag,
            "NREC": "120",
            "FILL": "",
            "KEYB": keyb,
        }
        try:
            response = kis_request(
                "GET", url, headers=headers,
                params=params, timeout=REQUEST_TIMEOUT,
            )
            data = parse_json_response(response)
            if not data:
                break

            rows = data.get("output2") or []
            if not isinstance(rows, list) or not rows:
                log(f"ℹ️ [USA] {ticker} page={page} 데이터 없음")
                break

            all_rows.extend(rows)

            parsed_times: List[str] = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                d = str(_first_existing(
                    row, ["xymd", "xymd1", "stck_bsop_date", "date"]
                )).strip()
                t = str(_first_existing(
                    row, ["xhms", "khms", "stck_cntg_hour", "time"]
                )).strip()
                d = "".join(ch for ch in d if ch.isdigit())
                t = "".join(ch for ch in t if ch.isdigit())
                if len(d) >= 8 and len(t) >= 6:
                    parsed_times.append(d[:8] + t[:6])

            if not parsed_times:
                log(f"⚠️ [USA] {ticker} page={page} 날짜/시간 해석 실패")
                break

            oldest = min(parsed_times)
            keyb = oldest
            next_flag = "1"
            pinc = "1"

            oldest_date = oldest[:8]
            log(
                f"📥 [USA] {ticker} page={page}/{pages} "
                f"rows={len(rows)} oldest={oldest_date}"
            )

            if until_date and oldest_date <= until_date:
                break

            # 120 미만이면 더 과거 데이터가 없을 가능성이 높다.
            if len(rows) < 120:
                break

        except Exception as e:
            log(f"❌ [USA] {ticker} page={page} 분봉 조회 오류: {e}")
            break

    df = _parse_usa_rows_to_df(all_rows, ticker, exchange)
    if df.empty:
        return df

    log(
        f"📊 [USA] {ticker} 1분봉={len(df)}건 "
        f"pages={pages} exchange={exchange} "
        f"dates={df['datetime'].dt.strftime('%Y%m%d').nunique()}"
    )
    return df


def _existing_usa_dates(ticker: str) -> set:
    """기존 종목별 CSV에서 이미 저장된 거래일 목록을 반환."""
    dates = set()
    pattern = f"USA_{ticker}_*.csv"
    for path in DATA_DIR.glob(pattern):
        stem = path.stem
        prefix = f"USA_{ticker}_"
        if not stem.startswith(prefix):
            continue
        ds = stem[len(prefix):]
        if len(ds) == 8 and ds.isdigit():
            dates.add(ds)
    return dates


def fetch_usa_trading_days(
    ticker: str,
    target_days: int = 100,
    until_date: Optional[str] = None,
) -> pd.DataFrame:
    """
    USA 실제 거래일 기준으로 target_days를 확보한다.

    ★ 수정 핵심
    - 120봉 미만 응답이 와도 즉시 종료하지 않는다.
    - KIS의 해외주식 분봉은 장시간대/페이지 경계에서 부분 페이지가
      반환될 수 있으므로 KEYB/NEXT로 계속 과거를 조회한다.
    - 단, 동일한 oldest timestamp가 반복되면 KEYB가 진행하지 않는 것으로
      판단하여 안전하게 종료한다.
    - 기존 저장 CSV의 거래일도 목표치에 포함한다.
    """
    ticker = str(ticker).strip().upper()
    try:
        target_days = max(1, int(target_days))
    except (TypeError, ValueError):
        target_days = 100

    if until_date and (
        len(str(until_date)) != 8 or not str(until_date).isdigit()
    ):
        raise ValueError("until은 YYYYMMDD 형식이어야 합니다.")

    existing = _existing_usa_dates(ticker)
    log(
        f"🇺🇸 [USA_DAYS] {ticker} 목표={target_days}거래일 "
        f"기존파일={len(existing)}일"
    )

    headers = build_headers("HHDFS76950200")
    if not headers:
        return pd.DataFrame()

    url = (
        f"{CONFIG['URL_BASE'].rstrip('/')}/"
        "uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    )
    exchange = _usa_exchange_code(ticker)

    all_rows: List[Dict[str, Any]] = []
    found_dates = set(existing)

    next_flag = ""
    keyb = ""
    pinc = "0"

    # 100거래일 * 약 8페이지/일(시간외 포함) ≈ 800페이지.
    # API 구조가 달라져도 충분히 탐색할 수 있도록 넉넉하게 설정.
    max_pages = max(100, target_days * 12 + 60)

    previous_oldest = ""
    previous_oldest_date = ""
    stall_count = 0

    for page in range(1, max_pages + 1):
        params = {
            "AUTH": "",
            "EXCD": exchange,
            "SYMB": ticker,
            "NMIN": "1",
            "PINC": pinc,
            "NEXT": next_flag,
            "NREC": "120",
            "FILL": "",
            "KEYB": keyb,
        }

        try:
            response = kis_request(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=REQUEST_TIMEOUT,
            )
            data = parse_json_response(response)
            if not data:
                log(f"ℹ️ [USA_DAYS] {ticker} page={page} 응답 없음")
                break

            if str(data.get("rt_cd", "0")) not in ("0", ""):
                log(
                    f"❌ [USA_DAYS] {ticker} page={page} "
                    f"rt_cd={data.get('rt_cd')} msg={data.get('msg1', '')}"
                )
                break

            rows = data.get("output2") or []
            if not isinstance(rows, list) or not rows:
                log(f"ℹ️ [USA_DAYS] {ticker} page={page} 데이터 없음")
                break

            all_rows.extend(rows)

            parsed_times: List[str] = []
            page_dates: set[str] = set()

            for row in rows:
                if not isinstance(row, dict):
                    continue

                d = str(_first_existing(
                    row,
                    ["xymd", "xymd1", "stck_bsop_date", "date"],
                )).strip()
                t = str(_first_existing(
                    row,
                    ["xhms", "khms", "stck_cntg_hour", "time"],
                )).strip()

                d = "".join(ch for ch in d if ch.isdigit())
                t = "".join(ch for ch in t if ch.isdigit())

                if len(d) >= 8 and len(t) >= 6:
                    stamp = d[:8] + t[:6]
                    parsed_times.append(stamp)
                    page_dates.add(d[:8])
                    found_dates.add(d[:8])

            if not parsed_times:
                log(
                    f"⚠️ [USA_DAYS] {ticker} page={page} "
                    f"날짜/시간 해석 실패"
                )
                break

            oldest = min(parsed_times)
            newest = max(parsed_times)
            oldest_date = oldest[:8]
            newest_date = newest[:8]

            # ★ KEYB 진행성 검사
            # KIS가 동일한 페이지를 반복 반환하면 더 이상 과거로 못 내려간다.
            if oldest == previous_oldest:
                stall_count += 1
            else:
                stall_count = 0

            previous_oldest = oldest
            previous_oldest_date = oldest_date

            keyb = oldest
            next_flag = "1"
            pinc = "1"

            log(
                f"📥 [USA_DAYS] {ticker} page={page}/{max_pages} "
                f"rows={len(rows)} range={newest}~{oldest} "
                f"page_dates={sorted(page_dates)[0] if page_dates else newest_date}~"
                f"{sorted(page_dates)[-1] if page_dates else oldest_date} "
                f"거래일={len(found_dates)}/{target_days}"
            )

            if len(found_dates) >= target_days:
                log(
                    f"✅ [USA_DAYS] {ticker} 목표 {target_days}거래일 달성 "
                    f"→ page={page}에서 조기 종료"
                )
                break

            if until_date and oldest_date <= until_date:
                log(
                    f"ℹ️ [USA_DAYS] {ticker} until={until_date} 도달 "
                    f"→ page={page}에서 종료"
                )
                break

            # ★ 중요: rows < 120이어도 종료하지 않는다.
            # 부분 페이지 뒤에 이전 거래일 데이터가 계속 있을 수 있다.
            if len(rows) < 120:
                log(
                    f"ℹ️ [USA_DAYS] {ticker} page={page} "
                    f"rows={len(rows)} 부분 페이지 → 과거 계속 조회"
                )

            if stall_count >= 3:
                log(
                    f"⚠️ [USA_DAYS] {ticker} KEYB 정체 "
                    f"oldest={oldest} 3회 반복 → 안전 종료"
                )
                break

        except Exception as e:
            log(
                f"❌ [USA_DAYS] {ticker} page={page} "
                f"분봉 조회 오류: {e}"
            )
            break

    df = _parse_usa_rows_to_df(all_rows, ticker, exchange)
    if df.empty:
        log(f"❌ [USA_DAYS] {ticker} 반환 데이터 없음")
        return df

    actual_dates = set(
        df["datetime"].dt.strftime("%Y%m%d").dropna().unique()
    )
    merged_dates = existing | actual_dates

    log(
        f"🏁 [USA_DAYS] {ticker} 이번조회={len(actual_dates)}일 "
        f"기존포함={len(merged_dates)}일 "
        f"조회범위={df['datetime'].min()} ~ {df['datetime'].max()}"
    )

    if len(merged_dates) < target_days:
        log(
            f"⚠️ [USA_DAYS] {ticker} 목표 미달: "
            f"{len(merged_dates)}/{target_days}거래일"
        )
        log(
            f"⚠️ 마지막 oldest={previous_oldest_date or '없음'} | "
            "KIS 연속조회(KEYB/NEXT)가 같은 시점에서 정체됐는지 확인하세요."
        )

    return df


# ================================================================
# CSV 저장
# ================================================================

def ticker_csv_path(mode: str, ticker: str, date_str: str) -> Path:
    return DATA_DIR / f"{mode}_{ticker}_{date_str}.csv"


def save_ticker_csv(df: pd.DataFrame) -> Optional[Path]:
    if df is None or df.empty:
        return None

    mode = str(df.iloc[0]["mode"])
    ticker = str(df.iloc[0]["ticker"])
    date_str = str(
        pd.to_datetime(df["datetime"].min()).strftime("%Y%m%d")
    )

    path = ticker_csv_path(mode, ticker, date_str)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 기존 파일이 있으면 병합 후 중복 제거.
    if path.exists():
        try:
            old = pd.read_csv(path, parse_dates=["datetime"])
            df = pd.concat([old, df], ignore_index=True)
        except Exception as e:
            log(f"⚠️ [CSV] 기존 파일 읽기 실패 → 새 데이터 사용: {path} | {e}")

    df = df.drop_duplicates(
        subset=["datetime", "ticker"],
        keep="last",
    )
    df = df.sort_values("datetime")

    df.to_csv(
        path,
        index=False,
        encoding="utf-8-sig",
        date_format="%Y-%m-%d %H:%M:%S",
    )

    log(f"💾 [CSV] 저장 완료 | {path.name} | rows={len(df)}")
    return path


def save_combined_csv(frames: List[pd.DataFrame]) -> Optional[Path]:
    valid = [df for df in frames if df is not None and not df.empty]
    if not valid:
        return None

    df = pd.concat(valid, ignore_index=True)
    df = df.drop_duplicates(
        subset=["datetime", "ticker"],
        keep="last",
    )
    df = df.sort_values(["datetime", "mode", "ticker"])

    path = DATA_DIR / "KIS_1MIN_ALL.csv"

    if path.exists():
        try:
            old = pd.read_csv(path, parse_dates=["datetime"])
            df = pd.concat([old, df], ignore_index=True)
            df = df.drop_duplicates(
                subset=["datetime", "ticker"],
                keep="last",
            )
            df = df.sort_values(["datetime", "mode", "ticker"])
        except Exception as e:
            log(f"⚠️ [CSV] 통합 파일 기존 데이터 읽기 실패: {e}")

    df.to_csv(
        path,
        index=False,
        encoding="utf-8-sig",
        date_format="%Y-%m-%d %H:%M:%S",
    )

    log(f"💾 [CSV] 통합 저장 완료 | rows={len(df)}")
    return path


# ================================================================
# 수집 실행
# ================================================================

def collect_kor(
    date_str: Optional[str] = None,
    ticker: Optional[str] = None,
) -> List[pd.DataFrame]:
    date_str = date_str or datetime.now().strftime("%Y%m%d")
    tickers = [ticker] if ticker else list(KOR_TICKERS.keys())

    frames: List[pd.DataFrame] = []

    for code in tickers:
        df = fetch_kor_minute_bars(
            code,
            date_yyyymmdd=date_str,
        )
        if not df.empty:
            # 하루 단위 파일이므로 해당 날짜만 저장.
            df = df[
                df["datetime"].dt.strftime("%Y%m%d") == date_str
            ].copy()
            if not df.empty:
                save_ticker_csv(df)
                frames.append(df)

    return frames


def collect_usa(
    pages: int = 1,
    ticker: Optional[str] = None,
    until_date: Optional[str] = None,
    days: Optional[int] = None,
) -> List[pd.DataFrame]:
    tickers = [ticker] if ticker else list(USA_TICKERS.keys())
    frames: List[pd.DataFrame] = []

    for code in tickers:
        if days is not None:
            df = fetch_usa_trading_days(
                code,
                target_days=days,
                until_date=until_date,
            )
        else:
            df = fetch_usa_minute_bars(
                code,
                pages=pages,
                until_date=until_date,
            )

        if df.empty:
            continue

        df["date_str"] = df["datetime"].dt.strftime("%Y%m%d")
        for date_str, day_df in df.groupby("date_str"):
            day_df = day_df.drop(columns=["date_str"])
            save_ticker_csv(day_df)

        frames.append(df.drop(columns=["date_str"]))

    return frames


def collect_once(
    mode: str = "ALL",
    kor_date: Optional[str] = None,
    usa_pages: int = 1,
    usa_until: Optional[str] = None,
    usa_days: Optional[int] = None,
) -> None:
    mode = mode.upper().strip()
    frames: List[pd.DataFrame] = []

    log(
        f"🚀 [COLLECT] 시작 | mode={mode} | "
        f"KOR_DATE={kor_date or 'today'} | USA_PAGES={usa_pages}"
    )

    if mode in ("KOR", "ALL"):
        frames.extend(
            collect_kor(
                date_str=kor_date,
            )
        )

    if mode in ("USA", "ALL"):
        frames.extend(
            collect_usa(
                pages=usa_pages,
                until_date=usa_until,
                days=usa_days,
            )
        )

    save_combined_csv(frames)

    log(
        f"✅ [COLLECT] 완료 | frames={len(frames)} | "
        f"API_CALLS={KIS_REQUEST_COUNT}"
    )


# ================================================================
# 실시간 수집 루프
# ================================================================

def run_loop(
    mode: str = "ALL",
    interval: int = 30,
) -> None:
    interval = max(10, int(interval))

    log(
        "▶️ [LOOP] 1분봉 CSV 수집 시작 | "
        f"mode={mode} | interval={interval}s"
    )
    log("🛑 [LOOP] 주문 기능 없음 — 시세 수집만 수행")

    while True:
        started = time.monotonic()

        try:
            # 실시간 모드에서는 최신 분봉만 갱신하면 되므로
            # USA pages=1을 사용한다.
            collect_once(
                mode=mode,
                kor_date=datetime.now().strftime("%Y%m%d"),
                usa_pages=1,
            )
        except KeyboardInterrupt:
            log("🛑 [LOOP] 사용자에 의해 종료")
            break
        except Exception as e:
            log(f"❌ [LOOP] 수집 오류: {e}")

        elapsed = time.monotonic() - started
        sleep_sec = max(1.0, interval - elapsed)

        log(
            f"⏳ [LOOP] 다음 수집까지 {sleep_sec:.1f}초"
        )

        try:
            time.sleep(sleep_sec)
        except KeyboardInterrupt:
            log("🛑 [LOOP] 사용자에 의해 종료")
            break


# ================================================================
# CLI
# ================================================================

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="한국투자증권 KOR/USA 1분봉 CSV Collector"
    )

    parser.add_argument(
        "--mode",
        choices=["KOR", "USA", "ALL"],
        default="ALL",
        help="수집 대상",
    )

    parser.add_argument(
        "--once",
        action="store_true",
        help="1회 수집 후 종료",
    )

    parser.add_argument(
        "--loop",
        action="store_true",
        help="반복 수집",
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=30,
        help="반복 수집 간격(초), 기본 30초",
    )

    parser.add_argument(
        "--date",
        dest="date_str",
        default=None,
        help="국내 조회 날짜 YYYYMMDD",
    )

    parser.add_argument(
        "--ticker",
        default=None,
        help="특정 종목만 수집 (예: 069500 또는 SOXL)",
    )

    parser.add_argument(
        "--pages",
        type=int,
        default=1,
        help=(
            "기본/USA=API 페이지 수(1회 최대 120건), "
            "KOR=과거 거래일 수. USA는 --days 사용 권장"
        ),
    )

    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help=(
            "실제 거래일 수 기준 과거 데이터 수집. "
            "USA에서 사용 권장 (예: --days 100)"
        ),
    )

    parser.add_argument(
        "--until",
        dest="until_date",
        default=None,
        help="미국 데이터를 이 날짜까지 내려가며 수집 YYYYMMDD",
    )

    parser.add_argument(
        "--config",
        default=None,
        help="사용할 config.json 경로",
    )

    return parser


def main() -> int:
    global CONFIG, CONFIG_PATH, DATA_DIR, LOG_FILE

    parser = build_parser()
    args = parser.parse_args()

    if args.config:
        CONFIG_PATH = Path(args.config).expanduser().resolve()
        CONFIG = load_config()

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # ticker를 지정한 경우 mode 자동 보정.
    mode = args.mode
    if args.ticker:
        ticker = args.ticker.strip().upper()
        if ticker in USA_TICKERS:
            mode = "USA"
        elif ticker in KOR_TICKERS:
            mode = "KOR"

    log("=" * 70)
    log("📥 KIS CSV COLLECTOR 시작")
    log(f"CONFIG={CONFIG_PATH}")
    log(f"DATA_DIR={DATA_DIR}")
    log(f"MODE={mode}")
    log("⚠️ 이 프로그램은 주문/매매를 수행하지 않습니다.")
    log("=" * 70)

    try:
        if args.ticker:
            if mode == "KOR":
                if args.date_str:
                    frames = collect_kor(
                        date_str=args.date_str,
                        ticker=args.ticker.strip(),
                    )
                else:
                    frames = collect_kor_pages(
                        pages=args.pages,
                        ticker=args.ticker.strip(),
                    )
            else:
                frames = collect_usa(
                    pages=args.pages,
                    ticker=args.ticker.strip(),
                    until_date=args.until_date,
                    days=args.days,
                )
            save_combined_csv(frames)

        elif args.loop:
            run_loop(
                mode=mode,
                interval=args.interval,
            )

        else:
            # --once가 없어도 기본 동작은 1회 수집.
            collect_once(
                mode=mode,
                kor_date=args.date_str,
                usa_pages=max(1, args.pages),
                usa_until=args.until_date,
                usa_days=args.days,
            )

    except KeyboardInterrupt:
        log("🛑 종료")
        return 0
    except Exception as e:
        log(f"❌ 치명적 오류: {e}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
