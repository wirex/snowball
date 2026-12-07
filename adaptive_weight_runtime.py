"""Daily AI-assisted USA weight proposals and order-free shadow evaluation."""
from __future__ import annotations

import json
import math
import os
import sqlite3
import threading
import time

from server_runtime_binding import bind_server_function


VERSION = "12.08.02"
USA_ADAPTIVE_WEIGHT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
USA_ADAPTIVE_BASE_PROFILE = {
    "etf_weights": {
        "QQQ": 25.0, "SOXX": 35.0, "VIXY": 15.0,
        "USO": 5.0, "IEF": 10.0, "UUP": 10.0,
    },
    "trend_momentum_weights": {"trend": 60.0, "momentum": 40.0},
    "momentum_horizon_weights": {"1m": 20.0, "5m": 50.0, "15m": 30.0},
}
USA_ADAPTIVE_ETF_DAILY_MAX_DELTA = 3.0
USA_ADAPTIVE_SPLIT_DAILY_MAX_DELTA = 5.0
USA_ADAPTIVE_SHADOW_HORIZON_SEC = 900.0
USA_ADAPTIVE_MIN_SHADOW_MARKET_DAYS = 5
USA_ADAPTIVE_MIN_SHADOW_RESOLVED_SAMPLES = 100
USA_ADAPTIVE_MIN_SHADOW_DIRECTIONAL_SAMPLES = 30


def _adaptive_weights_db_path():
    configured = str(globals().get("USA_ADAPTIVE_WEIGHTS_DB_PATH") or "").strip()
    if configured:
        path = os.path.abspath(os.path.expanduser(configured))
        parent = os.path.dirname(path) or os.getcwd()
        os.makedirs(parent, exist_ok=True)
        return path
    root = str(globals().get("SYS_DIR") or "").strip() or os.path.join(os.getcwd(), "data")
    os.makedirs(root, exist_ok=True)
    return os.path.join(os.path.abspath(os.path.expanduser(root)), "adaptive_weights.sqlite3")


