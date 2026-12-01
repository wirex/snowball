"""KIS market-data adapters and USA completed-candle collection runtime."""
from __future__ import annotations

from server_runtime_binding import bind_server_function
import threading
import time



def _market_data_runtime_default():
    """Create the shared, market-scoped in-memory snapshot cache state."""
    return {
        "KOR": {
            "snapshot": None,
            "fetched_at": 0.0,
            "us_market_snapshot": None,
            "us_market_fetched_at": 0.0,
        },
        "USA": {
            "snapshot": None,
            "fetched_at": 0.0,
        },
    }


def _market_data_cached_snapshot(
    mode,
    snapshot_key,
    fetched_at_key,
    ttl_sec,
    fetcher,
    force=False,
    allow_fetch=True,
    now_ts=None,
):
    """Get a cached market snapshot using one lock per market.

    KOR domestic and KOR U.S.-context snapshots retain separate cache slots but
    share the KOR fetch lock. USA snapshots use an independent lock. Source
    selection and cache lifetimes remain specific to each collector.
    """
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        raise ValueError(f"unsupported market data mode: {mode}")

    runtime = MARKET_DATA_RUNTIME.setdefault(mode, {})
    current_ts = float(now_ts if now_ts is not None else time.time())
    cached = runtime.get(snapshot_key)
    try:
        cached_at = float(runtime.get(fetched_at_key) or 0.0)
    except (TypeError, ValueError, OverflowError):
        cached_at = 0.0

    if not allow_fetch and isinstance(cached, dict):
        return cached
    if (
        not force
        and isinstance(cached, dict)
        and current_ts - cached_at < float(ttl_sec)
    ):
        return cached

    lock = MARKET_DATA_FETCH_LOCKS[mode]
    with lock:
        cached = runtime.get(snapshot_key)
        try:
            cached_at = float(runtime.get(fetched_at_key) or 0.0)
        except (TypeError, ValueError, OverflowError):
            cached_at = 0.0

        if not allow_fetch and isinstance(cached, dict):
            return cached
        if (
            not force
            and isinstance(cached, dict)
            and current_ts - cached_at < float(ttl_sec)
        ):
            return cached

        snapshot = fetcher(now_ts=current_ts)
        runtime[snapshot_key] = snapshot
        runtime[fetched_at_key] = current_ts
        return snapshot


def _kis_market_regime_pick(row, keys, default=None):
    if not isinstance(row, dict):
        return default
    lowered = {str(key).lower(): value for key, value in row.items()}
    for key in keys:
        value = lowered.get(str(key).lower())
        if value not in (None, ""):
            return value
    return default


def _kis_market_regime_float(row, keys, default=None):
    value = _kis_market_regime_pick(row, keys, None)
    if value in (None, ""):
        return default
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError, OverflowError):
        return default


