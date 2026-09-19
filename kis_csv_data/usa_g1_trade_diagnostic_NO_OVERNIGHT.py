#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA G1 거래 128건 진단

목적:
  - 전략 파라미터를 변경하지 않고 현재 G1 결과의 손익 구조를 분석
  - SOXL / SOXS 분리
  - ATR_STOP / MARKET_CLOSE 분리
  - 진입시간대별 성과
  - Context 동조 개수별 성과
  - Context Strength별 성과
  - Supertrend 방향별 성과
  - 보유시간별 성과
  - 손실 거래 상위/하위 확인

전제:
  이 파일과 백테스트 파일이 같은 폴더에 있다고 가정.
  백테스트 파일명:
    usa_g1_union_timeline_ET_FIXED2_NO_OVERNIGHT.py
  또는
    usa_g1_union_timeline_backtest_ET_FIXED2_NO_OVERNIGHT.py
"""

from pathlib import Path
import importlib.util
import sys
import numpy as np
import pandas as pd


BASE_DIR = Path(__file__).resolve().parent

CANDIDATES = [
    # 반드시 가장 최신 NO_OVERNIGHT 버전을 우선 사용
    BASE_DIR / "usa_g1_union_timeline_ET_FIXED2_NO_OVERNIGHT.py",
    BASE_DIR / "usa_g1_union_timeline_backtest_ET_FIXED2_NO_OVERNIGHT.py",
    BASE_DIR / "usa_g1_union_timeline_ET_FIXED.py",
    BASE_DIR / "usa_g1_union_timeline_backtest_ET_FIXED.py",
]

BACKTEST_FILE = next((p for p in CANDIDATES if p.exists()), None)

if BACKTEST_FILE is None:
    print("❌ 백테스트 파일을 찾지 못했습니다.")
    print("같은 폴더에 다음 파일 중 하나가 있어야 합니다.")
    for p in CANDIDATES:
        print("  ", p.name)
    raise SystemExit(1)


def load_module(path):
    spec = importlib.util.spec_from_file_location(
        "usa_g1_backtest_module",
        path
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"모듈 로드 실패: {path}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bt = load_module(BACKTEST_FILE)


def pct_stats(g):
    if g.empty:
        return {
            "거래": 0,
            "승률": 0.0,
            "합산수익률": 0.0,
            "평균": 0.0,
            "평균이익": 0.0,
            "평균손실": 0.0,
            "PF": 0.0,
        }

    wins = g[g["return_pct"] > 0]["return_pct"]
    losses = g[g["return_pct"] <= 0]["return_pct"]

    gross_profit = wins.sum()
    gross_loss = -losses.sum()

    return {
        "거래": len(g),
        "승률": (g["return_pct"] > 0).mean() * 100.0,
        "합산수익률": g["return_pct"].sum(),
        "평균": g["return_pct"].mean(),
        "평균이익": wins.mean() if len(wins) else 0.0,
        "평균손실": losses.mean() if len(losses) else 0.0,
        "PF": (
            gross_profit / gross_loss
            if gross_loss > 0 else np.inf
        ),
    }


def print_section(title):
    print()
    print("=" * 110)
    print(title)
    print("=" * 110)


def main():

    print("=" * 110)
    print("USA G1 거래 구조 진단")
    print("=" * 110)
    print("백테스트 파일:", BACKTEST_FILE.name)
    print("※ 최신 NO_OVERNIGHT 버전을 우선 사용")

    # 현재 G1과 동일 조건 재실행
    z = bt.prepare()
    z = bt.build_signals(z)

    result = bt.run_backtest(
        z,
        "gate_2of4",
        position_size=0.25,
        stop_atr_mult=2.0,
        cost_pct=0.0,
        exit_mode=None,
        cooldown_bars=0,
    )

    tdf = result["trade_log"].copy()

    if tdf.empty:
        print("❌ 거래가 없습니다.")
        return

    tdf["entry_time"] = pd.to_datetime(
        tdf["entry_time"],
        errors="coerce",
        utc=True
    )

    tdf["exit_time"] = pd.to_datetime(
        tdf["exit_time"],
        errors="coerce",
        utc=True
    )

    # 실제 entry 시각의 z row와 연결
    entry_cols = [
        "dt",
        "time_ny",
        "st_prev",
        "context_strength_pct",
        "context_agree_count",
        "nq_prev",
        "soxx_prev",
        "nvda_prev",
        "mu_prev",
    ]

    available = [c for c in entry_cols if c in z.columns]

    entry_z = z[available].copy()
    entry_z["entry_time"] = pd.to_datetime(
        entry_z["dt"],
        errors="coerce",
        utc=True
    )

    entry_z = entry_z.drop_duplicates("entry_time")

    tdf = tdf.merge(
        entry_z.drop(columns=["dt"], errors="ignore"),
        on="entry_time",
        how="left",
    )

    # ET 기준 진입시각
    if "time_ny" in tdf.columns:
        tdf["entry_hour_et"] = tdf["time_ny"].dt.hour
        tdf["entry_minute_et"] = tdf["time_ny"].dt.minute
        tdf["entry_hm_et"] = tdf["time_ny"].dt.strftime("%H:%M")
    else:
        ny = tdf["entry_time"].dt.tz_convert("America/New_York")
        tdf["entry_hour_et"] = ny.dt.hour
        tdf["entry_minute_et"] = ny.dt.minute
        tdf["entry_hm_et"] = ny.dt.strftime("%H:%M")

    # 진입 시간대
    def time_bucket(hour):
        if hour < 10:
            return "09:30~09:59"
        if hour < 11:
            return "10:00~10:59"
        if hour < 12:
            return "11:00~11:59"
        if hour < 13:
            return "12:00~12:59"
        if hour < 14:
            return "13:00~13:59"
        if hour < 15:
            return "14:00~14:59"
        return "15:00~15:44"

    tdf["entry_bucket"] = tdf["entry_hour_et"].map(time_bucket)

    # 보유시간
    if "hold_bars" in tdf.columns:
        tdf["hold_min"] = tdf["hold_bars"] * 5.0

    print_section("[1] 전체 요약")

    s = pct_stats(tdf)

    print(f"거래          : {s['거래']}")
    print(f"승률          : {s['승률']:.2f}%")
    print(f"합산 거래수익률: {s['합산수익률']:.2f}%")
    print(f"평균 거래     : {s['평균']:.2f}%")
    print(f"평균 이익     : {s['평균이익']:.2f}%")
    print(f"평균 손실     : {s['평균손실']:.2f}%")
    print(f"PF            : {s['PF']:.2f}")

    print(f"최종자산      : {result['final_asset']:,.0f}원")
    print(f"MDD           : {result['mdd_pct']:.2f}%")
    print(f"ATR_STOP      : {result['atr_exits']}")
    print(f"MARKET_CLOSE  : {result['market_close_exits']}")

    # --------------------------------------------------------
    # 2. SOXL / SOXS
    # --------------------------------------------------------
    print_section("[2] SOXL vs SOXS")

    rows = []

    for symbol, g in tdf.groupby("entry_symbol", sort=True):
        x = pct_stats(g)
        rows.append({
            "종목": symbol,
            **x
        })

    symbol_df = pd.DataFrame(rows)

    if not symbol_df.empty:
        print(
            symbol_df.to_string(
                index=False,
                formatters={
                    "승률": lambda x: f"{x:.2f}",
                    "합산수익률": lambda x: f"{x:.2f}",
                    "평균": lambda x: f"{x:.2f}",
                    "평균이익": lambda x: f"{x:.2f}",
                    "평균손실": lambda x: f"{x:.2f}",
                    "PF": lambda x: f"{x:.2f}",
                }
            )
        )

    # --------------------------------------------------------
    # 3. Exit reason
    # --------------------------------------------------------
    print_section("[3] 청산 원인별")

    rows = []

    for reason, g in tdf.groupby("reason", sort=True):
        x = pct_stats(g)
        rows.append({
            "청산": reason,
            **x
        })

    reason_df = pd.DataFrame(rows)

    if not reason_df.empty:
        print(
            reason_df.to_string(
                index=False,
                formatters={
                    "승률": lambda x: f"{x:.2f}",
                    "합산수익률": lambda x: f"{x:.2f}",
                    "평균": lambda x: f"{x:.2f}",
                    "평균이익": lambda x: f"{x:.2f}",
                    "평균손실": lambda x: f"{x:.2f}",
                    "PF": lambda x: f"{x:.2f}",
                }
            )
        )

    # --------------------------------------------------------
    # 4. 진입시간대
    # --------------------------------------------------------
    print_section("[4] 진입시간대별")

    rows = []

    for bucket, g in tdf.groupby("entry_bucket", sort=True):
        x = pct_stats(g)
        rows.append({
            "시간대": bucket,
            **x
        })

    time_df = pd.DataFrame(rows)

    if not time_df.empty:
        print(
            time_df.to_string(
                index=False,
                formatters={
                    "승률": lambda x: f"{x:.2f}",
                    "합산수익률": lambda x: f"{x:.2f}",
                    "평균": lambda x: f"{x:.2f}",
                    "평균이익": lambda x: f"{x:.2f}",
                    "평균손실": lambda x: f"{x:.2f}",
                    "PF": lambda x: f"{x:.2f}",
                }
            )
        )

    # --------------------------------------------------------
    # 5. Context agree count
    # --------------------------------------------------------
    print_section("[5] 진입 시 Context 동조 개수별")

    if "context_agree_count" in tdf.columns:

        rows = []

        for n, g in tdf.groupby(
            "context_agree_count",
            dropna=False,
            sort=True
        ):
            x = pct_stats(g)
            rows.append({
                "동조개수": n,
                **x
            })

        ctx_df = pd.DataFrame(rows)

        print(
            ctx_df.to_string(
                index=False,
                formatters={
                    "승률": lambda x: f"{x:.2f}",
                    "합산수익률": lambda x: f"{x:.2f}",
                    "평균": lambda x: f"{x:.2f}",
                    "평균이익": lambda x: f"{x:.2f}",
                    "평균손실": lambda x: f"{x:.2f}",
                    "PF": lambda x: f"{x:.2f}",
                }
            )
        )

    # --------------------------------------------------------
    # 6. Context strength
    # --------------------------------------------------------
    print_section("[6] Context Strength 분포")

    if "context_strength_pct" in tdf.columns:

        bins = [
            -np.inf,
            0.00,
            0.05,
            0.10,
            0.15,
            0.20,
            0.30,
            np.inf,
        ]

        labels = [
            "<0",
            "0~0.05",
            "0.05~0.10",
            "0.10~0.15",
            "0.15~0.20",
            "0.20~0.30",
            ">=0.30",
        ]

        tdf["strength_bucket"] = pd.cut(
            tdf["context_strength_pct"],
            bins=bins,
            labels=labels,
            right=False,
        )

        rows = []

        for bucket, g in tdf.groupby(
            "strength_bucket",
            observed=False,
            sort=False
        ):
            x = pct_stats(g)
            rows.append({
                "Strength": str(bucket),
                **x
            })

        strength_df = pd.DataFrame(rows)

        print(
            strength_df.to_string(
                index=False,
                formatters={
                    "승률": lambda x: f"{x:.2f}",
                    "합산수익률": lambda x: f"{x:.2f}",
                    "평균": lambda x: f"{x:.2f}",
                    "평균이익": lambda x: f"{x:.2f}",
                    "평균손실": lambda x: f"{x:.2f}",
                    "PF": lambda x: f"{x:.2f}",
                }
            )
        )

    # --------------------------------------------------------
    # 7. 보유시간
    # --------------------------------------------------------
    print_section("[7] 보유시간별")

    if "hold_min" in tdf.columns:

        bins = [-np.inf, 15, 30, 60, 120, 240, np.inf]
        labels = [
            "<15분",
            "15~30분",
            "30~60분",
            "1~2시간",
            "2~4시간",
            "4시간+",
        ]

        tdf["hold_bucket"] = pd.cut(
            tdf["hold_min"],
            bins=bins,
            labels=labels,
            right=False,
        )

        rows = []

        for bucket, g in tdf.groupby(
            "hold_bucket",
            observed=False,
            sort=False
        ):
            x = pct_stats(g)
            rows.append({
                "보유시간": str(bucket),
                **x
            })

        hold_df = pd.DataFrame(rows)

        print(
            hold_df.to_string(
                index=False,
                formatters={
                    "승률": lambda x: f"{x:.2f}",
                    "합산수익률": lambda x: f"{x:.2f}",
                    "평균": lambda x: f"{x:.2f}",
                    "평균이익": lambda x: f"{x:.2f}",
                    "평균손실": lambda x: f"{x:.2f}",
                    "PF": lambda x: f"{x:.2f}",
                }
            )
        )

    # --------------------------------------------------------
    # 8. 가장 큰 손실 15건
    # --------------------------------------------------------
    print_section("[8] 최악의 손실 15건")

    loss_cols = [
        "entry_time",
        "exit_time",
        "entry_symbol",
        "entry_hm_et",
        "entry",
        "exit",
        "return_pct",
        "reason",
        "hold_bars",
        "context_agree_count",
        "context_strength_pct",
    ]

    loss_cols = [
        c for c in loss_cols
        if c in tdf.columns
    ]

    print(
        tdf.sort_values(
            "return_pct",
            ascending=True
        )[loss_cols]
        .head(15)
        .to_string(index=False)
    )

    # --------------------------------------------------------
    # 9. 가장 큰 이익 15건
    # --------------------------------------------------------
    print_section("[9] 최고 이익 15건")

    print(
        tdf.sort_values(
            "return_pct",
            ascending=False
        )[loss_cols]
        .head(15)
        .to_string(index=False)
    )

    # --------------------------------------------------------
    # 10. 진단 결론
    # --------------------------------------------------------
    print_section("[10] 자동 진단")

    market_close = tdf[
        tdf["reason"] == "MARKET_CLOSE"
    ]

    atr_stop = tdf[
        tdf["reason"] == "ATR_STOP"
    ]

    print(
        f"① 장마감 청산 {len(market_close)}건 / "
        f"전체 {len(tdf)}건 "
        f"({len(market_close) / len(tdf) * 100:.1f}%)"
    )

    if len(market_close):
        print(
            f"   장마감 청산 평균수익률 = "
            f"{market_close['return_pct'].mean():.2f}%"
        )

    if len(atr_stop):
        print(
            f"② ATR 청산 {len(atr_stop)}건 / "
            f"전체 {len(tdf)}건 "
            f"({len(atr_stop) / len(tdf) * 100:.1f}%)"
        )

        print(
            f"   ATR 청산 평균수익률 = "
            f"{atr_stop['return_pct'].mean():.2f}%"
        )

    if "context_agree_count" in tdf.columns:
        low_ctx = tdf[
            tdf["context_agree_count"] <= 2
        ]

        high_ctx = tdf[
            tdf["context_agree_count"] >= 3
        ]

        print(
            f"③ Context 2개 이하 진입: {len(low_ctx)}건"
        )

        if len(low_ctx):
            print(
                f"   평균 = {low_ctx['return_pct'].mean():.2f}%"
            )

        print(
            f"   Context 3개 이상 진입: {len(high_ctx)}건"
        )

        if len(high_ctx):
            print(
                f"   평균 = {high_ctx['return_pct'].mean():.2f}%"
            )

    # 최종 무결성 확인
    if "overnight" in tdf.columns:
        overnight_count = int(tdf["overnight"].sum())
        if overnight_count != 0:
            print()
            print("❌ 무결성 실패: overnight 거래가 남아 있습니다.")
            print("   이 결과는 최종 전략 평가에 사용하지 마세요.")
        else:
            print()
            print("✅ 무결성 통과: overnight = 0")

    # CSV 저장
    out = BASE_DIR / "USA_G1_TRADE_DIAGNOSTIC_FULL.csv"
    tdf.to_csv(
        out,
        index=False,
        encoding="utf-8-sig"
    )

    print()
    print("=" * 110)
    print("📄 상세 분석 저장")
    print(out)
    print("=" * 110)


if __name__ == "__main__":
    main()
