"""
Smoke tests: every page runs without crashing (with the sample data).

AI notice: Tests generated with Claude (Anthropic) from the team's requirements; reviewed by Cosmo.
Run them with:  pytest tests/test_pages_smoke.py
(conftest.py runs them in an empty folder, so the sample fleet and made-up prices are used.)
"""

import re
import sqlite3
from datetime import datetime, time, timedelta
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import BuildDB
import daten
import depot
import ui_helpers

APP = str(Path(__file__).parent.parent / "app.py")
PAGES = ["pages/00_Home.py",
         "pages/0_Tonight.py", "pages/1_Prices.py", "pages/2_Fleet.py", "pages/3_Plan.py", "pages/4_Depot.py",
         "pages/5_Savings.py", "pages/6_Forecast.py", "pages/7_Company.py", "pages/8_About.py"]


def start_app() -> AppTest:
    """Start the whole app (app.py with the menu), like `streamlit run app.py`."""
    return AppTest.from_file(APP, default_timeout=60).run()


def button(at, label):
    """The button with this label on the current page."""
    return [b for b in at.button if b.label == label][0]


def table_with(at, column):
    """The table on the current page that has this column (the Plan page has several tables)."""
    return [d.value for d in at.dataframe if column in d.value.columns][0]


def kpis(at):
    """The key figure cards of the current page: {label: value}."""
    return {m.label: m.value for m in at.metric}


def planned_kwh(at):
    """kWh of all vans over the whole plan, from the table "All numbers" on the Plan page."""
    table = table_with(at, "Before it leaves (kWh)")
    return table["Before it leaves (kWh)"].sum() + table["Later nights (kWh)"].sum()


@pytest.mark.parametrize("page", PAGES)
def test_page_runs(page):
    at = start_app()
    at.switch_page(page).run()
    assert not at.exception, at.exception


def test_plan_then_depot():
    """Make a plan, send it to the depot, and press "+1 hour" a few times."""
    at = start_app()
    at.switch_page("pages/3_Plan.py").run()
    button(at, "Start tonight").click().run()
    assert at.session_state.plans, "no plans were sent"
    at.switch_page("pages/4_Depot.py").run()
    start = at.session_state.clock
    for _ in range(3):
        button(at, "+1 hour").click().run()
    assert not at.exception, at.exception
    assert (at.session_state.clock - start).total_seconds() == 3 * 3600


def test_play_and_pause():
    """"Play the night" moves the clock by itself, "Pause" stops it."""
    at = start_app()
    at.switch_page("pages/3_Plan.py").run()
    button(at, "Start tonight").click().run()
    at.switch_page("pages/4_Depot.py").run()
    start = at.session_state.clock
    button(at, "Play the night").click().run()
    assert at.session_state.playing
    assert at.session_state.clock > start      # the first step happens right away
    button(at, "Pause").click().run()
    assert not at.session_state.playing
    assert not at.exception, at.exception


def test_plan_page_shows_the_key_figures():
    """The Plan page starts with four key figure cards, then night by night."""
    at = start_app()
    at.switch_page("pages/3_Plan.py").run()
    assert not at.exception, at.exception
    assert at.title[0].value == "Charging plan"
    figures = kpis(at)
    assert list(figures)[:4] == ["Saved", "Cost with the plan", "Energy planned", "Fleet readiness"]
    assert re.match(r"CHF [\d,]+\.\d\d$", figures["Saved"])
    assert "Tonight" in list(table_with(at, "night")["night"])        # the table "Night by night"
    table = table_with(at, "Plan (CHF)")
    # The plan is never more expensive than charging on arrival
    assert (table["Plan (CHF)"] <= table["On arrival (CHF)"] + 0.005).all()


def test_leave_with_plans_more():
    """"Vans leave with at least 100 %" means more kWh in the plan than "next tour + reserve"."""
    at = start_app()
    at.switch_page("pages/3_Plan.py").run()
    at.select_slider[0].set_value(0).run()
    low = planned_kwh(at)
    at.select_slider[0].set_value(100).run()
    high = planned_kwh(at)
    assert high > low
    assert not at.exception, at.exception


def test_leave_with_is_saved():
    """The choice is still there when the app is opened again."""
    at = start_app()
    at.switch_page("pages/3_Plan.py").run()
    at.select_slider[0].set_value(90).run()
    again = start_app()
    assert again.session_state.leave_with == 90


