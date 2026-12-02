"""
design.py - the VOLT design system: colours, the one block of CSS and the small building blocks
that every page uses (page header, section header, key figure cards, status badges, cards).

AI notice: Code created with Claude (Anthropic) on 1 Dec 2026, from Cosmo's design brief.
The theme itself (page colour, text, buttons, font, light and dark mode) is in .streamlit/config.toml.
This file only adds what a Streamlit theme cannot do: white cards on the light grey page, a narrower
sidebar and the small headings of the menu. The CSS only uses class names that Streamlit makes from
our own keys (key="card-..." gives the class "st-key-card-..."), and the test ids of the sidebar and of
forms, so it does not depend on Streamlit's internal class names.
Changed with Claude on 2 Dec 2026 (Cosmo's mockup): a dark sidebar with the open page as a blue-teal pill
(highlight_page()), the gradient card at the top of Home (key "hero", ring()), and an icon on a tinted square
above every key figure (KPI_ICONS).
Later on 2 Dec 2026 (Cosmo: make the sidebar stand out): a deep blue gradient with a shadow, light blue
icons; the set-up steps of Home (.step-mark).
"""

import base64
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

TEAL = "#1FBFA9"    # the end of the blue-teal gradient (Home card, open page, charging bars)
GRADIENT = f"linear-gradient(115deg, #1D5FD8 0%, {BLUE} 42%, {TEAL} 100%)"

# What a colour means. Pages pass the meaning, not the colour.
TONES = {"good": "green", "info": "blue", "warn": "orange", "bad": "red", "idle": "gray"}

