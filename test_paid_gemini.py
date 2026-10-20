#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-shot, no-trade smoke test for GEMINI_API_KEY_PAYED.

Reads the paid key from the same config.json as server.py, never prints the key,
and uses VERTEX_MODEL (the model used by server.py's Vertex fallback path).
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def main() -> int:
    config_path = Path(__file__).resolve().with_name("config.json")
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[FAIL] Could not read config.json: {type(exc).__name__}: {exc}")
            return 2
    else:
        config = {}

    api_key = str(
        config.get("GEMINI_API_KEY_PAYED")
        or os.environ.get("GEMINI_API_KEY_PAYED")
        or ""
    ).strip()
    model = str(
        config.get("VERTEX_MODEL")
        or os.environ.get("VERTEX_MODEL")
        or "gemini-3.5-flash"
    ).strip().replace("models/", "")

    if not api_key:
        print("[FAIL] GEMINI_API_KEY_PAYED is missing in config.json and environment.")
        return 2

    try:
        from google import genai
        from google.genai import types
    except Exception as exc:
        print(f"[FAIL] google-genai package is unavailable: {type(exc).__name__}: {exc}")
        return 2

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents="Return only the text PAID_API_OK.",
            config=types.GenerateContentConfig(
                temperature=0,
                max_output_tokens=32,
            ),
        )
        response_text = str(getattr(response, "text", "") or "").strip()
        if not response_text:
            print(f"[FAIL] API returned no text. model={model}")
            return 1
        print(f"[PASS] GEMINI_API_KEY_PAYED request succeeded. model={model}")
        print(f"[PASS] Response received ({len(response_text)} chars); API key was not displayed.")
        print("[NOTE] This confirms one live API call, not a 100% future availability or signal-accuracy guarantee.")
        return 0
    except Exception as exc:
        print(f"[FAIL] GEMINI_API_KEY_PAYED request failed. model={model}")
        print(f"[FAIL] {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
