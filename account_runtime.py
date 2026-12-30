"""KIS account-balance and live-holdings access for KOR/USA."""
from __future__ import annotations

from server_runtime_binding import bind_server_function


def _account_usa_parse_present_balance_payload(payload):
    """Parse KIS overseas present-balance output1/output2 into a USD account snapshot.

    KIS inquire-balance output2 is not a USD cash/equity summary. The official
    inquire-present-balance API supplies positions in output1 and foreign-currency
    cash in output2/output3 (frcr_dncl_amt_2).
    """
    import math

    if not isinstance(payload, dict) or str(payload.get("rt_cd") or "") != "0":
        return {"ok": False, "reason": "KIS_RESPONSE_NOT_SUCCESS"}

    if "output1" not in payload or not (
        "output2" in payload or "output3" in payload
    ):
        return {"ok": False, "reason": "PRESENT_BALANCE_OUTPUT_MISSING"}

    def rows(value):
        if isinstance(value, dict):
            return [value] if value else []
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        return []

    def first_value(row, keys):
        for key in keys:
            value = row.get(key)
            if value not in (None, ""):
                return value
        return None

    def number(value):
        try:
            result = float(str(value).replace(",", "").strip())
            return result if math.isfinite(result) else 0.0
        except (TypeError, ValueError, OverflowError):
            return 0.0

    holding_rows = rows(payload.get("output1"))
    holdings = {}
    invalid_holding_rows = 0
    for item in holding_rows:
        qty_value = first_value(
            item, ("cblc_qty13", "ovrs_cblc_qty", "hldg_qty", "cblc_qty")
        )
        qty = number(qty_value)
        if qty <= 0.0:
            continue

        # Keep broker-reported balance quantity separate from orderable quantity.
        # A difference may reflect reserved/unsettled shares; it is not by itself
        # proof of a specific open sell order.
        orderable_value = first_value(
            item, ("ord_psbl_qty1", "ord_psbl_qty", "ovrs_ord_psbl_qty")
        )
        orderable_qty = (
            None if orderable_value is None
            else max(0.0, number(orderable_value))
        )
        restricted_qty = (
            None if orderable_qty is None
            else max(0.0, qty - orderable_qty)
        )

        ticker_value = first_value(
            item, ("pdno", "ovrs_pdno", "std_pdno", "ticker")
        )
        ticker = str(ticker_value or "").strip().upper()
        if not ticker:
            invalid_holding_rows += 1
            continue

        avg_price = number(first_value(
            item, ("avg_unpr3", "pchs_avg_pric", "pprc", "avg_price")
        ))
        current_price = number(first_value(
            item, ("ovrs_now_pric1", "now_pric2", "current_price")
        ))
        exchange = str(first_value(
            item, ("ovrs_excg_cd", "item_lnkg_excg_cd", "tr_mket_cd")
        ) or "").strip().upper()

        holdings[ticker] = {
            "ticker": ticker,
            "exchange": exchange,
            "qty": qty,
            "orderable_qty": orderable_qty,
            "restricted_qty": restricted_qty,
            "avg_price": avg_price,
            "current_price": current_price,
        }

    if invalid_holding_rows:
        return {
            "ok": False,
            "reason": "PRESENT_BALANCE_HOLDING_ROW_WITHOUT_TICKER",
            "invalid_holding_rows": invalid_holding_rows,
        }

    summary_rows = rows(payload.get("output2")) + rows(payload.get("output3"))
    usd_rows = []
    for row in summary_rows:
        currency = str(
            first_value(row, ("crcy_cd", "buy_crcy_cd", "crcy_cd_name")) or ""
        ).strip().upper()
        if not currency or currency in ("USD", "840", "US$", "US DOLLAR", "미국달러"):
            usd_rows.append(row)

    cash_fields = (
        "frcr_dncl_amt_2",
        "frcr_use_psbl_amt",
        "frcr_drwg_psbl_amt_1",
        "nxdy_frcr_drwg_psbl_amt",
    )
    cash = None
    cash_source = ""
    for field in cash_fields:
        for row in usd_rows:
            if field in row and row[field] not in (None, ""):
                cash = number(row[field])
                cash_source = field
                break
        if cash is not None:
            break

    if cash is None:
        fields = sorted({
            str(key)
            for row in summary_rows
            for key in row.keys()
        })
        return {
            "ok": False,
            "reason": "USD_CASH_FIELD_MISSING",
            "summary_fields": fields,
            "holding_rows": len(holding_rows),
        }

    market_value = 0.0
    for item in holdings.values():
        valuation_price = item["current_price"] or item["avg_price"]
        market_value += item["qty"] * valuation_price

    return {
        "ok": True,
        "cash": max(0.0, cash),
        "total_eval": max(0.0, cash + market_value),
        "holdings": holdings,
        "market_value": max(0.0, market_value),
        "cash_source": cash_source,
        "holding_rows": len(holding_rows),
        "summary_fields": sorted({
            str(key)
            for row in summary_rows
            for key in row.keys()
        }),
    }



def _account_usa_empty_snapshot_is_suspicious(previous_cache, total_eval, cash, holdings):
    """Reject incomplete USA snapshots that make held assets disappear without proceeds.

    A successful KIS response envelope can still contain an incomplete output1
    list. Compare missing prior holdings with the post-snapshot cash/equity before
    allowing the strategy to declare a position flat.
    """
    current_holdings = holdings if isinstance(holdings, dict) else {}
    previous = previous_cache if isinstance(previous_cache, dict) else {}
    previous_holdings = previous.get("holdings")
    previous_holdings = previous_holdings if isinstance(previous_holdings, dict) else {}

    def number(value):
        try:
            result = float(value or 0.0)
            return result if result == result and abs(result) != float("inf") else 0.0
        except (TypeError, ValueError, OverflowError):
            return 0.0

    current_total = number(total_eval)
    current_cash = number(cash)

    if not previous_holdings:
        # A complete first snapshot may legitimately contain held positions.
        # Require at least one positive held quantity before accepting a
        # large equity/cash gap as a valid position snapshot.
        has_current_position = any(
            isinstance(item, dict) and number(item.get("qty")) > 0.0
            for item in current_holdings.values()
        )
        if has_current_position:
            return False
        return current_total >= max(current_cash * 1.5, current_cash + 50.0)

    previous_total = number(previous.get("total_eval"))
    previous_cash = number(previous.get("cash"))
    previous_market_value = 0.0
    missing_market_value = 0.0
    current_ticker_keys = {str(key).upper().strip() for key in current_holdings.keys()}
    for ticker, item in previous_holdings.items():
        if not isinstance(item, dict):
            continue
        qty = number(item.get("qty"))
        price = number(item.get("current_price") or item.get("avg_price"))
        market_value = max(0.0, qty * price)
        previous_market_value += market_value
        if str(ticker).upper().strip() not in current_ticker_keys:
            missing_market_value += market_value

    previous_equity = max(previous_total, previous_cash + previous_market_value)
    if previous_equity <= 0.0:
        return False

    # If the position disappeared, a real sale should convert a meaningful
    # portion of its market value into cash. Do not accept an empty/partial
    # holdings payload that omits that value from both holdings and cash.
    missing_threshold = max(25.0, previous_equity * 0.10)
    expected_cash_floor = previous_cash + missing_market_value * 0.50
    if (
        missing_market_value >= missing_threshold
        and current_cash < expected_cash_floor
    ):
        return True

    # Also reject a completely empty payload if both total equity and cash
    # collapse by >25% versus the last complete account snapshot.
    if (
        not current_holdings
        and current_total < previous_equity * 0.75
        and current_cash < previous_equity * 0.75
    ):
        return True

    return False