def _adaptive_weights_connect():
    connection = sqlite3.connect(_adaptive_weights_db_path(), timeout=8.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=8000")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS adaptive_daily_profiles (
            market_date TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            profile_json TEXT NOT NULL DEFAULT '{}',
            context_json TEXT NOT NULL DEFAULT '{}',
            response_json TEXT NOT NULL DEFAULT '{}',
            reason TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS adaptive_hourly_profiles (
            run_key TEXT PRIMARY KEY,
            market_date TEXT NOT NULL,
            slot_index INTEGER NOT NULL,
            slot_kst TEXT NOT NULL,
            status TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            profile_json TEXT NOT NULL DEFAULT '{}',
            context_json TEXT NOT NULL DEFAULT '{}',
            response_json TEXT NOT NULL DEFAULT '{}',
            reason TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            UNIQUE(market_date, slot_index)
        );
        CREATE INDEX IF NOT EXISTS idx_adaptive_hourly_profiles_day
            ON adaptive_hourly_profiles(market_date, slot_index DESC);
        CREATE TABLE IF NOT EXISTS adaptive_shadow_predictions (
            market_date TEXT NOT NULL,
            bar_key TEXT NOT NULL,
            sample_ts REAL NOT NULL,
            soxx_price REAL NOT NULL,
            baseline_score REAL,
            baseline_direction TEXT NOT NULL DEFAULT 'NEUTRAL',
            adaptive_score REAL,
            adaptive_direction TEXT NOT NULL DEFAULT 'NEUTRAL',
            forward_return_pct REAL,
            outcome_ts REAL,
            outcome_status TEXT NOT NULL DEFAULT 'PENDING',
            PRIMARY KEY (market_date, bar_key)
        );
        CREATE INDEX IF NOT EXISTS idx_adaptive_shadow_outcomes
            ON adaptive_shadow_predictions(market_date, outcome_ts);
        """
    )
    existing_columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(adaptive_shadow_predictions)")
    }
    if "outcome_status" not in existing_columns:
        connection.execute(
            "ALTER TABLE adaptive_shadow_predictions "
            "ADD COLUMN outcome_status TEXT NOT NULL DEFAULT 'PENDING'"
        )
    connection.commit()
    return connection


def _adaptive_weights_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _adaptive_weights_hourly_record(run_key):
    connection = _adaptive_weights_connect()
    try:
        row = connection.execute(
            "SELECT * FROM adaptive_hourly_profiles WHERE run_key=?",
            (str(run_key),),
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        for field in ("profile_json", "context_json", "response_json"):
            try:
                result[field.replace("_json", "")] = json.loads(result.get(field) or "{}")
            except (TypeError, ValueError):
                result[field.replace("_json", "")] = {}
        return result
    finally:
        connection.close()


def _adaptive_weights_latest_hourly_record(market_date):
    connection = _adaptive_weights_connect()
    try:
        row = connection.execute(
            """
            SELECT * FROM adaptive_hourly_profiles
            WHERE market_date=? AND status='SHADOW'
            ORDER BY slot_index DESC LIMIT 1
            """,
            (str(market_date),),
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        for field in ("profile_json", "context_json", "response_json"):
            try:
                result[field.replace("_json", "")] = json.loads(result.get(field) or "{}")
            except (TypeError, ValueError):
                result[field.replace("_json", "")] = {}
        return result
    finally:
        connection.close()


def _adaptive_weights_save_hourly(
    market_date,
    slot_index,
    slot_kst,
    status,
    *,
    model="",
    profile=None,
    context=None,
    response=None,
    reason="",
):
    slot_index = int(slot_index)
    run_key = f"{str(market_date)}:{str(slot_kst)}"
    connection = _adaptive_weights_connect()
    try:
        connection.execute(
            """
            INSERT INTO adaptive_hourly_profiles (
                run_key, market_date, slot_index, slot_kst, status, model,
                profile_json, context_json, response_json, reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_key) DO UPDATE SET
                status=excluded.status,
                model=excluded.model,
                profile_json=excluded.profile_json,
                context_json=excluded.context_json,
                response_json=excluded.response_json,
                reason=excluded.reason,
                created_at=excluded.created_at
            """,
            (
                run_key, str(market_date), slot_index, str(slot_kst),
                str(status), str(model or ""),
                _adaptive_weights_json(profile or {}),
                _adaptive_weights_json(context or {}),
                _adaptive_weights_json(response or {}),
                str(reason or "")[:1200], time.time(),
            ),
        )
        connection.commit()
        return True
    finally:
        connection.close()


def _adaptive_weights_slot_info(now_kst):
    """Map KST 19:00..04:00 to ten stable hourly slots (index 0..9)."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    value = now_kst
    if getattr(value, "tzinfo", None) is None:
        value = value.replace(tzinfo=ZoneInfo("Asia/Seoul"))
    else:
        value = value.astimezone(ZoneInfo("Asia/Seoul"))
    hour = int(value.hour)
    if hour >= 19:
        slot_index = hour - 19
        window_date = value.date()
    elif hour <= 4:
        slot_index = hour + 5
        window_date = value.date() - timedelta(days=1)
    else:
        return None
    slot_hour = (19 + slot_index) % 24
    slot_kst = f"{slot_hour:02d}:00"
    return {
        "slot_index": slot_index,
        "slot_kst": slot_kst,
        "run_key": f"{value.astimezone(ZoneInfo('America/New_York')).strftime('%Y-%m-%d')}:{slot_kst}",
        "window_date_kst": window_date.isoformat(),
    }


def _adaptive_weights_save_daily(
    market_date,
    status,
    *,
    model="",
    profile=None,
    context=None,
    response=None,
    reason="",
):
    connection = _adaptive_weights_connect()
    try:
        connection.execute(
            """
            INSERT INTO adaptive_daily_profiles (
                market_date, status, model, profile_json, context_json,
                response_json, reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(market_date) DO UPDATE SET
                status=excluded.status,
                model=excluded.model,
                profile_json=excluded.profile_json,
                context_json=excluded.context_json,
                response_json=excluded.response_json,
                reason=excluded.reason,
                created_at=excluded.created_at
            """,
            (
                str(market_date), str(status), str(model or ""),
                _adaptive_weights_json(profile or {}),
                _adaptive_weights_json(context or {}),
                _adaptive_weights_json(response or {}),
                str(reason or "")[:1200], time.time(),
            ),
        )
        connection.commit()
        return True
    finally:
        connection.close()


def _adaptive_weights_daily_record(market_date):
    connection = _adaptive_weights_connect()
    try:
        row = connection.execute(
            "SELECT * FROM adaptive_daily_profiles WHERE market_date=?",
            (str(market_date),),
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        for field in ("profile_json", "context_json", "response_json"):
            try:
                result[field.replace("_json", "")] = json.loads(result.get(field) or "{}")
            except (TypeError, ValueError):
                result[field.replace("_json", "")] = {}
        return result
    finally:
        connection.close()


def _adaptive_weights_profile_for_day(market_date):
    """Return the latest hourly candidate for today's parallel shadow scoring."""
    record = _adaptive_weights_latest_hourly_record(market_date)
    if record is None:
        # Preserve compatibility with a pre-hourly database populated by an
        # earlier version of the feature.
        record = _adaptive_weights_daily_record(market_date)
    if not isinstance(record, dict) or record.get("status") != "SHADOW":
        return None
    profile = record.get("profile")
    return dict(profile) if isinstance(profile, dict) else None


def _adaptive_weights_validate_profile(candidate):
    """Strictly validate AI output; never silently normalize unsafe allocations."""
    if not isinstance(candidate, dict):
        return None, "응답이 JSON 객체가 아님"
    sections = (
        ("etf_weights", USA_ADAPTIVE_BASE_PROFILE["etf_weights"], 100.0, 3.0),
        ("trend_momentum_weights", USA_ADAPTIVE_BASE_PROFILE["trend_momentum_weights"], 100.0, 5.0),
        ("momentum_horizon_weights", USA_ADAPTIVE_BASE_PROFILE["momentum_horizon_weights"], 100.0, 5.0),
    )
    validated = {}
    for section, base, expected_total, max_delta in sections:
        supplied = candidate.get(section)
        if not isinstance(supplied, dict) or set(supplied) != set(base):
            return None, f"{section} 항목 구성이 기본 스키마와 다름"
        values = {}
        for key, base_value in base.items():
            try:
                value = float(supplied[key])
            except (TypeError, ValueError, OverflowError):
                return None, f"{section}.{key} 숫자 형식 오류"
            if not math.isfinite(value):
                return None, f"{section}.{key} 유한 숫자가 아님"
            low = max(0.0, base_value - max_delta)
            high = min(100.0, base_value + max_delta)
            if value < low - 1e-6 or value > high + 1e-6:
                return None, f"{section}.{key} 기준 대비 시간별 후보 변경 한도 초과({low:.1f}~{high:.1f})"
            values[key] = round(value, 2)
        total = sum(values.values())
        if abs(total - expected_total) > 0.05:
            return None, f"{section} 합계가 {expected_total:.0f}%가 아님({total:.2f}%)"
        validated[section] = values

    etf_limits = {
        "QQQ": (22.0, 28.0), "SOXX": (32.0, 38.0),
        "VIXY": (12.0, 18.0), "USO": (2.0, 8.0),
        "IEF": (7.0, 13.0), "UUP": (7.0, 13.0),
    }
    for key, (low, high) in etf_limits.items():
        value = validated["etf_weights"][key]
        if value < low or value > high:
            return None, f"ETF {key} 허용 범위({low:.0f}~{high:.0f}%) 초과"

    tm = validated["trend_momentum_weights"]
    if not 55.0 <= tm["trend"] <= 65.0 or not 35.0 <= tm["momentum"] <= 45.0:
        return None, "추세/모멘텀 비중 허용 범위 초과"
    horizons = validated["momentum_horizon_weights"]
    horizon_limits = {"1m": (15.0, 25.0), "5m": (45.0, 55.0), "15m": (25.0, 35.0)}
    for key, (low, high) in horizon_limits.items():
        if not low <= horizons[key] <= high:
            return None, f"{key} 모멘텀 비중 허용 범위 초과"

    return validated, ""


def _adaptive_weights_bar_metrics(bars, interval_minutes):
    rows = [
        row for row in (bars or [])
        if isinstance(row, dict)
        and _adaptive_weights_float(row.get("timestamp")) is not None
        and _adaptive_weights_float(row.get("close")) is not None
        and _adaptive_weights_float(row.get("close")) > 0
    ]
    rows.sort(key=lambda row: float(row["timestamp"]))
    closes = [float(row["close"]) for row in rows]
    latest = closes[-1] if closes else None

    def change(back):
        if latest is None or len(closes) <= back:
            return None
        return round((latest / closes[-1 - back] - 1.0) * 100.0, 4)

    tail = closes[-30:]
    returns = [
        (tail[index] / tail[index - 1] - 1.0) * 100.0
        for index in range(1, len(tail)) if tail[index - 1] > 0
    ]
    volatility = None
    if len(returns) >= 2:
        mean = sum(returns) / len(returns)
        volatility = round(math.sqrt(sum((value - mean) ** 2 for value in returns) / len(returns)), 5)
    range_pct = (
        round((max(tail) / min(tail) - 1.0) * 100.0, 4)
        if tail and min(tail) > 0 else None
    )
    return {
        "interval_minutes": int(interval_minutes),
        "sample_count": len(rows),
        "last_timestamp": float(rows[-1]["timestamp"]) if rows else None,
        "last_price": round(latest, 5) if latest is not None else None,
        "return_1": change(1),
        "return_3": change(3),
        "return_5": change(5),
        "return_15": change(15),
        "return_30": change(30),
        "return_60": change(60),
        "realized_volatility_pct": volatility,
        "range_30_pct": range_pct,
    }


def _adaptive_weights_float(value, default=None):
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _adaptive_weights_collect_context(now_ts):
    getter = globals().get("_symbol_market_db_get_bars")
    if not callable(getter):
        return None, "종목별 SQLite 분봉 조회 함수가 없음"
    context = {"as_of_epoch": float(now_ts), "tickers": {}}
    for ticker in USA_ADAPTIVE_WEIGHT_KEYS:
        try:
            bars_1m = getter(ticker, 1, max_bars=1200, now_ts=now_ts, cycle_key=None)
            bars_5m = getter(ticker, 5, max_bars=500, now_ts=now_ts, cycle_key=None)
            minute_metrics = _adaptive_weights_bar_metrics(bars_1m, 1)
            five_minute_metrics = _adaptive_weights_bar_metrics(bars_5m, 5)
            for metrics in (minute_metrics, five_minute_metrics):
                stamp = _adaptive_weights_float(metrics.get("last_timestamp"))
                metrics["age_sec"] = (
                    max(0.0, float(now_ts) - stamp) if stamp is not None else None
                )
            context["tickers"][ticker] = {
                "1m": minute_metrics,
                "5m": five_minute_metrics,
            }
        except Exception as exc:
            context["tickers"][ticker] = {
                "error": type(exc).__name__,
            }
    core = ("QQQ", "SOXX", "VIXY")
    insufficient = [
        ticker for ticker in core
        if context["tickers"].get(ticker, {}).get("1m", {}).get("sample_count", 0) < 20
        or context["tickers"].get(ticker, {}).get("5m", {}).get("sample_count", 0) < 10
        or context["tickers"].get(ticker, {}).get("1m", {}).get("age_sec", float("inf")) > 5 * 86400
        or context["tickers"].get(ticker, {}).get("5m", {}).get("age_sec", float("inf")) > 5 * 86400
    ]
    if insufficient:
        return context, "핵심 ETF 완료봉 부족: " + ", ".join(insufficient)
    return context, ""


def _adaptive_weights_api_keys():
    """Collect unique Gemini keys from config.json first, then environment fallback."""
    key_names = (
        "GEMINI_API_KEY", "GEMINI_API_KEY2", "GEMINI_API_KEY3",
        "GOOGLE_API_KEY",
    )
    keys = []
    seen = set()
    for source_name in ("CONFIG", "LIVE_CONFIG"):
        source = globals().get(source_name)
        if isinstance(source, dict):
            for key_name in key_names:
                value = source.get(key_name)
                if value is None:
                    continue
                candidate = str(value).strip()
                if candidate and candidate not in seen:
                    keys.append(candidate)
                    seen.add(candidate)
    for key_name in key_names:
        value = os.environ.get(key_name)
        if value:
            candidate = str(value).strip()
            if candidate and candidate not in seen:
                keys.append(candidate)
                seen.add(candidate)
    return keys


def _adaptive_weights_api_key():
    """Backward-compatible accessor for the first configured Gemini API key."""
    keys = _adaptive_weights_api_keys()
    return keys[0] if keys else ""


def _adaptive_weights_model():
    for key in ("GEMINI_MODEL", "GOOGLE_GEMINI_MODEL"):
        value = os.environ.get(key)
        if value:
            return str(value).strip()
    for source_name in ("CONFIG", "LIVE_CONFIG"):
        source = globals().get(source_name)
        if isinstance(source, dict):
            value = source.get("GEMINI_MODEL")
            if value:
                return str(value).strip()
    return "gemini-3.6-flash"


def _adaptive_weights_shadow_evidence_ready(validation):
    """Hard evidence gate: insufficient history must stay on the baseline profile."""
    if not isinstance(validation, dict):
        return False
    baseline = validation.get("baseline")
    adaptive = validation.get("adaptive")
    if not isinstance(baseline, dict) or not isinstance(adaptive, dict):
        return False
    market_days = _adaptive_weights_float(validation.get("market_days"), 0.0)
    resolved_samples = _adaptive_weights_float(validation.get("resolved_samples"), 0.0)
    baseline_samples = _adaptive_weights_float(baseline.get("directional_samples"), 0.0)
    adaptive_samples = _adaptive_weights_float(adaptive.get("directional_samples"), 0.0)
    return (
        market_days >= USA_ADAPTIVE_MIN_SHADOW_MARKET_DAYS
        and resolved_samples >= USA_ADAPTIVE_MIN_SHADOW_RESOLVED_SAMPLES
        and baseline_samples >= USA_ADAPTIVE_MIN_SHADOW_DIRECTIONAL_SAMPLES
        and adaptive_samples >= USA_ADAPTIVE_MIN_SHADOW_DIRECTIONAL_SAMPLES
    )


def _adaptive_weights_build_prompt(context, validation):
    """Build a conservative, evidence-led prompt for shadow-only weight proposals."""
    return {
        "role": (
            "You are a cautious quantitative market-weight analyst. Analyze the supplied "
            "completed KIS ETF evidence and propose bounded candidate weights for the next "
            "upcoming or remaining USA evaluation window. Never predict the market direction, recommend trades, invent data, "
            "or claim causal evidence that is not present."
        ),
        "objective": (
            "At this hourly evaluation slot, reassess whether small changes to ETF factor weights, "
            "the trend/momentum blend, and momentum horizons are justified by the latest supplied "
            "evidence. Compare every candidate independently with the fixed base profile; do not "
            "compound changes from prior hourly candidates. The proposal is for shadow evaluation "
            "only and has no live trading authority."
        ),
        "hard_rules": {
            "base_profile": USA_ADAPTIVE_BASE_PROFILE,
            "etf_max_change_from_base_per_hourly_proposal_percentage_points": 3,
            "trend_momentum_max_change_from_base_per_hourly_proposal_percentage_points": 5,
            "horizon_max_change_from_base_per_hourly_proposal_percentage_points": 5,
            "each_hourly_proposal_is_compared_independently_to_base": True,
            "all_sections_must_sum_to_100": True,
            "etf_bounds": {
                "QQQ": [22, 28], "SOXX": [32, 38], "VIXY": [12, 18],
                "USO": [2, 8], "IEF": [7, 13], "UUP": [7, 13],
            },
            "trend_range": [55, 65],
            "momentum_range": [35, 45],
            "horizon_ranges": {"1m": [15, 25], "5m": [45, 55], "15m": [25, 35]},
        },
        "analysis_protocol": {
            "step_1_data_quality": [
                "Inspect sample_count, interval_minutes, last_timestamp, and age_sec before interpreting each ETF.",
                "Treat missing, null, stale, or insufficient observations as unknown; never fill them with assumptions.",
                "A return_N field means N bars, not N minutes. Convert its horizon using interval_minutes before comparing 1m and 5m data.",
                "Use completed-bar evidence only. Do not treat a forming candle or a single raw price move as a trend change.",
            ],
            "step_2_factor_semantics": [
                "QQQ and SOXX are direct market-direction factors.",
                "VIXY, USO, and UUP are inverse-scored by the SnowBall engine. Their raw price rises are not automatically bullish contributions; interpret them with the inverse sign already applied by the scoring engine.",
                "IEF and UUP are slow macro context factors and are trend-only in the scorer; do not infer that 1m/5m/15m momentum weights directly change their contribution.",
                "ETF weights are contribution weights, not standalone return forecasts. Do not raise a weight merely because that ETF recently rose or fell.",
            ],
            "step_3_shadow_comparison": [
                "Compare baseline and adaptive statistics over the same resolved SOXX forward-return samples.",
                "Read accuracy_pct together with directional_coverage_pct and neutral_or_wait_samples. Accuracy is calculated only on directional predictions; it is not comparable in isolation when coverage differs.",
                "Read mean_signed_return_pct together with coverage. A high average from very few directional calls is not strong evidence.",
                "The adaptive statistics summarize previously tested adaptive profiles, not the exact new profile you are about to propose. Do not present them as a backtest result for the new candidate.",
                "If baseline and adaptive statistics are tied because earlier shadow profiles remained at the base profile, treat the result as an untested starting point, not proof that adaptation cannot help.",
                "Minute-by-minute 15-minute forward samples overlap and are serially correlated. Do not treat every row as an independent experiment or claim statistical significance from raw sample count alone.",
            ],
            "step_4_evidence_gate": {
                "minimum_market_days": USA_ADAPTIVE_MIN_SHADOW_MARKET_DAYS,
                "minimum_resolved_samples": USA_ADAPTIVE_MIN_SHADOW_RESOLVED_SAMPLES,
                "minimum_directional_samples_per_method": USA_ADAPTIVE_MIN_SHADOW_DIRECTIONAL_SAMPLES,
                "rule": (
                    "If market_days, resolved_samples, baseline.directional_samples, or "
                    "adaptive.directional_samples is missing or below its minimum, return "
                    "the exact base_profile unchanged in all three weight sections."
                ),
                "also_keep_base_when": [
                    "Baseline and adaptive accuracy and mean signed return are both unavailable.",
                    "Adaptive accuracy and adaptive mean signed return are both materially worse than baseline, without better directional coverage.",
                    "Adaptive directional coverage is materially lower than baseline without a clear improvement in mean signed return.",
                    "The market evidence is mixed, stale, contradictory, or too weak to justify a change.",
                ],
            },
            "step_5_weight_decision": [
                "Only adjust a section when the supplied evidence gives a clear reason relevant to that section.",
                "If the evidence gate passes but baseline/adaptive results are tied during the initial baseline-only shadow period, a first conservative experiment is allowed: change any ETF weight by no more than 1 percentage point, and the trend/momentum or horizon blend by no more than 2 percentage points. Mark it as an exploratory shadow candidate, not a proven improvement.",
                "Prefer the smallest possible adjustment; do not use the full allowed per-proposal change just because it is permitted.",
                "Do not change all three weight sections automatically. Keep any unsupported section exactly at its base_profile values.",
                "Do not infer a factor's marginal or causal contribution: the supplied summary does not include per-factor ablation tests. Use each ETF's trend, return, and volatility only as descriptive context.",
                "Do not chase short-lived volatility, one-day outliers, or recent winners. Require agreement across multiple completed observations and market days.",
            ],
            "confidence": (
                "Set confidence from evidence quality and consistency, not from how decisive the wording sounds. "
                "Use low confidence when the evidence gate fails or metrics conflict."
            ),
        },
        "recent_shadow_validation": validation,
        "local_market_evidence": context,
        "output_instruction": (
            "Return only the required JSON object. If the evidence gate fails or no clear "
            "improvement is supported, return the exact base_profile unchanged. In reason, "
            "briefly cite the actual validation counts and the most relevant numeric evidence; "
            "state uncertainty plainly. Do not include markdown or extra keys."
        ),
    }


def _adaptive_weights_call_gemini(api_key, model, context, validation):
    """Request one constrained JSON proposal; never log credentials or raw HTTP URLs."""
    import urllib.error
    import urllib.parse
    import urllib.request

    schema = {
        "type": "OBJECT",
        "properties": {
            "market_regime": {"type": "STRING"},
            "confidence": {"type": "NUMBER"},
            "reason": {"type": "STRING"},
            "etf_weights": {
                "type": "OBJECT",
                "properties": {key: {"type": "NUMBER"} for key in USA_ADAPTIVE_WEIGHT_KEYS},
                "required": list(USA_ADAPTIVE_WEIGHT_KEYS),
            },
            "trend_momentum_weights": {
                "type": "OBJECT",
                "properties": {"trend": {"type": "NUMBER"}, "momentum": {"type": "NUMBER"}},
                "required": ["trend", "momentum"],
            },
            "momentum_horizon_weights": {
                "type": "OBJECT",
                "properties": {"1m": {"type": "NUMBER"}, "5m": {"type": "NUMBER"}, "15m": {"type": "NUMBER"}},
                "required": ["1m", "5m", "15m"],
            },
        },
        "required": [
            "market_regime", "confidence", "reason", "etf_weights",
            "trend_momentum_weights", "momentum_horizon_weights",
        ],
    }
    prompt = _adaptive_weights_build_prompt(context, validation)
    body = {
        "contents": [{"role": "user", "parts": [{"text": json.dumps(prompt, ensure_ascii=False)}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "responseJsonSchema": schema,
        },
    }
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + urllib.parse.quote(str(model), safe=".-")
        + ":generateContent"
    )
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": str(api_key),
        },
        method="POST",
    )
    payload = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=35) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            status_code = int(exc.code)
            retryable = status_code in {429, 500, 502, 503, 504}
            retry_after = _adaptive_weights_float(
                (exc.headers or {}).get("Retry-After"), 2.0
            )
            exc.close()
            if retryable and attempt == 0:
                time.sleep(max(1.0, min(5.0, retry_after or 2.0)))
                continue
            raise RuntimeError(f"Gemini HTTP {status_code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt == 0:
                time.sleep(2.0)
                continue
            raise RuntimeError(f"Gemini connection {type(exc).__name__}") from None
    if not isinstance(payload, dict):
        raise ValueError("Gemini returned no JSON response")
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    parts = (
        candidates[0].get("content", {}).get("parts", [])
        if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict)
        else []
    )
    text = next(
        (str(part.get("text")) for part in parts if isinstance(part, dict) and part.get("text")),
        "",
    )
    if not text:
        raise ValueError("Gemini response has no text candidate")
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        raise ValueError("Gemini response is not valid JSON") from None
    if not isinstance(parsed, dict):
        raise ValueError("Gemini JSON root is not an object")
    return parsed