def test_savings_page():
    """The Savings page shows the saving, also for another period."""
    at = start_app()
    at.switch_page("pages/5_Savings.py").run()
    assert list(kpis(at))[:4] == ["Total saved", "Cost with the plan", "Energy charged", "Per van and year"]
    assert kpis(at)["Total saved"].startswith("CHF ")
    # Tests run without BuildDB.py's prices, so the page must say they are made up
    assert any("real saving" in w.value for w in at.warning)
    at.button_group[0].set_value("4 weeks").run()
    assert not at.exception, at.exception
    assert any(c.value.startswith("Last 4 weeks,") for c in at.caption)
    assert any(c.value == "Estimated from 4 weeks" for c in at.caption)   # under "Per van and year"


def test_save_fleet():
    """Press "Save changes" on the Fleet page: the vans are written to electricity_prices.db."""
    at = start_app()
    at.switch_page("pages/2_Fleet.py").run()
    button(at, "Save changes").click().run()
    assert not at.exception, at.exception
    assert any("Saved 4 vehicles" in s.value for s in at.success)


def test_winter_mode():
    """With a cold weather forecast the plan charges more; the switch turns it off and is saved."""
    at = start_app()                                  # makes electricity_prices.db with the sample fleet
    # 5 °C every hour from yesterday until 5 days from now (as BuildDB.py would store it)
    now = datetime.now(daten.TZ).replace(minute=0, second=0, microsecond=0)
    hours = [now + timedelta(hours=h) for h in range(-24, 24 * 5)]
    connection = sqlite3.connect(daten.DATABASE)
    connection.execute("CREATE TABLE weather (time_utc TEXT, temperature REAL)")
    connection.executemany("INSERT INTO weather VALUES (?, ?)",
                           [(h.astimezone(daten.ZoneInfo("UTC")).strftime(daten.TIME_FORMAT), 5.0) for h in hours])
    connection.commit()
    connection.close()

    at.switch_page("pages/3_Plan.py").run()
    assert not at.exception, at.exception
    assert any("Winter mode: each tour" in m.value and "+15%" in m.value for m in at.markdown)
    winter = planned_kwh(at)
    at.toggle(key="winter_mode").set_value(False).run()
    assert not at.exception, at.exception
    assert planned_kwh(at) < winter                   # without winter mode the tours need less
    assert not any("Winter mode" in c.value for c in at.caption)
    assert not any("Winter mode: each tour" in m.value for m in at.markdown)
    assert daten.get_setting("winter_mode", "1") == "0"


def test_home_is_the_start_page():
    """The app opens on Home: one answer, the start button, and the same numbers as the other pages."""
    at = start_app()
    assert not at.exception, at.exception
    assert any(m.value.startswith("Charge ") and "–" in m.value for m in at.markdown)   # the gradient card
    assert any(b.label == "Start tonight" for b in at.button)
    home = kpis(at)
    at.switch_page("pages/0_Tonight.py").run()
    saved_tonight = kpis(at)["Saved tonight"]                    # e.g. "CHF 4.95"
    at.switch_page("pages/3_Plan.py").run()
    until = [label for label in home if label.startswith("Saved until")][0]
    assert home[until] == kpis(at)["Saved"]                      # the whole plan, as on the Plan page
    at.switch_page("pages/00_Home.py").run()
    assert any(m.value == f"# {saved_tonight} saved" for m in at.markdown)


def test_home_shows_where_the_ml_forecast_comes_in():
    """The price curve on Home: tonight, or the next days with a sentence about the ML forecast."""
    at = start_app()
    assert not any("machine-learning" in m.value or "No new ML forecast" in m.value for m in at.markdown)
    at.button_group(key="home_view").set_value("Next days · ML forecast").run()
    assert not at.exception, at.exception
    # Tests run without the database, so there is no stored ML forecast: the page says so
    assert any("No new ML forecast" in m.value for m in at.markdown)


def test_tonight_page():
    """The Tonight page: what charging tonight costs and saves, one card per vehicle, and the
    saving of the whole plan, the same as on the Plan page."""
    at = start_app()
    at.switch_page("pages/0_Tonight.py").run()
    assert not at.exception, at.exception
    assert at.title[0].value == "Tonight's charging plan"
    labels = [m.label for m in at.metric]
    assert labels[:4] == ["Charging cost tonight", "Saved tonight", "Energy scheduled", "Fleet readiness"]
    assert "Cheapest hour tonight" in labels                     # folded into "More about tonight"
    vans = at.session_state.fleet.dropna(subset=["name"])
    assert len([box for box in at.number_input if box.key.startswith("battery ")]) == len(vans)
    captions = " ".join(c.value for c in at.caption)
    at.switch_page("pages/3_Plan.py").run()
    whole_plan = kpis(at)["Saved"]                               # e.g. "CHF 9.41"
    assert f"the whole plan saves {whole_plan}" in captions


