"""Minimal Gemini REST client. Used only when: (a) regex parsing can't find a merchant,
or (b) the user types a free-form chat question. Degrades gracefully if no key is set."""
from __future__ import annotations
import json
import requests
import streamlit as st


def _key() -> str | None:
    try:
        return st.secrets.get("GEMINI_API_KEY")
    except Exception:  # no secrets file at all -> behave as 'no key'
        return None


def has_key() -> bool:
    return bool(_key())


def gemini_json(prompt: str, system: str | None = None) -> dict | None:
    key = _key()
    if not key:
        return None
    model = st.secrets.get("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    try:
        res = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=20)
        res.raise_for_status()
        text = res.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
    except Exception as e:  # noqa: BLE001 - degrade gracefully, never crash the UI for this
        st.session_state.setdefault("_gemini_errors", []).append(str(e))
        return None
