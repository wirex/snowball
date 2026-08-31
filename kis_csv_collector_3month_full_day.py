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

4) 미국 최근 분봉을 최대 10페이지 수집
    python3 kis_csv_collector.py --mode USA --pages 10

5) 미국 최근 데이터를 특정 날짜까지 내려가며 수집
    python3 kis_csv_collector.py --mode USA --until 20260828

6) 최근 3개월 국내 + 미국 1분봉 수집
    python3 kis_csv_collector.py --history-months 3

7) 최근 3개월 KOR만 수집
    python3 kis_csv_collector.py --history-months 3 --mode KOR

8) 최근 3개월 USA만 수집
    python3 kis_csv_collector.py --history-months 3 --mode USA

주의
----
KIS 공식 API 기준으로 국내 주식 일별분봉조회는 1회 최대 120건이며,
과거 날짜 조회가 가능합니다. 이 버전은 하루 전체를 얻기 위해
여러 기준시각으로 반복 조회하여 병합합니다. 미국 해외주식 분봉조회는 1회 최대 120건이며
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

def _fetch_kor_minute_window(
    ticker: str,
    date_yyyymmdd: str,
    input_time: str,
) -> pd.DataFrame:
    """국내 1분봉 API를 특정 기준시각으로 1회 조회합니다."""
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
        if not isinstance(rows, list) or not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows)
        if df.empty:
            return df

        if "stck_bsop_date" not in df.columns or "stck_cntg_hour" not in df.columns:
            log(
                f"⚠️ [KOR] {ticker} {date_yyyymmdd} "
                f"필수 시간 필드 없음"
            )
            return pd.DataFrame()

        df["datetime"] = (
            df["stck_bsop_date"].astype(str).str.zfill(8)
            + df["stck_cntg_hour"].astype(str).str.zfill(6)
        )
        df["datetime"] = pd.to_datetime(
            df["datetime"],
            format="%Y%m%d%H%M%S",
            errors="coerce",
        )

        df["ticker"] = ticker
        df["mode"] = "KOR"
        df["name"] = KOR_TICKERS.get(ticker, ticker)

        for source, target, converter in [
            ("stck_oprc", "open", safe_float),
            ("stck_hgpr", "high", safe_float),
            ("stck_lwpr", "low", safe_float),
            ("stck_prpr", "close", safe_float),
            ("cntg_vol", "volume", safe_int),
        ]:
            if source in df.columns:
                df[target] = df[source].map(converter)
            else:
                df[target] = 0

        keep = [
            "datetime", "ticker", "mode", "name",
            "open", "high", "low", "close", "volume",
        ]
        df = df[keep].copy()
        df = df.dropna(subset=["datetime"])
        df = df[
            df["datetime"].dt.strftime("%Y%m%d") == date_yyyymmdd
        ].copy()
        df = df.drop_duplicates(
            subset=["datetime", "ticker"],
            keep="last",
        )
        return df.sort_values("datetime").reset_index(drop=True)

    except Exception as e:
        log(
            f"❌ [KOR] {ticker} {date_yyyymmdd} "
            f"input_time={input_time} 오류: {e}"
        )
        return pd.DataFrame()


def fetch_kor_minute_bars(
    ticker: str,
    date_yyyymmdd: Optional[str] = None,
    input_time: str = "235959",
) -> pd.DataFrame:
    """
    국내 1분봉 하루 전체 수집.

    KIS 국내 일별분봉조회는 1회 최대 120건이므로,
    2시간 안팎으로 겹치는 기준시각을 여러 번 조회한 뒤
    datetime 기준으로 병합합니다.

    09:00~15:30 정규장 전체를 보존하는 것이 목적입니다.
    """
    ticker = str(ticker).strip()
    date_yyyymmdd = date_yyyymmdd or datetime.now().strftime("%Y%m%d")

    if len(date_yyyymmdd) != 8 or not date_yyyymmdd.isdigit():
        raise ValueError("date는 YYYYMMDD 형식이어야 합니다.")

    # 각 호출이 120건을 반환하므로 4개 구간으로 겹쳐 수집합니다.
    window_times = [
        "103000",
        "123000",
        "143000",
        "153000",
    ]

    frames: List[pd.DataFrame] = []

    for window_time in window_times:
        df = _fetch_kor_minute_window(
            ticker,
            date_yyyymmdd,
            window_time,
        )
        if not df.empty:
            frames.append(df)

    if not frames:
        log(
            f"⚠️ [KOR] {ticker} {date_yyyymmdd} "
            f"1분봉 데이터 없음"
        )
        return pd.DataFrame()

    df = pd.concat(frames, ignore_index=True)
    df = df.drop_duplicates(
        subset=["datetime", "ticker"],
        keep="last",
    )
    df = df.sort_values("datetime").reset_index(drop=True)

    # KRX 정규장만 보관.
    market_open = datetime.strptime("09:00:00", "%H:%M:%S").time()
    market_close = datetime.strptime("15:30:00", "%H:%M:%S").time()

    df = df[
        (df["datetime"].dt.strftime("%Y%m%d") == date_yyyymmdd)
        & (df["datetime"].dt.time >= market_open)
        & (df["datetime"].dt.time <= market_close)
    ].copy()

    df = df.reset_index(drop=True)

    log(
        f"📊 [KOR] {ticker} {date_yyyymmdd} "
        f"하루전체 1분봉={len(df)}건 | windows={len(window_times)}"
    )

    return df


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