def test_battery_on_the_tonight_page():
    """A full battery typed in on a card: the van needs less tonight, and it is saved for next time."""
    at = start_app()
    at.switch_page("pages/0_Tonight.py").run()
    name = at.session_state.fleet["name"].iloc[0]
    before = kpis(at)["Energy scheduled"]                        # e.g. "92 kWh"
    at.number_input(key=f"battery {name}").set_value(100).run()
    assert not at.exception, at.exception
    assert float(kpis(at)["Energy scheduled"].split()[0]) < float(before.split()[0])
    assert at.session_state.fleet["battery_percent"].iloc[0] == 100
    assert daten.get_fleet()["battery_percent"].iloc[0] == 100


def test_big_fleet_gets_a_list():
    """With more than 6 vehicles the Tonight page shows a list instead of one card per vehicle."""
    at = start_app()
    fleet = at.session_state.fleet
    copies = [fleet.assign(name=fleet["name"] + f" ({n})", vehicle_id=None) for n in range(2)]
    at.session_state.fleet = pd.concat([fleet] + copies, ignore_index=True)   # 12 vehicles
    at.switch_page("pages/0_Tonight.py").run()
    assert not at.exception, at.exception
    assert at.button_group[0].value.endswith("List")
    assert not [box for box in at.number_input if box.key.startswith("battery ")]


def test_start_tonight_opens_the_depot():
    """"Start tonight" on Home sends the plan to the depot and opens the Depot page."""
    at = start_app()
    button(at, "Start tonight").click().run()
    assert not at.exception, at.exception
    assert at.session_state.plans
    assert at.title[0].value == "Live depot"


def test_start_tonight_on_the_plan_page():
    """The button on the Plan page also opens the Depot page right away."""
    at = start_app()
    at.switch_page("pages/3_Plan.py").run()
    button(at, "Start tonight").click().run()
    assert not at.exception, at.exception
    assert at.title[0].value == "Live depot"


def test_depot_starts_the_night_itself():
    """Without a plan, the Depot page has its own button to start tonight."""
    at = start_app()
    at.switch_page("pages/4_Depot.py").run()
    button(at, "Start tonight").click().run()
    assert not at.exception, at.exception
    assert at.session_state.plans
    assert any(b.label == "Play the night" for b in at.button)
    # The night starts when the first van is back: the others are still on the road
    assert any("on the road]" in m.value for m in at.markdown)


def test_download_button_without_prices():
    """Without prices (tests run in an empty folder) the sidebar offers the download."""
    at = start_app()
    assert any(b.label == "Download real prices" for b in at.sidebar.button)


def test_download_prices(monkeypatch):
    """download_prices() says what went wrong, instead of crashing the app."""
    def no_internet():
        raise RuntimeError("no internet")
    monkeypatch.setattr(BuildDB, "build_database", no_internet)   # instead of the real download
    assert ui_helpers.download_prices() == "no internet"
    monkeypatch.setattr(BuildDB, "build_database", lambda: None)  # a download that works
    assert ui_helpers.download_prices() is None


# --- Shared chargers -----------------------------------------------------------------------

def test_vans_share_the_chargers():
    """4 sample vans, 3 chargers: the plan says so and never needs more than 3 at once."""
    at = start_app()
    at.session_state.chargers = 3
    at.switch_page("pages/3_Plan.py").run()
    assert not at.exception, at.exception
    assert any("4 vehicles share 3 chargers" in c.value for c in at.caption)
    assert not at.warning


def test_no_moving_of_plugs_at_night():
    """4 sample vans, 2 chargers: they all need to charge at night, and at night nobody moves
    the plugs, so 2 chargers are not enough and the page says why."""
    at = start_app()
    at.session_state.chargers = 2
    at.switch_page("pages/3_Plan.py").run()
    assert not at.exception, at.exception
    assert any("2 chargers are not enough" in w.value and "07:30 and 17:00" in w.value for w in at.warning)


