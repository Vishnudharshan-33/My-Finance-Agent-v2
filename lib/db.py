"""Thin Supabase (Postgres via PostgREST) client wrapper, cached per Streamlit session."""
from __future__ import annotations
import streamlit as st
from supabase import create_client, Client


@st.cache_resource
def get_client() -> Client:
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_SERVICE_ROLE_KEY"]  # service role: server-side only, never shipped to browser
    return create_client(url, key)


def table(name: str):
    return get_client().table(name)
