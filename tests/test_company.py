"""
Tests for the company form on pages/7_Company.py.

AI notice: Code created with Claude (Anthropic).
Run them with:  pytest tests/test_company.py
"""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "app.py")


def open_company_page():
    """Start the whole app and go to the Company page."""
    at = AppTest.from_file(APP, default_timeout=60).run()
    return at.switch_page("pages/7_Company.py").run()


def test_save_company():
    """Fill in the form and save: the name then shows in the sidebar."""
    at = open_company_page()
    [t for t in at.text_input if t.label == "Company name"][0].input("Muster Transport AG")
    [t for t in at.text_input if t.label == "Email"][0].input("fleet@muster.ch")
    [b for b in at.button if b.label == "Save changes"][0].click().run()
    assert not at.exception, at.exception
    assert any(s.value.startswith("Saved") for s in at.success)
    again = AppTest.from_file(APP, default_timeout=60).run()   # open the app again
    assert any("Muster Transport AG" in m.value for m in again.sidebar.markdown)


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
