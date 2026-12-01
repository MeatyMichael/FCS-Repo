"""
app.py is the entry point of the app: page setup, menu and sidebar as well as other features are determined here.

Start the app with:  python -m streamlit run app.py
(all files in the same folder as electricity_prices.db, see BuildDB.py)

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
Added with Claude on 30 Nov 2026: the start page "Tonight" and the button that downloads the prices.
"""
from pathlib import Path

import streamlit as st

import BuildDB
import modell
from daten import data_source, database_ready, get_tariffs, save_setting
from ui_helpers import chosen_tariff, company, describe_tariff, download_prices, init_state

# Must be the first Streamlit command, and only once (here, not in the pages).
st.set_page_config(page_title="VOLT", page_icon=":material/ev_station:", layout="wide")

# this is supposed to add our own simple Logo (images/), shown at the top of the sidebar.
# icon_image is the small version for when the sidebar is closed.
IMAGES = Path(__file__).parent / "images"  # the folder images/
st.logo(IMAGES / "logo.png", icon_image=IMAGES / "icon.png", size="large")

# The menu: Each page is a file in pages/.
# A dictionary makes groups: "" has no heading, "Settings" gets a small heading.
pages = {
    "": [
        st.Page("pages/0_Tonight.py", title="Tonight", icon=":material/bedtime:", default=True),
        st.Page("pages/1_Prices.py", title="Prices", icon=":material/show_chart:"),
        st.Page("pages/2_Fleet.py", title="Fleet", icon=":material/local_shipping:"),
        st.Page("pages/3_Plan.py", title="Plan", icon=":material/battery_charging_full:"),
        st.Page("pages/4_Depot.py", title="Depot", icon=":material/ev_station:"),
        st.Page("pages/5_Savings.py", title="Savings", icon=":material/savings:"),
        st.Page("pages/6_Forecast.py", title="Forecast", icon=":material/insights:"),
    ],
    "Settings": [
        st.Page("pages/7_Company.py", title="Company", icon=":material/storefront:"),
        st.Page("pages/8_About.py", title="About", icon=":material/info:"),
    ],
}
# st.navigation() builds the menu and returns the page the user picked.
# The page itself is drawn at the very end, by navigation.run().
navigation = st.navigation(pages)

# Keep the prices up to date with Michael's function from BuildDB.py. It only downloads the missing hours
# (a few seconds) and tries at most every 30 minutes. The very first download (a few minutes) is done by hand with
# `python BuildDB.py`, so the app never hangs on the first start.
if database_ready():
    with st.spinner("checking for new electricity prices..."):
        notice = BuildDB.update_if_needed()
    if notice:
        st.sidebar.info(notice)
    # Then the price forecast for the two days after that: the app runs ml_model.py by
    # itself once a day, as soon as the new prices are in (modell.py, section 3)
    if modell.forecast_due():
        with st.spinner("Updating the price forecast for the next days (once a day, can take a minute) ..."):
            modell.update_forecast()
    problem = modell.forecast_problem()
    if problem:
        text, reason = problem
        st.sidebar.caption(f":material/schedule: {text}", help=reason)   # the reason shows on hover

init_state()


def remember_tariff():
    """Callback of the tariff box: store choice in electricity_prices.db for next time."""
    save_setting("selected_tariff", st.session_state.tariff_id)


tariffs = get_tariffs()
tariff_names = dict(zip(tariffs["tariff_id"], tariffs["name"]))  # 1 -> "Exchange price only", ...
# this defines the sidebar so it is the same on every page.
# Widgets with a 'key' write their value into st.session_state[key]

profile = company()
with st.sidebar:
    # Defines who is using the app, (the company's account)
    if profile["company_name"]:
        st.markdown(f"**{profile['company_name']}**")
        depot = profile["depot_address"] or "Depot"
        st.caption(f"{depot} · {st.session_state.chargers} chargers")
    else:
        st.page_link("pages/7_Company.py", label="Set up your company", icon=":material/add_business:")
    st.selectbox("Tariff", [int(i) for i in tariff_names], key="tariff_id",
                 format_func=lambda i: tariff_names[i], on_change=remember_tariff,
                 help="From the table tariffs: what your utility adds to the exchange price. "
                      "You can edit the tariffs on the Company page.")
    st.caption(describe_tariff(chosen_tariff()))
    st.divider()
    if database_ready():
        st.caption(data_source())   # "Real prices until Fri 27 Nov 23:00."
    else:
        st.warning(data_source())   # no prices yet: say so clearly
        # Without prices the app never updates by itself (see above), e.g. on Streamlit Cloud
        if st.button("Download real prices", key="download_prices", icon=":material/download:", type="primary",
                     width="stretch"):
            problem = download_prices()
            if problem:
                st.error(f"The download did not work: {problem}")
            else:
                st.rerun()           # start again, now with the real prices
    st.caption("Prices: Energy-Charts (CC BY 4.0). Weather: Open-Meteo.com (CC BY 4.0).")
    # Streamlit cannot switch the theme from Python, so we point to its own switch
    st.caption(":material/dark_mode: Light or dark mode: open the ⋮ menu at the top right.")

# Draw the chosen page. Everything above (sidebar, price update) runs first, on every page.
navigation.run()
