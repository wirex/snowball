
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
USA NQ + SOXX Context Exact-ish Backtest (ET FIXED)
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
    """
    KIS USA CSV의 datetime은 미국 동부시간(ET) 기준 naive datetime이다.

    예:
        2026-04-21 09:30:00
        2026-04-21 15:59:00

    따라서 이것을 UTC라고 가정하면 안 된다.
    naive datetime은 America/New_York으로 localize한 뒤 UTC로 변환한다.

    주의:
      - NQ(Databento)는 load_nq_symbol()에서 별도로 UTC 처리한다.
      - timezone-aware datetime이 이미 들어온 파일은 그대로 UTC로 변환한다.
    """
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

            raw_dt = pd.to_datetime(
                x[dt_col],
                errors="coerce",
            )

            # KIS USA CSV: naive ET
            # 이미 timezone이 있는 데이터는 해당 timezone을 UTC로 변환.
            try:
                if raw_dt.dt.tz is None:
                    dt_utc = (
                        raw_dt.dt
                        .tz_localize("America/New_York")
                        .dt
                        .tz_convert("UTC")
                    )
                else:
                    dt_utc = raw_dt.dt.tz_convert("UTC")
            except Exception:
                # 혼합/비표준 timezone 입력에 대한 안전 fallback
                dt_utc = pd.to_datetime(
                    x[dt_col],
                    errors="coerce",
                    utc=True,
                )

            y = pd.DataFrame({
                "dt": dt_utc,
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
    """
    UTC로 통일된 시각을 NY 현지시간으로 변환하여
    미국 정규장 09:30~15:59 ET만 남긴다.

    이렇게 하면 EDT/EST 전환을 하드코딩하지 않아도 된다.
    """
    if df.empty:
        return df

    x = df.copy()
    x["dt"] = pd.to_datetime(
        x["dt"],
        utc=True,
    )

    x["dt_ny"] = x["dt"].dt.tz_convert(
        "America/New_York"
    )

    t = x["dt_ny"].dt.time

    x = x[
        (t >= pd.Timestamp("09:30:00").time())
        & (t <= pd.Timestamp("15:59:59").time())
    ].copy()

    x = x.drop(columns=["dt_ny"])

    return x.reset_index(drop=True)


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
            how="outer"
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

    z = base.copy()
    z["soxx"] = asof_close(z, c, "soxx").to_numpy()
    z["nvda"] = asof_close(z, v, "nvda").to_numpy()
    z["mu"] = asof_close(z, m, "mu").to_numpy()
    z["nq"] = asof_close(z, nq5, "nq").to_numpy()

    # Only rows with the required context history are usable.
    # UNION timeline에서는 SOXS가 없는 후반 봉도 유지합니다.
    # SOXL + context가 있어야 ST/진입판단을 계산할 수 있습니다.
    z = z.dropna(
        subset=["soxl", "soxx", "nvda", "mu", "nq"]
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


def run_backtest(
    z,
    gate_col,
    position_size=0.25,
    stop_atr_mult=2.0,
    cost_pct=0.0,
    exit_mode=None,
    cooldown_bars=0,
):
    """
    UNION TIMELINE BACKTEST

    핵심:
      - SOXL/SOXS를 inner merge하지 않는다.
      - SOXL/SOXS 각각의 실제 5분봉 timestamp union을 master timeline으로 사용.
      - 보유 방향의 가격은 해당 종목의 최근 실제 완료봉을 사용.
      - Context(NQ/SOXX/NVDA/MU)는 기존 AS-OF 값을 그대로 사용.
      - 매 NY 거래일 EOD는 해당 종목의 15:45 ET 이후 첫 실제 봉에서 청산.
      - 어떤 청산 봉이든 same-bar 재진입 금지.
      - overnight 금지.

    gate_col은 z에 이미 존재하는 entry gate를 사용한다.
    """

    z = z.sort_values("dt").reset_index(drop=True).copy()

    # SOXL/SOXS 각 행이 실제로 존재하는지 확인.
    # prepare()에서 SOXL/SOXS 가격이 missing이면 NaN으로 남아 있을 수 있다.
    soxl_valid = z["soxl"].notna()
    soxs_valid = z["soxs"].notna()

    # 종목별 ATR 계산
    soxl_prev = z["soxl"].shift(1)
    soxl_tr = pd.concat([
        z["soxl_high"] - z["soxl_low"],
        (z["soxl_high"] - soxl_prev).abs(),
        (z["soxl_low"] - soxl_prev).abs(),
    ], axis=1).max(axis=1)
    soxl_atr = soxl_tr.ewm(
        alpha=1 / 12, min_periods=12, adjust=False
    ).mean()

    soxs_prev = z["soxs"].shift(1)
    soxs_tr = pd.concat([
        z["soxs_high"] - z["soxs_low"],
        (z["soxs_high"] - soxs_prev).abs(),
        (z["soxs_low"] - soxs_prev).abs(),
    ], axis=1).max(axis=1)
    soxs_atr = soxs_tr.ewm(
        alpha=1 / 12, min_periods=12, adjust=False
    ).mean()

    # 현재 봉 시가 진입이므로 현재 봉 ATR은 look-ahead 방지를 위해 사용하지 않는다.
    z["soxl_atr_prev"] = soxl_atr.shift(1)
    z["soxs_atr_prev"] = soxs_atr.shift(1)

    # 각 NY 날짜별 EOD:
    # SOXL / SOXS 각각 15:45 ET 이후 첫 실제 봉.
    ny = z["time_ny"]
    z["_ny_date_bt"] = ny.dt.date

    eod_pos = {}

    for _, day in z.groupby("_ny_date_bt", sort=True):

        # SOXL 기준 EOD 실제 봉
        soxl_after = day[
            soxl_valid.loc[day.index]
            & (
                (day["time_ny"].dt.hour > 15)
                | (
                    day["time_ny"].dt.hour.eq(15)
                    & day["time_ny"].dt.minute.ge(45)
                )
            )
        ]

        # SOXS 기준 EOD 실제 봉
        soxs_after = day[
            soxs_valid.loc[day.index]
            & (
                (day["time_ny"].dt.hour > 15)
                | (
                    day["time_ny"].dt.hour.eq(15)
                    & day["time_ny"].dt.minute.ge(45)
                )
            )
        ]

        pos_map = {}

        if len(soxl_after):
            pos_map["SOXL"] = int(soxl_after.index[0])

        if len(soxs_after):
            pos_map["SOXS"] = int(soxs_after.index[0])

        # 어느 한쪽도 15:45 이후 봉이 없으면 그 날짜의 마지막 실제 봉을
        # 그 종목의 마지막 청산봉으로 사용할 수 있도록 보정.
        if "SOXL" not in pos_map:
            soxl_day = day[soxl_valid.loc[day.index]]
            if len(soxl_day):
                pos_map["SOXL"] = int(soxl_day.index[-1])

        if "SOXS" not in pos_map:
            soxs_day = day[soxs_valid.loc[day.index]]
            if len(soxs_day):
                pos_map["SOXS"] = int(soxs_day.index[-1])

        eod_pos[day["_ny_date_bt"].iloc[0]] = pos_map

    equity = INITIAL
    pos = 0
    qty = 0.0
    entry_px = 0.0
    entry_time = None
    entry_symbol = None
    entry_atr = np.nan
    stop_price = np.nan

    peak = equity
    mdd = 0.0

    trades = []
    loss_streak = 0
    max_loss_streak = 0

    # position별 마지막 실제 price
    last_soxl = np.nan
    last_soxs = np.nan
    last_soxl_time = None
    last_soxs_time = None

    stats = {
        "entries": 0,
        "atr_exits": 0,
        "market_close_exits": 0,
        "cooldown_blocked_entries": 0,
        "eod_missing": 0,
        "entries_blocked_after_eod": 0,
        "union_rows": len(z),
    }

    cooldown_remaining = 0

    for i in range(len(z)):

        r = z.iloc[i]
        skip_entry_after_close = False

        # 실제 종목 price cache 업데이트
        if pd.notna(r["soxl"]):
            last_soxl = float(r["soxl"])
            last_soxl_time = r["dt"]

        if pd.notna(r["soxs"]):
            last_soxs = float(r["soxs"])
            last_soxs_time = r["dt"]

        if pd.isna(r["st_prev"]):
            continue

        desired = int(r["st_prev"])
        gate = bool(r[gate_col])

        if cooldown_remaining > 0:
            cooldown_remaining -= 1

        # --------------------------------------------------------
        # 보유 포지션 관리
        # --------------------------------------------------------
        if pos != 0:

            if pos == 1:
                px = last_soxl
                px_time = last_soxl_time
                symbol = "SOXL"
            else:
                px = last_soxs
                px_time = last_soxs_time
                symbol = "SOXS"

            # 현재 row 시점에서 보유종목 실제 값이 없으면
            # 해당 side의 마지막 실제 완료값을 사용.
            if not np.isfinite(px):
                continue

            if entry_px <= 0:
                continue

            current_ret = (
                (px - entry_px)
                / entry_px
                * pos
            )

            stop = False
            stop_fill_px = None

            # 진입 시 직전 완료봉 ATR로 계산한 고정 손절가격을 사용한다.
            # LONG(SOXL): low <= stop_price
            # SHORT(SOXS): high >= stop_price
            if np.isfinite(stop_price):
                if pos == 1:
                    bar_open = r["soxl_open"]
                    bar_low = r["soxl_low"]
                    if np.isfinite(bar_low) and bar_low <= stop_price:
                        stop = True
                        # 갭 하락이면 봉 시가, 아니면 stop_price 체결
                        if np.isfinite(bar_open) and bar_open <= stop_price:
                            stop_fill_px = float(bar_open)
                        else:
                            stop_fill_px = float(stop_price)
                else:
                    bar_open = r["soxs_open"]
                    bar_high = r["soxs_high"]
                    if np.isfinite(bar_high) and bar_high >= stop_price:
                        stop = True
                        # 갭 상승이면 봉 시가, 아니면 stop_price 체결
                        if np.isfinite(bar_open) and bar_open >= stop_price:
                            stop_fill_px = float(bar_open)
                        else:
                            stop_fill_px = float(stop_price)

            # EOD: 보유 종목 실제 EOD 봉의 row position에서만 청산.
            eod_today = eod_pos.get(r["_ny_date_bt"], {})
            current_symbol_eod = (
                eod_today.get("SOXL")
                if pos == 1
                else eod_today.get("SOXS")
            )

            close_exit = (
                current_symbol_eod is not None
                and i == current_symbol_eod
            )

            if stop or close_exit:

                exit_px = (
                    float(stop_fill_px)
                    if stop and stop_fill_px is not None
                    else float(px)
                )
                ret = (
                    (exit_px - entry_px)
                    / entry_px
                    * pos
                )
                net_ret = ret - cost_pct

                equity += (
                    qty
                    * entry_px
                    * net_ret
                )

                reason = (
                    "ATR_STOP"
                    if stop
                    else "MARKET_CLOSE"
                )

                if stop:
                    stats["atr_exits"] += 1
                else:
                    stats["market_close_exits"] += 1

                trades.append({
                    "entry_time": entry_time,
                    "exit_time": r["dt"],
                    "entry_symbol": entry_symbol,
                    "direction": pos,
                    "entry": entry_px,
                    "exit": exit_px,
                    "return_pct": net_ret * 100,
                    "entry_atr": entry_atr,
                    "stop_price": stop_price,
                    "reason": reason,
                    "hold_bars": (
                        int(
                            (r["dt"] - entry_time)
                            .total_seconds() / 300
                        )
                        if entry_time is not None else None
                    ),
                    "entry_date_ny": (
                        entry_time.tz_convert("America/New_York").date()
                        if entry_time is not None
                        else None
                    ),
                    "exit_date_ny": r["time_ny"].date(),
                    "exit_price_time": px_time,
                })

                if net_ret > 0:
                    loss_streak = 0
                else:
                    loss_streak += 1
                    max_loss_streak = max(
                        max_loss_streak,
                        loss_streak,
                    )

                pos = 0
                qty = 0.0
                entry_px = 0.0
                entry_time = None
                entry_symbol = None
                entry_atr = np.nan
                stop_price = np.nan

                # 어떤 방식으로든 청산한 봉에서는 same-bar re-entry 금지.
                # 특히 ATR STOP이 발생한 같은 5분봉의 open으로 재진입하면
                # 실제 시장에서는 불가능한 look-ahead / 재진입 왜곡이 생긴다.
                skip_entry_after_close = True

                if stop:
                    cooldown_remaining = max(1, int(cooldown_bars))

        # --------------------------------------------------------
        # 신규 진입
        # --------------------------------------------------------
        # 중요:
        # EOD cutoff(15:45 ET) 이후에는 신규 진입 금지.
        # 이전 버전은 15:50/15:55 ET에 새 포지션을 잡을 수 있었고,
        # 그 결과 다음 날 15:45 ET까지 보유하는 "overnight" 거래가
        # 발생했다.
        after_eod_cutoff = (
            r["time_ny"].hour > 15
            or (
                r["time_ny"].hour == 15
                and r["time_ny"].minute >= 45
            )
        )

        if (
            pos == 0
            and gate
            and not skip_entry_after_close
        ):
            if after_eod_cutoff:
                stats["entries_blocked_after_eod"] += 1
                continue

            if cooldown_remaining > 0:
                stats["cooldown_blocked_entries"] += 1
                continue

            if desired == 1:

                if pd.isna(r["soxl_open"]) or pd.isna(r["soxl_atr_prev"]):
                    continue

                px = float(r["soxl_open"])
                entry_atr = float(r["soxl_atr_prev"])
                symbol = "SOXL"
                stop_price = px - stop_atr_mult * entry_atr

            elif desired == -1:

                if pd.isna(r["soxs_open"]) or pd.isna(r["soxs_atr_prev"]):
                    continue

                px = float(r["soxs_open"])
                entry_atr = float(r["soxs_atr_prev"])
                symbol = "SOXS"
                stop_price = px + stop_atr_mult * entry_atr

            else:
                continue

            if px <= 0 or not np.isfinite(stop_price) or stop_price <= 0:
                continue

            alloc = equity * position_size
            qty = alloc / px

            entry_px = px
            entry_time = r["dt"]
            entry_symbol = symbol
            pos = desired

            stats["entries"] += 1

        # MTM
        if pos == 1 and np.isfinite(last_soxl) and entry_px > 0:
            mtm = equity + qty * (last_soxl - entry_px)
        elif pos == -1 and np.isfinite(last_soxs) and entry_px > 0:
            mtm = equity + qty * (last_soxs - entry_px)
        else:
            mtm = equity

        peak = max(peak, mtm)

        if peak > 0:
            mdd = min(
                mdd,
                mtm / peak - 1.0
            )

    # 마지막 잔여 포지션은 데이터 종료 시점에 청산.
    if pos != 0 and entry_px > 0:

        if pos == 1:
            px = last_soxl
            symbol = "SOXL"
        else:
            px = last_soxs
            symbol = "SOXS"

        if np.isfinite(px):

            ret = (
                (px - entry_px)
                / entry_px
                * pos
            )

            net_ret = ret - cost_pct
            equity += qty * entry_px * net_ret

            trades.append({
                "entry_time": entry_time,
                "exit_time": z.iloc[-1]["dt"],
                "entry_symbol": entry_symbol,
                "direction": pos,
                "entry": entry_px,
                "exit": px,
                "return_pct": net_ret * 100,
                "reason": "END",
                "hold_bars": (
                    int(
                        (z.iloc[-1]["dt"] - entry_time)
                        .total_seconds() / 300
                    )
                    if entry_time is not None else None
                ),
            })

    tdf = pd.DataFrame(trades)

    if tdf.empty:
        winrate = 0.0
    else:
        winrate = (
            (tdf["return_pct"] > 0).mean()
            * 100.0
        )

    return {
        "final_asset": equity,
        "return_pct": (equity / INITIAL - 1) * 100,
        "mdd_pct": mdd * 100,
        "trades": len(tdf),
        "winrate_pct": winrate,
        "max_loss_streak": max_loss_streak,
        **stats,
        "trade_log": tdf,
    }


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
    print("USA UNION TIMELINE BACKTEST")
    print("=" * 78)
    print("Entry = ST + 2/4 Context")
    print("ST    = 12 / 3.5")
    print("Exit  = 진입시 고정 ATR STOP + 각 종목 실제 EOD")
    print("Size  =", args.size)
    print("※ SOXL/SOXS INNER MERGE 금지 → UNION 사용")
    print("※ SOXL/SOXS timestamp UNION 사용")
    print("※ 보유 종목의 실제 가격으로 MTM/EOD 처리")
    print("※ SOXL/SOXS 각각 직전 완료봉 ATR 사용")
    print("※ ATR STOP은 진입 시 고정 / 5분봉 High·Low 기준")
    print("※ 15:45 ET 이후 신규진입 금지 / overnight 금지")

    result = run_backtest(
        z,
        "gate_2of4",
        position_size=args.size,
        stop_atr_mult=2.0,
        cost_pct=args.cost / 100.0,
        exit_mode=None,
        cooldown_bars=0,
    )

    tdf = result["trade_log"].copy()

    if not tdf.empty:
        tdf["entry_time"] = pd.to_datetime(
            tdf["entry_time"], errors="coerce"
        )
        tdf["exit_time"] = pd.to_datetime(
            tdf["exit_time"], errors="coerce"
        )

        tdf["overnight"] = (
            tdf["entry_time"].dt.date
            != tdf["exit_time"].dt.date
        )

        overnight = int(tdf["overnight"].sum())

        print("\n[1] 정상화 후 결과")
        print(
            pd.DataFrame([{
                "최종자산": round(result["final_asset"]),
                "수익률_%": round(result["return_pct"], 2),
                "MDD_%": round(result["mdd_pct"], 2),
                "거래": result["trades"],
                "승률_%": round(result["winrate_pct"], 2),
                "최대연속손실": result["max_loss_streak"],
                "ATR청산": result["atr_exits"],
                "장마감청산": result["market_close_exits"],
                "날짜넘김": overnight,
                "EOD이후진입차단": result["entries_blocked_after_eod"],
                "UNION_ROWS": result["union_rows"],
            }]).to_string(index=False)
        )

        print("\n[2] 거래별 결과")
        cols = [
            "entry_time",
            "exit_time",
            "entry_symbol",
            "direction",
            "entry",
            "entry_atr",
            "stop_price",
            "exit",
            "return_pct",
            "reason",
            "hold_bars",
            "overnight",
        ]
        cols = [c for c in cols if c in tdf.columns]

        print(
            tdf.sort_values(
                "return_pct",
                ascending=False
            )[cols].to_string(index=False)
        )

        tdf.sort_values(
            "return_pct",
            ascending=False
        )[cols].to_csv(
            "USA_UNION_G1_ATR2_FIXED_TRADES.csv",
            index=False
        )

    else:
        print("\n거래가 없습니다.")

    print("\n[검증] UNION 데이터")
    print(f"Master UNION rows = {len(z):,}")
    print(f"SOXL 실제 row     = {int(z['soxl'].notna().sum()):,}")
    print(f"SOXS 실제 row     = {int(z['soxs'].notna().sum()):,}")

    print("\n검증")
    overnight_count = (
        int(tdf["overnight"].sum())
        if (not tdf.empty and "overnight" in tdf.columns)
        else 0
    )

    if overnight_count == 0:
        print("✅ 날짜넘김 = 0")
    else:
        print(f"❌ 날짜넘김 발생 = {overnight_count}")

    print("\n저장:")
    print("  USA_UNION_G1_ATR2_TRADES.csv")


if __name__ == "__main__":
    main()
