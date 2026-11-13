#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Upload redacted server-log chunks into logs/YYYY/MM/DD/; keep the logs root free of chunks."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

VERSION = "11.13.01"
DEFAULT_REPO = "wirex/snowball"
DEFAULT_BRANCH = "main"
DEFAULT_INTERVAL_SECONDS = 900
MAX_CHUNK_BYTES = 256 * 1024
MAX_CHUNKS_PER_RUN = 4
API_BASE = "https://api.github.com"

REDACTION_PATTERNS = [
    (re.compile(r"""(?i)(authorization["']?\s*[:=]\s*["']?bearer\s+)[^\s,;\"']+"""), r"\1[REDACTED]"),
    (re.compile(r"""(?i)(\b(?:api[_-]?key|app[_-]?key|app[_-]?secret|client[_-]?secret|access[_-]?token|refresh[_-]?token|id[_-]?token|bot[_-]?token|password|passwd|secret[_-]?key|private[_-]?key)\b["']?\s*[:=]\s*["']?)[^\s,;\"'&]+"""), r"\1[REDACTED]"),
    (re.compile(r"""(?i)([?&](?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|token)=)[^&#\s]+"""), r"\1[REDACTED]"),
    (re.compile(r"""(?i)(\b(?:CANO|ACNT_PRDT_CD|account(?:_no|_number)?|계좌(?:번호)?)\b["']?\s*[:=：]?\s*["']?)[0-9* -]{6,}"""), r"\1[REDACTED]"),
    (re.compile(r"""(?i)\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|xox[baprs]-[A-Za-z0-9-]{10,})\b"""), "[REDACTED_SECRET]"),
    (re.compile(r"""(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"""), "[REDACTED_EMAIL]"),
    (re.compile(r"""(?<!\d)(?:\+82[- .]?)?0(?:10|11|16|17|18|19)[- .]?\d{3,4}[- .]?\d{4}(?!\d)"""), "[REDACTED_PHONE]"),
]