def _kis_market_regime_parse_bars(
    payload, is_index=False, source_timezone="America/New_York", now_ts=None
):
    """Normalize KIS OHLC rows; AUTO detects KIS futures candle timestamp timezone."""
    if not isinstance(payload, dict):
        return []
    raw_rows = payload.get("output2") or payload.get("output") or []
    if isinstance(raw_rows, dict):
        raw_rows = [raw_rows]
    if not isinstance(raw_rows, list):
        return []

    source_zone_name = str(source_timezone or "America/New_York").strip()
    if source_zone_name.upper() == "AUTO":
        now_value = float(now_ts if now_ts is not None else time.time())
        latest_naive = None
        for raw in raw_rows:
            if not isinstance(raw, dict):
                continue
            date_key = "".join(
                ch for ch in str(_kis_market_regime_pick(
                    raw, ("xymd", "stck_bsop_date", "data_date", "date", "trade_date"), ""
                )) if ch.isdigit()
            )[:8]
            time_key = "".join(
                ch for ch in str(_kis_market_regime_pick(
                    raw, ("xhms", "stck_cntg_hour", "data_time", "time", "trade_time"), ""
                )) if ch.isdigit()
            )
            if len(date_key) != 8 or len(time_key) < 4:
                continue
            time_key = time_key[:6] if len(time_key) >= 6 else time_key[:4] + "00"
            try:
                candidate = datetime.strptime(date_key + time_key, "%Y%m%d%H%M%S")
            except ValueError:
                continue
            if latest_naive is None or candidate > latest_naive:
                latest_naive = candidate

        if latest_naive is None:
            return []
        zone_candidates = ("Asia/Seoul", "America/Chicago", "America/New_York")
        scored_zones = []
        for zone_name in zone_candidates:
            stamp = latest_naive.replace(tzinfo=ZoneInfo(zone_name)).timestamp()
            age = now_value - stamp
            if 0.0 <= age <= 36.0 * 3600.0:
                rank = (0, age)
            elif -300.0 <= age < 0.0:
                rank = (1, abs(age))
            else:
                rank = (2, abs(age))
            scored_zones.append((rank, zone_name))
        source_zone_name = min(scored_zones, key=lambda item: item[0])[1]

    source_zone = ZoneInfo(source_zone_name)
    timezone_ny = ZoneInfo("America/New_York")
    rows = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        date_key = "".join(
            ch for ch in str(_kis_market_regime_pick(
                raw, ("xymd", "stck_bsop_date", "data_date", "date", "trade_date"), ""
            )) if ch.isdigit()
        )[:8]
        time_key = "".join(
            ch for ch in str(_kis_market_regime_pick(
                raw, ("xhms", "stck_cntg_hour", "data_time", "time", "trade_time"), ""
            )) if ch.isdigit()
        )
        if len(date_key) != 8 or len(time_key) < 4:
            continue
        time_key = (time_key[:6] if len(time_key) >= 6 else time_key[:4] + "00")
        try:
            local_bar_time = datetime.strptime(
                date_key + time_key, "%Y%m%d%H%M%S"
            ).replace(tzinfo=source_zone).astimezone(timezone_ny)
            timestamp = local_bar_time.timestamp()
        except (TypeError, ValueError, OverflowError):
            continue

        if is_index:
            close_keys = ("ovrs_nmix_prpr", "last", "close", "stck_prpr")
            open_keys = ("ovrs_prod_oprc", "optn_oprc", "open", "stck_oprc")
            high_keys = ("ovrs_prod_hgpr", "optn_hgpr", "high", "stck_hgpr")
            low_keys = ("ovrs_prod_lwpr", "optn_lwpr", "low", "stck_lwpr")
            volume_keys = ("cntg_vol", "acml_vol", "volume")
        else:
            close_keys = ("last", "last_price", "close", "stck_prpr", "clos")
            open_keys = ("open", "open_price", "stck_oprc", "oprc")
            high_keys = ("high", "high_price", "stck_hgpr", "hgpr")
            low_keys = ("low", "low_price", "stck_lwpr", "lwpr")
            volume_keys = ("evol", "last_qntt", "vol", "cntg_vol", "volume", "tvol", "acml_vol")

        close = _kis_market_regime_float(raw, close_keys)
        if close is None or close <= 0:
            continue
        open_price = _kis_market_regime_float(raw, open_keys, close)
        high = _kis_market_regime_float(raw, high_keys, max(close, open_price or close))
        low = _kis_market_regime_float(raw, low_keys, min(close, open_price or close))
        volume = _kis_market_regime_float(raw, volume_keys, 0.0) or 0.0
        rows.append({
            "timestamp": timestamp,
            "open": open_price if open_price is not None else close,
            "high": max(close, high if high is not None else close),
            "low": min(close, low if low is not None else close),
            "close": close,
            "volume": max(0.0, volume),
            "_source_timezone": source_zone_name,
        })
    rows.sort(key=lambda row: row["timestamp"])
    deduplicated = {row["timestamp"]: row for row in rows}
    return [deduplicated[key] for key in sorted(deduplicated)]


def _kis_market_regime_api_get(path, tr_id, params, timeout=7):
    """Call KIS and retain actionable diagnostics for non-JSON gateway responses."""
    base_url = str(CONFIG.get("URL_BASE") or "").strip()
    path_text = str(path or "").strip()
    is_mock = "openapivts" in base_url.lower()

    # KIS's public API availability matrix does not list overseas minute-chart
    # endpoints as VTS-supported. Fail clearly instead of parsing the VTS error page.
    if is_mock and path_text.endswith("/inquire-time-futurechartprice"):
        raise RuntimeError(
            "KIS VTS는 해외선물 분봉조회 미지원으로 확인되어 NQ/CL 5분봉을 받을 수 없습니다. "
            "실전 URL/계좌에서는 재시도하고, VTS에서는 2차 시세 공급자를 사용합니다."
        )
    if is_mock and path_text.endswith("/inquire-time-itemchartprice"):
        raise RuntimeError(
            "KIS VTS는 해외주식 분봉조회 미지원으로 확인되어 SOXX/IEF/VIXY 5분봉을 받을 수 없습니다. "
            "실전 URL/계좌에서는 재시도하고, VTS에서는 2차 시세 공급자를 사용합니다."
        )

    headers = build_headers(tr_id)
    if not headers:
        raise RuntimeError("KIS 인증 헤더를 만들 수 없습니다(토큰/APP KEY 확인)")
    url = f"{base_url}{path_text}"
    response = kis_request(
        "GET", url, headers=headers, params=params, timeout=timeout
    )
    if response is None:
        raise RuntimeError(f"KIS {tr_id} 응답 객체가 비어 있습니다.")

    raw_text = str(getattr(response, "text", "") or "")
    try:
        payload = response.json()
    except Exception as parse_exc:
        # Some gateways return a Python-dict representation rather than JSON.
        # literal_eval is restricted to Python literals and is not eval().
        try:
            payload = ast.literal_eval(raw_text)
        except Exception:
            response_headers = getattr(response, "headers", {}) or {}
            content_type = (
                response_headers.get("Content-Type")
                or response_headers.get("content-type")
                or "-"
            )
            body_preview = re.sub(r"\s+", " ", raw_text).strip()[:240]
            status_code = getattr(response, "status_code", "?")
            raise RuntimeError(
                f"KIS HTTP {status_code} {tr_id} 응답 JSON 파싱 실패 "
                f"| Content-Type={content_type} | body={body_preview or '<empty>'}"
            ) from parse_exc

    if not isinstance(payload, dict):
        raise RuntimeError(
            f"KIS {tr_id} 응답 형식 오류: root={type(payload).__name__}"
        )
    if str(payload.get("rt_cd") or "").strip() != "0":
        status_code = getattr(response, "status_code", "?")
        raise RuntimeError(
            f"KIS HTTP {status_code} {tr_id} "
            f"{payload.get('msg_cd') or '-'}: "
            f"{str(payload.get('msg1') or '응답 오류')[:180]}"
        )
    return payload


