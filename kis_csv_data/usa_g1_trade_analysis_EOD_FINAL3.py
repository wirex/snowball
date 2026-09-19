
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA NQ + SOXX Context Exact-ish Backtest
========================================
목적:
  9.18.12 USA Supertrend 구조를 기준으로
  ① BASE Supertrend
  ② + NQ Context
  ③ + NQ + SOXX Context
  를 동일 조건에서 비교한다.

주의:
  - AI/Gemini는 과거 데이터를 재현할 수 없으므로 제외한다.
  - Context는 "신규 진입 Gate"로만 사용하고 기존 포지션을 강제 청산하지 않는다.
  - 거래 비용은 기본 0으로 두고, 필요하면 --cost 옵션으로 왕복 비용을 넣는다.
  - 1분 데이터를 5분봉으로 집계한다.
  - 각 5분봉의 신호는 그 봉이 완료된 뒤 다음 5분봉 시가에 진입한다.
  - Supertrend: period=12, multiplier=3.5, 반대방향 2봉 확인.
"""

from pathlib import Path
import argparse
import numpy as np
import pandas as pd

DEFAULT_ROOT = Path.home() / "src" / "trading"
DEFAULT_TRADE = DEFAULT_ROOT / "kis_csv_data"
DEFAULT_CONTEXT = DEFAULT_ROOT / "kis_csv_data"
DEFAULT_NQ = DEFAULT_ROOT / "nq_databento_1m"

INITIAL = 10_000_000.0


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


def load_nq_symbol(root):
    """Load Databento NQ 1-minute CSV files using datetime_utc."""
    parts = []
    root = Path(root)
    files = sorted(root.rglob("NQ_*.csv")) if root.exists() else []

    for p in files:
        try:
            x = pd.read_csv(p)
            required = ["datetime_utc", "open", "high", "low", "close"]
            if not all(c in x.columns for c in required):
                continue

            y = pd.DataFrame({
                "dt": pd.to_datetime(x["datetime_utc"], errors="coerce", utc=True),
                "open": pd.to_numeric(x["open"], errors="coerce"),
                "high": pd.to_numeric(x["high"], errors="coerce"),
                "low": pd.to_numeric(x["low"], errors="coerce"),
                "close": pd.to_numeric(x["close"], errors="coerce"),
            }).dropna()

            if not y.empty:
                parts.append(y)
        except Exception as e:
            print(f"[WARN] NQ {p.name}: {e}")

    if not parts:
        return pd.DataFrame(columns=["dt", "open", "high", "low", "close"])

    return (
        pd.concat(parts, ignore_index=True)
        .drop_duplicates("dt")
        .sort_values("dt")
        .reset_index(drop=True)
    )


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


def supertrend(df, period=12, multiplier=3.5):
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)

    prev_c = np.r_[np.nan, c[:-1]]

    tr = np.maximum(
        h - l,
        np.maximum(
            np.abs(h - prev_c),
            np.abs(l - prev_c)
        )
    )

    atr = pd.Series(tr).ewm(
        alpha=1.0 / period,
        min_periods=period,
        adjust=False
    ).mean().to_numpy()

    hl2 = (h + l) / 2.0

    basic_upper = hl2 + multiplier * atr
    basic_lower = hl2 - multiplier * atr

    final_upper = np.full(len(df), np.nan)
    final_lower = np.full(len(df), np.nan)
    direction = np.zeros(len(df), dtype=int)

    # 첫 TR은 이전 종가가 없어 NaN이므로 Wilder ATR(period)의
    # 첫 유효값에서 Supertrend 재귀 계산을 시작해야 합니다.
    valid_atr = np.flatnonzero(np.isfinite(atr))

    if len(valid_atr) == 0:
        return direction, final_upper, final_lower

    start = int(valid_atr[0])

    final_upper[start] = basic_upper[start]
    final_lower[start] = basic_lower[start]

    direction[start] = (
        1 if c[start] >= hl2[start] else -1
    )

    for i in range(start + 1, len(df)):

        if (
            basic_upper[i] < final_upper[i - 1]
            or c[i - 1] > final_upper[i - 1]
        ):
            final_upper[i] = basic_upper[i]
        else:
            final_upper[i] = final_upper[i - 1]

        if (
            basic_lower[i] > final_lower[i - 1]
            or c[i - 1] < final_lower[i - 1]
        ):
            final_lower[i] = basic_lower[i]
        else:
            final_lower[i] = final_lower[i - 1]

        if direction[i - 1] == -1:
            direction[i] = (
                1
                if c[i] > final_upper[i - 1]
                else -1
            )
        else:
            direction[i] = (
                -1
                if c[i] < final_lower[i - 1]
                else 1
            )

    return direction, final_upper, final_lower


def confirmed_direction(raw, confirm=2):
    """
    서버의 '반대 방향 N회 확인' 개념을 백테스트용으로 재현.
    같은 방향 유지 중에는 그대로 유지.
    반대 방향이 연속 confirm개 완료봉에서 나타날 때만 전환.
    """
    out = np.zeros(len(raw), dtype=int)

    current = 0
    pending = 0
    count = 0

    for i, sig in enumerate(raw):

        if sig == 0:
            out[i] = current
            continue

        if sig == current:
            pending = 0
            count = 0
            out[i] = current
            continue

        if sig != pending:
            pending = sig
            count = 1
        else:
            count += 1

        if count >= confirm:
            current = sig
            pending = 0
            count = 0

        out[i] = current

    return out


def prepare():
    print("=" * 78)
    print("USA CONTEXT STRENGTH-SCORE AS-OF BACKTEST")
    print("=" * 78)

    print("\n[1] 데이터 검색")

    soxl = load_symbol(DEFAULT_TRADE, "SOXL")
    soxs = load_symbol(DEFAULT_TRADE, "SOXS")
    soxx = load_symbol(DEFAULT_CONTEXT, "SOXX")
    nvda = load_symbol(DEFAULT_CONTEXT, "NVDA")
    mu = load_symbol(DEFAULT_CONTEXT, "MU")
    nq = load_nq_symbol(DEFAULT_NQ)

    print(f"SOXL 1m rows = {len(soxl):,}")
    print(f"SOXS 1m rows = {len(soxs):,}")
    print(f"SOXX 1m rows = {len(soxx):,}")
    print(f"NVDA 1m rows = {len(nvda):,}")
    print(f"MU   1m rows = {len(mu):,}")
    print(f"NQ   1m rows = {len(nq):,}")

    if min(len(soxl), len(soxs), len(soxx), len(nvda), len(mu), len(nq)) == 0:
        print("\n❌ 데이터가 부족합니다.")
        print("경로를 확인하세요:")
        print(" TRADE  =", DEFAULT_TRADE)
        print(" CONTEXT=", DEFAULT_CONTEXT)
        print(" NQ     =", DEFAULT_NQ)
        raise SystemExit(1)

    print("\n[2] 5분봉 변환")

    a = make_5m(soxl)
    b = make_5m(soxs)
    c = make_5m(soxx)
    v = make_5m(nvda)
    m = make_5m(mu)

    # NQ is a 24h futures series. Do NOT restrict it to the stock regular
    # session before alignment. Keep its full 5m series and use the latest
    # completed NQ bar at each SOXL/SOXS timestamp.
    nq_all = nq.copy()
    nq_all["dt"] = pd.to_datetime(nq_all["dt"], utc=True)
    nq_all = nq_all.sort_values("dt").reset_index(drop=True)
    nq5 = (
        nq_all.set_index("dt")
        .resample("5min")
        .agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last"
        })
        .dropna()
        .reset_index()
    )

    print(f"SOXL 5m = {len(a):,}")
    print(f"SOXS 5m = {len(b):,}")
    print(f"SOXX 5m = {len(c):,}")
    print(f"NVDA 5m = {len(v):,}")
    print(f"MU   5m = {len(m):,}")
    print(f"NQ   5m = {len(nq5):,}")

    # SOXL/SOXS is the master time axis.
    # Use OUTER union for the two trade ETFs, then ASOF-merge context.
    base = (
        a.rename(columns={
            "open": "soxl_open",
            "high": "soxl_high",
            "low": "soxl_low",
            "close": "soxl"
        })[
            ["dt", "soxl_open", "soxl_high", "soxl_low", "soxl"]
        ]
        .merge(
            b.rename(columns={
                "open": "soxs_open",
                "high": "soxs_high",
                "low": "soxs_low",
                "close": "soxs"
            })[
                ["dt", "soxs_open", "soxs_high", "soxs_low", "soxs"]
            ],
            on="dt",
            how="inner"
        )
        .sort_values("dt")
        .reset_index(drop=True)
    )

    def asof_close(base_df, ctx_df, name):
        # pandas 3.x can preserve different datetime resolutions
        # (e.g. us from Databento vs ns from resampled ETF data).
        # merge_asof requires EXACTLY matching datetime dtypes.
        q = base_df[["dt"]].copy()
        cdf = (
            ctx_df[["dt", "close"]]
            .rename(columns={"close": name})
            .copy()
        )

        q["dt"] = pd.to_datetime(
            q["dt"], utc=True
        ).astype("datetime64[ns, UTC]")

        cdf["dt"] = pd.to_datetime(
            cdf["dt"], utc=True
        ).astype("datetime64[ns, UTC]")

        q = q.sort_values("dt").reset_index(drop=True)
        cdf = (
            cdf.sort_values("dt")
            .drop_duplicates("dt")
            .reset_index(drop=True)
        )

        return pd.merge_asof(
            q,
            cdf,
            on="dt",
            direction="backward",
            allow_exact_matches=True
        )[name]
        return pd.merge_asof(
            q,
            cdf,
            on="dt",
            direction="backward",
            allow_exact_matches=True
        )[name]

    z = base.copy()
    z["soxx"] = asof_close(z, c, "soxx").to_numpy()
    z["nvda"] = asof_close(z, v, "nvda").to_numpy()
    z["mu"] = asof_close(z, m, "mu").to_numpy()
    z["nq"] = asof_close(z, nq5, "nq").to_numpy()

    # Only rows with the required context history are usable.
    z = z.dropna(
        subset=["soxl", "soxs", "soxx", "nvda", "mu", "nq"]
    ).reset_index(drop=True)

    print(f"\nSOXL/SOXS 기준 5분봉 = {len(z):,}")
    print("기간:", z["dt"].min(), "~", z["dt"].max())
    print("※ NQ/SOXX/NVDA/MU는 각 거래 시각 직전의 가장 최근 완료값을 AS-OF 방식으로 사용")

    return z

def build_signals(z):
    st_df = pd.DataFrame({
        "open": z["soxl_open"],
        "high": z["soxl_high"],
        "low": z["soxl_low"],
        "close": z["soxl"]
    })

    raw, st_upper, st_lower = supertrend(
        st_df,
        period=12,
        multiplier=3.5
    )

    confirmed = confirmed_direction(raw, confirm=2)

    z = z.copy()
    z["st_raw"] = raw
    z["st"] = confirmed

    # 15-minute context momentum: 3 completed 5m bars.
    z["nq_dir"] = np.sign(z["nq"].pct_change(3))
    z["soxx_dir"] = np.sign(z["soxx"].pct_change(3))
    z["nvda_dir"] = np.sign(z["nvda"].pct_change(3))
    z["mu_dir"] = np.sign(z["mu"].pct_change(3))

    # Entry uses only the PREVIOUS completed master bar.
    z["st_prev"] = z["st"].shift(1)
    z["nq_prev"] = z["nq_dir"].shift(1)
    z["soxx_prev"] = z["soxx_dir"].shift(1)
    z["nvda_prev"] = z["nvda_dir"].shift(1)
    z["mu_prev"] = z["mu_dir"].shift(1)

    # ------------------------------------------------------------
    # CONTEXT STRENGTH SCORE
    # 각 context의 최근 15분 수익률을 ST 방향으로 부호 정렬한다.
    # +면 ST 방향과 같은 움직임, -면 반대 움직임이다.
    # 가중합은 NQ 30%, SOXX 30%, NVDA 15%, MU 25%.
    # Entry는 이전 완료봉의 score만 사용한다.
    # ------------------------------------------------------------
    z["nq_ret15"] = z["nq"].pct_change(3)
    z["soxx_ret15"] = z["soxx"].pct_change(3)
    z["nvda_ret15"] = z["nvda"].pct_change(3)
    z["mu_ret15"] = z["mu"].pct_change(3)

    z["nq_aligned"] = z["nq_ret15"] * z["st_prev"]
    z["soxx_aligned"] = z["soxx_ret15"] * z["st_prev"]
    z["nvda_aligned"] = z["nvda_ret15"] * z["st_prev"]
    z["mu_aligned"] = z["mu_ret15"] * z["st_prev"]

    z["context_strength"] = (
        0.30 * z["nq_aligned"]
        + 0.30 * z["soxx_aligned"]
        + 0.15 * z["nvda_aligned"]
        + 0.25 * z["mu_aligned"]
    )

    z["gate_base"] = z["st_prev"] != 0

    # Strength thresholds are expressed in percent units after *100.
    z["context_strength_pct"] = z["context_strength"] * 100.0
    for threshold in [0.00, 0.05, 0.10, 0.15, 0.20, 0.30]:
        key = f"gate_strength_{str(threshold).replace('.', '_')}"
        z[key] = (
            z["gate_base"]
            & z["context_strength_pct"].ge(threshold)
        )

    z["gate_nq"] = (
        z["gate_base"]
        & (z["nq_prev"] == z["st_prev"])
    )

    z["gate_nq_soxx"] = (
        z["gate_nq"]
        & (z["soxx_prev"] == z["st_prev"])
    )

    z["gate_nq_soxx_nvda"] = (
        z["gate_nq_soxx"]
        & (z["nvda_prev"] == z["st_prev"])
    )

    z["gate_all"] = (
        z["gate_nq_soxx_nvda"]
        & (z["mu_prev"] == z["st_prev"])
    )

    # Relaxed context gates
    # F: ST + at least 3 of 4 contexts (NQ/SOXX/NVDA/MU) agree
    z["context_agree_count"] = (
        (z["nq_prev"] == z["st_prev"]).astype(int)
        + (z["soxx_prev"] == z["st_prev"]).astype(int)
        + (z["nvda_prev"] == z["st_prev"]).astype(int)
        + (z["mu_prev"] == z["st_prev"]).astype(int)
    )

    z["gate_3of4"] = (
        z["gate_base"]
        & (z["context_agree_count"] >= 3)
    )

    # G: ST + at least 2 of 4 contexts agree
    z["gate_2of4"] = (
        z["gate_base"]
        & (z["context_agree_count"] >= 2)
    )

    # H: ST + NQ + SOXX + either NVDA or MU
    z["gate_core_plus_one"] = (
        z["gate_nq_soxx"]
        & (
            (z["nvda_prev"] == z["st_prev"])
            | (z["mu_prev"] == z["st_prev"])
        )
    )

    # Exhaustive context-combination gates
    from itertools import combinations
    ctx_names = ["NQ", "SOXX", "NVDA", "MU"]

    for n in range(1, 5):
        for combo in combinations(ctx_names, n):
            key = "gate_combo_" + "_".join(x.lower() for x in combo)
            mask = z["gate_base"].copy()
            for name in combo:
                mask = mask & (z[f"{name.lower()}_prev"] == z["st_prev"])
            z[key] = mask

    # 거래소 원본 시각을 UTC로 명확히 고정한 뒤 NY 시간으로 변환.
    z["dt"] = pd.to_datetime(z["dt"], utc=True)
    z["time_ny"] = z["dt"].dt.tz_convert("America/New_York")

    # No automatic entry during first 10 minutes of regular US session.
    z["quiet"] = (
        z["time_ny"].dt.hour.eq(9)
        & z["time_ny"].dt.minute.lt(40)
    )

    for col in [
        "gate_base",
        "gate_nq",
        "gate_nq_soxx",
        "gate_nq_soxx_nvda",
        "gate_all",
        "gate_3of4",
        "gate_2of4",
        "gate_core_plus_one",
        *[
            f"gate_strength_{str(t).replace('.', '_')}"
            for t in [0.00, 0.05, 0.10, 0.15, 0.20, 0.30]
        ],
        *[
            "gate_combo_" + "_".join(x.lower() for x in combo)
            for n in range(1, 5)
            for combo in combinations(ctx_names, n)
        ]
    ]:
        z.loc[z["quiet"], col] = False

    return z

def run_backtest(z, gate_col, position_size=1.0,
                 stop_atr_mult=2.0, cost_pct=0.0,
                 exit_mode=None, cooldown_bars=0):
    """
    Y7 backtest.

    Entry:
      기존 ST + 2/4 Context Gate.

    Exit:
      Y7-A: 이미 2봉 확인된 ST(st)가 보유방향 반대로 전환
             + Context 2/4 반대.
      Y7-B: 원시 ST(st_raw)가 실제로 Flip된 후
             2봉 연속 반대방향 유지
             + Context 2/4 반대.

    Context는 독립 EXIT가 아니다.
    장마감은 기존과 동일하게 15:45부터 청산한다.
    """

    equity = INITIAL
    pos = 0
    qty = 0.0
    entry_px = 0.0
    entry_time = None

    peak = equity
    mdd = 0.0
    trades = []
    loss_streak = 0
    max_loss_streak = 0
    cooldown_remaining = 0

    # Raw ST flip state
    raw_flip_pending = False
    raw_flip_direction = 0
    raw_flip_bars = 0

    prev_close = z["soxl"].shift(1)
    tr = pd.concat([
        z["soxl_high"] - z["soxl_low"],
        (z["soxl_high"] - prev_close).abs(),
        (z["soxl_low"] - prev_close).abs()
    ], axis=1).max(axis=1)

    atr = tr.ewm(
        alpha=1/12, min_periods=12, adjust=False
    ).mean()

    # ------------------------------------------------------------
    # CRITICAL EOD FIX
    # ------------------------------------------------------------
    # 기존 "15:45 이상인 모든 봉" 조건은 같은 봉 재진입과
    # 날짜 넘어가는 포지션을 만들 수 있습니다.
    #
    # 각 NY 거래일마다:
    #   1) 15:45 ET 이후 첫 가용 봉을 EOD 청산봉으로 사용
    #   2) 그런 봉이 없으면 당일 마지막 봉을 사용
    # 이렇게 해서 overnight position을 방지합니다.
    # ============================================================
    # POSITION-SAFE EOD INDEX
    # ============================================================
    # 이전 버전은 DataFrame index label을 eod_close_idx에 넣고
    # loop의 "i (position)"와 비교했습니다.
    # merge/concat 과정에서 index label과 position이 어긋나면
    # 15:45 ET가 아닌 엉뚱한 봉이 EOD 청산봉으로 선택될 수 있습니다.
    #
    # 이번에는 row position을 별도 컬럼으로 만들어 정확히 사용합니다.
    ny_series = z["time_ny"]
    z["_ny_date_tmp"] = ny_series.dt.date
    z["_row_pos_tmp"] = np.arange(len(z))

    eod_close_pos = set()

    for _, day in z.groupby("_ny_date_tmp", sort=True):

        after_1545 = day[
            (
                day["time_ny"].dt.hour > 15
            )
            | (
                day["time_ny"].dt.hour.eq(15)
                & day["time_ny"].dt.minute.ge(45)
            )
        ]

        if len(after_1545):
            eod_close_pos.add(
                int(after_1545["_row_pos_tmp"].iloc[0])
            )
        elif len(day):
            # 부분 데이터/조기 종료일: 해당 날짜 마지막 봉.
            eod_close_pos.add(
                int(day["_row_pos_tmp"].iloc[-1])
            )

    stats = {
        "st_confirmed_flip": 0,
        "raw_st_flip": 0,
        "raw_st_2bar": 0,
        "context_2of4": 0,
        "y7a_exits": 0,
        "y7b_exits": 0,
        "atr_exits": 0,
        "market_close_exits": 0,
        "entries": 0,
        "cooldown_blocked_entries": 0,
    }

    for i in range(len(z)):
        r = z.iloc[i]
        skip_entry_after_close = False

        if pd.isna(r["st_prev"]):
            peak = max(peak, equity)
            if peak > 0:
                mdd = min(mdd, equity / peak - 1.0)
            continue

        desired = int(r["st_prev"])
        gate = bool(r[gate_col])

        # ------------------------------------------------------------
        # RAW ST FLIP:
        # st_raw의 실제 방향 변화를 직접 추적한다.
        # ------------------------------------------------------------
        raw_now = int(r["st_raw"]) if pd.notna(r["st_raw"]) else 0

        if i > 0 and pd.notna(z.iloc[i - 1]["st_raw"]):
            raw_prev = int(z.iloc[i - 1]["st_raw"])

            if (
                raw_prev != 0
                and raw_now != 0
                and raw_now != raw_prev
            ):
                stats["raw_st_flip"] += 1
                raw_flip_pending = True
                raw_flip_direction = raw_now
                raw_flip_bars = 1

            elif (
                raw_flip_pending
                and raw_now == raw_flip_direction
            ):
                raw_flip_bars += 1

            elif (
                raw_flip_pending
                and raw_now != raw_flip_direction
            ):
                raw_flip_pending = False
                raw_flip_direction = 0
                raw_flip_bars = 0

        if raw_flip_pending and raw_flip_bars >= 2:
            stats["raw_st_2bar"] += 1

        if cooldown_remaining > 0:
            cooldown_remaining -= 1

        if pos != 0:

            px = float(r["soxl"]) if pos == 1 else float(r["soxs"])

            marked = equity + qty * (px - entry_px) * pos
            peak = max(peak, marked)

            if peak > 0:
                mdd = min(mdd, marked / peak - 1.0)

            # ATR protection
            stop = False

            if pd.notna(atr.iloc[i]) and entry_px > 0:
                stop_pct = (
                    stop_atr_mult
                    * float(atr.iloc[i])
                    / entry_px
                )
                current_ret = (
                    (px - entry_px) / entry_px * pos
                )
                stop = current_ret <= -stop_pct

            # --------------------------------------------------------
            # Y7-A:
            # confirmed ST가 이전 봉 방향과 달라졌고,
            # 그 방향이 현재 보유 포지션의 반대이면 Flip.
            # --------------------------------------------------------
            confirmed_flip = False

            if i > 0 and pd.notna(z.iloc[i - 1]["st_prev"]):
                confirmed_prev = int(z.iloc[i - 1]["st_prev"])

                confirmed_flip = (
                    confirmed_prev != 0
                    and desired != 0
                    and desired != confirmed_prev
                    and desired == -pos
                )

            if confirmed_flip:
                stats["st_confirmed_flip"] += 1

            # --------------------------------------------------------
            # Context 2/4 opposite
            # --------------------------------------------------------
            opposite_count = 0

            for col in [
                "nq_prev",
                "soxx_prev",
                "nvda_prev",
                "mu_prev",
            ]:
                val = r[col]
                if pd.notna(val) and int(val) == -pos:
                    opposite_count += 1

            context_confirmed = opposite_count >= 2

            if context_confirmed:
                stats["context_2of4"] += 1

            # Y7-A
            y7a_exit = (
                exit_mode == "Y7A"
                and confirmed_flip
                and context_confirmed
            )

            # Y7-B
            y7b_exit = (
                exit_mode == "Y7B"
                and raw_flip_pending
                and raw_flip_bars >= 2
                and raw_flip_direction == -pos
                and context_confirmed
            )

            # 각 거래일의 EOD 청산봉에서 강제 청산
            close_exit = i in eod_close_pos

            if stop or y7a_exit or y7b_exit or close_exit:

                ret = (
                    (px - entry_px) / entry_px * pos
                )
                net_ret = ret - cost_pct

                equity += (
                    qty * entry_px * net_ret
                )

                if stop:
                    reason = "ATR_STOP"
                    stats["atr_exits"] += 1
                elif y7a_exit:
                    reason = "Y7A_CONFIRMED_ST_FLIP_CTX2OF4"
                    stats["y7a_exits"] += 1
                elif y7b_exit:
                    reason = "Y7B_RAW_ST_FLIP2BAR_CTX2OF4"
                    stats["y7b_exits"] += 1
                else:
                    reason = "MARKET_CLOSE"
                    stats["market_close_exits"] += 1

                trades.append({
                    "entry_time": entry_time,
                    "exit_time": r["dt"],
                    "direction": pos,
                    "entry": entry_px,
                    "exit": px,
                    "return_pct": net_ret * 100,
                    "reason": reason,
                    "hold_bars": (
                        int(
                            (r["dt"] - entry_time)
                            .total_seconds() / 300
                        )
                        if entry_time is not None else None
                    ),
                    "st_prev": desired,
                    "st_raw": raw_now,
                    "raw_flip_direction": raw_flip_direction,
                    "raw_flip_bars": raw_flip_bars,
                    "context_opposite_count": opposite_count,
                })

                if net_ret > 0:
                    loss_streak = 0
                else:
                    loss_streak += 1
                    max_loss_streak = max(
                        max_loss_streak,
                        loss_streak
                    )

                pos = 0
                qty = 0.0
                entry_px = 0.0
                entry_time = None

                # EOD 청산 봉에서는 같은 봉 재진입을 금지.
                skip_entry_after_close = close_exit

                raw_flip_pending = False
                raw_flip_direction = 0
                raw_flip_bars = 0

                if y7a_exit or y7b_exit:
                    cooldown_remaining = cooldown_bars

        # 신규 진입
        if (
            pos == 0
            and gate
            and not skip_entry_after_close
        ):

            if cooldown_remaining > 0:
                stats["cooldown_blocked_entries"] += 1

            else:
                if desired == 1:
                    px = float(r["soxl_open"])
                elif desired == -1:
                    px = float(r["soxs_open"])
                else:
                    px = 0.0

                if px > 0:
                    alloc = equity * position_size
                    qty = alloc / px
                    entry_px = px
                    entry_time = r["dt"]
                    pos = desired
                    stats["entries"] += 1

        peak = max(peak, equity)

        if peak > 0:
            mdd = min(
                mdd,
                equity / peak - 1.0
            )

    # 마지막 포지션 청산
    if pos != 0 and len(z):

        r = z.iloc[-1]

        px = float(r["soxl"]) if pos == 1 else float(r["soxs"])

        ret = (
            (px - entry_px) / entry_px * pos
        )
        net_ret = ret - cost_pct

        equity += (
            qty * entry_px * net_ret
        )

        trades.append({
            "entry_time": entry_time,
            "exit_time": r["dt"],
            "direction": pos,
            "entry": entry_px,
            "exit": px,
            "return_pct": net_ret * 100,
            "reason": "END",
            "hold_bars": (
                int(
                    (r["dt"] - entry_time)
                    .total_seconds() / 300
                )
                if entry_time is not None else None
            ),
        })

    tdf = pd.DataFrame(trades)

    winrate = (
        ((tdf["return_pct"] > 0).mean() * 100.0)
        if not tdf.empty else 0.0
    )

    return {
        "final_asset": equity,
        "return_pct": (equity / INITIAL - 1) * 100,
        "mdd_pct": mdd * 100,
        "trades": len(tdf),
        "winrate_pct": winrate,
        "max_loss_streak": max_loss_streak,
        "trade_log": tdf,
        **stats,
    }


def _add_trade_metrics(tdf):
    if tdf is None or tdf.empty:
        return {}

    x = tdf.copy()
    x["exit_time"] = pd.to_datetime(x["exit_time"], errors="coerce")

    wins = x.loc[x["return_pct"] > 0, "return_pct"]
    losses = x.loc[x["return_pct"] <= 0, "return_pct"]

    gross_profit = wins.sum()
    gross_loss = -losses.sum()

    return {
        "trades": len(x),
        "winrate_pct": (x["return_pct"] > 0).mean() * 100,
        "avg_trade_pct": x["return_pct"].mean(),
        "avg_win_pct": wins.mean() if len(wins) else 0.0,
        "avg_loss_pct": losses.mean() if len(losses) else 0.0,
        "profit_factor": (
            gross_profit / gross_loss
            if gross_loss > 0 else np.inf
        ),
        "best_trade_pct": x["return_pct"].max(),
        "worst_trade_pct": x["return_pct"].min(),
        "median_hold_bars": (
            x["hold_bars"].median()
            if "hold_bars" in x.columns else np.nan
        ),
    }


def _monthly_report(tdf):
    if tdf is None or tdf.empty:
        return pd.DataFrame()

    x = tdf.copy()
    x["exit_time"] = pd.to_datetime(x["exit_time"], errors="coerce")
    x["month"] = x["exit_time"].dt.strftime("%Y-%m")

    rows = []

    for month, g in x.groupby("month", sort=True):
        wins = (g["return_pct"] > 0).sum()
        gross_profit = g.loc[g["return_pct"] > 0, "return_pct"].sum()
        gross_loss = -g.loc[g["return_pct"] <= 0, "return_pct"].sum()

        rows.append({
            "월": month,
            "거래": len(g),
            "승률_%": round(wins / len(g) * 100, 2),
            "합산수익률_%": round(g["return_pct"].sum(), 2),
            "평균거래_%": round(g["return_pct"].mean(), 2),
            "평균이익_%": round(
                g.loc[g["return_pct"] > 0, "return_pct"].mean(), 2
            ) if wins else 0.0,
            "평균손실_%": round(
                g.loc[g["return_pct"] <= 0, "return_pct"].mean(), 2
            ) if wins < len(g) else 0.0,
            "PF": round(
                gross_profit / gross_loss, 2
            ) if gross_loss > 0 else np.inf,
            "ATR_STOP": int((g["reason"] == "ATR_STOP").sum()),
            "MARKET_CLOSE": int((g["reason"] == "MARKET_CLOSE").sum()),
        })

    return pd.DataFrame(rows)


def _trade_quality(tdf):
    if tdf is None or tdf.empty:
        return {
            "평균거래_%": 0.0,
            "평균이익_%": 0.0,
            "평균손실_%": 0.0,
            "ProfitFactor": 0.0,
            "최고거래_%": 0.0,
            "최악거래_%": 0.0,
            "중앙보유봉": 0.0,
        }

    wins = tdf["return_pct"] > 0
    gross_profit = tdf.loc[wins, "return_pct"].sum()
    gross_loss = -tdf.loc[~wins, "return_pct"].sum()

    return {
        "평균거래_%": round(tdf["return_pct"].mean(), 3),
        "평균이익_%": round(
            tdf.loc[wins, "return_pct"].mean(), 3
        ) if wins.any() else 0.0,
        "평균손실_%": round(
            tdf.loc[~wins, "return_pct"].mean(), 3
        ) if (~wins).any() else 0.0,
        "ProfitFactor": round(
            gross_profit / gross_loss, 2
        ) if gross_loss > 0 else np.inf,
        "최고거래_%": round(tdf["return_pct"].max(), 3),
        "최악거래_%": round(tdf["return_pct"].min(), 3),
        "중앙보유봉": round(tdf["hold_bars"].median(), 1)
            if "hold_bars" in tdf.columns else 0.0,
    }


def _monthly_report(tdf, atr_stop):
    if tdf is None or tdf.empty:
        return pd.DataFrame()

    x = tdf.copy()
    x["exit_time"] = pd.to_datetime(
        x["exit_time"], errors="coerce"
    )
    x["month"] = x["exit_time"].dt.strftime("%Y-%m")

    rows = []

    for month, g in x.groupby("month", sort=True):
        wins = g["return_pct"] > 0
        gp = g.loc[wins, "return_pct"].sum()
        gl = -g.loc[~wins, "return_pct"].sum()

        rows.append({
            "ATR_STOP": atr_stop,
            "월": month,
            "거래": len(g),
            "승률_%": round(wins.mean() * 100, 2),
            "합산수익률_%": round(g["return_pct"].sum(), 2),
            "평균거래_%": round(g["return_pct"].mean(), 2),
            "평균이익_%": round(
                g.loc[wins, "return_pct"].mean(), 2
            ) if wins.any() else 0.0,
            "평균손실_%": round(
                g.loc[~wins, "return_pct"].mean(), 2
            ) if (~wins).any() else 0.0,
            "PF": round(gp / gl, 2) if gl > 0 else np.inf,
            "ATR청산": int(
                (g["reason"] == "ATR_STOP").sum()
            ),
            "장마감청산": int(
                (g["reason"] == "MARKET_CLOSE").sum()
            ),
        })

    return pd.DataFrame(rows)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--size", type=float, default=0.25
    )

    parser.add_argument(
        "--cost", type=float, default=0.0
    )

    args = parser.parse_args()

    z = prepare()
    z = build_signals(z)

    print("\n" + "=" * 78)
    print("G1 EOD-FIXED TRADE ANALYSIS")
    print("=" * 78)
    print("Entry = ST + 2/4 Context")
    print("ST    = 12 / 3.5")
    print("Exit  = ATR STOP + 매 NY 거래일 EOD 청산")
    print("Size  =", args.size)
    print("※ EOD 청산봉 동일봉 재진입 금지")
    print("※ 날짜를 넘어가는 포지션은 정상적으로 발생하면 안 됩니다.")

    stops = [1.5, 2.0, 2.5, 3.0]

    summary_rows = []
    monthly_frames = []
    all_trade_rows = []

    for stop in stops:

        result = run_backtest(
            z,
            "gate_2of4",
            position_size=args.size,
            stop_atr_mult=stop,
            cost_pct=args.cost / 100.0,
            exit_mode=None,
            cooldown_bars=0,
        )

        tdf = result["trade_log"].copy()

        overnight = 0

        if not tdf.empty:
            tdf["entry_time"] = pd.to_datetime(
                tdf["entry_time"],
                errors="coerce"
            )
            tdf["exit_time"] = pd.to_datetime(
                tdf["exit_time"],
                errors="coerce"
            )

            overnight = int(
                (
                    tdf["entry_time"].dt.date
                    != tdf["exit_time"].dt.date
                ).sum()
            )

        q = _trade_quality(tdf)

        summary_rows.append({
            "ATR_STOP": stop,
            "최종자산": round(result["final_asset"]),
            "수익률_%": round(result["return_pct"], 2),
            "MDD_%": round(result["mdd_pct"], 2),
            "거래": result["trades"],
            "승률_%": round(result["winrate_pct"], 2),
            "최대연속손실": result["max_loss_streak"],
            "ATR청산": result["atr_exits"],
            "장마감청산": result["market_close_exits"],
            "날짜넘김": overnight,
            **q,
        })

        monthly = _monthly_report(tdf, stop)
        if not monthly.empty:
            monthly_frames.append(monthly)

        if not tdf.empty:
            tdf.insert(0, "ATR_STOP_SETTING", stop)
            all_trade_rows.append(tdf)

        tdf.to_csv(
            f"USA_G1_EODFIX_ATR_{stop:g}_trade_log.csv",
            index=False
        )

    summary = pd.DataFrame(summary_rows)

    # ============================================================
    # MAIN-LEVEL EOD DIAGNOSTIC
    # run_backtest() 내부 지역변수에 의존하지 않고,
    # 동일한 규칙으로 EOD 청산봉을 독립적으로 계산합니다.
    # ============================================================
    ny_series = z["time_ny"]
    z["_diag_ny_date"] = ny_series.dt.date
    z["_diag_row_pos"] = np.arange(len(z))

    diag_eod_rows = []

    for _, day in z.groupby("_diag_ny_date", sort=True):

        after_1545 = day[
            (
                day["time_ny"].dt.hour > 15
            )
            | (
                day["time_ny"].dt.hour.eq(15)
                & day["time_ny"].dt.minute.ge(45)
            )
        ]

        if len(after_1545):
            rr = after_1545.iloc[0]
        elif len(day):
            rr = day.iloc[-1]
        else:
            continue

        diag_eod_rows.append({
            "date_ny": rr["time_ny"].date(),
            "eod_ny": rr["time_ny"],
            "eod_utc": rr["dt"],
            "row_pos": int(rr["_diag_row_pos"]),
        })

    eod_df = pd.DataFrame(diag_eod_rows)

    if not eod_df.empty:
        print("\n[검증] 선택된 EOD 청산 시각 앞 20개")
        print(
            eod_df.head(20)[
                ["date_ny", "eod_ny", "eod_utc"]
            ].to_string(index=False)
        )

        bad_eod = eod_df[
            ~(
                (eod_df["eod_ny"].dt.hour > 15)
                | (
                    eod_df["eod_ny"].dt.hour.eq(15)
                    & eod_df["eod_ny"].dt.minute.ge(45)
                )
            )
        ]

        print(
            f"\n[검증] 15:45 ET 이전 EOD 봉 = "
            f"{len(bad_eod)}건"
        )

        eod_df.to_csv(
            "USA_G1_EOD_SELECTED_BARS.csv",
            index=False
        )

    print("\n[1] EOD 수정 후 ATR별 성과")
    print(summary.to_string(index=False))

    summary.to_csv(
        "USA_G1_EODFIX_SUMMARY.csv",
        index=False
    )

    if monthly_frames:
        monthly_all = pd.concat(
            monthly_frames,
            ignore_index=True
        )

        print("\n[2] EOD 수정 후 월간 분석")
        print(monthly_all.to_string(index=False))

        monthly_all.to_csv(
            "USA_G1_EODFIX_MONTHLY.csv",
            index=False
        )

    # ATR 2.0 상세 거래
    base = run_backtest(
        z,
        "gate_2of4",
        position_size=args.size,
        stop_atr_mult=2.0,
        cost_pct=args.cost / 100.0,
        exit_mode=None,
        cooldown_bars=0,
    )

    base_tdf = base["trade_log"].copy()

    if not base_tdf.empty:

        base_tdf["entry_time"] = pd.to_datetime(
            base_tdf["entry_time"], errors="coerce"
        )
        base_tdf["exit_time"] = pd.to_datetime(
            base_tdf["exit_time"], errors="coerce"
        )

        base_tdf["overnight"] = (
            base_tdf["entry_time"].dt.date
            != base_tdf["exit_time"].dt.date
        )

        print("\n[3] ATR 2.0 거래별 결과 — 수익순")

        cols = [
            "entry_time",
            "exit_time",
            "direction",
            "entry",
            "exit",
            "return_pct",
            "reason",
            "hold_bars",
            "overnight",
        ]

        cols = [
            c for c in cols
            if c in base_tdf.columns
        ]

        ranked = base_tdf.sort_values(
            "return_pct",
            ascending=False
        )[cols]

        print(ranked.to_string(index=False))

        ranked.to_csv(
            "USA_G1_EODFIX_ATR2_TRADE_RANKED.csv",
            index=False
        )

        overnight_n = int(
            base_tdf["overnight"].sum()
        )

        print(
            f"\n[검증] ATR 2.0 날짜넘김 거래 = "
            f"{overnight_n}건"
        )

        if overnight_n == 0:
            print(
                "✅ EOD 청산 검증 통과: "
                "하루를 넘기는 거래가 없습니다."
            )
        else:
            print(
                "❌ EOD 청산 검증 실패: "
                "날짜를 넘긴 거래가 있습니다."
            )

    if not eod_df.empty:
        # EOD 선택 자체가 15:45 ET 이후인지 최종 확인.
        bad_count = len(
            eod_df[
                ~(
                    (eod_df["eod_ny"].dt.hour > 15)
                    | (
                        eod_df["eod_ny"].dt.hour.eq(15)
                        & eod_df["eod_ny"].dt.minute.ge(45)
                    )
                )
            ]
        )
        if bad_count == 0:
            print(
                "✅ EOD 시각 검증 통과: "
                "모든 선택 봉이 15:45 ET 이후입니다."
            )
        else:
            print(
                f"❌ EOD 시각 검증 실패: "
                f"{bad_count}건이 15:45 ET 이전입니다."
            )

    print("\n결과 파일:")
    print("  USA_G1_EODFIX_SUMMARY.csv")
    print("  USA_G1_EODFIX_MONTHLY.csv")
    print("  USA_G1_EODFIX_ATR2_TRADE_RANKED.csv")
    print("  USA_G1_EOD_SELECTED_BARS.csv")
    print("  USA_G1_EODFIX_ATR_*_trade_log.csv")


if __name__ == "__main__":
    main()
if __name__ == "__main__":
    main()
if __name__ == "__main__":
    main()