def _adaptive_weights_call_gemini_with_key_fallback(
    api_keys, model, context, validation, *, start_index=0,
):
    """Try the daily-rotated keys; fail over on key-specific auth or quota errors."""
    keys = []
    seen = set()
    for value in (api_keys or []):
        candidate = str(value or "").strip()
        if candidate and candidate not in seen:
            keys.append(candidate)
            seen.add(candidate)
    if not keys:
        raise ValueError("Gemini API 키가 없음")

    offset = int(start_index or 0) % len(keys)
    ordered_keys = keys[offset:] + keys[:offset]
    last_error = None
    for api_key in ordered_keys:
        try:
            return _adaptive_weights_call_gemini(api_key, model, context, validation)
        except RuntimeError as exc:
            message = str(exc)
            # 401/403 can indicate a revoked or restricted key; 429 is
            # commonly a per-key free-tier quota limit. Try the next key.
            if not any(f"Gemini HTTP {code}" in message for code in (401, 403, 429)):
                raise
            last_error = exc
    raise RuntimeError(
        f"Gemini API 키 {len(ordered_keys)}개 모두 인증 또는 할당량 오류"
        + (f": {last_error}" if last_error else "")
    ) from None


def _adaptive_weights_shadow_summary(days=20):
    connection = _adaptive_weights_connect()
    try:
        rows = connection.execute(
            """
            SELECT market_date, baseline_direction, adaptive_direction, forward_return_pct
            FROM adaptive_shadow_predictions
            WHERE forward_return_pct IS NOT NULL
            ORDER BY sample_ts DESC LIMIT 10000
            """
        ).fetchall()
    finally:
        connection.close()
    selected_dates = sorted({str(row["market_date"]) for row in rows}, reverse=True)[:max(1, int(days))]
    date_set = set(selected_dates)
    eligible = [dict(row) for row in rows if str(row["market_date"]) in date_set]
    summary = {
        "market_days": len(selected_dates),
        "resolved_samples": len(eligible),
        "baseline": {"directional_samples": 0, "correct": 0, "accuracy_pct": None, "mean_signed_return_pct": None},
        "adaptive": {"directional_samples": 0, "correct": 0, "accuracy_pct": None, "mean_signed_return_pct": None},
    }
    for label, direction_field in (
        ("baseline", "baseline_direction"),
        ("adaptive", "adaptive_direction"),
    ):
        values = []
        for row in eligible:
            direction = str(row.get(direction_field) or "").upper()
            forward = _adaptive_weights_float(row.get("forward_return_pct"))
            if direction not in {"BULLISH", "BEARISH"} or forward is None:
                continue
            signed = forward if direction == "BULLISH" else -forward
            values.append((signed > 0.0, signed))
        summary[label] = {
            "total_resolved_samples": len(eligible),
            "directional_samples": len(values),
            "neutral_or_wait_samples": max(0, len(eligible) - len(values)),
            "directional_coverage_pct": (
                round(100.0 * len(values) / len(eligible), 2) if eligible else None
            ),
            "correct": sum(1 for correct, _ in values if correct),
            "accuracy_pct": round(100.0 * sum(1 for correct, _ in values if correct) / len(values), 2) if values else None,
            "mean_signed_return_pct": round(sum(value for _, value in values) / len(values), 5) if values else None,
        }
    return summary