def _usa_market_regime_history_default():
    return {
        "version": 1,
        "trade_date": "",
        "bars": {},
        "last_save_ts": 0.0,
    }


def _usa_market_regime_history_load():
    global USA_MARKET_REGIME_HISTORY
    with USA_MARKET_REGIME_HISTORY_LOCK:
        if isinstance(USA_MARKET_REGIME_HISTORY, dict):
            return USA_MARKET_REGIME_HISTORY
        state = _usa_market_regime_history_default()
        try:
            if os.path.exists(USA_MARKET_REGIME_HISTORY_PATH):
                loaded = read_json_state_file(USA_MARKET_REGIME_HISTORY_PATH)
                if not isinstance(loaded, dict):
                    raise ValueError("USA market history root is not an object")
                state.update(loaded)
                if not isinstance(state.get("bars"), dict):
                    raise ValueError("USA market history bars is not an object")
                state["bars"] = {
                    str(symbol).upper(): rows[-240:]
                    for symbol, rows in state["bars"].items()
                    if isinstance(rows, list)
                }
        except FileNotFoundError:
            pass
        except Exception as exc:
            state = _usa_market_regime_history_default()
            log_event_keepalive(
                "USA_MARKET_HISTORY_LOAD_ERROR",
                f"⚠️ [USA TREND HISTORY] 저장 이력 복원 실패 — 오늘 데이터부터 재수집 "
                f"| {type(exc).__name__}: {str(exc)[:180]}",
                interval_sec=300,
            )
        USA_MARKET_REGIME_HISTORY = state
        return USA_MARKET_REGIME_HISTORY

def _usa_market_regime_history_save(force=False):
    state = _usa_market_regime_history_load()
    now_ts = time.time()
    with USA_MARKET_REGIME_HISTORY_LOCK:
        last_save = _safe_float(state.get("last_save_ts"), 0.0)
        if not force and now_ts - last_save < 15.0:
            return True
        try:
            state["last_save_ts"] = now_ts
            write_json_state_file_atomic(
                USA_MARKET_REGIME_HISTORY_PATH,
                state,
                ensure_ascii=False,
                indent=None,
                separators=(",", ":"),
                fsync=True,
            )
            return True
        except Exception as exc:
            log_event_keepalive(
                "USA_MARKET_HISTORY_SAVE_ERROR",
                f"⚠️ [USA TREND HISTORY] 완료봉 저장 실패 "
                f"| {type(exc).__name__}: {str(exc)[:180]}",
                interval_sec=120,
            )
            return False

def _usa_market_regime_history_merge(symbol, incoming_bars, now_ts):
    trade_date = usa_market_cycle_key(now_ts)
    if not trade_date:
        return []
    state = _usa_market_regime_history_load()
    symbol = str(symbol or "").upper().strip()
    if not symbol:
        return []
    with USA_MARKET_REGIME_HISTORY_LOCK:
        if str(state.get("trade_date") or "") != trade_date:
            state["trade_date"] = trade_date
            state["bars"] = {}
        existing = state.get("bars", {}).get(symbol, [])
        merged = merge_usa_market_session_bars(
            existing, incoming_bars, now_ts=now_ts, max_bars=240
        )
        state.setdefault("bars", {})[symbol] = merged
        state["updated_at"] = float(now_ts)
        return [dict(row) for row in merged]


