"""
Tests for the Fleet page: the views, the button "Add a van", the fleet as a CSV file
and the vehicle types.

AI notice: Tests generated with Claude (Anthropic) from the team's requirements; reviewed by Cosmo.
Run them with:  pytest tests/test_fleet_page.py
"""

import io
import json
from datetime import date, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from daten import get_fleet, get_vehicle_types
from ui_helpers import fleet_from_csv, fleet_overview, fleet_to_csv, type_renames

APP = str(Path(__file__).parent.parent / "app.py")


def fleet_page():
    """Start the app and open the Fleet page."""
    at = AppTest.from_file(APP, default_timeout=60).run()
    return at.switch_page("pages/2_Fleet.py").run()


def test_add_a_van():
    at = fleet_page()
    before = len(at.session_state.fleet)
    [b for b in at.button if b.label == "Add a van"][0].click().run()
    assert not at.exception, at.exception
    fleet = at.session_state.fleet
    assert len(fleet) == before + 1
    new = fleet.iloc[-1]
    assert new["name"] == f"Van {before + 1}" and new["depot_arrival"] == time(18, 0)
    assert "Vehicles" in at.segmented_control[0].value   # opens the view to fill it in
    assert len(get_fleet()) == before          # not saved until "Save changes"
    # The Plan page already plans the new van (it has no number in the database yet)
    at.switch_page("pages/3_Plan.py").run()
    [b for b in at.button if b.label == "Start tonight"][0].click().run()
    assert not at.exception, at.exception


def test_csv_there_and_back():
    """Download the sample fleet as CSV and load it again: the same vans come back."""
    fleet = get_fleet()
    text = fleet_to_csv(fleet)
    assert text.splitlines()[0].startswith("Van,Type,Arrives,Leaves,Charge %,Reserve %,Mon")
    loaded, problem = fleet_from_csv(io.StringIO(text))
    assert problem is None
    columns = [c for c in fleet.columns if c != "vehicle_id"]
    assert loaded[columns].astype(str).equals(fleet[columns].astype(str))
    assert loaded["vehicle_id"].isna().all()   # numbered by the database when saved


def test_csv_from_swiss_excel():
    """Excel in Switzerland uses ";" and may write times with seconds and decimal commas."""
    text = ("Van;Type;Arrives;Leaves;Charge %;Reserve %;Mon;Tue;Wed;Thu;Fri;Sat;Sun\n"
            "Van A;Small electric van;18:30:00;7:30;55,5;30;80;80;80;80;80;0;0\n"
            ";;;;;;;;;;;;\n")
    loaded, problem = fleet_from_csv(io.StringIO(text))
    assert problem is None and len(loaded) == 1
    van = loaded.iloc[0]
    assert van["depot_arrival"] == time(18, 30) and van["depot_departure"] == time(7, 30)
    assert van["battery_percent"] == 55.5


def test_csv_with_problems():
    _, problem = fleet_from_csv(io.StringIO("Van,Type\nVan A,Small electric van\n"))
    assert problem.startswith("These columns are missing") and "Arrives" in problem
    _, problem = fleet_from_csv(io.StringIO(""))
    assert problem == "This file could not be read. Is it a CSV file?"
    # A wrong value only empties that cell, so the checks on the page can point it out
    text = fleet_to_csv(get_fleet()).replace("18:00", "six pm", 1)
    loaded, problem = fleet_from_csv(io.StringIO(text))
    assert problem is None and loaded["depot_arrival"].isna().sum() == 1


def test_all_views_keep_all_columns():
    """Overview, Vehicles and Weekly routes show different columns of the same table."""
    at = fleet_page()
    view = at.segmented_control[0]
    assert "Overview" in view.value            # Overview first
    # AppTest shows the options without their icon, the value needs the whole label
    for option in [":material/local_shipping: Vehicles", ":material/route: Weekly routes (km)"]:
        at.segmented_control[0].set_value(option).run()
        assert not at.exception, at.exception
        assert at.segmented_control[0].value == option
        assert "km_mon" in at.session_state.fleet and "depot_arrival" in at.session_state.fleet