def fetch_usa_minute_bars(
    ticker: str,
    pages: int = 1,
    until_date: Optional[str] = None,
) -> pd.DataFrame:
    """
    KIS 해외주식 분봉조회.

    TR_ID:
        HHDFS76950200

    API:
        /uapi/overseas-price/v1/quotations/inquire-time-itemchartprice

    1회 최대 120건.
    다음 조회:
        NEXT=1
        PINC=1
        KEYB=직전 응답의 마지막 분봉 기준시간

    pages를 늘리면 과거 방향으로 내려간다.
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
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=REQUEST_TIMEOUT,
            )

            data = parse_json_response(response)
            if not data:
                break

            rows = data.get("output2") or []
            if not isinstance(rows, list) or not rows:
                log(
                    f"ℹ️ [USA] {ticker} page={page} 데이터 없음"
                )
                break

            all_rows.extend(rows)

            # 마지막 행의 시간으로 다음 페이지 KEYB를 만든다.
            # 응답 방향이 달라도 실제 날짜/시간을 추출해 정렬한 뒤
            # 가장 과거 시점을 사용한다.
            parsed_times: List[str] = []

            for row in rows:
                if not isinstance(row, dict):
                    continue

                d = str(
                    _first_existing(
                        row,
                        ["xymd", "xymd1", "stck_bsop_date", "date"],
                    )
                ).strip()
                t = str(
                    _first_existing(
                        row,
                        ["xhms", "khms", "stck_cntg_hour", "time"],
                    )
                ).strip()

                d = "".join(ch for ch in d if ch.isdigit())
                t = "".join(ch for ch in t if ch.isdigit())

                if len(d) >= 8 and len(t) >= 6:
                    parsed_times.append(
                        d[:8] + t[:6]
                    )

            if parsed_times:
                oldest = min(parsed_times)
                keyb = oldest
            else:
                keyb = ""

            # 다음 페이지부터 전일 포함.
            next_flag = "1"
            pinc = "1"

            if until_date and parsed_times:
                oldest_date = min(parsed_times)[:8]
                if oldest_date <= until_date:
                    break

            # 120건 미만이면 더 내려갈 데이터가 없을 가능성이 높다.
            if len(rows) < 120:
                break

        except Exception as e:
            log(
                f"❌ [USA] {ticker} page={page} "
                f"분봉 조회 오류: {e}"
            )
            break

    if not all_rows:
        return pd.DataFrame()

    df = pd.DataFrame(all_rows)

    # ------------------------------------------------------------
    # 해외 API 필드명은 버전/응답에 따라 약간 다를 수 있으므로
    # 여러 후보를 허용한다.
    # ------------------------------------------------------------

    def get_series(names: List[str], default: Any = 0) -> pd.Series:
        for name in names:
            if name in df.columns:
                return df[name]
        return pd.Series(default, index=df.index)

    date_s = get_series([
        "xymd",
        "xymd1",
        "stck_bsop_date",
        "date",
    ], "")

    time_s = get_series([
        "xhms",
        "khms",
        "stck_cntg_hour",
        "time",
    ], "")

    date_s = date_s.astype(str).str.replace(r"\D", "", regex=True).str.zfill(8)
    time_s = time_s.astype(str).str.replace(r"\D", "", regex=True).str.zfill(6)

    df["datetime"] = pd.to_datetime(
        date_s + time_s,
        format="%Y%m%d%H%M%S",
        errors="coerce",
    )

    df["ticker"] = ticker
    df["mode"] = "USA"
    df["name"] = USA_TICKERS.get(ticker, ticker)

    df["open"] = get_series([
        "open",
        "open1",
        "stck_oprc",
    ], 0).map(safe_float)

    df["high"] = get_series([
        "high",
        "high1",
        "stck_hgpr",
    ], 0).map(safe_float)

    df["low"] = get_series([
        "low",
        "low1",
        "stck_lwpr",
    ], 0).map(safe_float)

    df["close"] = get_series([
        "last",
        "clos",
        "close",
        "stck_prpr",
    ], 0).map(safe_float)

    df["volume"] = get_series([
        "tvol",
        "volume",
        "cntg_vol",
        "acml_vol",
    ], 0).map(safe_int)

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

    if until_date:
        df = df[
            df["datetime"].dt.strftime("%Y%m%d") >= until_date
        ].copy()

    log(
        f"📊 [USA] {ticker} 1분봉={len(df)}건 "
        f"pages={pages} exchange={exchange}"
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
) -> List[pd.DataFrame]:
    tickers = [ticker] if ticker else list(USA_TICKERS.keys())

    frames: List[pd.DataFrame] = []

    for code in tickers:
        df = fetch_usa_minute_bars(
            code,
            pages=pages,
            until_date=until_date,
        )
        if df.empty:
            continue

        # 여러 날짜가 섞여 있으면 날짜별로 저장.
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
            )
        )

    save_combined_csv(frames)

    log(
        f"✅ [COLLECT] 완료 | frames={len(frames)} | "
        f"API_CALLS={KIS_REQUEST_COUNT}"
    )



# ================================================================
# 과거 1분봉 대량 수집
# ================================================================

def collect_history(
    months: int = 3,
    mode: str = "KOR",
    end_date: Optional[str] = None,
) -> None:
    """
    최근 N개월의 1분봉을 자동 수집합니다.

    KOR:
        날짜별로 KIS 국내 일별분봉 API를 호출합니다.
        069500 / 114800 각각 하루씩 저장합니다.

    USA:
        해외 분봉 API의 페이지 연속조회를 이용하여
        최근 N개월 전까지 내려가며 수집합니다.

    저장 방식:
        기존 일자별 CSV에 병합하므로 중복 실행해도
        동일 timestamp가 중복되지 않습니다.

    주의:
        KIS API의 실제 과거 분봉 보관 범위/권한에 따라
        3개월 전체가 반환되지 않을 수 있습니다.
    """

    try:
        months = max(1, int(months))
    except (ValueError, TypeError):
        months = 3

    mode = str(mode).strip().upper()

    if mode not in ("KOR", "USA", "ALL"):
        raise ValueError("history mode는 KOR / USA / ALL 중 하나여야 합니다.")

    if end_date:
        if len(end_date) != 8 or not end_date.isdigit():
            raise ValueError("end_date는 YYYYMMDD 형식이어야 합니다.")
        end_dt = datetime.strptime(end_date, "%Y%m%d")
    else:
        end_dt = datetime.now()

    # 정확한 '월' 계산을 위해 30일 근사가 아니라 달력 기준으로 계산.
    start_year = end_dt.year
    start_month = end_dt.month - months

    while start_month <= 0:
        start_month += 12
        start_year -= 1

    # 같은 일(day)이 존재하지 않는 달은 해당 월의 마지막 날 사용.
    import calendar
    start_day = min(
        end_dt.day,
        calendar.monthrange(start_year, start_month)[1],
    )

    start_dt = datetime(
        start_year,
        start_month,
        start_day,
    )

    log("=" * 70)
    log(
        f"📚 [HISTORY] 최근 {months}개월 1분봉 수집 시작 | "
        f"{start_dt:%Y%m%d} ~ {end_dt:%Y%m%d} | mode={mode}"
    )
    log("⚠️ 주문/매매 기능 없음 — 과거 시세 CSV 수집만 수행")
    log("=" * 70)

    total_frames: List[pd.DataFrame] = []

    # ------------------------------------------------------------
    # KOR
    # ------------------------------------------------------------
    if mode in ("KOR", "ALL"):
        current = start_dt

        while current.date() <= end_dt.date():

            # 토/일은 API 호출하지 않는다.
            if current.weekday() < 5:
                date_str = current.strftime("%Y%m%d")

                for ticker in KOR_TICKERS:
                    try:
                        df = fetch_kor_minute_bars(
                            ticker,
                            date_yyyymmdd=date_str,
                        )

                        if not df.empty:
                            day_df = df[
                                df["datetime"].dt.strftime("%Y%m%d")
                                == date_str
                            ].copy()

                            if not day_df.empty:
                                if len(day_df) < 300:
                                    log(
                                        f"⚠️ [HISTORY-KOR] {date_str} {ticker} "
                                        f"수집봉수={len(day_df)} "
                                        f"— 하루 전체가 아닐 가능성"
                                    )
                                else:
                                    log(
                                        f"✅ [HISTORY-KOR] {date_str} {ticker} "
                                        f"전체장 데이터 확인={len(day_df)}봉"
                                    )

                                save_ticker_csv(day_df)
                                total_frames.append(day_df)

                    except Exception as e:
                        log(
                            f"❌ [HISTORY-KOR] "
                            f"{date_str} {ticker} 오류: {e}"
                        )

            current += timedelta(days=1)

        log("✅ [HISTORY-KOR] 국내 과거 데이터 수집 완료")

    # ------------------------------------------------------------
    # USA
    # ------------------------------------------------------------
    if mode in ("USA", "ALL"):

        # 해외 API는 페이지 단위로 과거 방향으로 이동.
        # 1페이지=최대 120분봉이므로 3개월을 확보하려면
        # 상당수 페이지가 필요할 수 있다.
        #
        # 넉넉하게 날짜 차이에 따라 페이지 수를 계산한다.
        days = max(
            1,
            (end_dt.date() - start_dt.date()).days + 1,
        )

        # 미국 정규장 약 390분/일.
        # 120건/페이지이므로 약 3.25페이지/거래일.
        # 휴장일/프리마켓 등을 고려해 여유를 둔다.
        estimated_pages = max(
            5,
            int(days * 4),
        )

        until_str = start_dt.strftime("%Y%m%d")

        log(
            f"🇺🇸 [HISTORY-USA] 목표={until_str} "
            f"| 예상 pages={estimated_pages}"
        )

        for ticker in USA_TICKERS:

            try:
                df = fetch_usa_minute_bars(
                    ticker,
                    pages=estimated_pages,
                    until_date=until_str,
                )

                if not df.empty:

                    # start_date 이전 데이터는 제거.
                    df = df[
                        df["datetime"] >= pd.Timestamp(start_dt)
                    ].copy()

                    # end_date 이후 데이터도 제거.
                    df = df[
                        df["datetime"] < (
                            pd.Timestamp(end_dt.date())
                            + pd.Timedelta(days=1)
                        )
                    ].copy()

                    if not df.empty:
                        df["date_str"] = (
                            df["datetime"]
                            .dt.strftime("%Y%m%d")
                        )

                        for date_str, day_df in df.groupby("date_str"):
                            day_df = day_df.drop(
                                columns=["date_str"]
                            )
                            save_ticker_csv(day_df)
                            total_frames.append(day_df)

            except Exception as e:
                log(
                    f"❌ [HISTORY-USA] {ticker} 오류: {e}"
                )

        log("✅ [HISTORY-USA] 미국 과거 데이터 수집 완료")

    # ------------------------------------------------------------
    # 통합 CSV
    # ------------------------------------------------------------
    save_combined_csv(total_frames)

    log("=" * 70)
    log(
        f"🏁 [HISTORY] 최근 {months}개월 수집 완료 | "
        f"frames={len(total_frames)} | "
        f"API_CALLS={KIS_REQUEST_COUNT}"
    )
    log(f"📁 DATA_DIR={DATA_DIR}")
    log("=" * 70)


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
        help="미국 분봉 페이지 수, 1회 최대 120건",
    )

    parser.add_argument(
        "--until",
        dest="until_date",
        default=None,
        help="미국 데이터를 이 날짜까지 내려가며 수집 YYYYMMDD",
    )

    parser.add_argument(
        "--history-months",
        type=int,
        default=None,
        help=(
            "최근 N개월 과거 1분봉 수집. "
            "예: --history-months 3"
        ),
    )

    parser.add_argument(
        "--history-end",
        default=None,
        help=(
            "과거 수집 종료일 YYYYMMDD. "
            "생략하면 오늘."
        ),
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
        # --------------------------------------------------------
        # 최근 N개월 과거 데이터 수집
        # --------------------------------------------------------
        if args.history_months is not None:
            collect_history(
                months=args.history_months,
                mode=mode,
                end_date=args.history_end,
            )

        elif args.ticker:
            if mode == "KOR":
                frames = collect_kor(
                    date_str=args.date_str,
                    ticker=args.ticker.strip(),
                )
            else:
                frames = collect_usa(
                    pages=args.pages,
                    ticker=args.ticker.strip(),
                    until_date=args.until_date,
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
