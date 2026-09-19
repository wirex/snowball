import pandas as pd
from pathlib import Path

BASE_DIR = Path("/Users/wirex/src/trading")
DATA_DIR = BASE_DIR / "kis_csv_data"

FILES = sorted(DATA_DIR.glob("USA_SOXS_*.csv"))

print("=" * 100)
print("SOXS 원본 1분봉 정규장 데이터 진단")
print("=" * 100)
print(f"경로      : {DATA_DIR}")
print(f"파일 수   : {len(FILES)}")
print()

results = []

for file in FILES:

    try:
        df = pd.read_csv(file)

        if "datetime" not in df.columns:
            print(f"⚠️ datetime 없음: {file.name}")
            continue

        # 중요:
        # 원본 datetime은 이미 ET이므로 UTC 변환 금지
        df["dt"] = pd.to_datetime(
            df["datetime"],
            errors="coerce"
        )

        df = df.dropna(subset=["dt"]).copy()

        if df.empty:
            continue

        df["date"] = df["dt"].dt.date
        df["time"] = df["dt"].dt.time

        # -----------------------------------------
        # 날짜별
        # -----------------------------------------
        for day, g in df.groupby("date"):

            g = g.sort_values("dt")

            # 정규장만 추출
            regular = g[
                (g["dt"].dt.time >= pd.Timestamp("09:30").time())
                &
                (g["dt"].dt.time <= pd.Timestamp("15:59").time())
            ].copy()

            regular_times = (
                regular["dt"]
                .drop_duplicates()
                .sort_values()
            )

            if regular_times.empty:
                continue

            first_dt = regular_times.iloc[0]
            last_dt = regular_times.iloc[-1]

            bar_count = len(regular_times)

            # 정상 정규장 1분봉
            expected = pd.date_range(
                start=pd.Timestamp(f"{day} 09:30:00"),
                end=pd.Timestamp(f"{day} 15:59:00"),
                freq="1min"
            )

            actual = set(regular_times)

            missing = [
                x for x in expected
                if x not in actual
            ]

            # 연속 누락 구간
            missing_ranges = []

            if missing:

                start = missing[0]
                prev = missing[0]

                for x in missing[1:]:

                    if x - prev != pd.Timedelta(minutes=1):

                        missing_ranges.append(
                            (start, prev)
                        )

                        start = x

                    prev = x

                missing_ranges.append(
                    (start, prev)
                )

            # 가장 큰 gap
            diffs = regular_times.diff().dropna()

            if len(diffs):
                max_gap_min = (
                    diffs.max().total_seconds() / 60
                )
            else:
                max_gap_min = 0

            full_ok = (
                bar_count == 390
                and len(missing) == 0
            )

            results.append({
                "file": file.name,
                "date": str(day),
                "first": first_dt.strftime("%H:%M"),
                "last": last_dt.strftime("%H:%M"),
                "bars": bar_count,
                "missing": len(missing),
                "max_gap": max_gap_min,
                "full_ok": full_ok,
                "missing_ranges": missing_ranges,
            })

    except Exception as e:

        print(
            f"❌ {file.name}: {type(e).__name__}: {e}"
        )


# =========================================================
# 결과
# =========================================================

result = pd.DataFrame(results)

if result.empty:
    print("❌ 결과가 없습니다.")
    raise SystemExit


print()
print("=" * 100)
print("1. 날짜별 SOXS 정규장 데이터")
print("=" * 100)

for _, r in result.iterrows():

    status = "✅ 정상" if r["full_ok"] else "❌ 누락"

    print(
        f'{r["date"]} | '
        f'{r["first"]} ~ {r["last"]} | '
        f'{r["bars"]}/390봉 | '
        f'누락 {r["missing"]} | '
        f'최대Gap {r["max_gap"]:.0f}분 | '
        f'{status}'
    )


# =========================================================
# 누락 날짜
# =========================================================

bad = result[~result["full_ok"]]

print()
print("=" * 100)
print(f"2. 정규장 데이터 누락 날짜 = {len(bad)}")
print("=" * 100)

for _, r in bad.iterrows():

    print(
        f'{r["date"]} | '
        f'{r["first"]} ~ {r["last"]} | '
        f'{r["bars"]}/390 | '
        f'누락 {r["missing"]}'
    )


# =========================================================
# 실제 누락 구간
# =========================================================

print()
print("=" * 100)
print("3. 실제 누락 구간")
print("=" * 100)

found = False

for _, r in result.iterrows():

    if not r["missing_ranges"]:
        continue

    found = True

    print(f'\n📅 {r["date"]}')

    for start, end in r["missing_ranges"]:

        print(
            f'   ❌ {start.strftime("%H:%M")}'
            f' ~ '
            f'{end.strftime("%H:%M")}'
        )

if not found:
    print("✅ 정규장 중간 누락 없음")


# =========================================================
# 요약
# =========================================================

total = len(result)
ok = int(result["full_ok"].sum())
bad_count = total - ok

print()
print("=" * 100)
print("4. 최종 요약")
print("=" * 100)

print(f"전체 날짜    : {total}")
print(f"정상         : {ok}")
print(f"누락         : {bad_count}")
print(f"정상 비율    : {ok / total * 100:.1f}%")

print()
print("정상 기준:")
print("09:30:00 ~ 15:59:00")
print("390개 1분봉")
print("=" * 100)


# =========================================================
# CSV 저장
# =========================================================

out = BASE_DIR / "SOXS_RAW_1MIN_DIAGNOSTIC.csv"

result.drop(
    columns=["missing_ranges"]
).to_csv(
    out,
    index=False,
    encoding="utf-8-sig"
)

print()
print(f"📄 결과 저장: {out}")