def account_snapshot_is_verified(mode, max_age_sec=90.0):
    """Return True only for a recent, complete KIS account snapshot with no pending fill reconciliation."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return False
    cache = (BALANCE_CACHE or {}).get(mode) or {}
    if not isinstance(cache, dict) or cache.get("verified") is not True:
        return False
    if bool(cache.get("reconcile_required")) or bool(cache.get("provisional")):
        return False
    pending = LIVE_CONFIG.get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED") or {}
    if isinstance(pending, dict) and isinstance(pending.get(mode), dict):
        return False
    try:
        timestamp = float(cache.get("timestamp", 0.0) or 0.0)
        age_sec = time.time() - timestamp
        max_age = max(0.0, float(max_age_sec))
        total_eval = float(cache.get("total_eval", 0.0) or 0.0)
        cash = float(cache.get("cash", 0.0) or 0.0)
    except (TypeError, ValueError, OverflowError):
        return False
    if timestamp <= 0.0 or age_sec < -5.0 or age_sec > max_age:
        return False
    if total_eval < 0.0 or cash < 0.0:
        return False
    holdings = cache.get("holdings")
    if not isinstance(holdings, dict):
        return False
    has_holdings = False
    for item in holdings.values():
        if not isinstance(item, dict):
            continue
        try:
            if float(item.get("qty", 0.0) or 0.0) > 0.0:
                has_holdings = True
                break
        except (TypeError, ValueError, OverflowError):
            continue
    # Cash-only and stock-only accounts are valid. A snapshot with neither
    # available cash nor any positive holding is not a usable AUTO baseline.
    if cash <= 0.0 and not has_holdings:
        return False
    return True


def account_snapshot_apply_order_result(
    mode,
    ticker,
    side,
    filled_qty=0.0,
    avg_fill_price=0.0,
    status="",
    order_no="",
    pending_cancel_uncertain=False,
    pre_order_snapshot=None,
    requested_qty=0.0,
    order_terminal_confirmed=False,
    pending_order_requested_qty=0.0,
    already_confirmed_qty=0.0,
):
    """Apply only confirmed fills to the shared provisional account snapshot, then require KIS reconciliation."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    status = str(status or "").upper().strip()
    if mode not in ("KOR", "USA") or not ticker or side not in ("BUY", "SELL"):
        return {"updated": False, "reason": "INVALID_ORDER_IDENTITY"}

    try:
        qty = max(0.0, float(filled_qty or 0.0))
        price = max(0.0, float(avg_fill_price or 0.0))
    except (TypeError, ValueError, OverflowError):
        qty, price = 0.0, 0.0

    with BALANCE_QUERY_LOCK:
        if isinstance(pre_order_snapshot, dict):
            baseline = dict(pre_order_snapshot)
            baseline_holdings = baseline.get("holdings")
            baseline["holdings"] = {
                str(key).upper().strip(): dict(value)
                for key, value in (baseline_holdings or {}).items()
                if isinstance(value, dict)
            } if isinstance(baseline_holdings, dict) else {}
            BALANCE_CACHE[mode] = baseline
        cache = (BALANCE_CACHE or {}).get(mode)
        if not isinstance(cache, dict):
            cache = {
                "timestamp": 0.0,
                "total_eval": 0.0,
                "cash": 0.0,
                "holdings": {},
                "verified": False,
            }
            BALANCE_CACHE[mode] = cache

        holdings = cache.get("holdings")
        if not isinstance(holdings, dict):
            holdings = {}
        else:
            holdings = {
                str(key).upper().strip(): dict(value)
                for key, value in holdings.items()
                if isinstance(value, dict)
            }

        # Preserve the true pre-fill quantity before mutating the provisional
        # holdings. Production callers pass an immutable order snapshot, while
        # direct/reconciliation callers may rely on the cache's original state.
        baseline_holdings_for_reconcile = {
            str(key).upper().strip(): dict(value)
            for key, value in holdings.items()
            if isinstance(value, dict)
        }
        was_verified = (
            cache.get("verified") is True
            and not bool(cache.get("reconcile_required"))
            and not bool(cache.get("provisional"))
        )
        updated = False
        conflict = ""
        gross = qty * price

        if qty > 0.0:
            if price <= 0.0:
                conflict = "FILL_PRICE_UNVERIFIED"
            elif not was_verified:
                conflict = "PRE_ORDER_ACCOUNT_SNAPSHOT_UNVERIFIED"
            else:
                previous = dict(holdings.get(ticker) or {})
                try:
                    previous_qty = max(0.0, float(previous.get("qty", 0.0) or 0.0))
                    previous_avg = max(0.0, float(previous.get("avg_price", 0.0) or 0.0))
                except (TypeError, ValueError, OverflowError):
                    previous_qty, previous_avg = 0.0, 0.0

                if side == "BUY":
                    if previous_qty > 0.0 and previous_avg <= 0.0:
                        conflict = "EXISTING_AVERAGE_COST_UNVERIFIED"
                    else:
                        next_qty = previous_qty + qty
                        next_avg = (
                            (previous_qty * previous_avg + qty * price) / next_qty
                            if next_qty > 0.0 else 0.0
                        )
                        previous.update({
                            "ticker": ticker,
                            "qty": next_qty,
                            "avg_price": next_avg,
                            "current_price": price,
                        })
                        holdings[ticker] = previous
                        updated = True
                else:
                    if previous_qty + 1e-6 < qty:
                        conflict = "SELL_FILL_EXCEEDS_SNAPSHOT_HOLDING"
                    else:
                        remaining = max(0.0, previous_qty - qty)
                        if remaining <= 1e-6:
                            holdings.pop(ticker, None)
                        else:
                            previous.update({
                                "ticker": ticker,
                                "qty": remaining,
                            })
                            holdings[ticker] = previous
                        updated = True

                if updated:
                    try:
                        cash = max(0.0, float(cache.get("cash", 0.0) or 0.0))
                    except (TypeError, ValueError, OverflowError):
                        cash = 0.0
                    # Gross proceeds/cost are a provisional estimate; fees and settlement
                    # adjustments are replaced by the next complete KIS snapshot.
                    cash = max(0.0, cash - gross) if side == "BUY" else cash + gross
                    market_value = 0.0
                    for item in holdings.values():
                        try:
                            item_qty = max(0.0, float(item.get("qty", 0.0) or 0.0))
                            item_price = max(
                                0.0,
                                float(item.get("current_price") or item.get("avg_price") or 0.0),
                            )
                            market_value += item_qty * item_price
                        except (TypeError, ValueError, OverflowError):
                            continue
                    cache["cash"] = cash
                    cache["total_eval"] = cash + market_value
                    cache["holdings"] = holdings
                    cache["provisional"] = True

        now = time.time()
        cache["timestamp"] = 0.0
        cache["verified"] = False
        cache["reconcile_required"] = True
        cache["last_order"] = {
            "ticker": ticker,
            "side": side,
            "status": status,
            "filled_qty": qty,
            "avg_fill_price": price,
            "order_no": str(order_no or ""),
            "pending_cancel_uncertain": bool(pending_cancel_uncertain),
            "updated_at": now,
            "provisional_updated": updated,
            "conflict": conflict,
        }
        pending_map = LIVE_CONFIG.get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED")
        if not isinstance(pending_map, dict):
            pending_map = {}
        current_pending = pending_map.get(mode)
        required_since = now
        if isinstance(current_pending, dict):
            try:
                required_since = float(current_pending.get("since", now) or now)
            except (TypeError, ValueError, OverflowError):
                required_since = now
        baseline_holdings = (
            (pre_order_snapshot or {}).get("holdings")
            if isinstance(pre_order_snapshot, dict)
            else baseline_holdings_for_reconcile
        ) or {}
        try:
            pre_order_qty = max(
                0.0,
                float((baseline_holdings.get(ticker) or {}).get("qty", 0.0) or 0.0),
            )
        except (TypeError, ValueError, OverflowError):
            pre_order_qty = 0.0
        expected_qty = None
        if (
            qty > 0.0
            and was_verified
            and conflict != "SELL_FILL_EXCEEDS_SNAPSHOT_HOLDING"
        ):
            expected_qty = (
                pre_order_qty + qty
                if side == "BUY"
                else max(0.0, pre_order_qty - qty)
            )
        try:
            requested_qty_value = max(0.0, float(requested_qty or 0.0))
            pending_requested_qty_value = max(
                0.0, float(pending_order_requested_qty or 0.0)
            )
            already_confirmed_qty_value = max(
                0.0, float(already_confirmed_qty or 0.0)
            )
        except (TypeError, ValueError, OverflowError):
            requested_qty_value = 0.0
            pending_requested_qty_value = 0.0
            already_confirmed_qty_value = 0.0
        unresolved_order = bool(
            not order_terminal_confirmed
            and (
                status in ("PENDING", "SUBMISSION_UNKNOWN", "PENDING_CANCEL_UNCERTAIN")
                or (status == "PARTIAL" and qty > 0.0)
            )
        )
        pending_map[mode] = {
            "since": required_since,
            "updated_at": now,
            "ticker": ticker,
            "side": side,
            "status": status,
            "filled_qty": qty,
            "expected_qty": expected_qty,
            "pre_order_qty": pre_order_qty,
            "requested_qty": requested_qty_value,
            "pending_order_requested_qty": pending_requested_qty_value,
            "already_confirmed_qty": already_confirmed_qty_value,
            "order_no": str(order_no or ""),
            "pending_cancel_uncertain": bool(pending_cancel_uncertain),
            "order_terminal_confirmed": bool(order_terminal_confirmed),
            "unresolved_order": unresolved_order,
            "conflict": conflict,
        }
        LIVE_CONFIG["_ACCOUNT_BALANCE_RECONCILE_REQUIRED"] = pending_map

        return {
            "updated": updated,
            "conflict": conflict,
            "reconcile_required": True,
            "cash": cache.get("cash", 0.0),
            "holdings": cache.get("holdings") or {},
        }


