"""Minimal Gemini REST client. Used only when: (a) regex parsing can't find a merchant,
or (b) the user types a free-form chat question. Degrades gracefully if no key is set."""
from __future__ import annotations
import base64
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


def _model() -> str:
    try:
        return st.secrets.get("GEMINI_MODEL", "gemini-2.5-flash")
    except Exception:  # noqa: BLE001 - no secrets file -> default model
        return "gemini-2.5-flash"


def gemini_vision_json(image_bytes: bytes, mime: str, prompt: str) -> tuple[dict | list | None, str | None]:
    """Send ONE image + instructions to Gemini and get JSON back. Returns (data, error): exactly one of
    them is None, and the error is a plain-English sentence the page can show as it is (rate limit,
    bad key, blocked image...). Unlike gemini_json this never hides why it failed."""
    key = _key()
    if not key:
        return None, "No GEMINI_API_KEY found in .streamlit/secrets.toml (a free key: aistudio.google.com/apikey)."
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{_model()}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(image_bytes).decode()}},
            {"text": prompt},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    try:
        res = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=60)
    except requests.RequestException as e:
        return None, f"Couldn't reach Gemini ({type(e).__name__}). Check your internet connection and retry."
    if res.status_code == 429:
        return None, "Gemini free-tier rate limit reached - wait a minute, then press the button again."
    if res.status_code in (400, 401, 403):
        return None, f"Gemini rejected the request ({res.status_code}). Check GEMINI_API_KEY / GEMINI_MODEL. {res.text[:160]}"
    if res.status_code != 200:
        return None, f"Gemini error {res.status_code}. Try again in a moment."
    try:
        data = res.json()
        cands = data.get("candidates") or []
        if not cands:
            why = (data.get("promptFeedback") or {}).get("blockReason") or "no answer"
            return None, f"Gemini didn't read this image ({why}). Try a clearer photo."
        return json.loads(cands[0]["content"]["parts"][0]["text"]), None
    except (ValueError, KeyError, IndexError, TypeError):
        return None, "Gemini replied in a format I couldn't read - press the button again."
