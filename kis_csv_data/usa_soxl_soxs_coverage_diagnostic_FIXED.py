#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from pathlib import Path
import pandas as pd
import numpy as np

DEFAULT_ROOT = Path.home() / "src" / "trading"
DEFAULT_TRADE = DEFAULT_ROOT / "kis_csv_data"

def find_symbol_files(root, symbol):
    root = Path(root)
    if not root.exists():
        return []
    return sorted([
        p for p in root.rglob("*.csv")
        if symbol.upper() in p.name.upper()
    ])

def load_symbol(root, symbol):
    parts = []

    for p in find_symbol_files(root, symbol):
        try:
            x = pd.read_csv(p)

            cmap = {str(c).lower(): c for c in x.columns}

            dt_col = (
                cmap.get("datetime")
                or cmap.get("ts_event")
                or cmap.get("timestamp")
                or cmap.get("date")
            )

            if dt_col is None:
                continue

            required = {}
            for c in ("open", "high", "low", "close"):
                if c in cmap:
                    required[c] = cmap[c]

            if len(required) != 4:
                continue

            y = pd.DataFrame({
                "dt": pd.to_datetime(
                    x[dt_col],
                    errors="coerce",
                    utc=True
                ),
                "open": pd.to_numeric(
                    x[required["open"]], errors="coerce"
                ),
                "high": pd.to_numeric(
                    x[required["high"]], errors="coerce"
                ),
                "low": pd.to_numeric(
                    x[required["low"]], errors="coerce"
                ),
                "close": pd.to_numeric(
                    x[required["close"]], errors="coerce"
                ),
            }).dropna()

            if not y.empty:
                parts.append(y)

        except Exception as e:
            print(f"[WARN] {p.name}: {e}")

    if not parts:
        return pd.DataFrame(
            columns=["dt", "open", "high", "low", "close"]
        )

    out = (
        pd.concat(parts, ignore_index=True)
        .drop_duplicates("dt")
        .sort_values("dt")
        .reset_index(drop=True)
    )

    return out

def regular_us_session(df):
    if df.empty:
        return df

    x = df.copy()
    x["dt"] = pd.to_datetime(x["dt"], utc=True)

    # 2026년 테스트 구간은 미국 DST(EDT) 기간.
    # UTC 13:30~20:00 = NY 09:30~16:00.
    x = x.set_index("dt")
    x = x.between_time("13:30", "19:59")
    return x.reset_index()

def make_5m(df):
    x = regular_us_session(df)

    if x.empty:
        return x

    x = x.set_index("dt")

    y = pd.DataFrame({
        "open": x["open"].resample("5min").first(),
        "high": x["high"].resample("5min").max(),
        "low": x["low"].resample("5min").min(),
        "close": x["close"].resample("5min").last(),
    }).dropna()

    return y.reset_index()


