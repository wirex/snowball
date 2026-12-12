"""Durable, fail-closed persistence for the explicit Telegram /auto switch."""
from __future__ import annotations

import json
import os
import threading
import time


_AUTO_MODE_STATE_LOCK = threading.RLock()
_AUTO_MODE_STATE_VERSION = 1
_AUTO_STRATEGY_STATE_VERSION = 2


def load_auto_mode_state(path, default=False):
    """Restore only a well-formed, explicitly saved boolean state.

    Missing, unreadable, or malformed state always falls back to the caller's
    safe default (False at server startup).
    """
    fallback = bool(default)
    if not path:
        return fallback
    with _AUTO_MODE_STATE_LOCK:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except FileNotFoundError:
            return fallback
        except (OSError, ValueError, TypeError):
            return fallback

    if not isinstance(payload, dict):
        return fallback
    version = payload.get("version")
    if version == _AUTO_MODE_STATE_VERSION:
        enabled = payload.get("enabled")
        return enabled if isinstance(enabled, bool) else fallback
    if version == _AUTO_STRATEGY_STATE_VERSION:
        auto1 = payload.get("auto1_enabled")
        auto2 = payload.get("auto2_enabled")
        if isinstance(auto1, bool) and isinstance(auto2, bool):
            return auto1 or auto2
    return fallback


def save_auto_mode_state(path, enabled):
    """Atomically persist an explicit AUTO ON/OFF selection.

    Returns False on any filesystem failure so /auto on can fail closed rather
    than enabling live orders without having recorded the user's selection.
    """
    if not path:
        return False

    target = os.path.abspath(os.fspath(path))
    parent = os.path.dirname(target)
    temp_path = (
        f"{target}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    payload = {
        "version": _AUTO_MODE_STATE_VERSION,
        "enabled": bool(enabled),
        "updated_at": time.time(),
    }

    with _AUTO_MODE_STATE_LOCK:
        try:
            os.makedirs(parent, exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, target)
            try:
                directory_fd = os.open(parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                # The file replacement itself succeeded; directory fsync is
                # best-effort on filesystems that do not support it.
                pass
            return True
        except (OSError, TypeError, ValueError):
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except OSError:
                pass
            return False


def save_auto_strategy_state(path, auto1_enabled, auto2_enabled):
    """Atomically persist the independent RAPID/AUTO1 and STR/AUTO2 switches.

    The effective legacy AUTO state is their logical OR. Startup code still
    deliberately initializes both switches OFF instead of restoring live
    authorization from this file.
    """
    if not path:
        return False

    target = os.path.abspath(os.fspath(path))
    parent = os.path.dirname(target)
    temp_path = f"{target}.{os.getpid()}.{threading.get_ident()}.tmp"
    auto1 = bool(auto1_enabled)
    auto2 = bool(auto2_enabled)
    payload = {
        "version": _AUTO_STRATEGY_STATE_VERSION,
        "enabled": auto1 or auto2,
        "auto1_enabled": auto1,
        "auto2_enabled": auto2,
        "updated_at": time.time(),
    }

    with _AUTO_MODE_STATE_LOCK:
        try:
            os.makedirs(parent, exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
                handle.write("\\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, target)
            try:
                directory_fd = os.open(parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                pass
            return True
        except (OSError, TypeError, ValueError):
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except OSError:
                pass
            return False