def _adaptive_weights_run_daily(now_kst=None):
    """Generate one USA shadow candidate for the current hourly KST slot."""
    from datetime import datetime, date
    from zoneinfo import ZoneInfo

    now_kst = now_kst or datetime.now(ZoneInfo("Asia/Seoul"))
    if getattr(now_kst, "tzinfo", None) is None:
        now_kst = now_kst.replace(tzinfo=ZoneInfo("Asia/Seoul"))
    else:
        now_kst = now_kst.astimezone(ZoneInfo("Asia/Seoul"))

    slot = _adaptive_weights_slot_info(now_kst)
    if slot is None:
        return False

    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    market_date = now_ny.strftime("%Y-%m-%d")
    if now_ny.weekday() >= 5:
        return False
    holidays = globals().get("USA_HOLIDAYS")
    holiday_dates = set(holidays) if isinstance(holidays, (set, list, tuple)) else set()
    if market_date in holiday_dates:
        return False

    existing = _adaptive_weights_hourly_record(slot["run_key"])
    if existing is not None:
        return existing.get("status") == "SHADOW"

    slot_args = (market_date, slot["slot_index"], slot["slot_kst"])
    now_ts = now_kst.timestamp()
    context, context_error = _adaptive_weights_collect_context(now_ts)
    if isinstance(context, dict):
        context["evaluation_slot"] = {
            "market_date_new_york": market_date,
            "kst_time": slot["slot_kst"],
            "slot_number": slot["slot_index"] + 1,
            "total_daily_slots": 10,
        }
    if context_error:
        _adaptive_weights_save_hourly(
            *slot_args, "INSUFFICIENT_DATA", context=context or {},
            reason=context_error,
        )
        log_to_file(
            f"🟡 [USA ADAPTIVE WEIGHTS] {market_date} {slot['slot_kst']} "
            f"후보 생성 보류 | {context_error}"
        )
        return False

    validation = _adaptive_weights_shadow_summary(days=20)
    if not _adaptive_weights_shadow_evidence_ready(validation):
        # Bootstrap paired comparison with the exact baseline until there is
        # enough independent market-day and resolved-sample history.
        baseline_profile = json.loads(_adaptive_weights_json(USA_ADAPTIVE_BASE_PROFILE))
        warmup_reason = (
            "Shadow 검증 이력 부족: "
            f"거래일 {validation.get('market_days', 0)}/"
            f"{USA_ADAPTIVE_MIN_SHADOW_MARKET_DAYS}, "
            f"완료 표본 {validation.get('resolved_samples', 0)}/"
            f"{USA_ADAPTIVE_MIN_SHADOW_RESOLVED_SAMPLES}, "
            "방향성 표본 기준 미충족 | 기본 가중치로 Shadow 학습"
        )
        warmup_response = {
            "market_regime": "BASELINE_WARMUP",
            "confidence": 0.0,
            "reason": warmup_reason,
            "validation": validation,
        }
        _adaptive_weights_save_hourly(
            *slot_args, "SHADOW", model="BASELINE_WARMUP",
            profile=baseline_profile, context=context,
            response=warmup_response, reason=warmup_reason,
        )
        log_to_file(
            f"🧪 [USA ADAPTIVE WEIGHTS] {market_date} {slot['slot_kst']} "
            f"기본 가중치 Shadow 준비 | {warmup_reason} | Gemini 호출 생략"
        )
        return True

    api_keys = _adaptive_weights_api_keys()
    model = _adaptive_weights_model()
    if not api_keys:
        _adaptive_weights_save_hourly(
            *slot_args, "NO_API_KEY", model=model, context=context,
            reason="config.json의 GEMINI_API_KEY 계열 또는 환경변수에 API 키 없음",
        )
        log_to_file(
            f"🟡 [USA ADAPTIVE WEIGHTS] {market_date} {slot['slot_kst']} "
            "AI 호출 생략 | API 키 미설정"
        )
        return False

    try:
        # Rotate keys every hour. Multiple keys in one Google project still
        # share that project's quota, but rotation can distribute distinct projects.
        key_rotation = (date.fromisoformat(market_date).toordinal() + slot["slot_index"]) % len(api_keys)
        response = _adaptive_weights_call_gemini_with_key_fallback(
            api_keys, model, context, validation, start_index=key_rotation,
        )
        candidate, validation_error = _adaptive_weights_validate_profile(response)
        confidence = _adaptive_weights_float(response.get("confidence"), 0.0)
        if candidate is None:
            _adaptive_weights_save_hourly(
                *slot_args, "INVALID_PROPOSAL", model=model, context=context,
                response=response, reason=validation_error,
            )
            log_to_file(
                f"🟡 [USA ADAPTIVE WEIGHTS] {market_date} {slot['slot_kst']} "
                f"후보 거부 | 검증 실패: {validation_error}"
            )
            return False
        reason = str(response.get("reason") or "AI 제안")[:1000]
        regime = str(response.get("market_regime") or "UNSPECIFIED")[:80]
        stored_response = {
            "market_regime": regime,
            "confidence": max(0.0, min(100.0, confidence or 0.0)),
            "reason": reason,
            "validation": validation,
        }
        _adaptive_weights_save_hourly(
            *slot_args, "SHADOW", model=model, profile=candidate,
            context=context, response=stored_response,
            reason=f"{regime} | {reason}",
        )
        log_to_file(
            f"🧪 [USA ADAPTIVE WEIGHTS] {market_date} {slot['slot_kst']} "
            f"SHADOW 후보 저장 | model={model} | regime={regime} "
            f"| confidence={confidence or 0.0:.0f}% "
            f"| ETF={candidate['etf_weights']} "
            f"| Trend/Momentum={candidate['trend_momentum_weights']} "
            f"| Horizon={candidate['momentum_horizon_weights']} "
            "| 실제 방향·주문에는 미반영"
        )
        return True
    except Exception as exc:
        error = f"{type(exc).__name__}: {str(exc)[:180]}"
        _adaptive_weights_save_hourly(
            *slot_args, "AI_ERROR", model=model, context=context,
            reason=error,
        )
        log_to_file(
            f"⚠️ [USA ADAPTIVE WEIGHTS] {market_date} {slot['slot_kst']} "
            f"AI 분석 실패 | {type(exc).__name__} | 기본 가중치 유지"
        )
        return False


