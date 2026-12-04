"""Small helper for relocating server functions without changing their globals."""
from __future__ import annotations

from types import FunctionType
from typing import Any


def bind_server_function(function: Any, namespace: dict[str, Any]) -> Any:
    """Rebind a function's global namespace to server.py's shared runtime namespace.

    This keeps legacy global-state dependencies intact while code is moved into
    focused modules. All server globals remain a single shared dictionary.
    """
    # Rebound functions use the supplied shared namespace as __globals__.
    # Preserve Python builtins in isolated runtime/test namespaces as well.
    namespace.setdefault("__builtins__", __builtins__)
    rebound = FunctionType(
        function.__code__,
        namespace,
        function.__name__,
        function.__defaults__,
        function.__closure__,
    )
    rebound.__kwdefaults__ = getattr(function, "__kwdefaults__", None)
    rebound.__annotations__ = dict(getattr(function, "__annotations__", {}) or {})
    rebound.__dict__.update(getattr(function, "__dict__", {}) or {})
    rebound.__doc__ = function.__doc__
    rebound.__module__ = str(namespace.get("__name__") or function.__module__)
    return rebound
