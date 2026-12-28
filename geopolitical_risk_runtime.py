"""Read-only geopolitical risk monitor. Alerts never alter trading direction or order gates."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

VERSION = "12.28.02"
GEOPOLITICAL_RISK_KST_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)
GEOPOLITICAL_RISK_RETRY_WINDOW_MINUTES = 5
GEOPOLITICAL_RISK_TIMEOUT_SEC = 60.0
GEOPOLITICAL_RISK_MIN_CONFIDENCE = 70.0
_GEOPOLITICAL_RISK_LOCK = threading.Lock()


def _geopolitical_risk_kst(value=None):
    zone = ZoneInfo("Asia/Seoul")
    if value is None:
        return datetime.now(zone)
    if value.tzinfo is None:
        return value.replace(tzinfo=zone)
    return value.astimezone(zone)


def _geopolitical_risk_prompt(now_kst=None):
    now = _geopolitical_risk_kst(now_kst)
    return (
        "Use Google Search to verify current, credible geopolitical and military developments "
        "that could materially affect US equity index futures or US markets. Focus on escalation "
        "involving the United States or major powers, military conflict, sanctions, major shipping "
        "routes, and energy supply. Do not treat a country's small direct GDP or commodity share "
        "as the only measure: assess escalation, retaliation, shipping, energy, and risk-sentiment "
        "channels. Exclude routine political statements and events with no plausible US-market "
        "transmission. Use information current as of "
        f"{now:%Y-%m-%d %H:%M KST}. Distinguish verified facts from uncertainty. "
        "Return exactly one JSON object, no markdown, with keys: "
        "risk_level (NONE, LOW, MODERATE, HIGH, CRITICAL), headline (short), "
        "summary (2 concise sentences in Korean), confidence (0-100), "
        "market_channels (array of short Korean strings), source_urls (array of URLs). "
        "If no verified material event is found, use NONE, empty headline/summary, "
        "confidence 0, and empty arrays. Never invent sources or facts."
    )


def _geopolitical_risk_extract_text(payload):
    if not isinstance(payload, dict):
        return ""
    output = payload.get("output_text")
    if isinstance(output, str) and output.strip():
        return output.strip()
    texts = []
    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        blocks = step.get("content") or []
        if isinstance(blocks, str):
            texts.append(blocks)
        elif isinstance(blocks, list):
            for block in blocks:
                if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                    texts.append(str(block["text"]))
    return "\n".join(texts).strip()


def _geopolitical_risk_parse(output):
    raw = str(output or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^\`\`\`(?:json)?\s*|\s*\`\`\`$", "", raw, flags=re.I).strip()
    start = raw.find("{")
    if start < 0:
        raise ValueError("Geopolitical risk response has no JSON object")
    parsed, _end = json.JSONDecoder().raw_decode(raw[start:])
    if not isinstance(parsed, dict):
        raise ValueError("Geopolitical risk response must be a JSON object")
    level = str(parsed.get("risk_level") or "NONE").strip().upper()
    if level not in {"NONE", "LOW", "MODERATE", "HIGH", "CRITICAL"}:
        raise ValueError(f"Invalid geopolitical risk level: {level}")
    try:
        confidence = float(parsed.get("confidence") or 0)
    except (TypeError, ValueError):
        confidence = 0.0
    urls = parsed.get("source_urls") or []
    if not isinstance(urls, list):
        urls = []
    urls = [str(url).strip() for url in urls if re.match(r"^https?://", str(url).strip())][:4]
    channels = parsed.get("market_channels") or []
    if not isinstance(channels, list):
        channels = []
    return {
        "risk_level": level,
        "headline": str(parsed.get("headline") or "").strip()[:180],
        "summary": str(parsed.get("summary") or "").strip()[:700],
        "confidence": max(0.0, min(100.0, confidence)),
        "market_channels": [str(x).strip()[:100] for x in channels if str(x).strip()][:5],
        "source_urls": urls,
    }


def _geopolitical_risk_api_keys():
    getter = globals().get("_adaptive_weights_api_keys")
    if callable(getter):
        try:
            values = getter()
            if isinstance(values, (list, tuple)):
                return list(dict.fromkeys(str(v).strip() for v in values if str(v or "").strip()))
        except Exception:
            pass
    keys = []
    for source_name in ("CONFIG", "LIVE_CONFIG"):
        source = globals().get(source_name)
        if isinstance(source, dict):
            for name in ("GEMINI_API_KEY", "GEMINI_API_KEY2", "GEMINI_API_KEY3", "GOOGLE_API_KEY"):
                value = str(source.get(name) or "").strip()
                if value and value not in keys:
                    keys.append(value)
    return keys


def _geopolitical_risk_model():
    getter = globals().get("_adaptive_weights_model")
    if callable(getter):
        try:
            value = str(getter() or "").strip()
            if value:
                return value
        except Exception:
            pass
    return "gemini-3.7-flash"


def _geopolitical_risk_analyze(now_kst=None):
    keys = _geopolitical_risk_api_keys()
    if not keys:
        raise ValueError("Gemini API key is not configured")
    now = _geopolitical_risk_kst(now_kst)
    model = _geopolitical_risk_model()
    prompt = _geopolitical_risk_prompt(now)
    offset = now.date().toordinal() % len(keys)
    ordered = keys[offset:] + keys[:offset]
    last_error = None
    for key in ordered:
        body = {
            "model": model,
            "input": prompt,
            "tools": [{"type": "google_search"}],
        }
        request = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=GEOPOLITICAL_RISK_TIMEOUT_SEC) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return _geopolitical_risk_parse(_geopolitical_risk_extract_text(payload)), model
        except urllib.error.HTTPError as exc:
            last_error = f"Gemini HTTP {int(exc.code)}"
            if int(exc.code) not in {401, 403, 429}:
                raise RuntimeError(last_error) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Geopolitical search connection error: {type(exc).__name__}") from None
    raise RuntimeError(last_error or "All Gemini keys failed")


def _geopolitical_risk_state_path():
    root = globals().get("SYS_DIR") or os.path.join(os.path.expanduser("~"), ".snowball")
    return os.path.join(os.path.abspath(os.path.expanduser(root)), "geopolitical_risk_alert_state.json")


def _geopolitical_risk_claim_alert(result, now_kst=None):
    level = result["risk_level"]
    if level not in {"MODERATE", "HIGH", "CRITICAL"}:
        return False
    if result["confidence"] < GEOPOLITICAL_RISK_MIN_CONFIDENCE or not result["headline"] or not result["source_urls"]:
        return False
    now = _geopolitical_risk_kst(now_kst)
    key = f"{now:%Y-%m-%d}:" + re.sub(r"\W+", "", result["headline"].lower())[:100]
    path = _geopolitical_risk_state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            state = json.load(handle)
        if not isinstance(state, dict):
            state = {}
    except (OSError, ValueError):
        state = {}
    if key in state:
        return False
    state[key] = now.isoformat()
    # Bound state size while retaining recent dedupe keys.
    state = dict(list(state.items())[-200:])
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, path)
    return True


def _geopolitical_risk_log(message):
    logger = globals().get("log_to_file")
    if callable(logger):
        try:
            logger(str(message))
        except Exception:
            pass


def _geopolitical_risk_run_once(now_kst=None):
    if not _GEOPOLITICAL_RISK_LOCK.acquire(blocking=False):
        return False
    try:
        now = _geopolitical_risk_kst(now_kst)
        result, model = _geopolitical_risk_analyze(now)
        level = result["risk_level"]
        _geopolitical_risk_log(
            f"🌐 [GEOPOLITICAL RISK] {now:%Y-%m-%d %H:%M KST} "
            f"level={level} confidence={result['confidence']:.1f} "
            f"headline={result['headline'] or 'NONE'} model={model} source=GOOGLE_SEARCH"
        )
        if level not in {"MODERATE", "HIGH", "CRITICAL"}:
            return True
        if not _geopolitical_risk_claim_alert(result, now):
            _geopolitical_risk_log("ℹ️ [GEOPOLITICAL RISK] 알림 기준 미충족 또는 중복 이벤트 — 매매 방향에는 영향 없음")
            return True
        icon = "🔴" if level in {"HIGH", "CRITICAL"} else "🟡"
        channels = "\n".join(f"• {item}" for item in result["market_channels"]) or "• 시장 전이 경로 추가 확인 필요"
        sources = "\n".join(result["source_urls"])
        message = (
            f"{icon} [GEOPOLITICAL RISK ALERT] {level}\n"
            f"• {result['headline']}\n"
            f"• {result['summary']}\n"
            f"• 신뢰도: {result['confidence']:.0f}%\n"
            f"• 시장 영향 경로:\n{channels}\n"
            f"• 출처:\n{sources}\n"
            "※ 뉴스 위험 알림 전용. EMA·ETF Universe·BOS 공식 방향 및 매매 조건은 변경하지 않습니다."
        )
        sender = globals().get("send_telegram_message")
        if callable(sender):
            sent = bool(sender(message, apply_direction_light=False))
            _geopolitical_risk_log(f"📨 [GEOPOLITICAL RISK] Telegram status={'SENT' if sent else 'NOT_SENT'}")
        return True
    finally:
        _GEOPOLITICAL_RISK_LOCK.release()


def geopolitical_risk_monitor_thread():
    schedule = ", ".join(f"{hour:02d}:00" for hour in GEOPOLITICAL_RISK_KST_HOURS)
    _geopolitical_risk_log(
        f"🌐 [GEOPOLITICAL RISK] 감시 시작 | KST {schedule} | Google Search 검증 | 방향/주문 로직과 분리"
    )
    while True:
        try:
            now = _geopolitical_risk_kst()
            if now.hour in GEOPOLITICAL_RISK_KST_HOURS and now.minute < GEOPOLITICAL_RISK_RETRY_WINDOW_MINUTES:
                _geopolitical_risk_run_once(now.replace(minute=0, second=0, microsecond=0))
                time.sleep(300.0)
            else:
                time.sleep(15.0)
        except Exception as exc:
            _geopolitical_risk_log(
                f"⚠️ [GEOPOLITICAL RISK] 분석 실패 | {type(exc).__name__}: {str(exc)[:180]} "
                "| 기존 방향 판정 및 매매 로직 유지"
            )
            time.sleep(30.0)


def install_geopolitical_risk_runtime(namespace):
    dependencies = {
        "json": json, "os": os, "re": re, "threading": threading,
        "time": time, "urllib": urllib, "datetime": datetime, "ZoneInfo": ZoneInfo,
    }
    constants = {
        "GEOPOLITICAL_RISK_KST_HOURS": GEOPOLITICAL_RISK_KST_HOURS,
        "GEOPOLITICAL_RISK_RETRY_WINDOW_MINUTES": GEOPOLITICAL_RISK_RETRY_WINDOW_MINUTES,
        "GEOPOLITICAL_RISK_MIN_CONFIDENCE": GEOPOLITICAL_RISK_MIN_CONFIDENCE,
        "_GEOPOLITICAL_RISK_LOCK": _GEOPOLITICAL_RISK_LOCK,
    }
    names = (
        "_geopolitical_risk_kst", "_geopolitical_risk_prompt",
        "_geopolitical_risk_extract_text", "_geopolitical_risk_parse",
        "_geopolitical_risk_api_keys", "_geopolitical_risk_model",
        "_geopolitical_risk_analyze", "_geopolitical_risk_state_path",
        "_geopolitical_risk_claim_alert", "_geopolitical_risk_log",
        "_geopolitical_risk_run_once", "geopolitical_risk_monitor_thread",
    )
    from server_runtime_binding import bind_server_function
    return {
        **dependencies, **constants,
        **{name: bind_server_function(globals()[name], namespace) for name in names},
    }
