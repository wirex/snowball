#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Databento NQ HTTP API 1일 테스트
- databento Python SDK / pyarrow 불필요
- requests만 사용
- config.json의 DATABENTO_API_KEY 사용
- CME Globex NQ parent symbol
- 1분 OHLCV
- JSON Lines 응답을 직접 CSV로 저장

실행:
    python3 test_databento_nq_http.py
"""

import csv
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"
OUTPUT_FILE = BASE_DIR / "nq_test_1day.csv"

API_URL = "https://hist.databento.com/v0/timeseries.get_range"
DATASET = "GLBX.MDP3"
SYMBOL = "NQ.FUT"
SCHEMA = "ohlcv-1m"


def log(msg):
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def load_key():
    if not CONFIG_FILE.exists():
        raise FileNotFoundError(f"config.json 없음: {CONFIG_FILE}")

    with CONFIG_FILE.open("r", encoding="utf-8") as f:
        cfg = json.load(f)

    key = str(cfg.get("DATABENTO_API_KEY", "")).strip()

    if not key:
        raise RuntimeError("config.json에 DATABENTO_API_KEY가 없습니다.")

    return key


def main():
    log("=" * 72)
    log("📡 DATABENTO NQ HTTP API TEST")
    log(f"API={API_URL}")
    log(f"DATASET={DATASET}")
    log(f"SYMBOL={SYMBOL}")
    log(f"SCHEMA={SCHEMA}")

    try:
        api_key = load_key()
        log(f"🔑 KEY={api_key[:8]}... | LEN={len(api_key)}")
    except Exception as e:
        log(f"❌ KEY 오류: {e}")
        return 1

    # 최근 완료된 UTC 하루를 테스트.
    end_dt = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start_dt = end_dt - timedelta(days=1)

    params = {
        "dataset": DATASET,
        "symbols": SYMBOL,
        "schema": SCHEMA,
        "stype_in": "parent",
        "start": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "encoding": "json",
        "pretty_px": "true",
        "pretty_ts": "true",
        "map_symbols": "true",
    }

    body = urlencode(params).encode("utf-8")

    # Databento HTTP Historical API:
    # Basic Auth username=API KEY, password=empty.
    import base64
    auth = base64.b64encode(f"{api_key}:".encode()).decode()

    req = Request(
        API_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )

    log(
        f"📅 WINDOW={params['start']} ~ {params['end']}"
    )
    log("🚀 요청 시작...")

    try:
        with urlopen(req, timeout=60) as response:
            raw = response.read()

        log(f"✅ HTTP {response.status}")
        log(f"📦 response bytes={len(raw):,}")

    except HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        log(f"❌ HTTP {e.code}")
        log(detail[:3000])
        return 2

    except URLError as e:
        log(f"❌ 네트워크 오류: {e}")
        return 3

    except Exception as e:
        log(f"❌ 요청 실패: {type(e).__name__}: {e}")
        return 4

    text = raw.decode("utf-8", errors="replace").strip()

    if not text:
        log("⚠️ 응답 데이터가 0건입니다.")
        log("→ 날짜/거래일 또는 CME 데이터 권한을 확인하세요.")
        return 5

    rows = []

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        # pretty JSON 응답에서 OHLCV 필드를 직접 추출.
        row = {
            "ts_event": obj.get("ts_event") or obj.get("ts_recv"),
            "open": obj.get("open"),
            "high": obj.get("high"),
            "low": obj.get("low"),
            "close": obj.get("close"),
            "volume": obj.get("volume"),
            "symbol": obj.get("symbol") or SYMBOL,
        }

        if row["ts_event"] is not None:
            rows.append(row)

    log(f"📊 parsed rows={len(rows):,}")

    if not rows:
        log("⚠️ JSON 응답은 받았지만 OHLCV row를 찾지 못했습니다.")
        log("응답 앞부분:")
        print(text[:3000])
        return 6

    with OUTPUT_FILE.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "ts_event",
                "symbol",
                "open",
                "high",
                "low",
                "close",
                "volume",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    log(f"💾 CSV 저장: {OUTPUT_FILE}")
    log("-" * 72)
    log("첫 5개:")
    for row in rows[:5]:
        log(str(row))

    log("-" * 72)
    log("🎉 NQ HTTP API 테스트 성공")
    log("다음 단계: NQ 100거래일 1분봉 수집기로 확장")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
