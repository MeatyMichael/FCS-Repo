"""
Tests for the company form and the tariffs on pages/7_Company.py.

AI notice: Tests generated with Claude (Anthropic) from the team's requirements; reviewed by Cosmo.
Run them with:  pytest tests/test_company.py
"""

from pathlib import Path

from streamlit.testing.v1 import AppTest

import daten

APP = str(Path(__file__).parent.parent / "app.py")


def open_company_page():
    """Start the whole app and go to the Company page."""
    # AppTest runs the app like a browser would, but without one, and lets the test click and type
    at = AppTest.from_file(APP, default_timeout=60).run()
    return at.switch_page("pages/7_Company.py").run()


def test_save_company():
    """Fill in the form and save: the name then shows in the sidebar."""
    at = open_company_page()
    # Find each field by its label and type into it; click() + run() presses the button and redraws the page
    [t for t in at.text_input if t.label == "Company name"][0].input("Muster Transport AG")
    [t for t in at.text_input if t.label == "Email"][0].input("fleet@muster.ch")
    [b for b in at.button if b.label == "Save changes"][0].click().run()
    assert not at.exception, at.exception
    assert any(s.value.startswith("Saved") for s in at.success)
    again = AppTest.from_file(APP, default_timeout=60).run()   # open the app again
    # the name is the menu link to the Company page
    assert any(link.label == "Muster Transport AG" for link in again.sidebar.get("page_link"))


def test_company_needs_a_name():
    """Saving without a company name shows an error."""
    at = open_company_page()
    [b for b in at.button if b.label == "Save changes"][0].click().run()
    assert any("company name" in e.value for e in at.error)


def test_email_needs_an_at_sign():
    """An email without "@" is not saved."""
    at = open_company_page()
    [t for t in at.text_input if t.label == "Company name"][0].input("Muster Transport AG")
    [t for t in at.text_input if t.label == "Email"][0].input("fleet.muster.ch")
    [b for b in at.button if b.label == "Save changes"][0].click().run()
    assert len(at.error) == 1
    assert not any(s.value.startswith("Saved") for s in at.success)


# --- The tariffs --------------------------------------------------------------------------

def test_tariffs_can_be_saved():
    """The table of tariffs is on the page, and "Save tariffs" writes it to the database."""
    at = open_company_page()
    before = daten.get_tariffs()
    assert any(s.value == "Electricity tariffs" for s in at.subheader)
    [b for b in at.button if b.label == "Save tariffs"][0].click().run()
    assert not at.exception, at.exception
    assert any(s.value.startswith("Saved 3 tariffs") for s in at.success)
    assert daten.get_tariffs().equals(before)      # nothing changed: still the example values


def test_chargers_are_saved():
    """A new number of chargers is saved and used by the plan."""
    at = open_company_page()
    at.number_input[0].set_value(2)
    [t for t in at.text_input if t.label == "Company name"][0].input("Muster Transport AG")
    [b for b in at.button if b.label == "Save changes"][0].click().run()
    assert not at.exception, at.exception
    assert at.session_state.chargers == 2
    assert daten.get_setting("num_charging_stations", 4) == "2"