def _adaptive_weights_resolve_shadow_outcomes(soxx_bars):
    bars = [
        row for row in (soxx_bars or [])
        if isinstance(row, dict)
        and _adaptive_weights_float(row.get("timestamp")) is not None
        and _adaptive_weights_float(row.get("close")) is not None
        and float(row.get("close") or 0.0) > 0
    ]
    bars.sort(key=lambda row: float(row["timestamp"]))
    if not bars:
        return 0
    connection = _adaptive_weights_connect()
    resolved = 0
    try:
        pending = connection.execute(
            """
            SELECT market_date, bar_key, sample_ts, soxx_price
            FROM adaptive_shadow_predictions
            WHERE outcome_status='PENDING' AND forward_return_pct IS NULL
            ORDER BY sample_ts LIMIT 2000
            """
        ).fetchall()
        latest_bar_ts = float(bars[-1]["timestamp"])
        for row in pending:
            target_ts = float(row["sample_ts"]) + USA_ADAPTIVE_SHADOW_HORIZON_SEC
            match = next(
                (bar for bar in bars if target_ts <= float(bar["timestamp"]) <= target_ts + 180.0),
                None,
            )
            if match is None:
                if latest_bar_ts > target_ts + 1800.0:
                    connection.execute(
                        """
                        UPDATE adaptive_shadow_predictions
                        SET outcome_status='EXPIRED', outcome_ts=?
                        WHERE market_date=? AND bar_key=? AND outcome_status='PENDING'
                        """,
                        (latest_bar_ts, str(row["market_date"]), str(row["bar_key"])),
                    )
                continue
            entry = float(row["soxx_price"])
            exit_price = float(match["close"])
            if entry <= 0:
                continue
            forward_return = (exit_price / entry - 1.0) * 100.0
            connection.execute(
                """
                UPDATE adaptive_shadow_predictions
                SET forward_return_pct=?, outcome_ts=?, outcome_status='RESOLVED'
                WHERE market_date=? AND bar_key=? AND outcome_status='PENDING'
                """,
                (
                    round(forward_return, 6), float(match["timestamp"]),
                    str(row["market_date"]), str(row["bar_key"]),
                ),
            )
            resolved += 1
        connection.commit()
    finally:
        connection.close()
    return resolved


