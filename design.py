"""
design.py - the VOLT design system: colours, the one block of CSS and the small building blocks
that every page uses (page header, section header, key figure cards, status badges, cards).

AI notice: Code created with Claude (Anthropic) on 1 Dec 2026, from Cosmo's design brief.
The theme itself (page colour, text, buttons, font, light and dark mode) is in .streamlit/config.toml.
This file only adds what a Streamlit theme cannot do: white cards on the light grey page, a narrower
sidebar and the small headings of the menu. The CSS only uses class names that Streamlit makes from
our own keys (key="card-..." gives the class "st-key-card-..."), and the test ids of the sidebar and of
forms, so it does not depend on Streamlit's internal class names.
"""

import json
import re

import streamlit as st

# The palette (light mode). grafiken.py uses the same colours for the charts.
NAVY = "#142B3B"    # headings, strong text
BLUE = "#2878E3"    # actions, selection, "our plan"
GREEN = "#20A46A"   # saved money, charging in cheap hours, ready
AMBER = "#B7791F"   # warnings, forecasts
RED = "#C2413B"     # real problems only
SLATE = "#65778A"   # secondary text, idle
BORDER = "#E5EAF0"
MUTED = "#EDF2F6"

# What a colour means. Pages pass the meaning, not the colour.
TONES = {"good": "green", "info": "blue", "warn": "orange", "bad": "red", "idle": "gray"}


def dark_mode():
    """True when this visitor's app is in dark mode (their system setting or the menu top right)."""
    return st.context.theme.type == "dark"


def dark_mode_switch(paths):
    """The switch "Dark mode" in the sidebar (1 Dec 2026, Cosmo: light/dark belongs to the settings).

    Streamlit has no Python command to change the theme. So the switch does what Streamlit's own menu
    (⋮ > Settings > theme) does: it saves "Light" or "Dark" in this browser (localStorage, under the
    name Streamlit reads when the app starts, "stActiveTheme-<address>-v2" in Streamlit 1.67) and
    loads the page again, which takes about a second. paths: the addresses of the pages (st.Page.url_path),
    because Streamlit keeps the choice per address. If a later Streamlit version uses another name,
    the switch simply does nothing and the ⋮ menu still works.
    """
    dark = dark_mode()
    wanted = st.toggle("Dark mode", value=dark, help="Saved in this browser. The page loads again.")
    if wanted != dark:
        choice = json.dumps("Dark" if wanted else "Light")    # Streamlit saves the text with its quotes
        st.html(f"""<script>
        const base = window.location.pathname.replace(/[^/]*$/, "");   // e.g. "/" when the page is "/Plan"
        const addresses = new Set([window.location.pathname, ...{json.dumps(list(paths))}.map(p => base + p)]);
        addresses.forEach(a => window.localStorage.setItem("stActiveTheme-" + a + "-v2", JSON.stringify({choice})));
        window.location.reload();
        </script>""", unsafe_allow_javascript=True)


def card_colour():
    """The background of the cards: white, dark blue in dark mode."""
    return "#131D29" if dark_mode() else "#FFFFFF"


def apply_style():
    """The CSS of the whole app. app.py calls it once per run, before the page is drawn."""
    card = card_colour()
    st.html(f"""<style>
    /* Cards: every container with a key that starts with "card", and every form, is white (dark blue in dark mode) */
    [class*="st-key-card"], [data-testid="stForm"] {{ background-color: {card}; }}
    /* A compact sidebar, about 240 px wide */
    section[data-testid="stSidebar"] {{ width: 15rem !important; min-width: 15rem !important; }}
    /* The small headings of the menu, e.g. OPERATIONS, and the buttons under Settings aligned like the links */
    [class*="st-key-menu-"] [data-testid="stCaptionContainer"] {{
        text-transform: uppercase; letter-spacing: 0.08em; font-weight: 600; font-size: 0.68rem;
        padding: 0 0 0.3rem 0.55rem; }}
    [class*="st-key-menu-"] [data-testid="stPopover"] button {{ justify-content: flex-start; padding-left: 0.55rem; }}
    [class*="st-key-menu-"] [data-testid="stCheckbox"] {{ padding: 0.3rem 0 0.3rem 0.55rem; }}
    /* "About" alone at the bottom left of the sidebar; room under the menu so nothing hides behind it */
    [class*="st-key-sidebar-bottom"] {{ position: fixed; bottom: 1rem; width: 12rem; }}
    section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{ padding-bottom: 5rem; }}
    /* Column headings of a table made of st.columns: on a phone the columns stand one below the other,
       so the headings would only be in the way */
    @media (max-width: 640px) {{ [class*="st-key-table-head"] {{ display: none; }} }}
    </style>""")


def _slug(text):
    """A key from a text, e.g. "Charging cost tonight" -> "charging-cost-tonight"."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def card(name, parent=None, height="content"):
    """A white card (a container with a border). name must be unique on the page.
    height="stretch": as high as its neighbours in the same row (used for the key figures)."""
    return (parent or st).container(border=True, key=f"card-{_slug(name)}", height=height)


def badge(text, tone="idle", icon=None):
    """A small coloured label as Markdown, e.g. badge("Ready 05:00", "good", "check")."""
    icon_text = f":material/{icon}: " if icon else ""
    return f":{TONES[tone]}-badge[{icon_text}{text}]"


def page_header(title, subtitle=None, eyebrow=None, status=None):
    """The top of every page: a small grey line (date, company), the title, status badges on the right,
    and one short sentence under it. The title and the badges stay in one row while there is room."""
    top = st.container(horizontal=True, vertical_alignment="bottom", gap="medium")
    left = top.container(gap=None)
    if eyebrow:
        left.caption(eyebrow)
    left.title(title)
    if status:
        top.markdown(status, width="content", text_alignment="right")
    if subtitle:
        st.caption(subtitle)


def section(title, caption=None):
    """A section title with an optional short grey sentence under it."""
    st.subheader(title)
    if caption:
        st.caption(caption)


def kpi(label, value, note=None, tone=None, help=None, parent=None):
    """One key figure in a white card: label, big value and one line under it.

    tone: None = a plain grey line; "good", "warn", "bad", "info" = a coloured pill (e.g. a saving in green).
    """
    with card(f"kpi-{label}", parent, height="stretch"):
        if note and tone:
            st.metric(label, value, delta=note, delta_color=TONES[tone], delta_arrow="off", help=help)
        else:
            st.metric(label, value, help=help)
            if note:
                st.caption(note)


def kpi_row(figures):
    """Several key figures side by side, e.g. [dict(label="Saved", value="CHF 4.95", tone="good", note=...)].
    On a phone the cards stand one below the other."""
    for column, figure in zip(st.columns(len(figures)), figures):
        kpi(parent=column, **figure)
