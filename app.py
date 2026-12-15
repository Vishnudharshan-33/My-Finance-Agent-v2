"""Expense Tracker - entry point and router.

Every page runs *through* this file, so the password gate, the dark theme and the sidebar are
set up exactly once and no page can be opened by URL without logging in.
Run: streamlit run app.py"""
import streamlit as st

from lib import nav, theme

theme.setup()   # must be the first Streamlit call
theme.gate()    # stops here (login screen) until the password is entered

items, sections = nav.build()
page = st.navigation(sections, position="hidden")  # our own sidebar below replaces the default menu
theme.render_sidebar(page, items)
page.run()