def _adaptive_weights_record_shadow(
    market_date, bar_key, baseline_result, adaptive_result, snapshot,
):
    """Persist paired results without publishing or submitting an order."""
    if not isinstance(snapshot, dict):
        return False
    soxx = snapshot.get("SOXX")
    if not isinstance(soxx, dict):
        return False
    sample_ts = _adaptive_weights_float(soxx.get("timestamp"))
    price = _adaptive_weights_float(soxx.get("last") or soxx.get("close"))
    if sample_ts is None or price is None or price <= 0:
        return False
    baseline_result = baseline_result if isinstance(baseline_result, dict) else {}
    adaptive_result = adaptive_result if isinstance(adaptive_result, dict) else {}
    # One paired observation per completed SOXX 1m candle. Other ETF timestamps
    # can advance independently and must not duplicate the same forward label.
    shadow_bar_key = f"SOXX_1M:{int(float(sample_ts) // 60)}"
    connection = _adaptive_weights_connect()
    try:
        connection.execute(
            """
            INSERT OR IGNORE INTO adaptive_shadow_predictions (
                market_date, bar_key, sample_ts, soxx_price,
                baseline_score, baseline_direction, adaptive_score, adaptive_direction
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(market_date), shadow_bar_key, float(sample_ts), float(price),
                _adaptive_weights_float(baseline_result.get("score")),
                str(baseline_result.get("direction") or "NEUTRAL"),
                _adaptive_weights_float(adaptive_result.get("score")),
                str(adaptive_result.get("direction") or "NEUTRAL"),
            ),
        )
        connection.commit()
        return True
    finally:
        connection.close()


def usa_adaptive_weight_thread():
    """Run ten hourly USA weight evaluations from KST 19:00 through 04:00."""
    from zoneinfo import ZoneInfo

    log_to_file(
        "🧪 [USA ADAPTIVE WEIGHTS] 시간별 AI 가중치 분석 스레드 시작 "
        "| KST 19:00~익일 04:00 | 1시간 간격 10회 | Shadow Mode only"
    )
    while True:
        try:
            now_kst = _as_kst_datetime().astimezone(ZoneInfo("Asia/Seoul"))
            slot = _adaptive_weights_slot_info(now_kst)
            # A 15-minute launch window makes startup/retry tolerant while
            # the persisted slot key guarantees a maximum of one run per hour.
            if slot is not None and now_kst.minute < 15:
                now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
                market_date = now_ny.strftime("%Y-%m-%d")
                holidays = globals().get("USA_HOLIDAYS")
                holiday_dates = set(holidays) if isinstance(holidays, (set, list, tuple)) else set()
                if now_ny.weekday() < 5 and market_date not in holiday_dates:
                    _adaptive_weights_run_daily(now_kst=now_kst)
            time.sleep(20.0)
        except Exception as exc:
            log_event_keepalive(
                "USA_ADAPTIVE_WEIGHTS_THREAD_ERROR",
                f"⚠️ [USA ADAPTIVE WEIGHTS] 시간별 분석 오류 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=300,
            )
            time.sleep(30.0)


def install_adaptive_weight_runtime(namespace):
    """Bind adaptive functions into the shared server namespace."""
    dependencies = {
        "json": json,
        "math": math,
        "os": os,
        "sqlite3": sqlite3,
        "time": time,
    }
    constants = {
        "USA_ADAPTIVE_WEIGHT_KEYS": USA_ADAPTIVE_WEIGHT_KEYS,
        "USA_ADAPTIVE_BASE_PROFILE": USA_ADAPTIVE_BASE_PROFILE,
        "USA_ADAPTIVE_ETF_DAILY_MAX_DELTA": USA_ADAPTIVE_ETF_DAILY_MAX_DELTA,
        "USA_ADAPTIVE_SPLIT_DAILY_MAX_DELTA": USA_ADAPTIVE_SPLIT_DAILY_MAX_DELTA,
        "USA_ADAPTIVE_SHADOW_HORIZON_SEC": USA_ADAPTIVE_SHADOW_HORIZON_SEC,
        "USA_ADAPTIVE_MIN_SHADOW_MARKET_DAYS": USA_ADAPTIVE_MIN_SHADOW_MARKET_DAYS,
        "USA_ADAPTIVE_MIN_SHADOW_RESOLVED_SAMPLES": USA_ADAPTIVE_MIN_SHADOW_RESOLVED_SAMPLES,
        "USA_ADAPTIVE_MIN_SHADOW_DIRECTIONAL_SAMPLES": USA_ADAPTIVE_MIN_SHADOW_DIRECTIONAL_SAMPLES,
    }
    names = (
        "_adaptive_weights_db_path", "_adaptive_weights_connect",
        "_adaptive_weights_json", "_adaptive_weights_save_daily", "_adaptive_weights_daily_record",
        "_adaptive_weights_hourly_record", "_adaptive_weights_latest_hourly_record",
        "_adaptive_weights_save_hourly", "_adaptive_weights_slot_info",
        "_adaptive_weights_profile_for_day", "_adaptive_weights_validate_profile",
        "_adaptive_weights_bar_metrics", "_adaptive_weights_float",
        "_adaptive_weights_collect_context", "_adaptive_weights_build_prompt",
        "_adaptive_weights_api_keys",
        "_adaptive_weights_api_key", "_adaptive_weights_model",
        "_adaptive_weights_call_gemini", "_adaptive_weights_call_gemini_with_key_fallback",
        "_adaptive_weights_shadow_summary", "_adaptive_weights_shadow_evidence_ready",
        "_adaptive_weights_run_daily",
        "_adaptive_weights_resolve_shadow_outcomes",
        "_adaptive_weights_record_shadow", "usa_adaptive_weight_thread",
    )
    return {
        **dependencies,
        **constants,
        **{
            name: bind_server_function(globals()[name], namespace)
            for name in names
        },
    }
