"""Prepare Yahoo PHLX SOX 1-minute bars for the production BOS/CHoCH engine."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

import pandas as pd


NEW_YORK = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")


def prepare_sox_bos_minute_frame(
    source_df: Optional[pd.DataFrame],
    now: Optional[datetime] = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Normalize completed Yahoo ^SOX OHLC rows to the server BOS input schema.

    Yahoo timestamps are UTC. The BOS engine minute_key is New York local
    wall time, matching the existing USA minute-buffer convention. The current
    forming minute is always excluded. Missing index volume is retained as NaN;
    price-structure BOS/CHoCH does not require volume.
    """
    empty_columns = [
        "minute_key", "stck_oprc", "stck_hgpr", "stck_lwpr",
        "stck_prpr", "cntg_vol", "timestamp_utc",
    ]
    empty = pd.DataFrame(columns=empty_columns)
    meta: dict[str, Any] = {
        "source_symbol": "^SOX",
        "available": False,
        "is_live": False,
        "bars": 0,
        "latest_bar_key": "",
        "latest_bar_timestamp_utc": None,
        "data_age_minutes": None,
        "reason": "PHLX ^SOX 데이터 없음",
    }

    if source_df is None or not isinstance(source_df, pd.DataFrame) or source_df.empty:
        return empty, meta

    raw = source_df.copy()
    if "Timestamp" not in raw.columns:
        meta["reason"] = "Yahoo SOX Timestamp 컬럼 없음"
        return empty, meta

    aliases = {
        "Open": ("Open", "open", "stck_oprc"),
        "High": ("High", "high", "stck_hgpr"),
        "Low": ("Low", "low", "stck_lwpr"),
        "Close": ("Close", "close", "stck_prpr"),
        "Volume": ("Volume", "volume", "cntg_vol"),
    }
    selected = {
        target: next((name for name in names if name in raw.columns), None)
        for target, names in aliases.items()
    }
    if any(selected[name] is None for name in ("Open", "High", "Low", "Close")):
        meta["reason"] = "Yahoo SOX OHLC 컬럼 부족"
        return empty, meta

    timestamps = pd.to_datetime(raw["Timestamp"], utc=True, errors="coerce")
    work = pd.DataFrame({"timestamp_utc": timestamps})
    for target in ("Open", "High", "Low", "Close", "Volume"):
        source = selected[target]
        work[target] = (
            pd.to_numeric(
                raw[source].astype(str).str.replace(",", "", regex=False),
                errors="coerce",
            )
            if source else float("nan")
        )
    work = work.dropna(subset=["timestamp_utc", "Open", "High", "Low", "Close"]).copy()
    work = work[
        (work["Open"] > 0) & (work["High"] > 0)
        & (work["Low"] > 0) & (work["Close"] > 0)
    ].copy()
    if work.empty:
        meta["reason"] = "유효한 PHLX SOX OHLC 행 없음"
        return empty, meta

    now_kst = pd.Timestamp(now or datetime.now(KST))
    if now_kst.tzinfo is None:
        now_kst = now_kst.tz_localize(KST)
    else:
        now_kst = now_kst.tz_convert(KST)
    current_minute_kst = now_kst.floor("min")
    work["timestamp_kst"] = work["timestamp_utc"].dt.tz_convert(KST)

    # Include only fully closed one-minute observations, comparing instants in KST.
    work = work[work["timestamp_kst"] < current_minute_kst]
    work = (
        work.sort_values("timestamp_utc")
        .drop_duplicates(subset=["timestamp_utc"], keep="last")
        .reset_index(drop=True)
    )
    if work.empty:
        meta["reason"] = "완료된 PHLX SOX 1분봉 없음"
        return empty, meta

    local_stamps = work["timestamp_utc"].dt.tz_convert(NEW_YORK)
    result = pd.DataFrame({
        "minute_key": local_stamps.dt.strftime("%Y%m%d%H%M"),
        "stck_oprc": work["Open"].astype(float),
        "stck_hgpr": work["High"].astype(float),
        "stck_lwpr": work["Low"].astype(float),
        "stck_prpr": work["Close"].astype(float),
        "cntg_vol": pd.to_numeric(work["Volume"], errors="coerce"),
        "timestamp_utc": work["timestamp_utc"],
    })
    latest = work["timestamp_utc"].iloc[-1]
    latest_kst = work["timestamp_kst"].iloc[-1]
    age_minutes = max(0.0, (now_kst - latest_kst).total_seconds() / 60.0)
    meta.update({
        "available": True,
        "bars": int(len(result)),
        "latest_bar_key": str(result["minute_key"].iloc[-1]),
        "latest_bar_timestamp_utc": latest.isoformat(),
        "data_age_minutes": round(age_minutes, 2),
        "reason": "OK",
    })
    return result.reset_index(drop=True), meta
