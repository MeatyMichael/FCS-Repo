"""
app.py is the entry point of the app: page setup, menu and sidebar as well as other features are determined here.

Start the app with:  python -m streamlit run app.py
(all files in the same folder as electricity_prices.db, see BuildDB.py)

AI notice: Idea and requirements by the team; code and comments generated with Claude (Anthropic); tested in
the running app, reviewed, commented and adapted by Cosmo.
"""
# threading lets python run a second task at the same time as the page. In this case the price download below.
import threading
from datetime import datetime, timedelta  # datetime shows a moment (date and time) while timedelta gives us a duration
from pathlib import Path  # builds file paths that work on Mac and Windows.

import streamlit as st

import BuildDB
import modell
from daten import data_source, database_ready, get_tariffs, save_setting
from design import apply_style, dark_mode_switch, highlight_page
from ui_helpers import company, describe_tariff, download_prices, init_state

IMAGES = Path(__file__).parent / "images"  # the folder images/

# Must be the first Streamlit command, and only once (here, not in the pages).
# The browser tab shows our logo (images/icon.png).
st.set_page_config(page_title="VOLT", page_icon=str(IMAGES / "icon.png"), layout="wide")
apply_style()   # the CSS of the design system (design.py), the same on every page

# this is supposed to add our own simple Logo (images/), shown at the top of the sidebar.
# icon_image is the small version for when the sidebar is closed.
# Cosmo's logo (the V with the lightning bolt and the word VOLT on the blue-teal square), with transparent
# rounded corners. The same picture is used everywhere; design.py shows it larger in the sidebar.
st.logo(IMAGES / "icon.png", icon_image=IMAGES / "icon.png", size="large")

# The menu: Each page is a file in pages/.
# A dictionary makes groups: "" has no heading, "Settings" gets a small heading.
# The groups come in the order a visitor needs them: Home first
# (the landing page, no heading), then the daily work (tonight, the plan, the depot, the fleet), then the
# numbers behind it, then the settings.
about = st.Page("pages/8_About.py", title="About", icon=":material/info:")   # drawn alone at the bottom left
pages = {
    "": [
        st.Page("pages/00_Home.py", title="Home", icon=":material/home:", default=True),
    ],
    "Operations": [  # groups the pages for the daily work
        st.Page("pages/0_Tonight.py", title="Tonight", icon=":material/bedtime:"),
        st.Page("pages/3_Plan.py", title="Charging plan", icon=":material/battery_charging_full:"),
        st.Page("pages/4_Depot.py", title="Live depot", icon=":material/ev_station:"),
        st.Page("pages/2_Fleet.py", title="Fleet", icon=":material/local_shipping:"),
    ],
    "Insights": [  # the group insight consisting of prices, forecast, savings
        st.Page("pages/1_Prices.py", title="Prices", icon=":material/show_chart:"),
        st.Page("pages/6_Forecast.py", title="Forecast", icon=":material/insights:"),
        st.Page("pages/5_Savings.py", title="Savings", icon=":material/savings:"),
    ],
    "Settings": [  # settings group, company page and about
        st.Page("pages/7_Company.py", title="Company", icon=":material/storefront:"),
        about,
    ],
}
# st.navigation() builds the menu and returns the page the user picked.
# The page itself is drawn at the very end, by navigation.run().
# position="hidden": Streamlit's own list of pages is hidden, because the
# sidebar draws the menu itself (further below): the pages of each group under a small heading, and
# under "Settings" also the tariff and "Data and sources", so everything is in one short list.
navigation = st.navigation(pages, position="hidden")  # returns the page the user picked
highlight_page(navigation.url_path)   # the open page as a blue-teal pill in the menu (design.py)

# Keep the prices up to date with Michael's function from BuildDB.py. It only downloads the missing hours
# (a few seconds) and tries at most every 30 minutes. The very first download (a few minutes) is done by hand with
# `python BuildDB.py`, so the app never hangs on the first start.
# This runs in a background thread: a second worker that runs at the same time as the page, so the page
# does not have to wait for the download.


# Streamlit runs the function only once and returns the same
# object to every visitor. Every visitor shares one updated record
@st.cache_resource
def background_update():
    """One record for the whole app, the same for every visitor: the update that runs in the background."""
    return {"thread": None, "started": None, "notice": None}


