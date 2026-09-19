#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USA_LIVE_IDENTICAL_BACKTEST.py

현재 Snowball 9.18.12 USA Supertrend 주 엔진을 최대한 동일하게 재현하는
과거 1분봉 리플레이/백테스트 엔진.

핵심 재현 범위
----------------
1) USA 주 엔진 = Supertrend
2) SOXL 1분봉이 신호의 기준
3) 정규장 NY 09:30~16:00만 사용
4) 미국장 세션 시작 시 버퍼 리셋
5) 서버 USA_PRICE_BUFFER 최대 60봉과 동일하게 계산
   - 서버 버퍼는 '현재 진행 1분봉'을 포함하므로
     신호 계산에 사용하는 완료봉은 최대 59개
6) 서버와 동일한 drop_forming_bar 의미를 historical replay로 재현
   - 현재 시점의 1분봉을 진행봉으로 취급하고 계산에서는 제외
7) Supertrend = period 12 / multiplier 3.5
8) 전환 확인 = 서로 다른 완료봉 2개
9) RSI2 = 서버 calculate_usa_supertrend_signal()과 동일하게
   '완료된 1분봉 close'에 Wilder RSI(2)를 계산
10) AI BRAIN/Gemini는 과거 재현 대상에서 제외
    - 이 파일은 Quant 신호 자체의 일치 여부를 검증하는 목적

중요한 데이터 차이
--------------------
실제 서버는 약 12초 간격 current price를 받아 1분 OHLC를 직접 구성합니다.
과거 CSV는 거래소/KIS의 완성 1분 OHLC이므로 '수식/버퍼/확인 로직'은 동일하게
재현하지만 가격 샘플 자체가 100% 동일하지 않을 수 있습니다.

입력 기본 경로
----------------
/Users/wirex/src/trading/kis_csv_data

기본 입력 파일
----------------
USA_SOXL_YYYYMMDD.csv
또는
KIS_1MIN_ALL.csv

출력
----------------
USA_LIVE_IDENTICAL_SIGNALS.csv
USA_LIVE_IDENTICAL_TRADES.csv
USA_LIVE_IDENTICAL_DAILY.csv
USA_LIVE_IDENTICAL_SUMMARY.txt
USA_LIVE_IDENTICAL_LIVE_COMPARE.csv (server.log가 존재하면)