def test_day_stop_is_in_the_vehicles_view():
    """Arrival and departure can be changed in one view only: the day stop is part of "Vehicles"."""
    at = fleet_page()
    view = at.segmented_control[0]
    assert len(view.options) == 3 and "Day stops" not in view.options
    # The options in AppTest are shown without their icon, the value needs the whole label
    view.set_value(":material/local_shipping: Vehicles").run()
    assert not at.exception, at.exception
    editor = at.dataframe[0].proto                                 # the table editor of this view
    assert list(editor.column_order) == ["name", "type", "depot_arrival", "depot_departure", "stop_from",
                                         "stop_until", "battery_percent", "min_reserve_percent"]
    labels = json.loads(editor.columns)
    assert [labels[c]["label"] for c in ["stop_from", "stop_until"]] == ["Stop from", "Stop until"]


def test_overview_numbers():
    """Van 1 of the sample fleet: 55 % of 45 kWh, reserve 30 %, uses 20 kWh per 100 km."""
    overview = fleet_overview(get_fleet(), get_vehicle_types(), date(2026, 12, 1))   # a Tuesday
    van = overview.iloc[0]
    assert van["Van"] == "Van 1" and van["Depot"] == "18:00 – 07:00"
    assert van["Range"] == pytest.approx(56.25)        # (55 - 30) % of 45 kWh = 11.25 kWh / 0.2 kWh per km
    assert van["Next route"] == 60                    # Tuesday's km
    assert list(van["Week"]) == [70, 60, 60, 60, 65, 35, 0]
    # Winter mode: 25 % more per km -> 25 % less range
    cold = fleet_overview(get_fleet(), get_vehicle_types(), date(2026, 12, 1), factor=1.25)
    assert cold.iloc[0]["Range"] == pytest.approx(45)


def test_type_renames():
    """A type is found by its number: only the names that really changed are listed."""
    stored = get_vehicle_types()
    edited = stored.copy()
    edited.loc[0, "name"] = "VW ID. Buzz Cargo"
    edited.loc[1, "battery_kwh"] = 90.0            # a new number is not a new name
    edited.loc[3] = [None, "Cargo bike", 2.0, 3.0, 0.5]   # a new type has no number yet
    assert type_renames(stored, edited) == {"Small electric van": "VW ID. Buzz Cargo"}


def test_save_types():
    at = fleet_page()
    [b for b in at.button if b.label == "Save types"][0].click().run()
    assert not at.exception, at.exception
    assert any("Saved 3 vehicle types" in s.value for s in at.success)
    assert len(get_vehicle_types()) == 3


def test_csv_with_day_stop_and_without():
    """The day stop goes into the CSV file and back; an older file without it still loads."""
    fleet = get_fleet()
    fleet.loc[0, "stop_from"], fleet.loc[0, "stop_until"] = time(12, 0), time(13, 0)
    loaded, problem = fleet_from_csv(io.StringIO(fleet_to_csv(fleet)))
    assert problem is None
    assert loaded.loc[0, "stop_from"] == time(12, 0) and loaded.loc[1, "stop_until"] is None
    old_file = "Van,Type,Arrives,Leaves,Charge %,Reserve %,Mon,Tue,Wed,Thu,Fri,Sat,Sun\n" \
               "Van A,Small electric van,18:00,07:00,50,30,60,60,60,60,60,0,0\n"
    loaded, problem = fleet_from_csv(io.StringIO(old_file))
    assert problem is None and loaded.loc[0, "stop_from"] is None


def test_delete_a_van():
    """The button "Delete a van" (on a Mac the delete key does not delete rows in the table)."""
    at = fleet_page()
    at.multiselect(key="vans_to_delete").set_value(["Van 2"]).run()
    [b for b in at.button if b.label == "Delete"][0].click().run()
    assert not at.exception, at.exception
    assert list(at.session_state.fleet["name"]) == ["Van 1", "Transporter 1", "Tricycle 1"]
    assert "Deleted Van 2" in at.success[0].value
    [b for b in at.button if b.label == "Save changes"][0].click().run()
    assert list(get_fleet()["name"]) == ["Van 1", "Transporter 1", "Tricycle 1"]