# The icon above a key figure, found by the figure's label (2 Dec 2026): (Material icon name, colour).
# A label that starts with one of these words gets its icon too, e.g. "Saved until Fri 24:00".
KPI_ICONS = {
    "Cheapest hour": ("bedtime", "good"), "Saved": ("trending_up", "good"), "Total saved": ("savings", "good"),
    "Waiting saves": ("hourglass_top", "good"), "Per van and year": ("local_shipping", "good"),
    "Fleet readiness": ("verified", "good"),
    "Energy": ("battery_charging_full", "info"), "Charging cost": ("payments", "info"),
    "Cost with the plan": ("payments", "info"), "When all vans are back": ("garage_home", "info"),
    "Average tonight": ("bar_chart", "info"),
    "Forecast accuracy": ("auto_awesome", "violet"), "Error": ("target", "violet"),
    "Days it wins": ("emoji_events", "violet"), "Newest forecast": ("auto_awesome", "violet"),
}
# The icon in its colour on a light square of the same colour (works on white and on dark cards)
ICON_COLOURS = {"good": (GREEN, "rgba(32, 164, 106, 0.14)"), "info": (BLUE, "rgba(40, 120, 227, 0.13)"),
                "violet": ("#8B6CC9", "rgba(139, 108, 201, 0.16)"), "warn": (AMBER, "rgba(224, 168, 74, 0.18)")}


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
    # The sidebar: a deep blue gradient (lighter in dark mode, so it still stands out from the dark page)
    side_top, side_bottom = ("#1B3A63", "#101F36") if dark_mode() else ("#14315A", "#0B1A30")
    st.html(f"""<style>
    /* Cards: every container with a key that starts with "card", and every form, is white (dark blue in dark mode) */
    [class*="st-key-card"], [data-testid="stForm"] {{ background-color: {card}; }}
    /* A compact sidebar, about 240 px wide */
    section[data-testid="stSidebar"] {{ width: 15rem !important; min-width: 15rem !important; }}
    /* The sidebar stands out (Cosmo, 2 Dec 2026): a deep blue gradient, a soft shadow to the right,
       light blue icons, and a light background under the link the mouse points at */
    section[data-testid="stSidebar"] {{
        background: linear-gradient(180deg, {side_top} 0%, {side_bottom} 100%) !important;
        box-shadow: 6px 0 26px rgba(8, 24, 48, 0.22); border-right: 1px solid rgba(120, 170, 235, 0.16); }}
    section[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] [data-testid="stIconMaterial"] {{
        color: #8DBAF5; }}
    /* The VOLT logo at the top of the sidebar, larger than st.logo's largest size, so that the word VOLT
       on it can be read (Cosmo's new logo, 2 Dec 2026) */
    [data-testid="stSidebarHeader"] {{ height: auto; padding-top: 1.1rem; padding-bottom: 0.2rem; }}
    img[data-testid="stSidebarLogo"] {{ height: 4.5rem; width: 4.5rem; max-width: none;
        filter: drop-shadow(0 6px 14px rgba(0, 0, 0, 0.35)); }}
    section[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"]:hover {{
        background: rgba(255, 255, 255, 0.08); border-radius: 10px; }}
    /* The small headings of the menu, e.g. OPERATIONS, and the buttons under Settings aligned like the links */
    [class*="st-key-menu-"] [data-testid="stCaptionContainer"] {{
        text-transform: uppercase; letter-spacing: 0.08em; font-weight: 600; font-size: 0.68rem;
        padding: 0 0 0.3rem 0.55rem; }}
    [class*="st-key-menu-"] [data-testid="stPopover"] button {{ justify-content: flex-start; padding-left: 0.55rem; }}
    [class*="st-key-menu-"] [data-testid="stCheckbox"] {{ padding: 0.3rem 0 0.3rem 0.55rem; }}
    /* Links of the menu a little apart, so the pill of the open page does not cover its neighbours */
    [class*="st-key-menu-"] [data-testid="stElementContainer"]:has(a[data-testid="stPageLink-NavLink"]) {{
        margin: 1px 0 !important; }}
    /* "About" alone at the bottom left of the sidebar; room under the menu so nothing hides behind it */
    [class*="st-key-sidebar-bottom"] {{ position: fixed; bottom: 1rem; width: 12rem; }}
    section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{ padding-bottom: 5rem; }}
    /* The key figure icon: a Material icon (the font Streamlit already loads) on a small tinted square */
    .kpi-icon {{ font-family: "Material Symbols Rounded"; font-size: 21px; line-height: 1; width: 38px;
        height: 38px; border-radius: 11px; display: flex; align-items: center; justify-content: center; }}
    [data-testid="stElementContainer"]:has(.kpi-icon) {{ margin-bottom: -0.35rem; }}
    /* The number of a set-up step on Home (a tick once done) */
    .step-mark {{ width: 36px; height: 36px; border-radius: 50%; background: {GRADIENT}; color: #FFFFFF;
        font-weight: 700; font-size: 1rem; display: flex; align-items: center; justify-content: center; }}
    .step-mark.done {{ background: rgba(32, 164, 106, 0.14); color: {ICON_COLOURS["good"][0]};
        font-family: "Material Symbols Rounded"; font-size: 22px; font-weight: 400; }}
    /* Home: the gradient card with tonight's answer, white text on blue-teal (2 Dec 2026, Cosmo's mockup) */
    [class*="st-key-hero"] {{ background: {GRADIENT}; border-radius: 20px; padding: 1.6rem 1.9rem;
        box-shadow: 0 14px 34px rgba(40, 120, 227, 0.28); }}
    [class*="st-key-hero"] p, [class*="st-key-hero"] h1, [class*="st-key-hero"] h2,
    [class*="st-key-hero"] [data-testid="stCaptionContainer"] {{ color: #FFFFFF !important; }}
    [class*="st-key-hero"] h1 {{ font-size: 2.9rem; font-weight: 750; letter-spacing: -0.02em; padding: 0; }}
    [class*="st-key-hero"] h2 {{ font-size: 2.1rem; font-weight: 720; letter-spacing: -0.01em; padding: 0.1rem 0; }}
    [class*="st-key-hero"] [data-testid="stCaptionContainer"] p {{ opacity: 0.85; font-size: 0.9rem; }}
    [class*="st-key-hero"] .pill {{ display: inline-block; background: rgba(255, 255, 255, 0.18);
        border-radius: 999px; padding: 0.3rem 0.85rem; font-size: 0.85rem; color: #FFFFFF; }}
    [class*="st-key-hero"] .pill.bad {{ background: rgba(194, 65, 59, 0.9); }}
    [class*="st-key-hero"] button[kind="primary"] {{ background: #FFFFFF; border-color: #FFFFFF; color: #1D5FD8; }}
    [class*="st-key-hero"] button[kind="primary"] p,
    [class*="st-key-hero"] button[kind="primary"] span {{ color: #1D5FD8 !important; font-weight: 600; }}
    [class*="st-key-hero"] .ring {{ display: flex; justify-content: center; align-items: center; }}
    @media (max-width: 640px) {{
        [class*="st-key-hero"] {{ padding: 1.2rem 1.2rem; }}
        [class*="st-key-hero"] h1 {{ font-size: 2.1rem; }}
        [class*="st-key-hero"] h2 {{ font-size: 1.6rem; }}
        [class*="st-key-hero"] .ring img {{ width: 120px; height: 120px; }}
    }}
    [class*="st-key-hero"] button[kind="secondary"] {{ background: transparent;
        border-color: rgba(255, 255, 255, 0.6); }}
    /* Column headings of a table made of st.columns: on a phone the columns stand one below the other,
       so the headings would only be in the way */
    @media (max-width: 640px) {{ [class*="st-key-table-head"] {{ display: none; }} }}
    </style>""")


