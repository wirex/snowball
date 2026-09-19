from pathlib import Path
import os
import glob
import re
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

    # TR의 첫 값은 이전 종가가 없어 NaN입니다.
    # 따라서 Wilder ATR(period)의 첫 유효값은 일반적으로 index=period 입니다.
    # period-1을 시작점으로 쓰면 basic_upper/basic_lower가 NaN인 상태에서
    # recursive band가 영원히 NaN으로 유지되는 문제가 발생합니다.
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


def main():
    z = prepare()
    z = build_signals(z)

    print("\n" + "=" * 78)
    print("SUPERTrend 진단 — Y7/Y8 EXIT가 0인 원인 확인")
    print("=" * 78)

    # 1) Raw / confirmed direction distribution
    raw_counts = z["st_raw"].value_counts(dropna=False).sort_index()
    st_counts = z["st"].value_counts(dropna=False).sort_index()

    print("\n[1] ST 방향 분포")
    print("RAW ST:")
    print(raw_counts.to_string())
    print("\nCONFIRMED ST:")
    print(st_counts.to_string())

    # 2) Number of raw and confirmed flips
    raw_flip = (
        z["st_raw"].ne(z["st_raw"].shift(1))
        & z["st_raw"].ne(0)
        & z["st_raw"].shift(1).ne(0)
    )
    st_flip = (
        z["st"].ne(z["st"].shift(1))
        & z["st"].ne(0)
        & z["st"].shift(1).ne(0)
    )

    print("\n[2] 방향 전환 횟수")
    print("RAW ST FLIP       =", int(raw_flip.sum()))
    print("CONFIRMED ST FLIP =", int(st_flip.sum()))

    # 3) Recalculate bands exactly as Y8 and inspect price-vs-active-ST.
    st_df = pd.DataFrame({
        "open": z["soxl_open"],
        "high": z["soxl_high"],
        "low": z["soxl_low"],
        "close": z["soxl"],
    })

    raw, upper, lower = supertrend(
        st_df,
        period=12,
        multiplier=3.5
    )

    active_st = np.where(raw == 1, lower, upper)
    price = z["soxl"].to_numpy(float)

    valid = np.isfinite(active_st) & np.isfinite(price)

    above = int(np.sum(valid & (price > active_st)))
    below = int(np.sum(valid & (price < active_st)))
    equal = int(np.sum(valid & (price == active_st)))

    print("\n[3] 가격 ↔ 활성 Supertrend 위치")
    print("가격 > ST :", above)
    print("가격 < ST :", below)
    print("가격 = ST :", equal)
    print("유효 ST 값   :", int(valid.sum()))
    print("ST Upper 유효:", int(np.isfinite(upper).sum()))
    print("ST Lower 유효:", int(np.isfinite(lower).sum()))

    # 4) Direct cross of price and active ST.
    relation = np.zeros(len(z), dtype=int)
    relation[valid & (price > active_st)] = 1
    relation[valid & (price < active_st)] = -1

    prev_relation = pd.Series(relation).shift(1).to_numpy()
    cross = (
        (relation != 0)
        & (prev_relation != 0)
        & (relation != prev_relation)
    )

    print("가격/ST 직접 교차 =", int(cross.sum()))

    # 5) Show actual ST transitions if any.
    flip_idx = np.flatnonzero(raw_flip.to_numpy())
    if len(flip_idx):
        print("\n[4] RAW ST 전환 샘플")
        rows = []
        for i in flip_idx[:30]:
            rows.append({
                "dt": z.iloc[i]["dt"],
                "price": z.iloc[i]["soxl"],
                "raw_prev": z.iloc[i-1]["st_raw"],
                "raw_now": z.iloc[i]["st_raw"],
                "upper": upper[i],
                "lower": lower[i],
            })
        print(pd.DataFrame(rows).to_string(index=False))
    else:
        print("\n[4] RAW ST 전환이 0회입니다.")
        print("→ 수정된 Supertrend 계산에서도 전환이 0회인지 확인해야 합니다.")
        print("→ 이전 진단의 '가격/ST 교차 0'은 band NaN 버그 때문에 발생한 것이므로 폐기합니다.")

    # 6) Save diagnostic CSV with all relevant fields.
    diag = z[[
        "dt", "soxl", "st_raw", "st", "st_prev",
        "nq_prev", "soxx_prev", "nvda_prev", "mu_prev",
        "gate_2of4"
    ]].copy()

    diag["st_upper"] = upper
    diag["st_lower"] = lower
    diag["active_st"] = active_st
    diag["price_minus_st"] = diag["soxl"] - diag["active_st"]
    diag["price_st_relation"] = relation
    diag["raw_flip"] = raw_flip.to_numpy()
    diag["confirmed_flip"] = st_flip.to_numpy()
    diag["price_st_cross"] = cross

    diag.to_csv(
        "USA_ST_DIAGNOSTIC.csv",
        index=False
    )

    print("\n진단 파일 저장:")
    print("  USA_ST_DIAGNOSTIC.csv")


if __name__ == "__main__":
    main()
