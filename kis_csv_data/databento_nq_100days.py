#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Databento NQ 100 거래일 1분봉 수집기
------------------------------------
- databento SDK / pyarrow 불필요
- requests + certifi 사용
- config.json의 DATABENTO_API_KEY 사용
- GLBX.MDP3 / NQ.FUT / parent symbology
- 계약별 데이터를 받은 뒤, 각 분의 "주력 계약"을 선택
- 최근 100 거래일을 날짜별 CSV로 저장
- CME Globex 전체 세션을 수집하고, 나중에 미국 정규장만 백테스트에서 사용 가능

실행:
    python3 databento_nq_100days.py

테스트:
    python3 databento_nq_100days.py --days 5

출력:
    nq_databento_1m/NQ_YYYYMMDD.csv
"""

import argparse
import csv
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import certifi

from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"
DATA_DIR = BASE_DIR / "nq_databento_1m"

API_URL = "https://hist.databento.com/v0/timeseries.get_range"

DATASET = "GLBX.MDP3"
PARENT_SYMBOL = "NQ.FUT"
SCHEMA = "ohlcv-1m"

# NQ 선물의 일반적인 거래일 기준.
# API에는 날짜별 UTC 00:00~다음날 00:00으로 요청한다.
# 실제 유효한 거래일은 결과 row가 있는 날짜로 판정한다.
DEFAULT_DAYS = 100

REQUEST_RETRY = 3
REQUEST_TIMEOUT = 120
REQUEST_SLEEP = 0.5


def log(msg):
    print(
        f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}",
        flush=True,
    )


def load_api_key():
    if not CONFIG_FILE.exists():
        raise FileNotFoundError(f"config.json 없음: {CONFIG_FILE}")

    with CONFIG_FILE.open("r", encoding="utf-8") as f:
        cfg = json.load(f)

    key = str(cfg.get("DATABENTO_API_KEY", "")).strip()

    if not key:
        raise RuntimeError(
            "config.json에 DATABENTO_API_KEY가 없습니다."
        )

    return key


def parse_ts(value):
    if value is None:
        return None

    s = str(value).strip()

    if s.endswith("Z"):
        s = s[:-1] + "+00:00"

    try:
        return datetime.fromisoformat(s)
    except Exception:
        return None


def normalize_price(value):
    if value is None:
        return None

    try:
        return float(value)
    except Exception:
        return None


def normalize_volume(value):
    if value is None:
        return 0

    try:
        return int(float(value))
    except Exception:
        return 0


def fetch_day(api_key, day):
    start_dt = datetime(
        day.year,
        day.month,
        day.day,
        tzinfo=timezone.utc,
    )
    # end_dt = start_dt + timedelta(days=1)
    if day == datetime.now(timezone.utc).date():
        end_dt = datetime.now(timezone.utc) - timedelta(minutes=20)
    else:
        end_dt = start_dt + timedelta(days=1)
        
    params = {
        "dataset": DATASET,
        "symbols": PARENT_SYMBOL,
        "stype_in": "parent",
        "schema": SCHEMA,
        "start": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "encoding": "json",
        "pretty_px": "true",
        "pretty_ts": "true",
        "map_symbols": "true",
    }

    for attempt in range(1, REQUEST_RETRY + 1):
        try:
            response = requests.post(
                API_URL,
                data=params,
                auth=(api_key, ""),
                headers={"Accept": "application/json"},
                timeout=REQUEST_TIMEOUT,
                verify=certifi.where(),
            )

            if response.status_code == 200:
                return response.text

            # Rate limit / temporary server error
            if response.status_code in (429, 500, 502, 503, 504):
                log(
                    f"⚠️ HTTP {response.status_code} "
                    f"| {day} | 재시도 {attempt}/{REQUEST_RETRY}"
                )
                time.sleep(2 * attempt)
                continue

            log(f"❌ HTTP {response.status_code} | {day}")
            log(response.text[:2000])
            return None

        except requests.exceptions.RequestException as e:
            log(
                f"⚠️ 네트워크 오류 | {day} | "
                f"재시도 {attempt}/{REQUEST_RETRY} | {e}"
            )
            time.sleep(2 * attempt)

    return None


def parse_json_lines(text):
    """
    Databento encoding=json 응답은 JSON Lines.
    실제 OHLCV 값은:
        obj["hd"]["ts_event"]
        obj["open"], ...
    """
    rows = []

    for line in text.splitlines():
        line = line.strip()

        if not line:
            continue

        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        hd = obj.get("hd") or {}

        ts_event = hd.get("ts_event") or obj.get("ts_event")
        symbol = obj.get("symbol")

        if not ts_event or not symbol:
            continue

        o = normalize_price(obj.get("open"))
        h = normalize_price(obj.get("high"))
        l = normalize_price(obj.get("low"))
        c = normalize_price(obj.get("close"))
        v = normalize_volume(obj.get("volume"))

        if None in (o, h, l, c):
            continue

        rows.append(
            {
                "ts_event": ts_event,
                "datetime_utc": ts_event,
                "symbol": str(symbol),
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": v,
                "instrument_id": hd.get("instrument_id"),
            }
        )

    return rows


def choose_active_contract(rows):
    """
    NQ.FUT에는 만기별 계약이 함께 올 수 있다.

    기본 선택 원칙:
    1. 각 분(minute)별로 계약을 묶는다.
    2. 해당 분의 거래량이 가장 큰 계약을 우선.
    3. 거래량이 같으면 해당 분의 마지막 close가 있는 계약 중
       가장 최신 만기 쪽을 선택하기 위해 symbol을 정렬.

    실제 백테스트에서는 연속선물(continuous contract) 자체가 아니라
    "거래량이 가장 많은 계약"을 사용한다.

    매우 작은 스프레드/캘린더 스프레드 심볼은 제외한다.
    """
    grouped = defaultdict(list)

    for row in rows:
        symbol = row["symbol"].upper()

        # NQU6-NQZ6 같은 calendar spread 제외.
        if "-" in symbol:
            continue

        # 일반 NQ outright만 허용.
        if not symbol.startswith("NQ"):
            continue

        grouped[row["ts_event"]].append(row)

    selected = []

    for ts_event, candidates in grouped.items():
        if not candidates:
            continue

        candidates.sort(
            key=lambda x: (
                x["volume"],
                x["symbol"],
            ),
            reverse=True,
        )

        selected.append(candidates[0])

    selected.sort(
        key=lambda x: parse_ts(x["ts_event"]) or datetime.min.replace(
            tzinfo=timezone.utc
        )
    )

    return selected


def deduplicate(rows):
    seen = set()
    result = []

    for row in rows:
        key = (
            row["ts_event"],
            row["symbol"],
        )

        if key in seen:
            continue

        seen.add(key)
        result.append(row)

    result.sort(
        key=lambda x: (
            parse_ts(x["ts_event"]) or datetime.min.replace(
                tzinfo=timezone.utc
            ),
            x["symbol"],
        )
    )

    return result


def save_csv(day, rows):
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    outfile = DATA_DIR / f"NQ_{day.strftime('%Y%m%d')}.csv"

    fields = [
        "datetime_utc",
        "symbol",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "instrument_id",
    ]

    with outfile.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()

        for row in rows:
            writer.writerow(
                {
                    "datetime_utc": row["datetime_utc"],
                    "symbol": row["symbol"],
                    "open": f"{row['open']:.5f}",
                    "high": f"{row['high']:.5f}",
                    "low": f"{row['low']:.5f}",
                    "close": f"{row['close']:.5f}",
                    "volume": row["volume"],
                    "instrument_id": row.get("instrument_id", ""),
                }
            )

    return outfile


def collect(days):
    api_key = load_api_key()

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    log("=" * 72)
    log("📡 DATABENTO NQ 1분봉 100거래일 수집기")
    log("=" * 72)
    log(f"DATASET={DATASET}")
    log(f"SYMBOL={PARENT_SYMBOL}")
    log(f"SCHEMA={SCHEMA}")
    log(f"TARGET DAYS={days}")
    log(f"OUTPUT={DATA_DIR}")
    log(f"🔑 KEY={api_key[:8]}... | LEN={len(api_key)}")
    log("-" * 72)

    found_days = 0
    scanned_calendar_days = 0

    # 충분한 달력 범위를 뒤로 탐색.
    # 주말/휴일은 자동으로 row=0 처리한다.
    # day = datetime.now(timezone.utc).date() - timedelta(days=1)
    day = datetime.now(ZoneInfo("America/New_York")).date()

    # 100 거래일 확보에 충분하도록 최대 180 calendar days.
    max_calendar_days = max(days * 2 + 20, 220)

    while found_days < days and scanned_calendar_days < max_calendar_days:
        outfile = DATA_DIR / f"NQ_{day.strftime('%Y%m%d')}.csv"

        # 이미 정상 파일이 있으면 재사용.
        if outfile.exists() and outfile.stat().st_size > 100:
            log(
                f"⏭️ {day} 기존 파일 존재 → 재사용 "
                f"({found_days + 1}/{days})"
            )
            found_days += 1
            day -= timedelta(days=1)
            scanned_calendar_days += 1
            continue

        log(
            f"📥 {day} 요청 "
            f"| 진행 {found_days}/{days}"
        )

        text = fetch_day(api_key, day)

        if text is None:
            log(f"❌ {day} 요청 실패 → 다음 날짜")
            day -= timedelta(days=1)
            scanned_calendar_days += 1
            continue

        raw_rows = parse_json_lines(text)

        if not raw_rows:
            log(f"⚪ {day} 데이터 없음 → 휴장/비거래일")
            day -= timedelta(days=1)
            scanned_calendar_days += 1
            continue

        raw_rows = deduplicate(raw_rows)
        selected = choose_active_contract(raw_rows)

        if not selected:
            log(f"⚪ {day} NQ outright 데이터 없음")
            day -= timedelta(days=1)
            scanned_calendar_days += 1
            continue

        outfile = save_csv(day, selected)

        symbols = sorted(set(r["symbol"] for r in raw_rows))
        selected_symbols = sorted(set(r["symbol"] for r in selected))

        log(
            f"✅ {day} "
            f"| raw={len(raw_rows):,} "
            f"| selected={len(selected):,} "
            f"| contracts={len(symbols)} "
            f"| active={selected_symbols} "
            f"| CSV={outfile.name}"
        )

        first_ts = selected[0]["ts_event"]
        last_ts = selected[-1]["ts_event"]

        log(
            f"   시간={first_ts} ~ {last_ts}"
        )

        found_days += 1
        day -= timedelta(days=1)
        scanned_calendar_days += 1

        time.sleep(REQUEST_SLEEP)

    log("-" * 72)
    log(
        f"🏁 완료: {found_days}/{days} 거래일 "
        f"| scanned={scanned_calendar_days}"
    )

    if found_days < days:
        log(
            "⚠️ 목표 거래일 수를 채우지 못했습니다. "
            "API 데이터 권한/조회기간을 확인하세요."
        )
        return 2

    log(f"💾 저장 위치: {DATA_DIR}")
    log("🎉 NQ 1분봉 수집 완료")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_DAYS,
        help="수집할 거래일 수 (기본 100)",
    )
    args = parser.parse_args()

    if args.days < 1:
        print("--days는 1 이상이어야 합니다.")
        return 1

    return collect(args.days)


if __name__ == "__main__":
    raise SystemExit(main())
