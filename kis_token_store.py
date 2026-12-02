"""Secure local persistence helpers for Korea Investment & Securities access tokens."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
from datetime import timezone
from email.utils import parsedate_to_datetime


def _environment_fingerprint(url_base: str, app_key: str, app_secret: str) -> str:
    normalized_url = str(url_base or "").strip().rstrip("/")
    normalized_key = str(app_key or "").strip()
    normalized_secret = str(app_secret or "").strip()
    if not normalized_url or not normalized_key or not normalized_secret:
        raise ValueError("KIS URL_BASE, APP_KEY, and APP_SECRET are required for token cache identity")
    material = f"{normalized_url}\0{normalized_key}\0{normalized_secret}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:24]


def token_cache_path(base_dir: str, url_base: str, app_key: str, app_secret: str) -> str:
    """Return a per-environment token-cache path without exposing the app key."""
    root_value = str(base_dir or "").strip()
    if not root_value:
        raise ValueError("token cache base directory is required")
    root = os.path.abspath(os.path.expanduser(root_value))
    fingerprint = _environment_fingerprint(url_base, app_key, app_secret)
    return os.path.join(root, ".kis_auth", f"access_token_{fingerprint}.json")


def load_access_token(
    path: str,
    url_base: str,
    app_key: str,
    app_secret: str,
    *,
    now_ts: float | None = None,
    min_remaining_sec: float = 600.0,
) -> dict | None:
    """Load a matching unexpired token; corrupt, mismatched, or near-expiry files fail closed."""
    try:
        expected_identity = _environment_fingerprint(url_base, app_key, app_secret)
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            return None
        if payload.get("environment_fingerprint") != expected_identity:
            return None
        token = str(payload.get("access_token") or "").strip()
        expires_at = float(payload.get("expires_at") or 0.0)
        current_ts = float(now_ts if now_ts is not None else time.time())
        if (
            not token
            or not math.isfinite(expires_at)
            or not math.isfinite(current_ts)
            or expires_at <= current_ts + max(0.0, float(min_remaining_sec))
        ):
            return None
        # Tighten permissions on caches created by older releases.
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return {"access_token": token, "expires_at": expires_at}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def save_access_token(
    path: str,
    url_base: str,
    app_key: str,
    app_secret: str,
    access_token: str,
    expires_at: float,
    *,
    now_ts: float | None = None,
) -> str:
    """Atomically persist a token with owner-only permissions (0600)."""
    token = str(access_token or "").strip()
    expiry = float(expires_at)
    if not token or not math.isfinite(expiry) or expiry <= 0:
        raise ValueError("a non-empty access token and positive expiry are required")
    identity = _environment_fingerprint(url_base, app_key, app_secret)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, mode=0o700, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass

    payload = {
        "schema_version": 1,
        "environment_fingerprint": identity,
        "access_token": token,
        "expires_at": expiry,
        "saved_at": float(now_ts if now_ts is not None else time.time()),
    }
    fd, temporary_path = tempfile.mkstemp(
        prefix=".kis-token-", suffix=".tmp", dir=directory
    )
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
        os.chmod(path, 0o600)
        return path
    finally:
        try:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)
        except OSError:
            pass


def describe_http_error(response, *, secrets=()) -> tuple[str, float | None]:
    """Extract a useful, credential-redacted KIS HTTP error and Retry-After hint."""
    status = getattr(response, "status_code", "UNKNOWN")
    payload = {}
    try:
        candidate = response.json()
        if isinstance(candidate, dict):
            payload = candidate
    except Exception:
        payload = {}

    message_code = str(payload.get("msg_cd") or payload.get("error_code") or "").strip()
    message_text = str(
        payload.get("msg1")
        or payload.get("error_description")
        or payload.get("error")
        or getattr(response, "text", "")
        or ""
    )
    for secret in secrets:
        value = str(secret or "")
        if value:
            message_text = message_text.replace(value, "[REDACTED]")
    message_text = "".join(
        " " if character in "\r\n\t" else character
        for character in message_text
        if character.isprintable() or character in "\r\n\t"
    ).strip()[:240]

    details = [f"HTTP {status}"]
    if message_code:
        details.append(message_code)
    if message_text:
        details.append(message_text)
    headers = getattr(response, "headers", {}) or {}
    request_id = str(
        headers.get("X-Request-Id")
        or headers.get("X-Correlation-Id")
        or headers.get("Traceparent")
        or ""
    ).strip()
    if request_id:
        details.append(f"request_id={request_id[:100]}")

    retry_after_seconds = None
    retry_after = str(headers.get("Retry-After") or "").strip()
    if retry_after:
        try:
            retry_after_seconds = max(0.0, float(retry_after))
        except (TypeError, ValueError, OverflowError):
            try:
                retry_at = parsedate_to_datetime(retry_after)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                retry_after_seconds = max(
                    0.0,
                    retry_at.timestamp() - float(time.time()),
                )
            except (TypeError, ValueError, OverflowError):
                retry_after_seconds = None
        if retry_after_seconds is not None:
            details.append(f"retry_after={retry_after_seconds:.0f}s")
    return " ".join(details)[:500], retry_after_seconds