def test_depot_never_charges_more_vans_than_chargers():
    """"Start tonight" with 3 chargers: at no minute do more than 3 vans charge, and between
    17:00 and 07:30 only 3 different vans charge at all (nobody moves a plug at night)."""
    at = start_app()
    at.session_state.chargers = 3
    at.switch_page("pages/0_Tonight.py").run()
    button(at, "Start tonight").click().run()
    assert not at.exception, at.exception
    plans, now = at.session_state.plans, at.session_state.sim_start
    at_night = set()
    for minute in range(24 * 60):
        moment = now + timedelta(minutes=minute)
        statuses = depot.status_at(plans, moment)
        assert list(statuses.values()).count("charging") <= 3
        if not time(7, 30) <= moment.time() < time(17, 0):
            at_night |= {name for name, status in statuses.items() if status == "charging"}
    assert len(at_night) <= 3


def test_too_few_chargers_warns():
    """Long tours and short nights: 1 charger cannot charge the 4 vans in time, so the pages warn."""
    at = start_app()
    fleet = at.session_state.fleet.copy()
    for i, km in enumerate([120, 120, 160, 50]):     # about twice the km of the sample fleet
        fleet.loc[i, ["km_mon", "km_tue", "km_wed", "km_thu", "km_fri", "km_sat"]] = km
    fleet["depot_arrival"], fleet["depot_departure"] = time(22, 0), time(5, 0)   # 7 hours in the depot
    at.session_state.fleet = fleet
    at.session_state.chargers = 1
    at.switch_page("pages/3_Plan.py").run()
    assert not at.exception, at.exception
    assert any("1 charger is not enough" in w.value for w in at.warning)
    at.switch_page("pages/0_Tonight.py").run()
    assert any("1 charger is not enough" in w.value for w in at.warning)


def test_menu_keeps_every_page():
    """The grouped menu leads to every page, and the tariff is in it."""
    at = start_app()
    links = [link.label for link in at.sidebar.get("page_link")]
    assert links == ["Home", "Tonight", "Charging plan", "Live depot", "Fleet", "Prices", "Forecast", "Savings",
                     "Company", "About"]
    assert [c.value for c in at.sidebar.caption][:3] == ["Operations", "Insights", "Settings"]
    assert any(r.key == "tariff_id" for r in at.sidebar.radio)


def test_home_design_of_the_mockup():
    """Home as in Cosmo's mockup: the ring in the gradient card, icons on the key figures and the
    open page as a pill in the menu."""
    at = start_app()
    assert not at.exception, at.exception
    html = " ".join(h.proto.body for h in at.get("html"))
    assert 'class="ring"><img src="data:image/svg+xml;base64,' in html
    assert html.count('class="kpi-icon"') == 4
    assert 'a[data-testid="stPageLink-NavLink"][href=""]' in html      # Home is open: its link is the pill


def test_ring_shows_the_share():
    """design.ring draws an SVG picture, sent as a data URL because st.html removes <svg> tags."""
    import base64
    import design
    picture = design.ring(0.16, "vs. on arrival")
    svg = base64.b64decode(picture.split("base64,")[1].split('"')[0]).decode("utf-8")
    assert "&#8722;16%" in svg and "vs. on arrival" in svg
    assert 'alt="16% vs. on arrival"' in picture
    assert design.kpi_icon("Saved until Thu 24:00") == design.KPI_ICONS["Saved"]   # labels that start the same
    assert design.kpi_icon("Something new") is None