def _fetch_kis_usa_instrument_snapshot(symbol, exchanges, now_ts, stock_path):
    """Fetch one KIS instrument and build trend from persisted same-cycle bars."""
    session = usa_session_from_kst(
        datetime.fromtimestamp(float(now_ts), timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    best_snapshot = None
    best_bar_count = -1
    exchange_errors = []
    for exchange in exchanges:
        try:
            payload = _kis_market_regime_api_get(
                stock_path,
                "HHDFS76950200",
                {
                    "AUTH": "", "EXCD": exchange, "SYMB": symbol,
                    "NMIN": "5", "PINC": "1", "NEXT": "", "NREC": "120",
                    "FILL": "", "KEYB": "",
                },
            )
            bars = _kis_market_regime_parse_bars(payload, is_index=False)
            if not bars:
                raise ValueError("KIS completed 5m bars empty")
            trend_history = _usa_market_regime_history_merge(
                symbol, bars, now_ts
            )
            snapshot = build_usa_intraday_snapshot_from_bars(
                bars,
                now_ts=now_ts,
                bar_interval_minutes=5,
                source="KIS OpenAPI",
                trend_history_bars=trend_history,
            )
            snapshot.update({
                "symbol": str(symbol).upper(),
                "source_symbol": str(symbol).upper(),
                "source_exchange": exchange,
                "trend_history_source": "KIS DAYMARKET+PREMARKET+REGULAR",
            })
            trend = snapshot.get("trend") if isinstance(snapshot.get("trend"), dict) else {}
            bar_count = int(trend.get("five_minute_bars") or 0)
            if bar_count > best_bar_count:
                best_snapshot = snapshot
                best_bar_count = bar_count
            # BAA is the DAYMARKET source. Once it supplies candles, do not
            # replace that live feed with a closed NAS/AMS route.
            if bool(trend.get("ready")) or (session == "DAY" and trend_history):
                break
        except Exception as exc:
            exchange_errors.append(
                f"{exchange}: {type(exc).__name__}: {str(exc)[:140]}"
            )
    return best_snapshot, exchange_errors


def _fetch_kis_usa_macro_etf_snapshots(now_ts=None):
    """Fetch IEF and VIXY directly from KIS, joining same-cycle session history."""
    now_ts = float(now_ts if now_ts is not None else time.time())
    session = usa_session_from_kst(
        datetime.fromtimestamp(now_ts, timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    stock_path = "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    result = {"macro": {}, "errors": {}, "source": "KIS OpenAPI"}
    etf_proxy_specs = (
        # IEF is NASDAQ-listed: use BAQ for the US daytime session.
        ("US10Y", "IEF", "BAQ", ("NAS",)),
        # VIXY is routed through the AMEX/AMS family: use BAA for daytime.
        ("VIX", "VIXY", "BAA", ("AMS", "NAS")),
    )
    for macro_key, symbol, daytime_exchange, standard_exchanges in etf_proxy_specs:
        exchanges = (
            (daytime_exchange,) + tuple(standard_exchanges)
            if session == "DAY" else tuple(standard_exchanges)
        )
        best_snapshot, exchange_errors = _fetch_kis_usa_instrument_snapshot(
            symbol, exchanges, now_ts, stock_path
        )
        if best_snapshot is not None:
            best_snapshot.update({
                "symbol": symbol, "source_symbol": symbol,
                "proxy_symbol": symbol, "proxy_for": macro_key,
            })
            result["macro"][macro_key] = best_snapshot
            trend = best_snapshot.get("trend") if isinstance(best_snapshot.get("trend"), dict) else {}
            if not bool(trend.get("ready")):
                result["errors"][f"ETF:{symbol}"] = (
                    f"KIS {symbol} 5분 추세봉 부족"
                    f"({trend.get('five_minute_bars', 0)}/{trend.get('required_bars', 49)})"
                    + (f" | {'; '.join(exchange_errors)}" if exchange_errors else "")
                )
        else:
            result["errors"][f"ETF:{symbol}"] = (
                "KIS ETF 분봉 조회 실패"
                + (f" | {'; '.join(exchange_errors)}" if exchange_errors else "")
            )
    return result



def _fetch_kis_usa_simple_snapshot(now_ts=None):
    """Fetch every KIS-supported USA Decision Engine input before external fallbacks."""
    now_ts = float(now_ts if now_ts is not None else time.time())
    session = usa_session_from_kst(
        datetime.fromtimestamp(now_ts, timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    stock_path = "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"
    exchanges = ("BAQ", "NAS") if session == "DAY" else ("NAS",)
    result = {
        "NQ": None, "OIL": None, "SOXX": None,
        "IEF": None, "VIXY": None,
        "errors": {}, "source": "KIS OpenAPI",
    }

    # KIS overseas-futures API: NQ and WTI (CL), using the current active
    # contract from ffcode.mst rather than a hard-coded expiry month.
    try:
        from kis_usa_futures import fetch_kis_usa_futures_snapshots
        futures = fetch_kis_usa_futures_snapshots(
            now_ts=now_ts,
            api_get=_kis_market_regime_api_get,
            parse_bars=_kis_market_regime_parse_bars,
            history_merge=_usa_market_regime_history_merge,
            snapshot_builder=build_usa_intraday_snapshot_from_bars,
        )
        for key in ("NQ", "OIL"):
            if isinstance(futures.get(key), dict):
                result[key] = futures[key]
        if isinstance(futures.get("errors"), dict):
            result["errors"].update(futures["errors"])
    except Exception as exc:
        result["errors"]["KIS_FUTURES"] = (
            f"{type(exc).__name__}: {str(exc)[:180]}"
        )

    # KIS overseas-stock endpoint: SOXX plus IEF/VIXY ETF proxies.
    try:
        snapshot, errors = _fetch_kis_usa_instrument_snapshot(
            "SOXX", exchanges, now_ts, stock_path
        )
        if snapshot is not None:
            snapshot.update({"symbol": "SOXX", "source_symbol": "SOXX"})
            result["SOXX"] = snapshot
        elif errors:
            result["errors"]["SOXX"] = "; ".join(errors)
    except Exception as exc:
        result["errors"]["SOXX"] = f"{type(exc).__name__}: {str(exc)[:160]}"

    try:
        macro = _fetch_kis_usa_macro_etf_snapshots(now_ts=now_ts)
        rows = macro.get("macro") if isinstance(macro, dict) else {}
        errors = macro.get("errors") if isinstance(macro, dict) else {}
        for key, target in (("US10Y", "IEF"), ("VIX", "VIXY")):
            item = rows.get(key) if isinstance(rows, dict) else None
            if isinstance(item, dict):
                result[target] = item
            elif isinstance(errors, dict) and errors.get(f"ETF:{target}"):
                result["errors"][target] = errors[f"ETF:{target}"]
    except Exception as exc:
        result["errors"]["KIS_MACRO_ETFS"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return result


def _fetch_kis_kor_decision_snapshot(now_ts=None):
    """Fetch completed KOSPI200 futures, Samsung, and SK hynix KIS trend snapshots."""
    now_ts = float(now_ts if now_ts is not None else time.time())
    now_kst = datetime.fromtimestamp(
        now_ts, timezone.utc
    ).astimezone(ZoneInfo("Asia/Seoul"))
    from market_regime_strategy import analyze_trend

    result = {
        "futures": None,
        "stocks": {"SAMSUNG": None, "SK_HYNIX": None},
        "errors": {},
        "fetched_at": now_ts,
    }
    with KOR_DECISION_FETCH_LOCK:
        # KOSPI200 front-quarter futures: KIS completed 1-minute chart candles.
        try:
            codes = kospi200_front_fut_codes(now_kst)
            market_div = "F"
            query_date = now_kst.date()
            query_hour = now_kst.strftime("%H%M%S")
            clock = now_kst.time().replace(tzinfo=None)
            if dtime(18, 0) <= clock or clock < dtime(6, 0):
                market_div = "CM"
                if clock < dtime(6, 0):
                    query_date = _previous_k200_night_session_date(now_kst.date() + timedelta(days=1))
                    query_hour = f"{now_kst.hour + 24:02d}{now_kst.minute:02d}00"
            elif clock < dtime(8, 45):
                market_div = "CM"
                query_date = _previous_k200_night_session_date(now_kst.date())
                query_hour = "300000"
            if query_date is None:
                raise RuntimeError("KOSPI200 선물 차트 기준일을 찾지 못함")

            base = CONFIG.get("URL_BASE")
            url = f"{base}/uapi/domestic-futureoption/v1/quotations/inquire-time-fuopchartprice"
            headers = build_headers("FHKIF03020200")
            if not headers:
                raise RuntimeError("KIS 국내선물 인증 헤더 없음")
            chart_rows = []
            selected_code = ""
            for code in codes:
                params = {
                    "FID_COND_MRKT_DIV_CODE": market_div,
                    "FID_INPUT_ISCD": str(code),
                    "FID_HOUR_CLS_CODE": "60",
                    "FID_PW_DATA_INCU_YN": "Y",
                    "FID_FAKE_TICK_INCU_YN": "N",
                    "FID_INPUT_DATE_1": query_date.strftime("%Y%m%d"),
                    "FID_INPUT_HOUR_1": query_hour,
                }
                payload = kis_request(
                    "GET", url, headers=headers, params=params, timeout=7
                ).json()
                if str(payload.get("rt_cd") or "") != "0":
                    continue
                rows = payload.get("output2") or payload.get("output1") or []
                valid = []
                for row in rows if isinstance(rows, list) else []:
                    if not isinstance(row, dict):
                        continue
                    price = _safe_float(row.get("futs_prpr") or row.get("prpr"))
                    date_text = str(
                        row.get("stck_bsop_date") or row.get("bsop_date")
                        or query_date.strftime("%Y%m%d")
                    )
                    time_text = str(
                        row.get("stck_cntg_hour") or row.get("cntg_hour")
                        or row.get("futs_cntg_hour") or ""
                    )
                    date_digits = "".join(ch for ch in date_text if ch.isdigit())[:8]
                    time_digits = "".join(ch for ch in time_text if ch.isdigit())[:6]
                    if price <= 0 or len(date_digits) != 8 or not time_digits:
                        continue
                    time_digits = time_digits[:6].ljust(6, "0")
                    try:
                        bar_dt = datetime.strptime(
                            date_digits + time_digits, "%Y%m%d%H%M%S"
                        ).replace(tzinfo=ZoneInfo("Asia/Seoul"))
                    except Exception:
                        continue
                    bar_ts = bar_dt.timestamp()
                    # Never score the still-forming minute.
                    if bar_ts >= now_ts - 60.0:
                        continue
                    valid.append((bar_ts, price))
                valid.sort(key=lambda item: item[0])
                if len(valid) >= 55:
                    chart_rows = valid
                    selected_code = str(code)
                    break
                if len(valid) > len(chart_rows):
                    chart_rows = valid
                    selected_code = str(code)

            if len(chart_rows) >= 55:
                closes = [item[1] for item in chart_rows[-240:]]
                trend = analyze_trend(closes)
                latest_ts, latest_price = chart_rows[-1]
                result["futures"] = {
                    "last": latest_price,
                    "timestamp": latest_ts,
                    "age_sec": max(0.0, now_ts - latest_ts),
                    "trend": trend,
                    "trend_score": trend.get("trend_score"),
                    "source": "KIS OpenAPI",
                    "source_frequency": "1m",
                    "symbol": selected_code,
                    "session": market_div,
                    "bars": len(closes),
                }
            else:
                result["errors"]["K200F"] = (
                    f"KIS 완료 1분봉 부족({len(chart_rows)}/55)"
                )
        except Exception as exc:
            result["errors"]["K200F"] = f"{type(exc).__name__}: {str(exc)[:180]}"

        # Samsung and SK hynix use the same KIS domestic minute feed as the KOR ETF path.
        for key, ticker in (("SAMSUNG", "005930"), ("SK_HYNIX", "000660")):
            try:
                frame = fetch_market_dataframe(ticker, mode="KOR")
                if frame is None or getattr(frame, "empty", True):
                    raise RuntimeError("KIS 국내 분봉 응답 없음")
                completed = drop_forming_bar(frame.copy(), mode="KOR")
                if completed is None or getattr(completed, "empty", True):
                    raise RuntimeError("완료봉 없음")
                close_col = next(
                    (name for name in ("stck_prpr", "close") if name in completed.columns),
                    None,
                )
                if close_col is None:
                    raise RuntimeError("종가 컬럼 없음")
                close_values = pd.to_numeric(
                    completed[close_col], errors="coerce"
                ).dropna()
                if len(close_values) < 55:
                    raise RuntimeError(f"KIS 완료 1분봉 부족({len(close_values)}/55)")
                last_row = completed.iloc[-1]
                date_text = str(last_row.get("stck_bsop_date") or "")
                time_text = str(last_row.get("stck_cntg_hour") or "")
                date_digits = "".join(ch for ch in date_text if ch.isdigit())[:8]
                time_digits = "".join(ch for ch in time_text if ch.isdigit())[:6]
                if len(date_digits) != 8 or not time_digits:
                    raise RuntimeError("KIS 완료봉 시각 정보 없음")
                time_digits = time_digits[:6].ljust(6, "0")
                latest_dt = datetime.strptime(
                    date_digits + time_digits, "%Y%m%d%H%M%S"
                ).replace(tzinfo=ZoneInfo("Asia/Seoul"))
                latest_ts = latest_dt.timestamp()
                trend = analyze_trend(close_values.tolist()[-240:])
                result["stocks"][key] = {
                    "last": float(close_values.iloc[-1]),
                    "timestamp": latest_ts,
                    "age_sec": max(0.0, now_ts - latest_ts),
                    "trend": trend,
                    "trend_score": trend.get("trend_score"),
                    "source": "KIS OpenAPI",
                    "source_frequency": "1m",
                    "symbol": ticker,
                    "bars": int(len(close_values)),
                }
            except Exception as exc:
                result["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return result



def _market_regime_provider_keys():
    """Read provider credentials from server CONFIG (config.json), then environment."""
    file_config = CONFIG if isinstance(CONFIG, dict) else {}
    live_config = LIVE_CONFIG if isinstance(LIVE_CONFIG, dict) else {}

    def _credential(name, *aliases):
        for candidate in (name, *aliases):
            value = os.environ.get(candidate)
            if value is None or not str(value).strip():
                value = file_config.get(candidate)
            if value is None or not str(value).strip():
                value = live_config.get(candidate)
            if value is not None and str(value).strip():
                return str(value).strip()
        return ""

    return {
        "databento_api_key": _credential("DATABENTO_API_KEY"),
        "databento_dataset": _credential("DATABENTO_DATASET") or "EQUS.MINI",
        "alpaca_api_key": _credential("ALPACA_API_KEY"),
        "alpaca_api_secret": _credential("ALPACA_API_SECRET", "ALPACA_SECRET_KEY"),
        "alpaca_data_feed": _credential("ALPACA_DATA_FEED") or "iex",
        "twelve_data_api_key": _credential("TWELVE_DATA_API_KEY", "TWELVEDATA_API_KEY"),
    }


def _market_regime_fetch_kor_bluechips(force=False, range_period="1d"):
    """Fetch cached KIS KOSPI200 futures, Samsung and SK hynix snapshots."""
    return _market_data_cached_snapshot(
        "KOR",
        "snapshot",
        "fetched_at",
        45.0,
        lambda now_ts: _fetch_kis_kor_decision_snapshot(now_ts=now_ts),
        force=force,
    )


def _market_regime_fetch_kor_us_context(force=False):
    """Fetch the compact U.S. context used by the KOR Decision Engine."""
    def _fetch(now_ts):
        from market_regime_strategy import fetch_simple_us_market_snapshot
        return fetch_simple_us_market_snapshot(
            now_ts=now_ts,
            provider_keys=_market_regime_provider_keys(),
            kis_snapshot_fetcher=_fetch_kis_usa_simple_snapshot,
        )

    return _market_data_cached_snapshot(
        "KOR",
        "us_market_snapshot",
        "us_market_fetched_at",
        55.0,
        _fetch,
        force=force,
    )


def _market_regime_fetch_usa_snapshot(force=False, allow_fetch=True, range_period="5d"):
    """Fetch the USA Decision Engine market snapshot."""
    def _fetch(now_ts):
        from market_regime_strategy import fetch_simple_us_market_snapshot
        return fetch_simple_us_market_snapshot(
            now_ts=now_ts,
            provider_keys=_market_regime_provider_keys(),
            kis_snapshot_fetcher=_fetch_kis_usa_simple_snapshot,
        )

    return _market_data_cached_snapshot(
        "USA",
        "snapshot",
        "fetched_at",
        45.0,
        _fetch,
        force=force,
        allow_fetch=allow_fetch,
    )


def _fetch_kis_usa_market_regime_snapshot(now_ts=None, constituents=None):
    """Fetch BAA DAY candles then join NAS/AMS PREMARKET and REGULAR history."""
    now_ts = float(now_ts if now_ts is not None else time.time())
    session = usa_session_from_kst(
        datetime.fromtimestamp(now_ts, timezone.utc).astimezone(
            ZoneInfo("Asia/Seoul")
        )
    )
    constituents = (
        dict(constituents) if isinstance(constituents, dict)
        else dict(MARKET_REGIME_SOXX_CONSTITUENTS)
    )
    result = {
        "components": {}, "reference": {}, "macro": {}, "errors": {},
        "source": "KIS OpenAPI",
    }
    stock_path = "/uapi/overseas-price/v1/quotations/inquire-time-itemchartprice"

    # DAYMARKET uses KIS BAA; PREMARKET/REGULAR use each instrument's
    # native NAS/AMS/NYSE route. Both are merged by the same KST trade cycle.
    nyse_tickers = {"ASX", "STM", "TSM", "UMC"}
    for ticker in constituents:
        ticker = str(ticker).upper().strip()
        standard_exchange = (
            "NYS" if ticker in nyse_tickers
            else "AMS" if _usa_exchange_for_ticker(ticker) == "AMEX"
            else "NAS"
        )
        exchanges = (
            ("BAA", standard_exchange)
            if session == "DAY" else (standard_exchange,)
        )
        snapshot, exchange_errors = _fetch_kis_usa_instrument_snapshot(
            ticker, exchanges, now_ts, stock_path
        )
        if snapshot is not None:
            result["components"][ticker] = snapshot
        else:
            result["errors"][f"STOCK:{ticker}"] = (
                f"KIS 수집 실패 | {'; '.join(exchange_errors) or '분봉 없음'}"
            )

    # SOXX is the 50% direct ETF trend anchor.
    soxx_exchanges = ("BAA", "NAS") if session == "DAY" else ("NAS",)
    soxx_snapshot, soxx_errors = _fetch_kis_usa_instrument_snapshot(
        "SOXX", soxx_exchanges, now_ts, stock_path
    )
    if soxx_snapshot is not None:
        result["reference"]["SOXX"] = soxx_snapshot
    else:
        result["errors"]["STOCK:SOXX"] = (
            f"KIS 수집 실패 | {'; '.join(soxx_errors) or '분봉 없음'}"
        )

    # IEF and VIXY remain KIS-only macro proxies.
    etf_data = _fetch_kis_usa_macro_etf_snapshots(now_ts=now_ts)
    result["macro"].update(etf_data.get("macro") or {})
    result["errors"].update(etf_data.get("errors") or {})

    # KIS's overseas-index minute endpoint has not returned enough completed
    # history for the required 49-bar model. Only the SOX index stays external.
    result["errors"]["INDEX:SOX"] = (
        "KIS 지수 분봉 이력 부족 — SOX 지수는 외부 지수 공급자 사용"
    )

    # NQ/WTI remain on the existing external-data provider path.
    result["fetched_at"] = now_ts
    _usa_market_regime_history_save(force=True)
    return result


def fetch_market_dataframe(ticker, mode="KOR"):
    """Fetch KOR-only KIS minute bars used by the Decision Engine blue-chip inputs."""
    market = str(mode or "").upper().strip()
    if market != "KOR":
        return pd.DataFrame()

    symbol = str(ticker or "").strip()
    if not symbol:
        return pd.DataFrame()

    try:
        headers = build_headers("FHKST03010230")
        if not headers:
            return pd.DataFrame()

        now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
        params = {
            "FID_COND_MRKT_DIV_CODE": "J",
            "FID_INPUT_ISCD": symbol,
            "FID_INPUT_DATE_1": now_kst.strftime("%Y%m%d"),
            "FID_INPUT_HOUR_1": now_kst.strftime("%H%M%S"),
            "FID_PW_DATA_INCU_YN": "Y",
            "FID_FAKE_TICK_INCU_YN": "N",
        }
        url = (
            f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/quotations/"
            "inquire-time-dailychartprice"
        )
        response = kis_request(
            "GET", url, headers=headers, params=params, timeout=6
        ).json()
        if str(response.get("rt_cd") or "") != "0":
            raise RuntimeError(
                f"KIS {symbol} minute query failed: "
                f"{response.get('msg_cd')} {response.get('msg1')}"
            )

        rows = response.get("output2") or []
        frame = pd.DataFrame(rows)
        if frame.empty:
            return pd.DataFrame()
        for column in (
            "stck_prpr", "stck_oprc", "stck_hgpr", "stck_lwpr", "cntg_vol"
        ):
            if column in frame.columns:
                frame[column] = pd.to_numeric(frame[column], errors="coerce")
        return frame.iloc[::-1].reset_index(drop=True)
    except Exception as exc:
        log_event_keepalive(
            f"KOR_DECISION_MINUTE_DATA_{symbol}",
            f"⚠️ [KOR DECISION ENGINE] {symbol} KIS 완료 분봉 조회 실패 "
            f"| {type(exc).__name__}: {exc}",
            interval_sec=120,
        )
        return pd.DataFrame()


def install_market_data_runtime(namespace):
    """Install market-data collectors and shared state into server.py."""
    runtime = namespace.setdefault("MARKET_DATA_RUNTIME", _market_data_runtime_default())
    if not isinstance(runtime, dict):
        raise TypeError("MARKET_DATA_RUNTIME must be a dictionary")
    for mode, mode_state in _market_data_runtime_default().items():
        current = runtime.setdefault(mode, {})
        if not isinstance(current, dict):
            raise TypeError(f"MARKET_DATA_RUNTIME[{mode!r}] must be a dictionary")
        for key, value in mode_state.items():
            current.setdefault(key, value)

    locks = namespace.setdefault(
        "MARKET_DATA_FETCH_LOCKS",
        {"KOR": threading.Lock(), "USA": threading.Lock()},
    )
    if not isinstance(locks, dict):
        raise TypeError("MARKET_DATA_FETCH_LOCKS must be a dictionary")
    locks.setdefault("KOR", threading.Lock())
    locks.setdefault("USA", threading.Lock())
    namespace.setdefault("KOR_DECISION_FETCH_LOCK", threading.Lock())

    names = (
        "_market_data_cached_snapshot",
        "_kis_market_regime_pick",
        "_kis_market_regime_float",
        "_kis_market_regime_parse_bars",
        "_kis_market_regime_api_get",
        "_usa_market_regime_history_default",
        "_usa_market_regime_history_load",
        "_usa_market_regime_history_save",
        "_usa_market_regime_history_merge",
        "_fetch_kis_kor_decision_snapshot",
        "_fetch_kis_usa_instrument_snapshot",
        "_fetch_kis_usa_macro_etf_snapshots",
        "_fetch_kis_usa_simple_snapshot",
        "_fetch_kis_usa_market_regime_snapshot",
        "_market_regime_provider_keys",
        "_market_regime_fetch_kor_bluechips",
        "_market_regime_fetch_kor_us_context",
        "_market_regime_fetch_usa_snapshot",
        "fetch_market_dataframe",
    )
    return {
        name: bind_server_function(globals()[name], namespace)
        for name in names
    }