예시
----------------
python3 USA_LIVE_IDENTICAL_BACKTEST.py
python3 USA_LIVE_IDENTICAL_BACKTEST.py --date 20260918
python3 USA_LIVE_IDENTICAL_BACKTEST.py --date 20260918 --server-log /Users/wirex/src/trading/server.log
python3 USA_LIVE_IDENTICAL_BACKTEST.py --execution next_open --position-size 0.25
"""

from __future__ import annotations

import argparse
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None


# ============================================================================
# LIVE LOCKED DEFAULTS - server_9.18.12 기준
# ============================================================================
DEFAULT_DATA_DIR = Path("/Users/wirex/src/trading/kis_csv_data")
DEFAULT_OUTPUT_DIR = Path("/Users/wirex/src/trading")
DEFAULT_SERVER_LOG = Path("/Users/wirex/src/trading/server.log")

LIVE_MAX_BUFFER_LEN = 60
LIVE_ST_PERIOD = 12
LIVE_ST_MULTIPLIER = 3.5
LIVE_CONFIRM = 2
LIVE_REG_OPEN_MIN = 9 * 60 + 30
LIVE_REG_CLOSE_MIN = 16 * 60
LIVE_FORCE_CLOSE_MIN = 15 * 60 + 45

# KIS realistic one-way cost proxy from previous research.
# 0.25103% per side -> 0.50206% per completed entry/exit leg.
DEFAULT_ONE_WAY_COST_PCT = 0.25103
DEFAULT_POSITION_SIZE = 1.0
DEFAULT_EXECUTION = "next_open"

ET = "America/New_York"
KST = "Asia/Seoul"


# ============================================================================
# Utilities
# ============================================================================
def pct(a: float, b: float) -> float:
    if not np.isfinite(a) or not np.isfinite(b) or b == 0:
        return 0.0
    return (a / b - 1.0) * 100.0


def safe_float(x, default=np.nan) -> float:
    try:
        if x is None or (isinstance(x, str) and not x.strip()):
            return default
        v = float(str(x).replace(",", "").strip())
        return v
    except (TypeError, ValueError):
        return default


def parse_local_timestamp(s: pd.Series, timezone_name: str = ET) -> pd.Series:
    """Naive CSV datetime를 ET로 해석하고 tz-aware면 ET로 변환."""
    t = pd.to_datetime(s, errors="coerce", format="mixed")
    try:
        if getattr(t.dt, "tz", None) is not None:
            return t.dt.tz_convert(timezone_name)
        return t.dt.tz_localize(timezone_name, ambiguous="NaT", nonexistent="shift_forward")
    except Exception:
        # Series가 혼합/특이 timezone인 경우 개별 변환 fallback
        out = []
        for x in t:
            if pd.isna(x):
                out.append(pd.NaT)
                continue
            try:
                ts = pd.Timestamp(x)
                if ts.tzinfo is None:
                    ts = ts.tz_localize(timezone_name)
                else:
                    ts = ts.tz_convert(timezone_name)
                out.append(ts)
            except Exception:
                out.append(pd.NaT)
        return pd.Series(out, index=s.index)


def to_kst(ts) -> str:
    try:
        return pd.Timestamp(ts).tz_convert(KST).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts)


# ============================================================================
# Exact server calculation: _rsi_wilder + calculate_supertrend
# ============================================================================
def rsi_wilder(series: pd.Series, period: int = 2) -> pd.Series:
    """server.py _rsi_wilder()와 동일."""
    delta = pd.to_numeric(series, errors="coerce").diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.where(avg_loss != 0.0, 100.0)
    rsi = rsi.where(~((avg_gain == 0.0) & (avg_loss == 0.0)), 50.0)
    return rsi


def calculate_supertrend_exact(
    df: pd.DataFrame,
    period: int = LIVE_ST_PERIOD,
    multiplier: float = LIVE_ST_MULTIPLIER,
) -> Tuple[Optional[pd.Series], Optional[pd.Series]]:
    """server.py calculate_supertrend()의 핵심 계산을 그대로 옮긴 함수."""
    close_col = "close" if "close" in df.columns else "stck_prpr" if "stck_prpr" in df.columns else None
    if close_col is None:
        return None, None

    c = pd.to_numeric(df[close_col], errors="coerce")
    high_col = "high" if "high" in df.columns else "stck_hgpr" if "stck_hgpr" in df.columns else None
    low_col = "low" if "low" in df.columns else "stck_lwpr" if "stck_lwpr" in df.columns else None
    h = pd.to_numeric(df[high_col], errors="coerce") if high_col else c
    l = pd.to_numeric(df[low_col], errors="coerce") if low_col else c

    aligned = pd.concat([c, h, l], axis=1)
    aligned.columns = ["c", "h", "l"]
    aligned = aligned.dropna()
    n = len(aligned)
    if n < period + 2:
        return None, None

    c = aligned["c"]
    h = aligned["h"]
    l = aligned["l"]
    prev_c = c.shift(1)

    tr = pd.concat([
        (h - l).abs(),
        (h - prev_c).abs(),
        (l - prev_c).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    hl2 = (h + l) / 2.0
    basic_ub = hl2 + multiplier * atr
    basic_lb = hl2 - multiplier * atr

    final_ub = basic_ub.copy()
    final_lb = basic_lb.copy()
    st = pd.Series(index=c.index, dtype=float)
    trend = pd.Series(index=c.index, dtype=float)

    start = period
    while start < n and (pd.isna(atr.iloc[start]) or pd.isna(basic_ub.iloc[start])):
        start += 1
    if start >= n:
        return None, None

    trend.iloc[start] = 1 if c.iloc[start] >= hl2.iloc[start] else -1
    st.iloc[start] = basic_lb.iloc[start] if trend.iloc[start] == 1 else basic_ub.iloc[start]
    final_ub.iloc[start] = basic_ub.iloc[start]
    final_lb.iloc[start] = basic_lb.iloc[start]

    for i in range(start + 1, n):
        if basic_ub.iloc[i] < final_ub.iloc[i - 1] or c.iloc[i - 1] > final_ub.iloc[i - 1]:
            final_ub.iloc[i] = basic_ub.iloc[i]
        else:
            final_ub.iloc[i] = final_ub.iloc[i - 1]

        if basic_lb.iloc[i] > final_lb.iloc[i - 1] or c.iloc[i - 1] < final_lb.iloc[i - 1]:
            final_lb.iloc[i] = basic_lb.iloc[i]
        else:
            final_lb.iloc[i] = final_lb.iloc[i - 1]

        if trend.iloc[i - 1] == 1:
            if c.iloc[i] < final_lb.iloc[i]:
                trend.iloc[i] = -1
                st.iloc[i] = final_ub.iloc[i]
            else:
                trend.iloc[i] = 1
                st.iloc[i] = final_lb.iloc[i]
        else:
            if c.iloc[i] > final_ub.iloc[i]:
                trend.iloc[i] = 1
                st.iloc[i] = final_lb.iloc[i]
            else:
                trend.iloc[i] = -1
                st.iloc[i] = final_ub.iloc[i]

    return st, trend


# ============================================================================
# Input loader
# ============================================================================
def normalize_ohlcv(raw: pd.DataFrame, source: str) -> pd.DataFrame:
    df = raw.copy()

    # Standard collector output is datetime/open/high/low/close/volume.
    if "datetime" not in df.columns:
        # Some raw files may only contain KIS original columns.
        if "stck_bsop_date" in df.columns and "stck_cntg_hour" in df.columns:
            ds = df["stck_bsop_date"].astype(str).str.replace(r"\D", "", regex=True).str.zfill(8)
            ts = df["stck_cntg_hour"].astype(str).str.replace(r"\D", "", regex=True).str.zfill(6)
            df["datetime"] = pd.to_datetime(ds + ts, format="%Y%m%d%H%M%S", errors="coerce")
        else:
            raise ValueError(f"{source}: datetime 컬럼을 찾을 수 없습니다.")

    df["datetime"] = parse_local_timestamp(df["datetime"], ET)

    mappings = {
        "open": ["open", "open1", "stck_oprc"],
        "high": ["high", "high1", "stck_hgpr"],
        "low": ["low", "low1", "stck_lwpr"],
        "close": ["close", "last", "clos", "stck_prpr"],
        "volume": ["volume", "tvol", "cntg_vol", "acml_vol"],
    }
    for dest, candidates in mappings.items():
        found = next((c for c in candidates if c in df.columns), None)
        if found is not None:
            df[dest] = pd.to_numeric(df[found], errors="coerce")
        else:
            df[dest] = np.nan

    df = df.dropna(subset=["datetime", "close"]).copy()
    # OHLC fallback: live server fills missing OHLC with current price.
    for col in ["open", "high", "low"]:
        df[col] = df[col].fillna(df["close"])

    df["source"] = source
    df = df.sort_values("datetime").drop_duplicates("datetime", keep="last")
    return df.reset_index(drop=True)


def load_soxl(data_dir: Path, date_filter: Optional[str] = None) -> pd.DataFrame:
    """개별 USA_SOXL_*.csv + KIS_1MIN_ALL.csv fallback."""
    frames: List[pd.DataFrame] = []

    files = sorted(data_dir.glob("USA_SOXL_*.csv"))
    if date_filter:
        files = [f for f in files if date_filter in f.stem]

    for f in files:
        try:
            raw = pd.read_csv(f, encoding="utf-8-sig")
            frames.append(normalize_ohlcv(raw, f.name))
        except Exception as e:
            print(f"⚠️ [LOAD] {f.name} 읽기 실패: {e}")

    # Combined file is useful when per-day files are missing.
    if not frames and (data_dir / "KIS_1MIN_ALL.csv").exists():
        f = data_dir / "KIS_1MIN_ALL.csv"
        raw = pd.read_csv(f, encoding="utf-8-sig")
        if "ticker" in raw.columns:
            raw = raw[raw["ticker"].astype(str).str.upper().eq("SOXL")]
        frames.append(normalize_ohlcv(raw, f.name))

    if not frames:
        raise FileNotFoundError(
            f"SOXL CSV를 찾지 못했습니다: {data_dir}\n"
            f"필요: USA_SOXL_YYYYMMDD.csv 또는 KIS_1MIN_ALL.csv"
        )

    df = pd.concat(frames, ignore_index=True)
    df = df.sort_values("datetime").drop_duplicates("datetime", keep="last").reset_index(drop=True)
    return df


def load_soxs(data_dir: Path) -> Optional[pd.DataFrame]:
    """실제 거래 시뮬레이션용 SOXS. 신호 계산에는 사용하지 않음."""
    frames: List[pd.DataFrame] = []
    for f in sorted(data_dir.glob("USA_SOXS_*.csv")):
        try:
            raw = pd.read_csv(f, encoding="utf-8-sig")
            frames.append(normalize_ohlcv(raw, f.name))
        except Exception:
            continue
    if not frames and (data_dir / "KIS_1MIN_ALL.csv").exists():
        try:
            raw = pd.read_csv(data_dir / "KIS_1MIN_ALL.csv", encoding="utf-8-sig")
            if "ticker" in raw.columns:
                raw = raw[raw["ticker"].astype(str).str.upper().eq("SOXS")]
            if not raw.empty:
                frames.append(normalize_ohlcv(raw, "KIS_1MIN_ALL.csv:SOXS"))
        except Exception:
            pass
    if not frames:
        return None
    return pd.concat(frames, ignore_index=True).sort_values("datetime").drop_duplicates("datetime", keep="last").reset_index(drop=True)


# ============================================================================
# Server-log live transition parser / comparator
# ============================================================================
QUANT_TRANSITION_RE = re.compile(
    r"\[(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\].*?\[QUANT\]\s+"
    r"(?P<frm>NEUTRAL|BULLISH|BEARISH)\s*→\s*(?P<to>NEUTRAL|BULLISH|BEARISH).*?"
    r"mode=USA"
)


def load_live_transitions(server_log: Path, date_filter: Optional[str] = None) -> pd.DataFrame:
    """서버의 Telegram 신호시각이 아니라 [QUANT] 실제 전환시각을 사용."""
    if not server_log.exists():
        return pd.DataFrame()
    try:
        txt = server_log.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        print(f"⚠️ [COMPARE] server.log 읽기 실패: {e}")
        return pd.DataFrame()

    rows = []
    for i, line in enumerate(txt.splitlines()):
        m = QUANT_TRANSITION_RE.search(line)
        if not m:
            continue
        frm, to = m.group("frm"), m.group("to")
        if frm == to:
            continue
        ts = pd.Timestamp(m.group("ts")).tz_localize(KST).tz_convert(ET)
        if date_filter and ts.strftime("%Y%m%d") != date_filter:
            continue
        rows.append({
            "live_time_et": ts,
            "live_time_kst": to_kst(ts),
            "live_from": frm,
            "live_to": to,
            "source_line": i + 1,
        })
    if not rows:
        return pd.DataFrame()
    return (
        pd.DataFrame(rows)
        .drop_duplicates(["live_time_et", "live_from", "live_to"])
        .sort_values("live_time_et")
        .reset_index(drop=True)
    )


def compare_live_vs_replay(live_df: pd.DataFrame, replay_df: pd.DataFrame, tolerance_min: int = 5) -> pd.DataFrame:
    if live_df.empty or replay_df.empty:
        return pd.DataFrame()

    replay_events = replay_df[replay_df["event_type"].eq("CONFIRMED_TRANSITION")].copy()
    if replay_events.empty:
        return pd.DataFrame()

    out = []
    used = set()
    for _, lr in live_df.iterrows():
        same_dir = replay_events[replay_events["to_direction"].eq(lr["live_to"])].copy()
        if same_dir.empty:
            out.append({
                **lr.to_dict(),
                "replay_time_et": pd.NaT,
                "replay_time_kst": "",
                "replay_to": "",
                "delta_min": np.nan,
                "match": False,
            })
            continue
        same_dir["delta"] = (same_dir["decision_time_et"] - lr["live_time_et"]).abs().dt.total_seconds() / 60.0
        for idx in used:
            if idx in same_dir.index:
                same_dir = same_dir.drop(index=idx)
        if same_dir.empty:
            best = None
        else:
            best = same_dir.sort_values("delta").iloc[0]

        if best is None:
            out.append({
                **lr.to_dict(),
                "replay_time_et": pd.NaT,
                "replay_time_kst": "",
                "replay_to": "",
                "delta_min": np.nan,
                "match": False,
            })
            continue

        idx = best.name
        used.add(idx)
        delta = float(best["delta"])
        out.append({
            **lr.to_dict(),
            "replay_time_et": best["decision_time_et"],
            "replay_time_kst": best["decision_time_kst"],
            "replay_to": best["to_direction"],
            "delta_min": delta,
            "match": delta <= tolerance_min,
        })
    return pd.DataFrame(out)


# ============================================================================
# Replay engine
# ============================================================================
@dataclass
class ReplayConfig:
    max_buffer: int = LIVE_MAX_BUFFER_LEN
    period: int = LIVE_ST_PERIOD
    multiplier: float = LIVE_ST_MULTIPLIER
    confirm: int = LIVE_CONFIRM


def regular_session(df: pd.DataFrame) -> pd.DataFrame:
    ny = df["datetime"].dt.tz_convert(ET)
    mins = ny.dt.hour * 60 + ny.dt.minute
    mask = (mins >= LIVE_REG_OPEN_MIN) & (mins < LIVE_REG_CLOSE_MIN)
    out = df.loc[mask].copy()
    out["session_date"] = ny.loc[mask].dt.strftime("%Y%m%d")
    return out.sort_values("datetime").reset_index(drop=True)


def replay_day(day: pd.DataFrame, cfg: ReplayConfig) -> pd.DataFrame:
    """한 정규장 날짜를 실제 서버 버퍼/상태 전이 방식으로 재생."""
    day = day.sort_values("datetime").drop_duplicates("datetime", keep="last").reset_index(drop=True)
    records: List[Dict] = []

    state = "NEUTRAL"
    candidate: Optional[str] = None
    candidate_bar: Optional[str] = None
    candidate_count = 0

    n = len(day)
    for i in range(n):
        current_row = day.iloc[i]

        # ------------------------------------------------------------------
        # LIVE server buffer semantics:
        # current 1m is present in buffer, then drop_forming_bar() removes it.
        # Max raw buffer = 60 -> max completed bars = 59.
        # ------------------------------------------------------------------
        completed_start = max(0, i - (cfg.max_buffer - 1))
        completed = day.iloc[completed_start:i].copy()
        raw_buffer_count = min(i + 1, cfg.max_buffer)
        completed_count = len(completed)

        decision_time = current_row["datetime"]
        current_bar_key = (
            completed["datetime"].iloc[-1].strftime("%Y%m%d%H%M")
            if not completed.empty else current_row["datetime"].strftime("%Y%m%d%H%M")
        )

        if completed_count < cfg.period + 2:
            records.append({
                "decision_time_et": decision_time,
                "decision_time_kst": to_kst(decision_time),
                "completed_bar_time_et": completed["datetime"].iloc[-1] if not completed.empty else pd.NaT,
                "buffer_raw_count": raw_buffer_count,
                "completed_count": completed_count,
                "raw_direction": "",
                "candidate": candidate or "",
                "candidate_count": candidate_count,
                "from_direction": state,
                "to_direction": state,
                "event_type": "INSUFFICIENT_BARS",
                "st": np.nan,
                "gap": np.nan,
                "change_1m_pct": np.nan,
                "rsi2": np.nan,
                "rsi2_prev": np.nan,
                "reason": f"USA Supertrend 완료봉 부족 ({completed_count}/{cfg.period + 2})",
            })
            continue

        st_line, trend = calculate_supertrend_exact(completed, cfg.period, cfg.multiplier)
        if st_line is None or trend is None:
            records.append({
                "decision_time_et": decision_time,
                "decision_time_kst": to_kst(decision_time),
                "completed_bar_time_et": completed["datetime"].iloc[-1],
                "buffer_raw_count": raw_buffer_count,
                "completed_count": completed_count,
                "raw_direction": "",
                "candidate": candidate or "",
                "candidate_count": candidate_count,
                "from_direction": state,
                "to_direction": state,
                "event_type": "CALC_FAIL",
                "st": np.nan,
                "gap": np.nan,
                "change_1m_pct": np.nan,
                "rsi2": np.nan,
                "rsi2_prev": np.nan,
                "reason": "USA Supertrend 계산 실패",
            })
            continue

        close_completed = pd.to_numeric(completed["close"], errors="coerce").dropna()
        if len(close_completed) < cfg.period + 2:
            continue

        c_now = float(close_completed.iloc[-1])
        c_prev = float(close_completed.iloc[-2])
        curr_trend = int(trend.iloc[-1]) if pd.notna(trend.iloc[-1]) else 0
        prev_trend = int(trend.iloc[-2]) if pd.notna(trend.iloc[-2]) else curr_trend
        st_val = float(st_line.iloc[-1]) if pd.notna(st_line.iloc[-1]) else c_now
        gap = c_now - st_val
        change_1m = ((c_now - c_prev) / c_prev) * 100.0 if c_prev else 0.0

        rsi2s = rsi_wilder(close_completed.reset_index(drop=True), 2)
        rsi_now = float(rsi2s.iloc[-1]) if pd.notna(rsi2s.iloc[-1]) else np.nan
        rsi_prev = float(rsi2s.iloc[-2]) if pd.notna(rsi2s.iloc[-2]) else np.nan

        raw_direction = "BULLISH" if curr_trend == 1 else "BEARISH" if curr_trend == -1 else state
        from_state = state
        event_type = "KEEP"

        # Exact server confirmation state machine.
        if raw_direction in ("BULLISH", "BEARISH"):
            if raw_direction == state:
                state = state
                candidate = None
                candidate_bar = None
                candidate_count = 0
                event_type = "KEEP"
            else:
                if candidate != raw_direction:
                    candidate = raw_direction
                    candidate_bar = current_bar_key
                    candidate_count = 1
                elif candidate_bar != current_bar_key:
                    candidate_bar = current_bar_key
                    candidate_count += 1

                if candidate_count >= cfg.confirm:
                    state = raw_direction
                    candidate = None
                    candidate_bar = None
                    candidate_count = 0
                    event_type = "CONFIRMED_TRANSITION"
                else:
                    state = from_state if from_state in ("BULLISH", "BEARISH") else "NEUTRAL"
                    event_type = "CANDIDATE"

        rsi_support = "NONE"
        if np.isfinite(rsi_now) and np.isfinite(rsi_prev):
            if curr_trend == 1 and rsi_now <= 20.0 and rsi_now > rsi_prev:
                rsi_support = "BULLISH"
            elif curr_trend == -1 and rsi_now >= 80.0 and rsi_now < rsi_prev:
                rsi_support = "BEARISH"
            elif curr_trend == 1 and rsi_now >= 80.0:
                rsi_support = "BULLISH_OVERBOUGHT"
            elif curr_trend == -1 and rsi_now <= 20.0:
                rsi_support = "BEARISH_OVERSOLD"

        if event_type == "CANDIDATE":
            reason = (
                f"USA ST 전환 후보 {candidate_count}/{cfg.confirm}봉 "
                f"| ST={st_val:.2f} gap={gap:+.2f} "
                f"| RSI2={rsi_now:.1f}/{rsi_prev:.1f} | RSI보조={rsi_support}"
            )
        else:
            keep_text = "상승유지" if raw_direction == "BULLISH" else "하락유지"
            reason = (
                f"🚀 [USA ST {keep_text}] ST={st_val:.2f} gap={gap:+.2f} "
                f"1봉={change_1m:+.3f}% | 완료봉[-2] 기준 | "
                f"RSI2={rsi_now:.1f}/{rsi_prev:.1f} 보조={rsi_support}"
            )

        records.append({
            "decision_time_et": decision_time,
            "decision_time_kst": to_kst(decision_time),
            "completed_bar_time_et": completed["datetime"].iloc[-1],
            "buffer_raw_count": raw_buffer_count,
            "completed_count": completed_count,
            "raw_direction": raw_direction,
            "candidate": candidate or "",
            "candidate_count": candidate_count,
            "from_direction": from_state,
            "to_direction": state,
            "event_type": event_type,
            "st": st_val,
            "gap": gap,
            "change_1m_pct": change_1m,
            "rsi2": rsi_now,
            "rsi2_prev": rsi_prev,
            "prev_trend": prev_trend,
            "curr_trend": curr_trend,
            "reason": reason,
        })

    return pd.DataFrame(records)


def replay_all(df: pd.DataFrame, cfg: ReplayConfig) -> pd.DataFrame:
    reg = regular_session(df)
    if reg.empty:
        return pd.DataFrame()

    parts = []
    for date_str, day in reg.groupby("session_date", sort=True):
        day = day.sort_values("datetime").reset_index(drop=True)
        if len(day) < cfg.period + 2:
            print(f"⚠️ [DAY] {date_str}: 정규장 데이터 부족 {len(day)}봉")
        r = replay_day(day, cfg)
        if not r.empty:
            r["session_date"] = date_str
            parts.append(r)

    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True)


# ============================================================================
# Optional quant-only trade simulation
# ============================================================================
def merge_soxs_prices(replay: pd.DataFrame, soxl: pd.DataFrame, soxs: Optional[pd.DataFrame]) -> pd.DataFrame:
    out = replay.copy()
    soxl_px = soxl[["datetime", "open", "high", "low", "close"]].copy()
    soxl_px = soxl_px.rename(columns={c: f"soxl_{c}" for c in ["open", "high", "low", "close"]})
    out = out.merge(soxl_px, left_on="decision_time_et", right_on="datetime", how="left").drop(columns=["datetime"], errors="ignore")

    if soxs is not None:
        sx = soxs[["datetime", "open", "high", "low", "close"]].copy()
        sx = sx.rename(columns={c: f"soxs_{c}" for c in ["open", "high", "low", "close"]})
        out = out.merge(sx, left_on="decision_time_et", right_on="datetime", how="left").drop(columns=["datetime"], errors="ignore")
    else:
        for c in ["open", "high", "low", "close"]:
            out[f"soxs_{c}"] = np.nan
    return out


def next_regular_open(day: pd.DataFrame, i: int) -> Optional[pd.Series]:
    if i + 1 >= len(day):
        return None
    return day.iloc[i + 1]


def simulate_quant_switching(
    signals: pd.DataFrame,
    soxl: pd.DataFrame,
    soxs: Optional[pd.DataFrame],
    execution: str = DEFAULT_EXECUTION,
    position_size: float = DEFAULT_POSITION_SIZE,
    one_way_cost_pct: float = DEFAULT_ONE_WAY_COST_PCT,
) -> Tuple[pd.DataFrame, Dict[str, float]]:
    """
    Quant-only 가상 전환 전략.

    이 부분은 현재 live AI FINAL을 재현하는 것이 아니라
    'Quant confirmed direction만 따라간다면'을 보는 보조 리포트다.

    execution=next_open 권장:
      signal이 현재 시점 T에 확정됐다고 보고 T+1 open에서 체결.
      미래를 보지 않는 보수적 proxy.
    """
    if signals.empty:
        return pd.DataFrame(), {}

    reg_soxl = regular_session(soxl)
    if reg_soxl.empty:
        return pd.DataFrame(), {}

    cash = 1_000_000.0
    equity = cash
    peak = cash
    mdd = 0.0
    pos = 0  # 1 SOXL / -1 SOXS / 0 flat
    entry_price = 0.0
    entry_time = None
    entry_equity = cash
    units = 0.0
    trades = []
    cost = one_way_cost_pct / 100.0

    # Work one day at a time, reset flat at each session close like live.
    for date_str, day in reg_soxl.groupby(reg_soxl["datetime"].dt.tz_convert(ET).dt.strftime("%Y%m%d"), sort=True):
        day = day.sort_values("datetime").reset_index(drop=True)
        day_sig = signals[signals["session_date"].eq(date_str)].copy()
        if day_sig.empty:
            continue

        # Map decision time -> row number.
        idx_map = {pd.Timestamp(ts): i for i, ts in enumerate(day["datetime"])}

        pos = 0
        entry_price = 0.0
        entry_time = None
        units = 0.0
        entry_equity = equity

        for _, sig in day_sig.iterrows():
            if sig["event_type"] != "CONFIRMED_TRANSITION":
                continue
            direction = 1 if sig["to_direction"] == "BULLISH" else -1 if sig["to_direction"] == "BEARISH" else 0
            if direction == 0 or direction == pos:
                continue
            i = idx_map.get(pd.Timestamp(sig["decision_time_et"]))
            if i is None:
                continue

            if execution == "current_open":
                exrow = day.iloc[i]
            else:
                exrow = next_regular_open(day, i)
            if exrow is None:
                continue

            ex_time = exrow["datetime"]
            if ex_time.hour * 60 + ex_time.minute >= LIVE_FORCE_CLOSE_MIN:
                continue

            # Exit old leg first at current held symbol's open.
            if pos != 0 and entry_price > 0 and units > 0:
                held_open = safe_float(exrow["open"] if pos == 1 else np.nan)
                if pos == -1 and soxs is not None:
                    # Get SOXS same timestamp.
                    sx = soxs[soxs["datetime"].eq(ex_time)]
                    held_open = float(sx["open"].iloc[0]) if not sx.empty else np.nan
                if not np.isfinite(held_open) or held_open <= 0:
                    continue
                gross = ((held_open - entry_price) / entry_price) * pos
                net = gross - 2.0 * cost
                equity *= 1.0 + max(-0.999, net * position_size)
                trades.append({
                    "session_date": date_str,
                    "entry_time_et": entry_time,
                    "entry_time_kst": to_kst(entry_time),
                    "exit_time_et": ex_time,
                    "exit_time_kst": to_kst(ex_time),
                    "direction": pos,
                    "entry_symbol": "SOXL" if pos == 1 else "SOXS",
                    "entry": entry_price,
                    "exit": held_open,
                    "gross_return_pct": gross * 100.0,
                    "net_return_pct": net * 100.0,
                    "reason": "SIGNAL_FLIP",
                })
                peak = max(peak, equity)
                mdd = min(mdd, equity / peak - 1.0)

            # Enter new leg.
            entry_price = safe_float(exrow["open"] if direction == 1 else np.nan)
            if direction == -1:
                if soxs is None:
                    continue
                sx = soxs[soxs["datetime"].eq(ex_time)]
                entry_price = float(sx["open"].iloc[0]) if not sx.empty else np.nan
            if not np.isfinite(entry_price) or entry_price <= 0:
                continue

            # Apply entry one-way cost; exit applies another one-way cost.
            equity *= (1.0 - cost * position_size)
            units = max(0.0, equity * position_size / entry_price)
            pos = direction
            entry_time = ex_time
            entry_equity = equity

        # Force close at 15:45 proxy.
        close_candidates = day[(day["datetime"].dt.hour == 15) & (day["datetime"].dt.minute == 45)]
        if not close_candidates.empty and pos != 0 and entry_price > 0:
            exrow = close_candidates.iloc[0]
            ex_time = exrow["datetime"]
            held_open = safe_float(exrow["open"] if pos == 1 else np.nan)
            if pos == -1 and soxs is not None:
                sx = soxs[soxs["datetime"].eq(ex_time)]
                held_open = float(sx["open"].iloc[0]) if not sx.empty else np.nan
            if np.isfinite(held_open) and held_open > 0:
                gross = ((held_open - entry_price) / entry_price) * pos
                net = gross - 2.0 * cost
                equity *= 1.0 + max(-0.999, net * position_size)
                trades.append({
                    "session_date": date_str,
                    "entry_time_et": entry_time,
                    "entry_time_kst": to_kst(entry_time),
                    "exit_time_et": ex_time,
                    "exit_time_kst": to_kst(ex_time),
                    "direction": pos,
                    "entry_symbol": "SOXL" if pos == 1 else "SOXS",
                    "entry": entry_price,
                    "exit": held_open,
                    "gross_return_pct": gross * 100.0,
                    "net_return_pct": net * 100.0,
                    "reason": "MARKET_CLOSE",
                })
                peak = max(peak, equity)
                mdd = min(mdd, equity / peak - 1.0)

        pos = 0
        entry_price = 0.0
        units = 0.0
        entry_time = None

    tdf = pd.DataFrame(trades)
    if tdf.empty:
        stats = {
            "start_equity": 1_000_000.0,
            "final_equity": equity,
            "return_pct": (equity / 1_000_000.0 - 1.0) * 100.0,
            "mdd_pct": mdd * 100.0,
            "trades": 0,
            "wins": 0,
            "winrate_pct": 0.0,
            "profit_factor": 0.0,
        }
    else:
        wins = int((tdf["net_return_pct"] > 0).sum())
        gross_profit = tdf.loc[tdf["net_return_pct"] > 0, "net_return_pct"].sum()
        gross_loss = abs(tdf.loc[tdf["net_return_pct"] < 0, "net_return_pct"].sum())
        pf = float(gross_profit / gross_loss) if gross_loss > 0 else math.inf
        stats = {
            "start_equity": 1_000_000.0,
            "final_equity": equity,
            "return_pct": (equity / 1_000_000.0 - 1.0) * 100.0,
            "mdd_pct": mdd * 100.0,
            "trades": int(len(tdf)),
            "wins": wins,
            "winrate_pct": wins / len(tdf) * 100.0,
            "profit_factor": pf,
        }
    return tdf, stats


# ============================================================================
# Summary/report
# ============================================================================
def make_daily_summary(signals: pd.DataFrame) -> pd.DataFrame:
    if signals.empty:
        return pd.DataFrame()
    rows = []
    for date_str, g in signals.groupby("session_date", sort=True):
        eligible = g[g["event_type"].ne("INSUFFICIENT_BARS")]
        events = g[g["event_type"].eq("CONFIRMED_TRANSITION")]
        candidates = g[g["event_type"].eq("CANDIDATE")]
        rows.append({
            "session_date": date_str,
            "rows": len(g),
            "max_completed_bars": int(g["completed_count"].max()),
            "confirmed_transitions": len(events),
            "candidate_rows": len(candidates),
            "first_confirmed_kst": events["decision_time_kst"].iloc[0] if not events.empty else "",
            "last_confirmed_kst": events["decision_time_kst"].iloc[-1] if not events.empty else "",
            "first_direction": events["to_direction"].iloc[0] if not events.empty else "",
            "last_direction": events["to_direction"].iloc[-1] if not events.empty else "",
            "eligible_rows": len(eligible),
        })
    return pd.DataFrame(rows)


def write_report(
    out_dir: Path,
    signals: pd.DataFrame,
    daily: pd.DataFrame,
    trade_stats: Dict[str, float],
    live_compare: pd.DataFrame,
    args: argparse.Namespace,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "USA_LIVE_IDENTICAL_SUMMARY.txt"

    events = signals[signals["event_type"].eq("CONFIRMED_TRANSITION")] if not signals.empty else pd.DataFrame()
    lines = []
    lines.append("=" * 90)
    lines.append("USA LIVE-IDENTICAL SUPER TREND REPLAY")
    lines.append("=" * 90)
    lines.append(f"Data dir          : {args.data_dir}")
    lines.append(f"Date filter       : {args.date or 'ALL'}")
    lines.append(f"SOXL source rows  : {args.soxl_rows}")
    lines.append(f"Session rows      : {args.session_rows}")
    lines.append("")
    lines.append("[LIVE LOCK]")
    lines.append(f"MAX_BUFFER_LEN    = {LIVE_MAX_BUFFER_LEN}")
    lines.append(f"ST PERIOD         = {LIVE_ST_PERIOD}")
    lines.append(f"ST MULTIPLIER     = {LIVE_ST_MULTIPLIER}")
    lines.append(f"CONFIRM            = {LIVE_CONFIRM} completed bars")
    lines.append("ENGINE             = USA SUPERTREND")
    lines.append("SIGNAL DATA        = SOXL 1-minute OHLC")
    lines.append("SESSION            = NY 09:30~16:00, overnight off")
    lines.append("")
    lines.append("[IMPORTANT DATA CAVEAT]")
    lines.append("실제 서버는 약 12초 current-price polling으로 1분 OHLC를 구성합니다.")
    lines.append("과거 CSV는 완성 1분 OHLC이므로 수식/버퍼/확인 로직은 동일하지만")
    lines.append("가격 샘플 자체는 완전히 동일하지 않을 수 있습니다.")
    lines.append("")

    if not events.empty:
        lines.append("[CONFIRMED TRANSITIONS]")
        for _, r in events.iterrows():
            lines.append(
                f"{r['decision_time_kst']} | {r['from_direction']} -> {r['to_direction']} "
                f"| completed={int(r['completed_count'])} | ST={r['st']:.2f} "
                f"| gap={r['gap']:+.2f} | RSI2={r['rsi2']:.1f}/{r['rsi2_prev']:.1f}"
            )
    else:
        lines.append("[CONFIRMED TRANSITIONS]")
        lines.append("없음")

    lines.append("")
    lines.append("[TRADE PROXY - QUANT ONLY]")
    if trade_stats:
        lines.append(f"execution          = {args.execution}")
        lines.append(f"position_size      = {args.position_size:.4f}")
        lines.append(f"one_way_cost_pct   = {args.one_way_cost_pct:.5f}%")
        lines.append(f"final_equity       = {trade_stats.get('final_equity', 0):,.2f}")
        lines.append(f"return_pct         = {trade_stats.get('return_pct', 0):+.4f}%")
        lines.append(f"mdd_pct            = {trade_stats.get('mdd_pct', 0):+.4f}%")
        lines.append(f"trades             = {int(trade_stats.get('trades', 0))}")
        lines.append(f"winrate_pct        = {trade_stats.get('winrate_pct', 0):.2f}%")
        pf = trade_stats.get("profit_factor", 0)
        lines.append(f"profit_factor      = {pf if math.isfinite(pf) else 'inf'}")
    else:
        lines.append("trade proxy 결과 없음")

    lines.append("")
    lines.append("[LIVE LOG COMPARISON]")
    if live_compare.empty:
        lines.append("비교할 server.log USA '매매신호 1회' 항목이 없거나 server.log가 없습니다.")
    else:
        m = int(live_compare["match"].sum())
        total = len(live_compare)
        lines.append(f"match <= 5min = {m}/{total}")
        for _, r in live_compare.iterrows():
            lines.append(
                f"LIVE {r['live_time_kst']} {r['live_from']}->{r['live_to']} "
                f"| REPLAY {r['replay_time_kst'] or '-'} {r['replay_to'] or '-'} "
                f"| delta={r['delta_min'] if pd.notna(r['delta_min']) else '-'} min "
                f"| match={bool(r['match'])}"
            )

    lines.append("")
    lines.append("=" * 90)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ============================================================================
# CLI
# ============================================================================
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Snowball USA Supertrend live-identical replay/backtest")
    p.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="KIS CSV directory")
    p.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="output directory")
    p.add_argument("--server-log", default=str(DEFAULT_SERVER_LOG), help="server.log for optional live comparison")
    p.add_argument("--date", default=None, help="YYYYMMDD single trading day")
    p.add_argument("--execution", choices=["current_open", "next_open"], default=DEFAULT_EXECUTION,
                   help="trade proxy execution price; next_open is the no-lookahead default")
    p.add_argument("--position-size", type=float, default=DEFAULT_POSITION_SIZE)
    p.add_argument("--one-way-cost-pct", type=float, default=DEFAULT_ONE_WAY_COST_PCT)
    p.add_argument("--compare-tolerance-min", type=int, default=5)
    p.add_argument("--no-trade", action="store_true", help="skip optional trade proxy")
    p.add_argument("--print-all-events", action="store_true")
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    data_dir = Path(args.data_dir).expanduser()
    output_dir = Path(args.output_dir).expanduser()

    if args.date and (len(args.date) != 8 or not args.date.isdigit()):
        parser.error("--date는 YYYYMMDD 형식이어야 합니다.")
    if args.position_size <= 0 or args.position_size > 1.0:
        parser.error("--position-size는 0 초과 1 이하입니다.")
    if args.one_way_cost_pct < 0:
        parser.error("--one-way-cost-pct는 0 이상이어야 합니다.")

    print("=" * 90)
    print("🚀 USA LIVE-IDENTICAL SUPER TREND REPLAY")
    print("=" * 90)
    print(f"DATA_DIR = {data_dir}")
    print(f"OUTPUT   = {output_dir}")
    print(f"LOCK     = BUFFER {LIVE_MAX_BUFFER_LEN} | ST {LIVE_ST_PERIOD}/{LIVE_ST_MULTIPLIER} | CONFIRM {LIVE_CONFIRM}")
    print("SIGNAL   = SOXL 1m | REGULAR SESSION NY 09:30~16:00")
    print("")

    soxl = load_soxl(data_dir, args.date)
    if args.date:
        # date-specific load may have only one daily file.
        soxl = soxl[soxl["datetime"].dt.tz_convert(ET).dt.strftime("%Y%m%d").eq(args.date)].copy()
    args.soxl_rows = len(soxl)

    session_soxl = regular_session(soxl)
    if session_soxl.empty:
        print("❌ 정규장 SOXL 데이터가 없습니다.")
        return 2
    args.session_rows = len(session_soxl)

    print(f"SOXL total rows   = {len(soxl):,}")
    print(f"Regular rows      = {len(session_soxl):,}")
    print(f"Period ET         = {session_soxl['datetime'].min()} ~ {session_soxl['datetime'].max()}")
    print("")

    cfg = ReplayConfig()
    signals = replay_all(soxl, cfg)
    if signals.empty:
        print("❌ replay 결과가 없습니다.")
        return 3

    events = signals[signals["event_type"].eq("CONFIRMED_TRANSITION")].copy()
    daily = make_daily_summary(signals)

    # Print confirmed transitions.
    print("=" * 90)
    print("📌 CONFIRMED TRANSITIONS")
    print("=" * 90)
    if events.empty:
        print("없음")
    else:
        for _, r in events.iterrows():
            print(
                f"{r['decision_time_kst']} | {r['from_direction']} -> {r['to_direction']} "
                f"| completed={int(r['completed_count'])} | ST={r['st']:.2f} "
                f"| gap={r['gap']:+.2f} | RSI2={r['rsi2']:.1f}/{r['rsi2_prev']:.1f}"
            )

    if args.print_all_events:
        print("\n" + "=" * 90)
        print("🔎 ALL CANDIDATE/CONFIRMED EVENTS")
        print("=" * 90)
        ev_all = signals[signals["event_type"].isin(["CANDIDATE", "CONFIRMED_TRANSITION"])]
        for _, r in ev_all.iterrows():
            print(f"{r['decision_time_kst']} | {r['event_type']} | {r['from_direction']}->{r['to_direction']} | {r['reason']}")

    # Optional trade proxy.
    trade_df = pd.DataFrame()
    trade_stats: Dict[str, float] = {}
    if not args.no_trade:
        soxs = load_soxs(data_dir)
        if args.date and soxs is not None:
            soxs = soxs[soxs["datetime"].dt.tz_convert(ET).dt.strftime("%Y%m%d").eq(args.date)].copy()
        if soxs is None:
            print("\n⚠️ SOXS 데이터 없음 → trade proxy 생략 (Quant signal replay는 정상 수행)")
        else:
            trade_df, trade_stats = simulate_quant_switching(
                signals,
                soxl,
                soxs,
                execution=args.execution,
                position_size=args.position_size,
                one_way_cost_pct=args.one_way_cost_pct,
            )
            print("\n" + "=" * 90)
            print("📈 QUANT-ONLY TRADE PROXY")
            print("=" * 90)
            print(f"execution      = {args.execution}")
            print(f"position_size  = {args.position_size:.2f}")
            print(f"one-way cost   = {args.one_way_cost_pct:.5f}%")
            print(f"final equity   = {trade_stats.get('final_equity', 0):,.2f}")
            print(f"return         = {trade_stats.get('return_pct', 0):+.4f}%")
            print(f"MDD            = {trade_stats.get('mdd_pct', 0):+.4f}%")
            print(f"trades         = {int(trade_stats.get('trades', 0))}")
            print(f"winrate        = {trade_stats.get('winrate_pct', 0):.2f}%")
            pf = trade_stats.get("profit_factor", 0)
            print(f"PF             = {pf if math.isfinite(pf) else 'inf'}")

    # Compare live log if available.
    live_df = load_live_transitions(Path(args.server_log).expanduser(), args.date)
    live_compare = compare_live_vs_replay(live_df, signals, args.compare_tolerance_min) if not live_df.empty else pd.DataFrame()

    if not live_df.empty:
        print("\n" + "=" * 90)
        print("🧪 LIVE LOG vs REPLAY")
        print("=" * 90)
        print(f"LIVE USA transitions = {len(live_df)}")
        if live_compare.empty:
            print("비교표 생성 실패")
        else:
            matches = int(live_compare["match"].sum())
            print(f"match <= {args.compare_tolerance_min} min = {matches}/{len(live_compare)}")
            for _, r in live_compare.iterrows():
                print(
                    f"LIVE {r['live_time_kst']} {r['live_from']}->{r['live_to']}"
                    f" | REPLAY {r['replay_time_kst'] or '-'} {r['replay_to'] or '-'}"
                    f" | delta={r['delta_min'] if pd.notna(r['delta_min']) else '-'}"
                )

    # Write files.
    output_dir.mkdir(parents=True, exist_ok=True)
    signals_path = output_dir / "USA_LIVE_IDENTICAL_SIGNALS.csv"
    daily_path = output_dir / "USA_LIVE_IDENTICAL_DAILY.csv"
    trade_path = output_dir / "USA_LIVE_IDENTICAL_TRADES.csv"
    compare_path = output_dir / "USA_LIVE_IDENTICAL_LIVE_COMPARE.csv"

    signals.to_csv(signals_path, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d %H:%M:%S%z")
    daily.to_csv(daily_path, index=False, encoding="utf-8-sig")
    trade_df.to_csv(trade_path, index=False, encoding="utf-8-sig")
    if not live_compare.empty:
        live_compare.to_csv(compare_path, index=False, encoding="utf-8-sig")

    report = write_report(output_dir, signals, daily, trade_stats, live_compare, args)

    print("\n" + "=" * 90)
    print("✅ OUTPUT")
    print("=" * 90)
    print(f"{signals_path}")
    print(f"{daily_path}")
    print(f"{trade_path}")
    if not live_compare.empty:
        print(f"{compare_path}")
    print(f"{report}")
    print("")
    print("⚠️ 이 결과는 AI FINAL을 재현하지 않습니다.")
    print("⚠️ Quant Supertrend 신호의 live-logic parity를 검증하는 용도입니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