def main():
    print("=" * 78)
    print("SOXL / SOXS DATA COVERAGE DIAGNOSTIC")
    print("=" * 78)

    soxl = load_symbol(DEFAULT_TRADE, "SOXL")
    soxs = load_symbol(DEFAULT_TRADE, "SOXS")

    a = make_5m(soxl)
    b = make_5m(soxs)

    a = a.sort_values("dt").reset_index(drop=True)
    b = b.sort_values("dt").reset_index(drop=True)

    print("\n[1] 전체 5분봉")
    print(f"SOXL = {len(a):,}")
    print(f"SOXS = {len(b):,}")

    a2 = a.copy()
    b2 = b.copy()
    a2["date_ny"] = (
        pd.to_datetime(a2["dt"], utc=True)
        .dt.tz_convert("America/New_York")
        .dt.date
    )
    b2["date_ny"] = (
        pd.to_datetime(b2["dt"], utc=True)
        .dt.tz_convert("America/New_York")
        .dt.date
    )

    da = (
        a2.groupby("date_ny")
        .agg(
            SOXL_FIRST=("dt", "min"),
            SOXL_LAST=("dt", "max"),
            SOXL_BARS=("dt", "size"),
        )
        .reset_index()
    )

    db = (
        b2.groupby("date_ny")
        .agg(
            SOXS_FIRST=("dt", "min"),
            SOXS_LAST=("dt", "max"),
            SOXS_BARS=("dt", "size"),
        )
        .reset_index()
    )

    coverage = da.merge(db, on="date_ny", how="outer").sort_values("date_ny")

    # SOXL/SOXS 각각의 마지막 시각.
    # 실제 INNER 공통축의 마지막 시각은 아래 common_daily에서 별도로 계산합니다.
    coverage["PAIR_LAST"] = coverage[
        ["SOXL_LAST", "SOXS_LAST"]
    ].min(axis=1)

    # 공통 시간축을 실제로 계산
    common = (
        a[["dt"]]
        .merge(b[["dt"]], on="dt", how="inner")
        .sort_values("dt")
    )

    common["date_ny"] = (
        pd.to_datetime(common["dt"], utc=True)
        .dt.tz_convert("America/New_York")
        .dt.date
    )

    common_daily = (
        common.groupby("date_ny")
        .agg(
            INNER_FIRST=("dt", "min"),
            INNER_LAST=("dt", "max"),
            INNER_BARS=("dt", "size"),
        )
        .reset_index()
    )

    coverage = coverage.merge(
        common_daily,
        on="date_ny",
        how="left"
    )

    coverage["SOXL_TO_EOD_MIN"] = (
        (
            coverage["SOXL_LAST"]
            - coverage["SOXL_FIRST"]
        ).dt.total_seconds() / 60.0
    )

    coverage["SOXS_TO_EOD_MIN"] = (
        (
            coverage["SOXS_LAST"]
            - coverage["SOXS_FIRST"]
        ).dt.total_seconds() / 60.0
    )

    coverage["COMMON_SPAN_MIN"] = (
        (
            coverage["INNER_LAST"]
            - coverage["INNER_FIRST"]
        ).dt.total_seconds() / 60.0
    )

    print("\n[2] 날짜별 커버리지 — 문제 있는 날짜 먼저")
    problem = coverage[
        (coverage["SOXL_BARS"] < 70)
        | (coverage["SOXS_BARS"] < 70)
        | (coverage["INNER_BARS"] < 70)
        | (coverage["SOXL_TO_EOD_MIN"] < 360)
        | (coverage["SOXS_TO_EOD_MIN"] < 360)
        | (coverage["COMMON_SPAN_MIN"] < 360)
    ].copy()

    cols = [
        "date_ny",
        "SOXL_FIRST",
        "SOXL_LAST",
        "SOXL_BARS",
        "SOXS_FIRST",
        "SOXS_LAST",
        "SOXS_BARS",
        "INNER_FIRST",
        "INNER_LAST",
        "INNER_BARS",
    ]

    if not problem.empty:
        print(problem[cols].to_string(index=False))
    else:
        print("문제 날짜가 발견되지 않았습니다.")

    print("\n[3] 핵심 집계")
    print(f"일수                 = {len(coverage):,}")
    print(f"SOXL 전체 5m         = {len(a):,}")
    print(f"SOXS 전체 5m         = {len(b):,}")
    print(f"SOXL/SOXS INNER 공통 = {len(common):,}")
    print(
        "평균 SOXL/일         = "
        f"{coverage['SOXL_BARS'].mean():.1f}"
    )
    print(
        "평균 SOXS/일         = "
        f"{coverage['SOXS_BARS'].mean():.1f}"
    )
    print(
        "평균 INNER 공통/일   = "
        f"{coverage['INNER_BARS'].mean():.1f}"
    )

    # 15:45 ET 이후 데이터 존재 여부
    eod_cut = pd.Timestamp("15:45").time()

    coverage["SOXL_EOD_OK"] = (
        pd.to_datetime(coverage["SOXL_LAST"], utc=True)
        .dt.tz_convert("America/New_York")
        .dt.time >= eod_cut
    )

    coverage["SOXS_EOD_OK"] = (
        pd.to_datetime(coverage["SOXS_LAST"], utc=True)
        .dt.tz_convert("America/New_York")
        .dt.time >= eod_cut
    )

    coverage["INNER_EOD_OK"] = (
        pd.to_datetime(coverage["INNER_LAST"], utc=True)
        .dt.tz_convert("America/New_York")
        .dt.time >= eod_cut
    )

    print("\n[4] EOD(15:45 ET) 데이터 존재 여부")
    print(
        f"SOXL EOD OK   = {coverage['SOXL_EOD_OK'].sum()} / {len(coverage)}"
    )
    print(
        f"SOXS EOD OK   = {coverage['SOXS_EOD_OK'].sum()} / {len(coverage)}"
    )
    print(
        f"INNER EOD OK  = {coverage['INNER_EOD_OK'].sum()} / {len(coverage)}"
    )

    coverage.to_csv(
        "USA_SOXL_SOXS_COVERAGE.csv",
        index=False
    )

    print("\n저장:")
    print("  USA_SOXL_SOXS_COVERAGE.csv")


if __name__ == "__main__":
    main()
