"""A small Gemini REST client for drafting candidate questions.

Drafts are only candidates. Every question that enters the key is kept or dropped by a
script that looks for its quote on the stated page (eval/verified.py). The model never
decides what is correct. The free tier is rate limited, so calls are paced and retried.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request

# Gemini 3 Flash has a free tier cap of 20 requests a day, so most drafts use Flash-Lite.
MODEL = os.environ.get("LLM_MODEL", "gemini-3.1-flash-lite-preview")
PACE_SECONDS = 4.5


def api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key and os.name == "nt":
        key = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "[Environment]::GetEnvironmentVariable('GEMINI_API_KEY','User')",
            ],
            capture_output=True,
            text=True,
        ).stdout.strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    return key


def ask(prompt: str, model: str = MODEL, retries: int = 6) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"thinkingConfig": {"thinkingLevel": "low"}},
        }
    ).encode()
    headers = {"x-goog-api-key": api_key(), "Content-Type": "application/json"}
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310
                data = json.load(r)
            time.sleep(PACE_SECONDS)
            return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 503) or attempt == retries - 1:
                raise
            time.sleep(min(60, 8 * 2**attempt))
    raise RuntimeError("unreachable")


def parse_json(text: str):
    """The first JSON array or object in a model reply, or None if there is none."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    for opener, closer in (("[", "]"), ("{", "}")):
        i, j = text.find(opener), text.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(text[i : j + 1])
            except json.JSONDecodeError:
                continue
    return None