def test_new_logo_is_cut_out():
    """Cosmo's logo: images/icon.png is a square picture with transparent rounded corners,
    used for the sidebar, the closed sidebar and the browser tab."""
    from PIL import Image
    picture = Image.open(Path(APP).parent / "images" / "icon.png").convert("RGBA")
    width, height = picture.size
    assert width == height
    assert picture.getpixel((0, 0))[3] == 0 and picture.getpixel((width - 1, height - 1))[3] == 0  # corners
    assert picture.getpixel((width // 2, height // 2))[3] == 255                                 # the logo
    app_code = Path(APP).read_text(encoding="utf-8")
    assert 'page_icon=str(IMAGES / "icon.png")' in app_code and 'st.logo(IMAGES / "icon.png"' in app_code


def test_charging_is_blue_in_every_chart():
    """Every charging bar in our blue tone (the blue-to-teal gradient of the cards)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import grafiken
    for upright in (False, True):
        stops = grafiken.charging_fill(upright).to_dict()["stops"]
        assert stops[0]["color"] == "#1D5FD8" and stops[-1]["color"] == grafiken.TEAL
    fig, ax = plt.subplots()
    bars = ax.bar([0, 1, 2], [30, 20, 40])
    limits = ax.get_xlim(), ax.get_ylim()
    grafiken.gradient_bars(ax, [bars[1]])                    # the Prices page: one charging hour
    assert (ax.get_xlim(), ax.get_ylim()) == limits           # the axes do not move to the picture
    assert len(ax.images) == 1 and bars[1].get_facecolor()[3] == 0
    plt.close(fig)


def test_walkthrough_counts_what_is_done(monkeypatch):
    """The set-up steps: a welcome card that counts the steps already done."""
    monkeypatch.setattr(daten, "START_EMPTY", True)
    at = start_app()
    html = " ".join(h.proto.body for h in at.get("html"))
    assert "0 of 3 done" in html and html.count('class="step-mark"') == 3
    daten.save_setting("company_name", "Example AG")
    at = start_app()
    html = " ".join(h.proto.body for h in at.get("html"))
    assert "1 of 3 done" in html and 'class="step-mark done"' in html


def test_charging_windows_do_not_join_separate_hours():
    """23:00 and 03:00 are two windows, not "23:00 to 04:00"."""
    from datetime import datetime, timedelta
    from ui_helpers import charging_windows
    night = datetime(2026, 12, 2, 23)
    hour = timedelta(hours=1)
    assert charging_windows([night, night + 4 * hour]) == "23:00–00:00 and 03:00–04:00"
    assert charging_windows([night, night + hour, night + 2 * hour]) == "23:00–02:00"
    assert charging_windows([night - hour, night + hour, night + 3 * hour]) == "in 3 windows between 22:00 and 03:00"


def switch_page_script():
    """A tiny app with only the switch (AppTest cannot click widgets of app.py's sidebar after the first run)."""
    import design
    design.dark_mode_switch(["", "Plan"])


def test_dark_mode_switch():
    """The switch "Dark mode" (Settings in the sidebar) saves the choice in the browser and loads the page again."""
    at = start_app()
    assert [t.label for t in at.sidebar.toggle] == ["Dark mode"]
    at = AppTest.from_function(switch_page_script).run()
    assert at.toggle[0].value is False                 # tests run in light mode
    assert not at.get("html")                          # nothing to do while the switch is not touched
    at.toggle[0].set_value(True).run()
    assert not at.exception, at.exception
    script = at.get("html")[0].proto.body
    assert "stActiveTheme-" in script and '"Dark"' in script and "location.reload()" in script


@pytest.mark.parametrize("ml_until, expected, not_expected", [
    # After 13:00: the forecast reaches the end of the page
    ("2026-12-05 23:00", ["ML forecast until Sat 23:00"], ["last week's prices"]),
    # Before 13:00: the forecast covers Thu and Fri, only Sat uses last week's prices
    ("2026-12-04 23:00", ["ML forecast until Fri 23:00", "After that: last week's prices"], ["No new ML"]),
    # An old forecast that ends before the first hour the exchange has not published
    ("2026-12-02 23:00", ["No new ML forecast yet: last week's prices"], ["ML forecast until"]),
    (None, ["No new ML forecast yet: last week's prices"], ["ML forecast until"]),
])
def test_data_badges_tell_ml_and_last_week_apart(monkeypatch, ml_until, expected, not_expected):
    """The badge says how far the ML forecast reaches, and only the hours after it use last week's prices."""
    monkeypatch.setattr(ui_helpers, "database_ready", lambda: True)
    # Published until Wed 2 Dec 23:00, like on Wednesday morning before the new prices come at 13:00
    monkeypatch.setattr(ui_helpers, "published_until", lambda: pd.Timestamp("2026-12-03 00:00", tz=daten.TZ))
    monkeypatch.setattr(ui_helpers, "ml_forecast_until",
                        lambda: None if ml_until is None else pd.Timestamp(ml_until, tz=daten.TZ))
    hours = pd.date_range("2026-12-02 18:00", "2026-12-05 23:00", freq="h", tz=daten.TZ)
    prices = pd.DataFrame({"ts": hours, "is_forecast": hours >= pd.Timestamp("2026-12-03 00:00", tz=daten.TZ)})
    text = ui_helpers.data_badges(prices)
    for words in expected:
        assert words in text
    for words in not_expected:
        assert words not in text


@pytest.mark.parametrize("published, ml_until, end", [
    # After 13:00 on Wednesday: real prices until Thursday, ML forecast for Friday and Saturday
    ("2026-12-04 00:00", "2026-12-05 23:00", "2026-12-06 00:00"),
    # Before 13:00: real prices until tonight, ML forecast for Thursday and Friday
    ("2026-12-03 00:00", "2026-12-04 23:00", "2026-12-05 00:00"),
    # No forecast: only tonight and tomorrow
    ("2026-12-03 00:00", None, "2026-12-04 00:00"),
    ("2026-12-04 00:00", None, "2026-12-04 00:00"),
    # An old forecast that ends before the real prices: the same
    ("2026-12-04 00:00", "2026-12-02 23:00", "2026-12-04 00:00"),
    # Never beyond the end of day 3
    ("2026-12-04 00:00", "2026-12-08 23:00", "2026-12-06 00:00"),
])
def test_plan_ends_where_the_prices_end(monkeypatch, published, ml_until, end):
    """The plan never charges in hours whose price is neither published nor forecast by the ML model."""
    monkeypatch.setattr(ui_helpers, "published_until", lambda: pd.Timestamp(published, tz=daten.TZ))
    monkeypatch.setattr(ui_helpers, "ml_forecast_until",
                        lambda: None if ml_until is None else pd.Timestamp(ml_until, tz=daten.TZ))
    start = datetime(2026, 12, 2, 18, 0, tzinfo=daten.TZ)        # Wednesday, the first van arrives
    assert ui_helpers.plan_end(start) == pd.Timestamp(end, tz=daten.TZ)


def test_prices_page_shows_the_next_night():
    """One chart of the coming night across midnight instead of a choice of Today / Tomorrow."""
    at = start_app()
    at.switch_page("pages/1_Prices.py").run()
    assert not at.exception, at.exception
    assert not at.segmented_control                 # no Today / Tomorrow any more
    night = table_with(at, "charging")              # the table "The night as a table"
    midnight = pd.Timestamp(datetime.now(daten.TZ).date() + timedelta(days=1), tz=daten.TZ)
    assert night["ts"].iloc[0] < midnight <= night["ts"].iloc[-1]     # tonight and tomorrow morning
    assert (night["ts"].diff().dropna() == pd.Timedelta(hours=1)).all()   # every hour, none missing
    assert night["charging"].any()                  # the sample fleet charges tonight (green bars)
    words = " ".join(m.value for m in at.markdown)
    assert "The fleet charges tonight" in words


@pytest.mark.parametrize("page", PAGES)
def test_pages_run_without_vans(monkeypatch, page):
    """A new database starts with an empty fleet; every page must still work."""
    monkeypatch.setattr(daten, "START_EMPTY", True)
    at = start_app()
    at.switch_page(page).run()
    assert not at.exception, at.exception


def test_home_offers_the_sample_fleet(monkeypatch):
    monkeypatch.setattr(daten, "START_EMPTY", True)
    at = start_app()                                  # opens Home
    words = " ".join(m.value for m in at.markdown)
    assert "Get started in 3 steps" in words and words.count("Step ") == 3     # nothing done yet
    button(at, "Load the sample fleet").click().run()
    assert not at.exception, at.exception
    assert len(at.session_state.fleet) == 4
    assert "Get started in 3 steps" not in " ".join(m.value for m in at.markdown)


def test_set_up_steps_tick_off_what_is_done(monkeypatch):
    """Step 1 company, step 2 tariff, step 3 vehicles; a saved company counts as done."""
    monkeypatch.setattr(daten, "START_EMPTY", True)
    daten.save_setting("company_name", "Example AG")
    at = start_app()
    words = " ".join(m.value for m in at.markdown)
    assert "Saved: Example AG" in words and words.count("Step ") == 2


def test_plan_page_when_nothing_needs_charging():
    """No tours until the plan ends (like the sample fleet on a Saturday): the Plan page says so and still works."""
    at = start_app()
    fleet = at.session_state.fleet.copy()
    fleet[daten.KM_COLUMNS] = 0
    at.session_state.fleet = fleet
    at.switch_page("pages/3_Plan.py").run()
    assert not at.exception, at.exception
    assert any("No vehicle needs to charge" in m.value for m in at.markdown)