def _account_balance_impl(mode=None, force=False):
    """
    국내/미국 잔고 조회
    반환: (total_eval, cash, holdings) 또는 ALL일 때 6개 값
    """
    global BALANCE_CACHE, BALANCE_LAST_REQUEST_TS

    if not mode:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    mode = str(mode).upper().strip()

    if mode in ("ALL", "INTEGRATED"):
        k_tot, k_cash, k_hold = account_balance(mode="KOR", force=force)
        u_tot, u_cash, u_hold = account_balance(mode="USA", force=force)
        return k_tot, k_cash, k_hold, u_tot, u_cash, u_hold

    if mode not in ("KOR", "USA"):
        log_to_file(f"⚠️ [BALANCE] 지원하지 않는 mode: {mode}")
        return 0.0, 0.0, {}

    now = time.time()
    # 정상 조회 결과는 45초 캐시한다. force=True도 최소 호출 간격과 오류 backoff는 우회하지 않는다.
    BALANCE_CACHE_TTL = 45.0
    cache = BALANCE_CACHE.get(mode, {"timestamp": 0, "total_eval": 0.0, "cash": 0.0, "holdings": {}})

    def _get_cached():
        return cache.get("total_eval", 0.0), cache.get("cash", 0.0), cache.get("holdings", {})

    rate_backoffs = LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL_BY_MODE") or {}
    try:
        backoff_until = float(rate_backoffs.get(mode, 0.0) or 0.0)
    except (AttributeError, TypeError, ValueError, OverflowError):
        backoff_until = 0.0
    empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
    try:
        empty_backoff_until = float(empty_backoffs.get(mode, 0) or 0)
    except (TypeError, ValueError):
        empty_backoff_until = 0.0
    if now < max(backoff_until, empty_backoff_until):
        return _get_cached()
    if not force and (now - cache.get("timestamp", 0) < BALANCE_CACHE_TTL):
        return _get_cached()

    # Repeated force=True calls from the data, risk, and order-monitor threads
    # must not flood the KIS account ledger. The RLock serializes the full query;
    # this per-market interval also limits sequential forced refreshes.
    last_request_ts = float(BALANCE_LAST_REQUEST_TS.get(mode, 0.0) or 0.0)
    if last_request_ts > 0 and now - last_request_ts < BALANCE_MIN_REQUEST_INTERVAL_SEC:
        return _get_cached()
    BALANCE_LAST_REQUEST_TS[mode] = now

    tok = get_access_token()
    if not tok:
        log_to_file(f"⚠️ [{mode}] 접근토큰을 확보하지 못했습니다.")
        return _get_cached()

    is_mock = "openapivts" in CONFIG.get("URL_BASE", "")

    try:
        if mode == "USA":
            # Use the KIS overseas present-balance API for both holdings and USD cash.
            # The older inquire-balance output2 does not expose the USD cash fields
            # consumed by this runtime and can therefore produce false zero balances.
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-present-balance"
            tr_id = "VTRP6504R" if is_mock else "CTRP6504R"
            headers = build_headers(tr_id)
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "WCRC_FRCR_DVSN_CD": "02",
                "NATN_CD": "840",
                "TR_MKET_CD": "00",
                "INQR_DVSN_CD": "00",
            }

            response_obj = kis_request(
                "GET", url, headers=headers, params=params, timeout=10
            )
            response = response_obj.json()
            if str(response.get("rt_cd") or "") != "0":
                msg_cd = str(response.get("msg_cd") or "")
                msg1 = str(response.get("msg1") or "")
                log_to_file(
                    f"⚠️ [USA] KIS 체결기준현재잔고 조회 실패 "
                    f"| tr_id={tr_id} | msg_cd={msg_cd or '-'} | msg1={msg1[:160]}"
                )
                if "EGW00215" in msg_cd or "초당" in msg1:
                    rate_backoffs = LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL_BY_MODE") or {}
                    rate_backoffs = dict(rate_backoffs) if isinstance(rate_backoffs, dict) else {}
                    rate_backoffs[mode] = max(
                        float(rate_backoffs.get(mode, 0.0) or 0.0),
                        time.time() + 60.0,
                    )
                    LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL_BY_MODE"] = rate_backoffs
                return _get_cached()

            # Collect every KIS continuation page before publishing any account
            # snapshot. Never accept a partial output1 position list as a complete
            # holdings ledger.
            page_count = 1
            page_rows = []
            output1 = response.get("output1")
            if isinstance(output1, list):
                page_rows.extend(item for item in output1 if isinstance(item, dict))
            elif isinstance(output1, dict) and output1:
                page_rows.append(output1)
            summary_output2 = response.get("output2")
            summary_output3 = response.get("output3")
            response_headers = getattr(response_obj, "headers", {}) or {}
            tr_cont = str(
                response_headers.get("tr_cont")
                or response_headers.get("TR_CONT")
                or ""
            ).strip().upper()
            seen_contexts = set()

            while tr_cont in ("M", "F"):
                if page_count >= 10:
                    log_to_file(
                        "⚠️ [USA] KIS 현재잔고 페이지 수가 10회를 초과 — "
                        "불완전 스냅샷을 거부하고 이전 정상 잔고를 유지합니다."
                    )
                    return _get_cached()

                fk200 = str(response.get("ctx_area_fk200") or "").strip()
                nk200 = str(response.get("ctx_area_nk200") or "").strip()
                context_key = (fk200, nk200)
                if not fk200 and not nk200 or context_key in seen_contexts:
                    log_to_file(
                        "⚠️ [USA] KIS 현재잔고 연속조회 키 누락/반복 — "
                        "불완전 스냅샷을 거부하고 이전 정상 잔고를 유지합니다."
                    )
                    return _get_cached()
                seen_contexts.add(context_key)

                params.update({
                    "CTX_AREA_FK200": fk200,
                    "CTX_AREA_NK200": nk200,
                })
                next_headers = dict(headers or {})
                next_headers["tr_cont"] = "N"
                response_obj = kis_request(
                    "GET", url, headers=next_headers, params=params, timeout=10
                )
                response = response_obj.json()
                if str(response.get("rt_cd") or "") != "0":
                    msg_cd = str(response.get("msg_cd") or "")
                    msg1 = str(response.get("msg1") or "")
                    log_to_file(
                        f"⚠️ [USA] KIS 현재잔고 연속조회 실패 "
                        f"| msg_cd={msg_cd or '-'} | msg1={msg1[:160]}"
                    )
                    if "EGW00215" in msg_cd or "초당" in msg1:
                        rate_backoffs = LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL_BY_MODE") or {}
                        rate_backoffs = dict(rate_backoffs) if isinstance(rate_backoffs, dict) else {}
                        rate_backoffs[mode] = max(
                            float(rate_backoffs.get(mode, 0.0) or 0.0),
                            time.time() + 60.0,
                        )
                        LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL_BY_MODE"] = rate_backoffs
                    return _get_cached()

                next_rows = response.get("output1")
                if isinstance(next_rows, list):
                    page_rows.extend(item for item in next_rows if isinstance(item, dict))
                elif isinstance(next_rows, dict) and next_rows:
                    page_rows.append(next_rows)

                if summary_output2 in (None, [], {}):
                    summary_output2 = response.get("output2")
                if summary_output3 in (None, [], {}):
                    summary_output3 = response.get("output3")

                response_headers = getattr(response_obj, "headers", {}) or {}
                tr_cont = str(
                    response_headers.get("tr_cont")
                    or response_headers.get("TR_CONT")
                    or ""
                ).strip().upper()
                page_count += 1

            response = dict(response)
            response["output1"] = page_rows
            if summary_output2 not in (None, [], {}):
                response["output2"] = summary_output2
            if summary_output3 not in (None, [], {}):
                response["output3"] = summary_output3
            if page_count > 1:
                log_to_file(
                    f"📚 [USA] KIS 현재잔고 연속조회 완료 | pages={page_count} "
                    f"| holdings_rows={len(page_rows)}"
                )

            parsed = _account_usa_parse_present_balance_payload(response)
            if not parsed.get("ok"):
                empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
                empty_backoffs = dict(empty_backoffs) if isinstance(empty_backoffs, dict) else {}
                empty_backoffs[mode] = time.time() + max(
                    5.0, float(BALANCE_MIN_REQUEST_INTERVAL_SEC or 5.0)
                )
                LIVE_CONFIG["_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL"] = empty_backoffs
                log_to_file(
                    f"⚠️ [USA] KIS 체결기준현재잔고 응답 불완전 — 이전 정상 잔고 유지 "
                    f"| reason={parsed.get('reason')} "
                    f"| output1_rows={parsed.get('holding_rows', 0)} "
                    f"| summary_fields={parsed.get('summary_fields', [])}"
                )
                return _get_cached()

            total_eval = float(parsed["total_eval"])
            cash = float(parsed["cash"])
            holdings = dict(parsed["holdings"])

            # Normalize KIS exchange labels for subsequent order routing.
            exchange_map = LIVE_CONFIG.setdefault("_USA_TICKER_EXCHANGE_MAP", {})
            for ticker, item in holdings.items():
                exchange = str(item.get("exchange") or "").upper().strip()
                if exchange in ("NASDAQ", "NAS", "NASD"):
                    exchange = "NASD"
                elif exchange in ("NEW YORK", "NEWYORK", "NYSE"):
                    exchange = "NYSE"
                elif exchange in ("AMEX", "NYSEAMERICAN"):
                    exchange = "AMEX"
                if exchange in ("NASD", "NYSE", "AMEX"):
                    item["exchange"] = exchange
                    exchange_map[ticker] = exchange

            hold_keys = list(holdings.keys())
            holding_summary = ",".join(
                f"{ticker}:{float(item.get('qty', 0) or 0):g}/"
                + (
                    f"{float(item.get('orderable_qty')):g}"
                    if item.get("orderable_qty") is not None else "?"
                )
                for ticker, item in sorted(holdings.items())
            )
            log_key = f"USA_{total_eval:.2f}_{cash:.2f}_{holding_summary}"
            if force or LIVE_CONFIG.get("_LAST_BAL_LOG_USA") != log_key:
                LIVE_CONFIG["_LAST_BAL_LOG_USA"] = log_key
                log_to_file(
                    f"📊 [USA] KIS 체결기준현재잔고 확인 완료: "
                    f"total=${total_eval:,.2f}, cash=${cash:,.2f}, "
                    f"holdings(balance/orderable)={holding_summary or hold_keys} "
                    f"| cash_field={parsed['cash_source']} "
                    f"| holdings_value=${parsed['market_value']:,.2f}"
                )

            # Preserve the existing integrated-margin fallback for accounts whose
            # USD cash is zero but whose verified KOR cash can fund USA orders.
            if cash <= 0 and LIVE_CONFIG.get("INTEGRATED_MARGIN", True):
                try:
                    kor_cache = BALANCE_CACHE.get("KOR", {})
                    kor_cash = kor_cache.get("cash", 0.0)
                    if kor_cash <= 0 or (now - kor_cache.get("timestamp", 0) >= BALANCE_CACHE_TTL):
                        _, kor_cash, _ = account_balance(mode="KOR", force=False)

                    exchange_rate = float(LIVE_CONFIG.get("EXCHANGE_RATE", 1350.0) or 1350.0)
                    if exchange_rate <= 0:
                        exchange_rate = 1350.0

                    if kor_cash > 0:
                        reserve_krw = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH", 0) or 0))
                        usable_krw = max(0.0, float(kor_cash) - reserve_krw)
                        cash = round(usable_krw / exchange_rate, 2)
                        last_key = f"{kor_cash:.0f}_{reserve_krw:.0f}_{cash:.2f}_{exchange_rate}"
                        if LIVE_CONFIG.get("_LAST_INTEGRATED_MARGIN_LOG") != last_key:
                            LIVE_CONFIG["_LAST_INTEGRATED_MARGIN_LOG"] = last_key
                            log_to_file(
                                f"💡 [USA] 통합증거금: ₩{kor_cash:,.0f} - 예비 ₩{reserve_krw:,.0f}"
                                f" → ${cash:,.2f} (환율 {exchange_rate})"
                            )
                except Exception as ex:
                    log_to_file(f"⚠️ [USA] 통합증거금 환산 예외: {ex}")

        else:  # KOR
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-balance"
            tr_id = "VTTC8434R" if is_mock else "TTTC8434R"
            headers = build_headers(tr_id)
            params = {
                "CANO": CONFIG["CANO"],
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "AFHR_FLPR_YN": "N",
                "OFL_YN": "",
                "INQR_DVSN": "02",
                "UNPR_DVSN": "01",
                "FUND_STTL_ICLD_YN": "N",
                "FNCG_AMT_AUTO_RDPT_YN": "N",
                "PRCS_DVSN": "00",
                "CTX_AREA_FK100": "",
                "CTX_AREA_NK100": "",
            }

            res = kis_request("GET", url, headers=headers, params=params, timeout=10).json()
            if res.get("rt_cd") != "0":
                msg_cd = str(res.get("msg_cd") or "")
                log_to_file(f"⚠️ [KOR] 잔고조회 실패: {msg_cd} / {res.get('msg1')}")
                if "EGW00215" in msg_cd or "초당" in str(res.get("msg1") or ""):
                    # Do not allow force=True to bypass this 60-second server backoff.
                    rate_backoffs = LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL_BY_MODE") or {}
                    rate_backoffs = dict(rate_backoffs) if isinstance(rate_backoffs, dict) else {}
                    rate_backoffs[mode] = max(
                        float(rate_backoffs.get(mode, 0.0) or 0.0),
                        time.time() + 60.0,
                    )
                    LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL_BY_MODE"] = rate_backoffs
                return _get_cached()

            output2 = res.get("output2", {})
            out2 = output2[0] if isinstance(output2, list) and output2 else (output2 if isinstance(output2, dict) else {})

            total_eval = _safe_float(out2.get("tot_evlu_amt"))
            cash = _safe_float(out2.get("dnca_tot_amt") or out2.get("prvs_rcdl_exn_amt") or out2.get("nxdy_excc_amt"))

            holdings = {}
            for item in (res.get("output1") or []):
                if not isinstance(item, dict):
                    continue
                qty = _safe_int(item.get("hldg_qty"))
                if qty <= 0:
                    continue
                ticker = str(item.get("pdno") or "").strip()
                if not ticker:
                    continue
                holdings[ticker] = {
                    "ticker": ticker,
                    "qty": qty,
                    "avg_price": _safe_float(item.get("pchs_avg_pric") or item.get("pprc")),
                    "current_price": _safe_float(item.get("prpr")),
                }

            # Recover total evaluation when KIS omits tot_evlu_amt but usable cash/holdings exist.
            if total_eval <= 0:
                holdings_market_value = 0.0
                for _item in holdings.values():
                    try:
                        _qty = float(_item.get("qty", 0) or 0)
                        _price = float(_item.get("current_price", 0) or 0)
                        if _qty > 0 and _price > 0:
                            holdings_market_value += _qty * _price
                    except (TypeError, ValueError):
                        continue
                if cash > 0 or holdings_market_value > 0:
                    total_eval = round(float(cash) + holdings_market_value, 2)
                    log_to_file(
                        f"🔧 [EQUITY] KOR 평가금액 필드 보정: "
                        f"cash={cash:,.0f} + holdings={holdings_market_value:,.0f} "
                        f"→ total={total_eval:,.0f}원"
                    )

            # An all-zero successful-looking payload is not a usable equity baseline.
            # Keep the value explicit, but negative-cache it so every loop cannot force another ledger call.
            if total_eval <= 0 and cash <= 0 and not holdings:
                empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
                empty_backoffs = dict(empty_backoffs)
                empty_backoffs[mode] = time.time() + 30.0
                LIVE_CONFIG["_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL"] = empty_backoffs
                key_text = ",".join(sorted(str(key) for key in out2.keys())) if isinstance(out2, dict) else "none"
                log_to_file(
                    f"⚠️ [KOR] 잔고 응답이 모두 0이고 보유종목도 없음 "
                    f"| output2_fields={key_text or 'none'} | 30초 후 재확인 "
                    "| 기준 평가금액은 유효한 양수 값이 확인될 때까지 설정하지 않음"
                )
                return _get_cached()

            empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
            if isinstance(empty_backoffs, dict):
                empty_backoffs = dict(empty_backoffs)
                empty_backoffs.pop(mode, None)
                LIVE_CONFIG["_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL"] = empty_backoffs

            hold_keys = list(holdings.keys())
            log_key = f"KOR_{total_eval:.0f}_{cash:.0f}_{hold_keys}"
            if force or LIVE_CONFIG.get("_LAST_BAL_LOG_KOR") != log_key:
                LIVE_CONFIG["_LAST_BAL_LOG_KOR"] = log_key
                log_to_file(f"📊 [KOR] 잔고 조회 완료: total={total_eval:,.0f}원, cash={cash:,.0f}원, holdings={hold_keys}")

        if mode == "USA" and _account_usa_empty_snapshot_is_suspicious(
            cache, total_eval, cash, holdings
        ):
            empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
            empty_backoffs = dict(empty_backoffs) if isinstance(empty_backoffs, dict) else {}
            empty_backoffs[mode] = time.time() + max(
                5.0, float(BALANCE_MIN_REQUEST_INTERVAL_SEC or 5.0)
            )
            LIVE_CONFIG["_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL"] = empty_backoffs
            log_to_file(
                "⚠️ [USA] KIS 잔고에서 기존 보유종목이 누락됐고 현금 반영도 부족합니다 "
                f"(이전={max(_safe_float(cache.get('total_eval')), 0.0):,.2f} USD, "
                f"현재={max(_safe_float(total_eval), _safe_float(cash)):,.2f} USD) "
                "| 이전 정상 잔고를 유지하고 재조회합니다 — 미청산을 청산으로 오인하지 않음"
            )
            return _get_cached()

        # A successful-looking but lagging KIS response must not undo a just-confirmed
        # BUY/SELL locally. Keep the provisional ledger and order gate closed until
        # the broker reports the expected post-fill quantity for the traded symbol.
        reconcile_map = LIVE_CONFIG.get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED")
        pending_reconcile = (
            reconcile_map.get(mode)
            if isinstance(reconcile_map, dict) else None
        )
        if isinstance(pending_reconcile, dict) and bool(
            pending_reconcile.get("unresolved_order", False)
        ):
            pending_ticker = str(pending_reconcile.get("ticker") or "").upper().strip()
            pending_side = str(pending_reconcile.get("side") or "").upper().strip()
            pending_order_no = str(pending_reconcile.get("order_no") or "").strip()
            try:
                pending_requested_qty = max(
                    0.0,
                    float(
                        pending_reconcile.get("pending_order_requested_qty")
                        or pending_reconcile.get("requested_qty", 0.0)
                        or 0.0
                    ),
                )
                pending_pre_qty = max(
                    0.0, float(pending_reconcile.get("pre_order_qty", 0.0) or 0.0)
                )
                already_confirmed_qty = max(
                    0.0, float(pending_reconcile.get("already_confirmed_qty", 0.0) or 0.0)
                )
            except (TypeError, ValueError, OverflowError):
                pending_requested_qty, pending_pre_qty, already_confirmed_qty = 0.0, 0.0, 0.0

            presence_reader = globals().get("query_working_order_presence")
            fill_reader = globals().get("_query_order_fill")
            if (
                not pending_order_no
                or not pending_ticker
                or pending_side not in ("BUY", "SELL")
                or not callable(presence_reader)
                or not callable(fill_reader)
            ):
                log_to_file(
                    f"🛑 [{mode}] 미확인 주문을 자동 대조할 수 없음 "
                    f"| ticker={pending_ticker or '-'} | order_no={pending_order_no or '-'} "
                    "| 계좌 원장 잠금 유지"
                )
                return _get_cached()

            try:
                presence = presence_reader(
                    pending_ticker, pending_side, mode, pending_order_no
                )
            except Exception as _presence_error:
                presence = {"status": "UNKNOWN", "reason": str(_presence_error)}
            if str((presence or {}).get("status") or "UNKNOWN").upper() != "CLOSED":
                log_to_file(
                    f"⏳ [{mode}] 기존 주문 종료 확인 대기 | {pending_ticker} "
                    f"| ODNO={pending_order_no} "
                    f"| 상태={str((presence or {}).get('status') or 'UNKNOWN')} "
                    "| 미체결 주문 잔존/상태 불명 — 신규 주문 잠금 유지"
                )
                return _get_cached()

            try:
                fill_result = fill_reader(
                    pending_ticker,
                    pending_side,
                    mode,
                    pending_order_no,
                    pending_requested_qty,
                )
            except Exception as _fill_error:
                fill_result = {"status": "UNKNOWN", "reason": str(_fill_error)}
            fill_status = str((fill_result or {}).get("status") or "UNKNOWN").upper()
            if fill_status not in ("NO_FILL", "PARTIAL", "FILLED"):
                log_to_file(
                    f"⏳ [{mode}] 주문 종료 후 체결내역 확인 대기 | {pending_ticker} "
                    f"| ODNO={pending_order_no} | fill_status={fill_status} "
                    "| 체결수량 확인 전 신규 주문 잠금 유지"
                )
                return _get_cached()

            try:
                reconciled_filled_qty = max(
                    0.0, float((fill_result or {}).get("filled_qty", 0.0) or 0.0)
                )
            except (TypeError, ValueError, OverflowError):
                reconciled_filled_qty = -1.0
            if (
                reconciled_filled_qty < 0.0
                or reconciled_filled_qty > pending_requested_qty + 0.001
            ):
                return _get_cached()

            cumulative_filled_qty = already_confirmed_qty + reconciled_filled_qty
            expected_qty = (
                pending_pre_qty + cumulative_filled_qty
                if pending_side == "BUY"
                else max(0.0, pending_pre_qty - cumulative_filled_qty)
            )
            broker_info = (holdings or {}).get(pending_ticker) or {}
            try:
                broker_qty = max(0.0, float(broker_info.get("qty", 0.0) or 0.0))
            except (TypeError, ValueError, OverflowError):
                broker_qty = -1.0
            if broker_qty < 0.0 or abs(broker_qty - expected_qty) > 0.001:
                log_to_file(
                    f"⏳ [{mode}] 주문 종료·체결 확인 후 잔고 반영 대기 | {pending_ticker} "
                    f"| KIS={broker_qty:g}주 | 체결기준 예상={expected_qty:g}주 "
                    "| 불일치 — 임시 원장 유지 및 추가 주문 차단"
                )
                return _get_cached()

            reconcile_map = dict(reconcile_map)
            pending_reconcile = dict(pending_reconcile)
            pending_reconcile.update({
                "filled_qty": cumulative_filled_qty,
                "expected_qty": expected_qty,
                "status": fill_status,
                "unresolved_order": False,
                "order_terminal_confirmed": True,
                "pending_cancel_uncertain": False,
                "broker_order_presence": "CLOSED",
            })
            reconcile_map[mode] = pending_reconcile
            LIVE_CONFIG["_ACCOUNT_BALANCE_RECONCILE_REQUIRED"] = reconcile_map

        if (
            isinstance(pending_reconcile, dict)
            and float(pending_reconcile.get("filled_qty", 0.0) or 0.0) > 0.0
            and pending_reconcile.get("expected_qty") is not None
        ):
            pending_ticker = str(pending_reconcile.get("ticker") or "").upper().strip()
            broker_info = (holdings or {}).get(pending_ticker) or {}
            try:
                broker_qty = max(0.0, float(broker_info.get("qty", 0.0) or 0.0))
                expected_qty = max(0.0, float(pending_reconcile.get("expected_qty") or 0.0))
            except (TypeError, ValueError, OverflowError):
                broker_qty, expected_qty = -1.0, -2.0
            if broker_qty < 0.0 or abs(broker_qty - expected_qty) > 0.001:
                empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
                empty_backoffs = dict(empty_backoffs) if isinstance(empty_backoffs, dict) else {}
                empty_backoffs[mode] = time.time() + max(
                    2.0, float(BALANCE_MIN_REQUEST_INTERVAL_SEC or 2.0)
                )
                LIVE_CONFIG["_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL"] = empty_backoffs
                log_to_file(
                    f"⏳ [{mode}] 체결 후 KIS 잔고 반영 대기 | {pending_ticker} "
                    f"| broker={broker_qty:g}주 | expected={expected_qty:g}주 "
                    "| 지연된 계좌 응답으로 판단 — 임시 원장 유지 및 추가 주문 차단"
                )
                return _get_cached()

        rate_backoffs = LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL_BY_MODE") or {}
        if isinstance(rate_backoffs, dict) and mode in rate_backoffs:
            rate_backoffs = dict(rate_backoffs)
            rate_backoffs.pop(mode, None)
            LIVE_CONFIG["_BALANCE_BACKOFF_UNTIL_BY_MODE"] = rate_backoffs

        snapshot_timestamp = time.time()
        BALANCE_CACHE[mode] = {
            "timestamp": snapshot_timestamp,
            "total_eval": total_eval,
            "cash": cash,
            "holdings": holdings,
            "verified": True,
            "source": "KIS",
            "provisional": False,
            "reconcile_required": False,
        }
        reconcile_map = LIVE_CONFIG.get("_ACCOUNT_BALANCE_RECONCILE_REQUIRED")
        if isinstance(reconcile_map, dict):
            pending_reconcile = reconcile_map.get(mode)
            if isinstance(pending_reconcile, dict):
                try:
                    pending_since = float(pending_reconcile.get("since", 0.0) or 0.0)
                except (TypeError, ValueError, OverflowError):
                    pending_since = 0.0
                if snapshot_timestamp > pending_since:
                    reconcile_map = dict(reconcile_map)
                    reconcile_map.pop(mode, None)
                    LIVE_CONFIG["_ACCOUNT_BALANCE_RECONCILE_REQUIRED"] = reconcile_map
        return total_eval, cash, holdings

    except Exception as e:
        log_to_file(f"❌ [{mode}] 계좌 잔고 조회 예외: {e}")
        return _get_cached()


