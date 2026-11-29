"""
Smoke tests: every page runs without crashing (with the sample data).

AI notice: Code created with Claude (Anthropic).
Run them with:  pytest tests/test_pages_smoke.py
(conftest.py runs them in an empty folder, so the sample fleet and made-up prices are used.)
"""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "app.py")
PAGES = ["pages/1_Prices.py", "pages/2_Fleet.py", "pages/3_Plan.py", "pages/4_Depot.py",
         "pages/5_Savings.py", "pages/6_Forecast.py", "pages/7_Company.py", "pages/8_About.py"]


def start_app() -> AppTest:
    """Start the whole app (app.py with the menu), like `streamlit run app.py`."""
    return AppTest.from_file(APP, default_timeout=60).run()


def button(at, label):
    """The button with this label on the current page."""
    return [b for b in at.button if b.label == label][0]


def planned_kwh(at):
    """kWh of all vans over the whole plan, from the table "All numbers" on the Plan page."""
    table = at.dataframe[0].value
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
    button(at, "Simulate tonight").click().run()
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
    button(at, "Simulate tonight").click().run()
    at.switch_page("pages/4_Depot.py").run()
    start = at.session_state.clock
    button(at, "Play the night").click().run()
    assert at.session_state.playing
    assert at.session_state.clock > start      # the first step happens right away
    button(at, "Pause").click().run()
    assert not at.session_state.playing
    assert not at.exception, at.exception


def test_plan_page_shows_the_key_figures():
    """The Plan page shows the saving and the four key figures of the team plan."""
    at = start_app()
    at.switch_page("pages/3_Plan.py").run()
    assert any(m.value.startswith("# Saves CHF") for m in at.markdown)
    assert [m.label for m in at.metric] == ["Price now (Rp./kWh)", "Our plan", "Charging on arrival", "Saved"]
    table = at.dataframe[0].value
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
    assert any(m.value.startswith("# Saved CHF") for m in at.markdown)
    # Tests run without BuildDB.py's prices, so the page must say they are made up
    assert any("real saving" in w.value for w in at.warning)
    at.button_group[0].set_value("Last 4 weeks").run()
    assert not at.exception, at.exception


def test_save_fleet():
    """Press "Save changes" on the Fleet page: the vans are written to electricity_prices.db."""
    at = start_app()
    at.switch_page("pages/2_Fleet.py").run()
    button(at, "Save changes").click().run()
    assert not at.exception, at.exception
    assert any("Saved 4 vehicles" in s.value for s in at.success)
