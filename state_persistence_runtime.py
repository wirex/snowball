"""Shared low-level JSON persistence and market-scoped state helpers.

This module deliberately does not decide state defaults, migrations, recovery
policy, or trading behavior. Each owning runtime retains those responsibilities.
"""
from __future__ import annotations

import json
import os
from typing import Any

from server_runtime_binding import bind_server_function


def read_json_state_file(path: str) -> Any:
    """Read one JSON document. Missing/corrupt-file policy belongs to the caller."""
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json_state_file_atomic(
    path: str,
    state: Any,
    *,
    ensure_ascii: bool = False,
    indent: int | None = 2,
    separators: tuple[str, str] | None = None,
    default: Any = None,
    fsync: bool = True,
) -> None:
    """Write JSON using the existing '<path>.tmp' then os.replace pattern.

    The caller owns its lock and exception handling so each state file keeps its
    existing concurrency, logging, and recovery semantics.
    """
    path_text = os.fspath(path)
    directory = os.path.dirname(path_text)
    if directory:
        os.makedirs(directory, exist_ok=True)

    kwargs: dict[str, Any] = {
        "ensure_ascii": ensure_ascii,
        "indent": indent,
    }
    if separators is not None:
        kwargs["separators"] = separators
    if default is not None:
        kwargs["default"] = default

    temp_path = path_text + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(state, handle, **kwargs)
        if fsync:
            handle.flush()
            os.fsync(handle.fileno())
    os.replace(temp_path, path_text)


def set_market_state_bucket(mapping: Any, mode: str, value: Any) -> dict:
    """Return a copy with only the requested KOR/USA bucket replaced."""
    market = str(mode or "").upper().strip()
    if market not in ("KOR", "USA"):
        raise ValueError(f"unsupported market state bucket: {mode!r}")
    result = dict(mapping) if isinstance(mapping, dict) else {}
    result[market] = value
    return result


def remove_market_state_bucket(mapping: Any, mode: str) -> dict:
    """Return a copy with only the requested KOR/USA bucket removed."""
    market = str(mode or "").upper().strip()
    if market not in ("KOR", "USA"):
        raise ValueError(f"unsupported market state bucket: {mode!r}")
    result = dict(mapping) if isinstance(mapping, dict) else {}
    result.pop(market, None)
    return result


def install_state_persistence_runtime(namespace: dict[str, Any]) -> dict:
    """Install shared state helpers in server.py's common runtime namespace."""
    names = (
        "read_json_state_file",
        "write_json_state_file_atomic",
        "set_market_state_bucket",
        "remove_market_state_bucket",
    )
    return {
        name: bind_server_function(globals()[name], namespace)
        for name in names
    }