def reset_account_balance_cache():
    """Invalidate both KIS account snapshots so AUTO ON must fetch fresh balances."""
    with BALANCE_QUERY_LOCK:
        for market in ("KOR", "USA"):
            BALANCE_CACHE[market] = {
                "timestamp": 0.0,
                "total_eval": 0.0,
                "cash": 0.0,
                "holdings": {},
                "verified": False,
                "source": "",
                "provisional": False,
                "reconcile_required": False,
            }
        LIVE_CONFIG.pop("_ACCOUNT_BALANCE_RECONCILE_REQUIRED", None)
    return True


def account_balance(mode=None, force=False):
    """Read balances in AUTO ON, manual-order scope, or read-only balance scope."""
    requested_mode = str(
        mode or LIVE_CONFIG.get("CURRENT_MODE", "KOR") or "KOR"
    ).upper().strip()

    with BALANCE_QUERY_LOCK:
        # AUTO OFF returns only the last local snapshot. It never refreshes the
        # account ledger or contacts KIS; callers must treat its timestamp as stale.
        if (
            is_observation_mode()
            and not _manual_kis_access_active()
            and not _readonly_kis_balance_access_active()
        ):
            if requested_mode in ("ALL", "INTEGRATED"):
                kor = BALANCE_CACHE.get("KOR", {}) or {}
                usa = BALANCE_CACHE.get("USA", {}) or {}
                return (
                    kor.get("total_eval", 0.0), kor.get("cash", 0.0),
                    kor.get("holdings", {}) or {},
                    usa.get("total_eval", 0.0), usa.get("cash", 0.0),
                    usa.get("holdings", {}) or {},
                )
            if requested_mode not in ("KOR", "USA"):
                requested_mode = (
                    str(LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "KOR").upper()
                )
                if requested_mode not in ("KOR", "USA"):
                    requested_mode = "KOR"
            cached = BALANCE_CACHE.get(requested_mode, {}) or {}
            return (
                cached.get("total_eval", 0.0),
                cached.get("cash", 0.0),
                cached.get("holdings", {}) or {},
            )
        return _account_balance_impl(mode=mode, force=force)


