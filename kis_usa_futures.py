"""KIS-first CME futures snapshots for the USA Decision Engine.

The active NQ and CL contracts are resolved from KIS's official ffcode.mst
master file. No expiry month is hard-coded; if the master cannot identify a
reliable contract, the caller can fall back to its configured market-data APIs.
"""
from __future__ import annotations

import io
import zipfile
from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Callable, Mapping
from zoneinfo import ZoneInfo


KIS_FUTURE_MASTER_URL = "https://new.real.download.dws.co.kr/common/master/ffcode.mst.zip"
KIS_FUTURE_CHART_PATH = "/uapi/overseas-futureoption/v1/quotations/inquire-time-futurechartprice"
KIS_FUTURE_CHART_TR_ID = "HHDFC55020400"
KIS_FUTURE_SOURCE_TIMEZONE = "America/Chicago"

_MASTER_LOCK = RLock()
_MASTER_CACHE: dict[str, Any] = {"day": "", "contracts": None, "error": "", "retry_after": 0.0}


def parse_kis_future_master(master_zip_bytes: bytes) -> dict[str, dict[str, str]]:
    """Parse KIS ffcode.mst and select each product's most-active listed contract."""
    if not isinstance(master_zip_bytes, (bytes, bytearray)) or not master_zip_bytes:
        raise ValueError("KIS 해외선물 종목 마스터 파일이 비어 있습니다.")

    with zipfile.ZipFile(io.BytesIO(master_zip_bytes)) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith("ffcode.mst")]
        if not names:
            raise ValueError("KIS 마스터 ZIP에서 ffcode.mst를 찾지 못했습니다.")
        raw_text = archive.read(names[0]).decode("cp949")

    candidates: dict[str, list[dict[str, str]]] = {"NQ": [], "CL": []}
    for line in raw_text.splitlines():
        # KIS's official fixed-width parser uses the same field offsets.
        if len(line) < 199:
            continue
        contract = line[:32].strip().upper()
        exchange = line[-92:-82].strip().upper()
        product = line[-82:-72].strip().upper()
        most_active = line[-7:-6].strip()
        nearest_month = line[-6:-5].strip()
        if product not in candidates or not contract or not exchange:
            continue
        candidates[product].append({
            "contract": contract,
            "exchange": exchange,
            "product": product,
            "most_active": most_active,
            "nearest_month": nearest_month,
        })

    selected: dict[str, dict[str, str]] = {}
    for product, rows in candidates.items():
        # Prefer KIS's "most active" marker; use its nearest-month marker only
        # when the master does not designate a most-active contract.
        preferred = [row for row in rows if row["most_active"] == "1"]
        if not preferred:
            preferred = [row for row in rows if row["nearest_month"] == "1"]
        if not preferred:
            raise ValueError(
                f"KIS 해외선물 마스터에서 {product} 최다월물/최근월물을 확인하지 못했습니다."
            )
        preferred.sort(
            key=lambda row: (
                row["nearest_month"] == "1",
                row["contract"],
            ),
            reverse=True,
        )
        selected[product] = dict(preferred[0])

    return selected


def _download_master_bytes() -> bytes:
    try:
        import requests
    except ImportError as exc:  # pragma: no cover - requests is a runtime dependency
        raise RuntimeError("KIS 선물 마스터 다운로드에 requests가 필요합니다.") from exc

    response = requests.get(KIS_FUTURE_MASTER_URL, timeout=(5, 15))
    response.raise_for_status()
    if not response.content:
        raise RuntimeError("KIS 해외선물 종목 마스터 다운로드 응답이 비어 있습니다.")
    return bytes(response.content)


def load_kis_future_contracts(
    now_ts: float,
    *,
    master_zip_bytes: bytes | None = None,
    downloader: Callable[[], bytes] | None = None,
) -> dict[str, dict[str, str]]:
    """Load contracts once per KST calendar day, with injectable bytes for tests."""
    if master_zip_bytes is not None:
        return parse_kis_future_master(master_zip_bytes)

    kst_day = datetime.fromtimestamp(
        float(now_ts), timezone.utc
    ).astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")

    with _MASTER_LOCK:
        cached = _MASTER_CACHE.get("contracts")
        if _MASTER_CACHE.get("day") == kst_day and isinstance(cached, dict):
            return deepcopy(cached)
        if (
            _MASTER_CACHE.get("day") == kst_day
            and _MASTER_CACHE.get("error")
            and float(now_ts) < float(_MASTER_CACHE.get("retry_after") or 0.0)
        ):
            raise RuntimeError(str(_MASTER_CACHE["error"]))

        try:
            payload = (downloader or _download_master_bytes)()
            contracts = parse_kis_future_master(payload)
        except Exception as exc:
            message = f"{type(exc).__name__}: {str(exc)[:180]}"
            _MASTER_CACHE.update({
                "day": kst_day,
                "contracts": None,
                "error": message,
                "retry_after": float(now_ts) + 300.0,
            })
            raise

        _MASTER_CACHE.update({
            "day": kst_day,
            "contracts": deepcopy(contracts),
            "error": "",
            "retry_after": 0.0,
        })
        return contracts