def update_data(record):
    """Runs in the background thread (no st.* commands here, only the database).

    First the new prices (BuildDB.py), then the price forecast for the two days after
    that: ml_model.py runs once a day, as soon as the new prices are in (modell.py, section 3).
    """
    notice = BuildDB.update_if_needed()  # download the missing hours. Returns None if everything goes well
    if notice and " for url" in notice:   # an error from the internet: without its long web address
        notice = notice.split(" for url")[0] + "). Using the last known data."
    record["notice"] = notice
    if modell.forecast_due():  # saves and shows the message in the sidebar.
        modell.update_forecast()  # if today's forecast is still missing, run the ML model now


@st.fragment(run_every=3)
def wait_for_update(thread):
    """While the update runs: a small note in the sidebar, checked every 3 seconds.

    When the thread is done, the whole app runs again, so the page shows the new prices.
    """
    if not thread.is_alive():
        st.rerun(scope="app")
    st.caption(":material/sync: Getting the newest prices in the background ...")


notice = None     # what the price update reports, e.g. "not published yet" (shown under "Data and sources")
problem = None    # why the newest price forecast is missing (shown under "Data and sources")
updating = None   # the background thread while it runs
if database_ready():
    record = background_update()
    running = record["thread"] is not None and record["thread"].is_alive()
    # New prices are missing, and the last try is at least 30 minutes ago (like BuildDB.RETRY_INTERVAL_MIN)
    prices_due = not BuildDB.is_up_to_date() and (
        record["started"] is None or datetime.now() - record["started"] >= timedelta(minutes=30))
    if not running and (prices_due or modell.forecast_due()):
        # start a new update only if none is running and there is something to do (prices or forecast)
        record["started"] = datetime.now()
        # daemon=True: the thread stops when the app is closed
        record["thread"] = threading.Thread(target=update_data, args=(record,), daemon=True)
        record["thread"].start()
    # keep the thread running so the sidebar can show the note (line 194)
    if record["thread"] is not None and record["thread"].is_alive():
        updating = record["thread"]
    notice = record["notice"]
    problem = modell.forecast_problem()  # why the forecast is missing or none

init_state()  # fills st.session_state with start values (only the first time)


def remember_tariff():
    """Callback of the tariff box: store choice in electricity_prices.db for next time."""
    save_setting("selected_tariff", st.session_state.tariff_id)


tariffs = get_tariffs()
tariff_names = dict(zip(tariffs["tariff_id"], tariffs["name"]))  # 1 -> "Exchange price only", ...
# this defines the sidebar so it is the same on every page.
# Widgets with a 'key' write their value into st.session_state[key]

profile = company()


def data_and_sources():
    """The small dropdown "Data and sources": how up to date the prices are, and where the data comes from."""
    # The clock icon shows that the prices or the forecast are not up to date, the tick that everything is.
    icon = ":material/schedule:" if notice or problem or updating else ":material/check_circle:"
    with st.popover("Data and sources", icon=icon, type="tertiary", width="stretch"):
        st.caption(data_source())   # "Real prices until Fri 27 Nov 23:00."
        if notice:
            st.caption(notice)
        if problem:
            text, reason = problem
            st.caption(f"{text} {reason}")
        st.caption("Prices: Energy-Charts (CC BY 4.0). Weather: Open-Meteo.com (CC BY 4.0).")


with st.sidebar:
    # The menu: a small heading per group, then its pages.
    # key="menu-..." lets design.py style the headings; the page that is open is highlighted by Streamlit.
    for group, group_pages in pages.items():
        with st.container(key="menu-" + (group.lower() or "home"), gap=None):
            if group:   # Home has no heading
                st.caption(group)
            for page in group_pages:
                if page is about:
                    continue   # "About" is at the bottom left, see below
                # Defines who is using the app, (the company's account)
                label = profile["company_name"] if page.title == "Company" and profile["company_name"] else None
                st.page_link(page, label=label, width="stretch")
            if group == "Settings":
                with st.popover("Tariff", icon=":material/payments:", type="tertiary", width="stretch"):
                    st.radio("Tariff", [int(i) for i in tariff_names], key="tariff_id",
                             format_func=lambda i: tariff_names[i], on_change=remember_tariff,
                             captions=[describe_tariff(row) for _, row in tariffs.iterrows()],   # one line per tariff
                             help="From the table tariffs: what your utility adds to the exchange price. "
                                  "You can edit the tariffs on the Company page.")
                dark_mode_switch([p.url_path for group_list in pages.values() for p in group_list])
                if database_ready():
                    data_and_sources()
    if not database_ready():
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
    if updating:
        wait_for_update(updating)
    with st.container(key="sidebar-bottom"):   # design.py pins it to the bottom left
        st.page_link(about, width="stretch")

# Draw the chosen page. Everything above (sidebar, price update) runs first, on every page.
navigation.run()