def _wait_for_fresh_account_balance(
    mode,
    *,
    after_ts=None,
    timeout_sec=90.0,
    max_age_sec=15.0,
    poll_interval_sec=0.5,
):
    """Wait for a successful KIS balance response requested after the last SELL.

    force=True does not bypass the shared per-market 10-second ledger throttle.
    Keep waiting until both the request and its returned snapshot are newer than
    the last confirmed SELL fill; never treat a throttled cached response as fresh.
    """
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return {"ok": False, "reason": "INVALID_MARKET", "timestamp": 0.0}

    try:
        required_after = max(0.0, float(after_ts or 0.0))
    except (TypeError, ValueError, OverflowError):
        required_after = 0.0
    last_sell_times = LIVE_CONFIG.get("_LAST_SELL_FILL_TS") or {}
    if isinstance(last_sell_times, dict):
        try:
            required_after = max(
                required_after,
                float(last_sell_times.get(mode, 0.0) or 0.0),
            )
        except (TypeError, ValueError, OverflowError):
            pass

    try:
        timeout_sec = max(0.1, float(timeout_sec or 90.0))
    except (TypeError, ValueError, OverflowError):
        timeout_sec = 90.0
    try:
        poll_interval_sec = max(0.1, float(poll_interval_sec or 0.5))
    except (TypeError, ValueError, OverflowError):
        poll_interval_sec = 0.5
    try:
        max_age_sec = max(1.0, float(max_age_sec or 15.0))
    except (TypeError, ValueError, OverflowError):
        max_age_sec = 15.0

    deadline = time.monotonic() + timeout_sec
    next_wait_log = time.monotonic() + 10.0
    last_error = ""

    while True:
        try:
            account_balance(mode=mode, force=True)
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            log_to_file(
                f"⚠️ [{mode}] 매수 전 신규 잔고조회 예외: {last_error}"
            )

        cache = (BALANCE_CACHE or {}).get(mode) or {}
        try:
            cache_ts = float(cache.get("timestamp", 0.0) or 0.0)
            request_ts = float(
                (BALANCE_LAST_REQUEST_TS or {}).get(mode, 0.0) or 0.0
            )
        except (TypeError, ValueError, OverflowError):
            cache_ts = 0.0
            request_ts = 0.0
        now = time.time()
        age_sec = now - cache_ts if cache_ts > 0 else float("inf")

        is_fresh = (
            cache_ts > required_after
            and request_ts > required_after
            and cache_ts + 1e-6 >= request_ts
            and -5.0 <= age_sec <= max_age_sec
        )
        if is_fresh:
            return {
                "ok": True,
                "timestamp": cache_ts,
                "request_ts": request_ts,
                "age_sec": max(0.0, age_sec),
                "holdings": cache.get("holdings") or {},
                "cash": float(cache.get("cash", 0.0) or 0.0),
            }

        remaining_sec = deadline - time.monotonic()
        if remaining_sec <= 0:
            break

        try:
            min_interval = max(
                0.0, float(BALANCE_MIN_REQUEST_INTERVAL_SEC or 0.0)
            )
        except (TypeError, ValueError, OverflowError):
            min_interval = 10.0
        backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
        try:
            empty_backoff = float(backoffs.get(mode, 0.0) or 0.0)
        except (AttributeError, TypeError, ValueError, OverflowError):
            empty_backoff = 0.0
        rate_backoffs = LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL_BY_MODE") or {}
        try:
            market_backoff = float(rate_backoffs.get(mode, 0.0) or 0.0)
        except (AttributeError, TypeError, ValueError, OverflowError):
            market_backoff = 0.0

        next_allowed = max(
            request_ts + min_interval if request_ts > 0 else 0.0,
            empty_backoff,
            market_backoff,
        )
        wait_for_slot = max(0.0, next_allowed - time.time())
        sleep_for = max(poll_interval_sec, wait_for_slot)
        time.sleep(min(sleep_for, remaining_sec))

        if time.monotonic() >= next_wait_log:
            log_to_file(
                f"⏳ [{mode}] 매수 전 최신 잔고 대기 "
                f"| snapshot_age={age_sec:.1f}s "
                f"| required_after={required_after:.3f} "
                f"| request_ts={request_ts:.3f} "
                f"| timeout={timeout_sec:.0f}s"
            )
            next_wait_log = time.monotonic() + 10.0

    return {
        "ok": False,
        "reason": last_error or "FRESH_POST_SELL_BALANCE_TIMEOUT",
        "timestamp": cache_ts,
        "request_ts": request_ts,
        "age_sec": age_sec,
        "holdings": (BALANCE_CACHE.get(mode) or {}).get("holdings") or {},
    }