def fetch_kis_usa_futures_snapshots(
    *,
    now_ts: float,
    api_get: Callable[..., Mapping[str, Any]],
    parse_bars: Callable[..., list[dict[str, Any]]],
    history_merge: Callable[..., list[dict[str, Any]]],
    snapshot_builder: Callable[..., dict[str, Any]],
    master_zip_bytes: bytes | None = None,
    downloader: Callable[[], bytes] | None = None,
    products: tuple[str, ...] = ("NQ", "CL"),
) -> dict[str, Any]:
    """Fetch KIS 5-minute completed candles for requested futures products.

    Returns the two snapshots plus per-input errors. The caller should retain
    successful KIS snapshots and use external providers only for missing/stale
    values. KIS timestamp timezone is inferred from the freshest returned candle.
    """
    now_ts = float(now_ts)
    result: dict[str, Any] = {"NQ": None, "OIL": None, "errors": {}, "contracts": {}}

    try:
        contracts = load_kis_future_contracts(
            now_ts, master_zip_bytes=master_zip_bytes, downloader=downloader
        )
        result["contracts"] = deepcopy(contracts)
    except Exception as exc:
        result["errors"]["FUTURES_MASTER"] = (
            f"{type(exc).__name__}: {str(exc)[:200]}"
        )
        return result

    exchange_date = datetime.fromtimestamp(
        now_ts, timezone.utc
    ).astimezone(ZoneInfo(KIS_FUTURE_SOURCE_TIMEZONE)).strftime("%Y%m%d")

    product_keys = {"NQ": "NQ", "CL": "OIL"}
    requested_products = tuple(
        str(product or "").strip().upper()
        for product in (products or ())
        if str(product or "").strip().upper() in product_keys
    )
    for product in requested_products:
        result_key = product_keys[product]
        contract = contracts.get(product) or {}
        contract_code = str(contract.get("contract") or "").strip().upper()
        exchange_code = str(contract.get("exchange") or "").strip().upper()
        if not contract_code or not exchange_code:
            result["errors"][result_key] = (
                f"KIS {product} 활성 월물 종목코드/거래소 확인 실패"
            )
            continue

        params = {
            "SRS_CD": contract_code,
            "EXCH_CD": exchange_code,
            "START_DATE_TIME": "",
            "CLOSE_DATE_TIME": exchange_date,
            "QRY_TP": "Q",
            "QRY_CNT": "120",
            "QRY_GAP": "5",
            "INDEX_KEY": "",
        }
        try:
            payload = api_get(
                KIS_FUTURE_CHART_PATH,
                KIS_FUTURE_CHART_TR_ID,
                params,
                timeout=9,
            )
            bars = parse_bars(
                payload,
                is_index=False,
                source_timezone="AUTO",
                now_ts=now_ts,
            )
            if not bars:
                raise ValueError("KIS 해외선물 완료 5분봉 응답이 비어 있습니다.")

            history_key = f"USA_{product}_{contract_code}"
            trend_history = history_merge(history_key, bars, now_ts)
            snapshot = snapshot_builder(
                bars,
                now_ts=now_ts,
                bar_interval_minutes=5,
                source="KIS OpenAPI (CME Futures)",
                trend_history_bars=trend_history,
            )
            if not isinstance(snapshot, dict):
                raise ValueError("KIS 해외선물 추세 스냅샷 생성 결과가 올바르지 않습니다.")
            snapshot = dict(snapshot)
            detected_timezone = str(bars[-1].get("_source_timezone") or "AUTO")
            snapshot.update({
                "symbol": contract_code,
                "source_symbol": contract_code,
                "contract_symbol": contract_code,
                "underlying": product,
                "source_exchange": exchange_code,
                "source": "KIS OpenAPI (CME Futures)",
                "source_frequency": "5m",
                "source_timezone": detected_timezone,
            })
            result[result_key] = snapshot
        except Exception as exc:
            result["errors"][result_key] = (
                f"KIS {product}({contract_code}/{exchange_code}) "
                f"{type(exc).__name__}: {str(exc)[:220]}"
            )

    return result