def redact(text: str) -> str:
    for pattern, replacement in REDACTION_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def api_request(token: str, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        API_BASE + path,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Snowball-Redacted-Log-Uploader",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
            return json.loads(body.decode("utf-8")) if body else {}
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and method == "GET":
            return None
        raise RuntimeError(f"GitHub API request failed: HTTP {exc.code} ({method} {path})") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub API network error: {exc.reason}") from None


def load_state(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, dict) and isinstance(value.get("offsets"), dict):
            return value
    except FileNotFoundError:
        pass
    except (OSError, json.JSONDecodeError):
        print("[log-uploader] State file unreadable; starting with zero offsets.", flush=True)
    return {"offsets": {}}


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def next_complete_chunk(path: Path, offset: int) -> tuple[bytes, int] | None:
    with path.open("rb") as handle:
        handle.seek(offset)
        data = handle.read(MAX_CHUNK_BYTES + 1)
    if not data:
        return None
    boundary = data.rfind(b"\n", 0, MAX_CHUNK_BYTES + 1)
    if boundary < 0:
        if len(data) > MAX_CHUNK_BYTES:
            raise RuntimeError(f"A log line exceeds {MAX_CHUNK_BYTES} bytes; paused at {path.name}")
        return None
    chunk = data[:boundary + 1]
    return chunk, offset + len(chunk)


def archive_destination(source_name: str, start: int, digest: str, today: str | None = None) -> str:
    """Return the single canonical date-folder path for an uploaded daily-log chunk."""
    match = re.fullmatch(r"server_(\d{8})\.log", source_name)
    date = match.group(1) if match else (today or time.strftime("%Y%m%d"))
    return (
        f"logs/{date[:4]}/{date[4:6]}/{date[6:8]}/"
        f"{source_name[:-4]}_offset_{start:012d}_{digest}.log"
    )


def upload_chunk(token: str, repo: str, branch: str, source_name: str, start: int, raw: bytes) -> str:
    safe = redact(raw.decode("utf-8", errors="replace")).encode("utf-8")
    digest = hashlib.sha256(safe).hexdigest()[:12]
    date_match = re.fullmatch(r"server_(\\d{8})\\.log", source_name)
    log_date = date_match.group(1) if date_match else time.strftime("%Y%m%d")
    destination = archive_destination(source_name, start, digest, today=log_date)
    encoded_path = "/".join(urllib.parse.quote(part, safe="") for part in destination.split("/"))
    api_path = f"/repos/{repo}/contents/{encoded_path}"
    ref = urllib.parse.quote(branch, safe="")
    existing = api_request(token, "GET", api_path + "?ref=" + ref)
    if existing is not None:
        previous = base64.b64decode(existing.get("content", ""), validate=False)
        if previous == safe:
            return destination
        raise RuntimeError(f"Refusing to overwrite different existing chunk: {destination}")
    api_request(token, "PUT", api_path, {
        "message": f"logs: upload redacted {log_date} chunk at offset {start}",
        "content": base64.b64encode(safe).decode("ascii"),
        "branch": branch,
    })
    return destination


def run_once(log_dir: Path, state_path: Path, token: str, repo: str, branch: str) -> int:
    state = load_state(state_path)
    offsets: dict[str, int] = state["offsets"]
    uploaded = 0
    for log_path in sorted(log_dir.glob("server_????????.log")):
        if not re.fullmatch(r"server_\d{8}\.log", log_path.name):
            continue
        try:
            size = log_path.stat().st_size
        except OSError:
            continue
        offset = int(offsets.get(log_path.name, 0) or 0)
        if offset > size:
            offset = 0
        while uploaded < MAX_CHUNKS_PER_RUN:
            result = next_complete_chunk(log_path, offset)
            if result is None:
                break
            raw, next_offset = result
            destination = upload_chunk(token, repo, branch, log_path.name, offset, raw)
            offsets[log_path.name] = next_offset
            offset = next_offset
            save_state(state_path, state)
            uploaded += 1
            print(f"[log-uploader] uploaded {destination}; source={log_path.name}, offset={next_offset}", flush=True)
        if uploaded >= MAX_CHUNKS_PER_RUN:
            break
    if uploaded == 0:
        print("[log-uploader] no new complete log lines to upload", flush=True)
    return uploaded


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload redacted Snowball server logs to a private GitHub branch.")
    # The uploader now lives in scripts/; defaults must still resolve from the repository root.
    root = Path(__file__).resolve().parents[1]
    parser.add_argument("--log-dir", default=os.environ.get("SNOWBALL_LOG_DIR", str(root / "logs")))
    parser.add_argument("--state-file", default=os.environ.get("SNOWBALL_LOG_UPLOAD_STATE", str(root / ".snowball_log_upload_state.json")))
    parser.add_argument("--repo", default=os.environ.get("SNOWBALL_GITHUB_REPO", DEFAULT_REPO))
    parser.add_argument("--branch", default=os.environ.get("SNOWBALL_GITHUB_BRANCH", DEFAULT_BRANCH))
    parser.add_argument("--interval", type=int, default=int(os.environ.get("SNOWBALL_LOG_UPLOAD_INTERVAL", DEFAULT_INTERVAL_SECONDS)))
    parser.add_argument("--once", action="store_true", help="run a single upload pass and exit")
    args = parser.parse_args()
    token = os.environ.get("SNOWBALL_GITHUB_TOKEN", "").strip()
    if not token:
        print("[log-uploader] SNOWBALL_GITHUB_TOKEN is not set; no logs uploaded.", file=sys.stderr, flush=True)
        return 2

    log_dir = Path(args.log_dir).expanduser().resolve()
    state_path = Path(args.state_file).expanduser().resolve()
    if args.once:
        try:
            run_once(log_dir, state_path, token, args.repo, args.branch)
            return 0
        except Exception as exc:
            print(f"[log-uploader] upload failed: {exc}", file=sys.stderr, flush=True)
            return 1

    print(f"[log-uploader] v{VERSION} watching {log_dir}; repo={args.repo}, branch={args.branch}, interval={args.interval}s", flush=True)
    while True:
        try:
            run_once(log_dir, state_path, token, args.repo, args.branch)
        except Exception as exc:
            print(f"[log-uploader] upload pass failed: {exc}", file=sys.stderr, flush=True)
        time.sleep(max(60, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
