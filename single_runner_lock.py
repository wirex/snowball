"""Exclusive process lock shared by the live SnowBall and ORB test runners."""
from __future__ import annotations

import os

try:
    import fcntl
except ImportError:  # pragma: no cover - deployed Linux runtime provides fcntl
    fcntl = None


def acquire_single_runner_lock(owner: str, lock_path: str | None = None) -> int:
    """Hold a non-blocking exclusive lock until the returned descriptor is closed."""
    if fcntl is None:
        raise RuntimeError("fcntl is required for the SnowBall single-runner lock")

    path = lock_path or os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        ".snowball_runtime.lock",
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.lseek(fd, 0, os.SEEK_SET)
            current = os.read(fd, 512).decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"another SnowBall process already owns {path}: {current or 'owner unknown'}"
            ) from exc

        metadata = f"pid={os.getpid()} owner={str(owner or 'unknown')[:80]}\n"
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, metadata.encode("utf-8"))
        os.fsync(fd)
        return fd
    except Exception:
        os.close(fd)
        raise