def _get_position_snapshot(mode, ticker):
    """주문 전 캐시된 KIS 잔고에서 보유수량/평단/예수금을 읽는다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    cache = BALANCE_CACHE.get(mode, {}) or {}
    holdings = cache.get("holdings", {}) or {}
    info = holdings.get(ticker) or holdings.get(str(ticker).upper()) or {}
    return {
        "qty": float(info.get("qty", 0) or 0),
        "avg_price": float(info.get("avg_price", 0) or 0),
        "current_price": float(info.get("current_price", 0) or 0),
        "cash": float(cache.get("cash", 0) or 0),
        "total_eval": float(cache.get("total_eval", 0) or 0),
        "timestamp": float(cache.get("timestamp", 0) or 0),
    }


def _decision_engine_market_holdings(mode):
    mode = str(mode or "").upper().strip()
    if mode == "KOR":
        return _kor_decision_engine_holdings(force=True)
    if mode == "USA":
        # The account adapter can return a cached empty dict after a failed
        # KIS request. Never let that masquerade as a verified flat account.
        holdings = _usa_soxx_orb_holdings(force=True)
        if holdings is None:
            return None
        cache = (BALANCE_CACHE or {}).get("USA") or {}
        try:
            received_at = float(cache.get("timestamp", 0.0) or 0.0)
            age_sec = time.time() - received_at
        except (TypeError, ValueError, OverflowError):
            received_at = 0.0
            age_sec = float("inf")
        age_label = (
            f"{age_sec:.1f}s" if received_at > 0.0 else "UNKNOWN(timestamp=0)"
        )
        if received_at <= 0.0 or age_sec < -5.0 or age_sec > 90.0:
            log_event_keepalive(
                "DECISION_ENGINE_USA_BALANCE_NOT_VERIFIED",
                "⏳ [DECISION ENGINE] USA KIS 잔고 미확인/오래된 스냅샷 "
                f"| age={age_label} | 보유분 인수·청산·신규진입 보류",
                interval_sec=60,
            )
            return None
        return holdings
    return None


def _decision_engine_holding_qty(mode, holdings, ticker):
    if not isinstance(holdings, dict):
        return 0
    if str(mode or "").upper().strip() == "KOR":
        return int(_kor_decision_engine_holding_qty(holdings, ticker) or 0)
    return int(_usa_soxx_orb_qty(holdings, ticker) or 0)


def _account_adopt_startup_strategy_holding(mode, state, now_kst=None):
    """Import one verified pre-existing strategy ETF into the live position ledger.

    This is reconciliation only: it never submits a BUY or SELL. It preserves the
    broker's actual quantity and average cost, while failing closed for ambiguous,
    stale, manual-protected, or conflicting account positions.
    """
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA") or not isinstance(state, dict):
        return False
    # Startup adoption is automatic account reconciliation, never an AUTO OFF task.
    if is_observation_mode():
        return False
    if bool(state.get("state_load_error")):
        return False

    positions = state.setdefault("positions", {"KOR": None, "USA": None})
    pending_orders = state.setdefault("pending_orders", {"KOR": None, "USA": None})
    positions.setdefault(mode, None)
    pending_orders.setdefault(mode, None)
    if positions.get(mode) is not None or pending_orders.get(mode) is not None:
        return False

    blocks = LIVE_CONFIG.setdefault("_ACCOUNT_ADOPTION_BLOCKS", {})
    if not isinstance(blocks, dict):
        blocks = {}
        LIVE_CONFIG["_ACCOUNT_ADOPTION_BLOCKS"] = blocks

    def _block(reason, tickers):
        detail = {
            "reason": str(reason),
            "tickers": list(tickers),
            "updated_at": _as_kst_datetime(now_kst).isoformat(timespec="seconds"),
        }
        previous = blocks.get(mode)
        was_same = (
            isinstance(previous, dict)
            and previous.get("reason") == detail["reason"]
            and previous.get("tickers") == detail["tickers"]
        )
        blocks[mode] = detail
        if not was_same:
            label = ", ".join(str(item) for item in tickers) or "UNKNOWN"
            log_event_keepalive(
                f"STARTUP_ACCOUNT_ADOPTION_BLOCK_{mode}",
                f"🛡️ [STARTUP POSITION] [{mode}] {label} 인수 보류 | 사유={reason} | 신규 자동진입도 잔고 확인까지 차단",
                interval_sec=300,
            )
            if reason == "LONG_AND_INVERSE_BOTH_HELD":
                send_telegram_message(
                    f"🛡️ [STARTUP POSITION] [{mode}] 레버리지·인버스 동시 보유 확인 "
                    f"| {label} | 한 포지션으로 임의 통합하지 않고 신규 자동진입을 보류합니다."
                )

    cache = (BALANCE_CACHE or {}).get(mode) or {}
    try:
        received_at = float(cache.get("timestamp", 0.0) or 0.0)
        age_sec = time.time() - received_at
    except (TypeError, ValueError, OverflowError):
        received_at = 0.0
        age_sec = float("inf")

    # The position monitor ticks every two seconds. Reuse a recent successful
    # broker snapshot instead of forcing a KIS account-ledger request each tick.
    if received_at > 0.0 and 0.0 <= age_sec <= 45.0:
        holdings = cache.get("holdings")
    else:
        try:
            holdings = _decision_engine_market_holdings(mode)
        except Exception as exc:
            _block("KIS_BALANCE_UNVERIFIED", [])
            log_event_keepalive(
                f"STARTUP_ACCOUNT_ADOPTION_BALANCE_ERROR_{mode}",
                f"⚠️ [STARTUP POSITION] [{mode}] KIS 잔고 확인 실패 — 보유분 인수 보류: {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            return False
        cache = (BALANCE_CACHE or {}).get(mode) or {}
        try:
            received_at = float(cache.get("timestamp", 0.0) or 0.0)
            age_sec = time.time() - received_at
        except (TypeError, ValueError, OverflowError):
            received_at = 0.0
            age_sec = float("inf")

    if not isinstance(holdings, dict):
        _block("KIS_BALANCE_UNVERIFIED", [])
        return False
    age_label = (
        f"{age_sec:.1f}s" if received_at > 0.0 else "UNKNOWN(timestamp=0)"
    )
    if received_at <= 0.0 or age_sec < -5.0 or age_sec > 90.0:
        _block("KIS_BALANCE_UNVERIFIED", [])
        log_event_keepalive(
            f"STARTUP_ACCOUNT_ADOPTION_STALE_{mode}",
            f"⏳ [STARTUP POSITION] [{mode}] KIS 잔고 미확인/오래된 스냅샷 | age={age_label} | 기존 보유분 인수 대기",
            interval_sec=60,
        )
        return False

    pair = (
        (str(KOR_LEV).upper(), str(KOR_INV).upper())
        if mode == "KOR"
        else (str(USA_LEV).upper(), str(USA_INV).upper())
    )
    normalized = {
        str(key).upper().strip(): value
        for key, value in holdings.items()
        if isinstance(value, dict)
    }
    present = []
    for ticker in pair:
        info = normalized.get(ticker) or {}
        try:
            qty = max(0, int(_decision_engine_holding_qty(mode, normalized, ticker) or 0))
        except (TypeError, ValueError, OverflowError):
            qty = 0
        if qty > 0:
            present.append((ticker, qty, info))

    if len(present) > 1:
        _block("LONG_AND_INVERSE_BOTH_HELD", [item[0] for item in present])
        return False
    if not present:
        blocks.pop(mode, None)
        return False

    ticker, actual_qty, info = present[0]
    manual_tickers = set()
    protected_tickers = set()
    # USA /b holdings are reconciled by the same direction/three-minute
    # transition policy as every other account holding. Keep KOR's legacy
    # manual-protection behavior unchanged.
    if mode != "USA":
        try:
            manual_state = _manual_position_get_state() or {}
            manual_tickers = {
                str(item).upper().strip()
                for item in ((manual_state.get("positions") or {}).keys())
            }
            protected_tickers = {
                str(item).upper().strip()
                for item in (MANUAL_PROTECTED_TICKERS or [])
            }
        except Exception as exc:
            _block("MANUAL_STATE_UNVERIFIED", [ticker])
            log_event_keepalive(
                f"STARTUP_ACCOUNT_ADOPTION_MANUAL_STATE_{mode}",
                f"⚠️ [STARTUP POSITION] [{mode}] 수동 보호 상태 확인 실패 — {ticker} 인수 보류: {exc}",
                interval_sec=120,
            )
            return False
        if ticker in manual_tickers or ticker in protected_tickers:
            _block("ALREADY_MANUAL_MANAGED", [ticker])
            return False

    entry_price = _safe_float(
        info.get("avg_price") or info.get("pchs_avg_pric") or info.get("avg_buy_price"),
        0.0,
    )
    if entry_price <= 0.0:
        _block("AVERAGE_COST_UNVERIFIED", [ticker])
        log_event_keepalive(
            f"STARTUP_ACCOUNT_ADOPTION_AVG_WAIT_{mode}_{ticker}",
            f"⏳ [STARTUP POSITION] [{mode}] {ticker} 실제 평균매입단가 미확인 — 인수 대기",
            interval_sec=120,
        )
        return False

    now_kst = _as_kst_datetime(now_kst)
    local_session_time = (
        now_kst.astimezone(ZoneInfo("America/New_York"))
        if mode == "USA"
        else now_kst.astimezone(ZoneInfo("Asia/Seoul"))
    )
    session_date = local_session_time.strftime("%Y%m%d")
    direction = "BULLISH" if ticker in (str(KOR_LEV).upper(), str(USA_LEV).upper()) else "BEARISH"
    position = {
        "mode": mode,
        "ticker": ticker,
        "direction": direction,
        "qty": int(actual_qty),
        "entry_price": float(entry_price),
        "signal_key": f"STARTUP_ACCOUNT:{mode}:{ticker}:{session_date}",
        "entry_at": now_kst.isoformat(timespec="seconds"),
        "session_date": session_date,
        "allocation_pct": 100.0,
        "paper": False,
        "exit_requested": False,
        "exit_reason": "",
        "exit_source": "STARTUP_ACCOUNT_ADOPTION",
        "account_adopted": True,
        "account_adopted_startup": True,
        "last_order_attempt_ts": 0.0,
    }

    # Serialize reconciliation with the other position/order-state workers.
    state_lock = globals().get("DECISION_ENGINE_TRADE_STATE_LOCK")
    if state_lock is not None:
        with state_lock:
            if state["positions"].get(mode) is not None:
                return False
            if state["pending_orders"].get(mode) is not None:
                return False
            state["positions"][mode] = position
            saved = _decision_engine_trade_state_save()
            if not saved:
                state["positions"][mode] = None
    else:
        if state["positions"].get(mode) is not None:
            return False
        if state["pending_orders"].get(mode) is not None:
            return False
        state["positions"][mode] = position
        saved = _decision_engine_trade_state_save()
        if not saved:
            state["positions"][mode] = None

    if not saved:
        _block("POSITION_STATE_SAVE_FAILED", [ticker])
        return False

    blocks.pop(mode, None)
    log_event_keepalive(
        f"STARTUP_ACCOUNT_ADOPTED_{mode}_{ticker}",
        f"✅ [STARTUP POSITION] [{mode}] 기존 계좌 보유 인수 완료 | {ticker} {actual_qty:,}주 | 실제 평단={entry_price:,.4f}",
        interval_sec=86400,
    )
    send_telegram_message(
        f"🔄 [STARTUP POSITION] 기존 보유 종목 인수 [{mode}] {ticker}\n"
        f"• 수량: {actual_qty:,}주 | KIS 실제 평단: {entry_price:,.4f}\n"
        "• 기존 보유 그대로 복원했습니다. 신규 매수·매도 주문은 제출하지 않았습니다.\n"
        "• 이후 방향 전환은 기존 확인봉·AUTO·거래시간·위험 조건을 따릅니다."
    )
    return True

def install_account_runtime(namespace):
    """Install account and holding readers into the shared server namespace."""
    names = (
        "_account_usa_empty_snapshot_is_suspicious",
        "_account_usa_parse_present_balance_payload",
        "account_snapshot_is_verified",
        "account_snapshot_apply_order_result",
        "_account_balance_impl",
        "account_balance",
        "_wait_for_fresh_account_balance",
        "reset_account_balance_cache",
        "_get_position_snapshot",
        "_decision_engine_market_holdings",
        "_decision_engine_holding_qty",
        "_account_adopt_startup_strategy_holding",
    )
    return {
        name: bind_server_function(globals()[name], namespace)
        for name in names
    }