def _slug(text):
    """A key from a text, e.g. "Charging cost tonight" -> "charging-cost-tonight"."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def highlight_page(url_path):
    """The open page in the menu as a blue-teal pill with white text (2 Dec 2026, Cosmo's mockup).

    url_path: the address of the open page (st.navigation's page.url_path, "" for Home). Each link in the
    menu points to the address of its page, so the CSS finds the open one by its address.
    """
    link = f'section[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"][href="{url_path}"]'
    st.html(f"""<style>
    {link} {{ background: {GRADIENT}; border-radius: 10px; box-shadow: 0 6px 16px rgba(31, 191, 169, 0.28); }}
    {link} p, {link} span {{ color: #FFFFFF !important; font-weight: 600; }}
    </style>""")


def ring(share, label):
    """A ring like a progress circle, as a picture, e.g. ring(0.16, "vs. on arrival") shows "−16%".

    The light arc is the share; used in the gradient card of Home. The SVG drawing goes in as an
    <img> with a data URL, because st.html removes inline <svg> tags.
    """
    radius = 58
    length = 2 * 3.1416 * radius
    arc = max(min(share, 1), 0) * length
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="150" height="150" viewBox="0 0 150 150">
      <circle cx="75" cy="75" r="{radius}" fill="none" stroke="#FFFFFF" stroke-opacity="0.95" stroke-width="14"/>
      <circle cx="75" cy="75" r="{radius}" fill="none" stroke="#7BE6D3" stroke-width="14" stroke-linecap="round"
              stroke-dasharray="{arc:.1f} {length:.1f}" transform="rotate(-90 75 75)"/>
      <circle cx="75" cy="75" r="48" fill="#1E7FD9"/>
      <text x="75" y="80" text-anchor="middle" fill="#FFFFFF" font-size="27" font-weight="700"
            font-family="Inter, Helvetica, Arial, sans-serif">&#8722;{share:.0%}</text>
      <text x="75" y="99" text-anchor="middle" fill="#FFFFFF" font-size="10.5" opacity="0.9"
            font-family="Inter, Helvetica, Arial, sans-serif">{label}</text>
    </svg>"""
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return (f'<div class="ring"><img src="data:image/svg+xml;base64,{data}" width="150" height="150" '
            f'alt="{share:.0%} {label}"></div>')


def kpi_icon(label):
    """The (icon, colour) of a key figure from KPI_ICONS, or None."""
    if label in KPI_ICONS:
        return KPI_ICONS[label]
    for start, icon in KPI_ICONS.items():
        if label.startswith(start):
            return icon
    return None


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
        icon = kpi_icon(label)
        if icon:   # since 2 Dec 2026: an icon on a tinted square above the figure (Cosmo's mockup)
            name, colour = icon
            text_colour, square = ICON_COLOURS[colour]
            st.html(f'<div class="kpi-icon" style="color:{text_colour};background:{square}">{name}</div>')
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
