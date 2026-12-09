"""
Tests for the database functions in daten.py (fleet, tariffs and prices).

AI notice: Tests generated with Claude (Anthropic) from the team's requirements; reviewed by Cosmo.
Run them with:  pytest tests/test_daten.py
"""

import sqlite3
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import daten


def test_sample_fleet_is_created():
    fleet = daten.get_fleet()
    assert list(fleet["name"]) == ["Van 1", "Van 2", "Transporter 1", "Tricycle 1"]
    assert fleet.loc[0, "km_mon"] == 70


def test_saved_fleet_comes_back():
    fleet = daten.get_fleet()
    fleet.loc[0, "km_fri"] = 99
    new_van = fleet.iloc[[3]].copy()
    new_van["vehicle_id"] = np.nan       # a new row from the table editor has no number
    new_van["name"] = "Tricycle 2"
    fleet = pd.concat([fleet, new_van], ignore_index=True)

    daten.save_fleet(fleet, daten.get_vehicle_types())
    again = daten.get_fleet()
    assert len(again) == 5
    assert again.loc[0, "km_fri"] == 99
    assert again.loc[4, "name"] == "Tricycle 2" and again.loc[4, "vehicle_id"] == 5


def test_saved_vehicle_types_come_back():
    types = daten.get_vehicle_types()
    types.loc[0, "name"] = "VW ID. Buzz Cargo"     # a new name for type 1
    types.loc[0, "battery_kwh"] = 77.0
    new = pd.DataFrame([{"type_id": np.nan, "name": "Cargo bike", "battery_kwh": 2.0,
                         "consumption_kwh_100km": 3.0, "charging_power_kw": 0.5}])
    daten.save_vehicle_types(pd.concat([types, new], ignore_index=True))

    again = daten.get_vehicle_types()
    assert list(again["name"]) == ["VW ID. Buzz Cargo", "Large electric transporter", "Electric tricycle",
                                   "Cargo bike"]
    assert again.loc[0, "battery_kwh"] == 77.0 and again.loc[3, "type_id"] == 4
    # The vans keep their type by its number, so Van 1 now shows the new name
    assert daten.get_fleet().loc[0, "type"] == "VW ID. Buzz Cargo"

    # Without the cargo bike in the table (no van uses it), it is deleted
    daten.save_vehicle_types(again.iloc[:3])
    assert list(daten.get_vehicle_types()["type_id"]) == [1, 2, 3]


def test_saved_tariffs_come_back():
    """save_tariffs() (Company page): numbers stay, new rows are added, missing rows are deleted."""
    tariffs = daten.get_tariffs()
    assert list(tariffs["source"]) == ["-", "PLACEHOLDER", "PLACEHOLDER"]   # the examples of BuildDB.py
    tariffs.loc[1, "surcharge_rp_kwh"] = 16.4                    # the real surcharge of the utility
    new = pd.DataFrame([{"tariff_id": np.nan, "name": "Night tariff", "surcharge_rp_kwh": 9.0,
                         "peak_surcharge_rp_kwh": 21.0, "peak_start": 6.0, "peak_end": 22.0}])
    daten.save_tariffs(pd.concat([tariffs, new], ignore_index=True))

    again = daten.get_tariffs()
    assert list(again["tariff_id"]) == [1, 2, 3, 4]
    assert list(again["source"]) == ["-", "OWN", "PLACEHOLDER", "OWN"]   # changed or new: OWN
    assert again.loc[1, "surcharge_rp_kwh"] == 16.4
    assert again.loc[3, "peak_start"] == 6 and again.loc[3, "peak_end"] == 22
    # The new tariff is used for the prices: 21 Rp. extra from 6:00 until 22:00, else 9 Rp.
    day = datetime.now(daten.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    market = daten.get_market_prices(day, day + timedelta(days=1))
    surcharge = (daten.get_prices(4, day, day + timedelta(days=1))["rp_kwh"] - market["market_rp"]).round(1)
    assert surcharge[5] == 9 and surcharge[6] == 21 and surcharge[21] == 21 and surcharge[22] == 9

    # Without the first row it is deleted
    daten.save_tariffs(again.iloc[1:])
    assert list(daten.get_tariffs()["tariff_id"]) == [2, 3, 4]


def test_temperatures_from_the_weather_table():
    start = datetime(2026, 12, 1, 0, 0, tzinfo=daten.TZ)
    assert daten.get_temperatures(start, start + timedelta(days=1)).empty   # no table weather yet
    connection = sqlite3.connect(daten.DATABASE)
    connection.execute("CREATE TABLE weather (time_utc TEXT, temperature REAL, is_forecast INTEGER)")
    connection.executemany("INSERT INTO weather VALUES (?, ?, ?)",
                           [("2026-11-30 22:00", -1.0, 1), ("2026-11-30 23:00", -2.0, 1),
                            ("2026-12-01 23:00", 3.0, 1)])
    connection.commit()
    connection.close()
    temperatures = daten.get_temperatures(start, start + timedelta(days=1))
    # 23:00 UTC on 30 Nov is midnight in Switzerland, so it is the first hour of 1 Dec
    assert list(temperatures) == [-2.0]
    assert temperatures.index[0] == start


def test_high_tariff_surcharge():
    day = datetime.now(daten.TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    market = daten.get_market_prices(day, day + timedelta(days=1))
    prices = daten.get_prices(3, day, day + timedelta(days=1))   # 12 Rp., 18 Rp. from 7 to 20 h
    surcharge = (prices["rp_kwh"] - market["market_rp"]).round(1)
    assert surcharge[3] == 12 and surcharge[7] == 18 and surcharge[19] == 18 and surcharge[20] == 12


# --- The ML forecast in the price list ---------------------------------------------------

def test_ml_forecast_fills_the_hours_after_the_real_prices():
    """Hours with a real price use it; the hours after that use the newest ML forecast."""
    assert daten.ml_forecast_until() is None                     # the empty test database has no forecast yet
    connection = sqlite3.connect(daten.DATABASE)
    connection.execute("CREATE TABLE prices_ch (time_utc TEXT, price_rp_kwh REAL)")
    connection.executemany("INSERT INTO prices_ch VALUES (?, ?)",
                           [("2026-12-01 10:00", 10.0), ("2026-12-01 11:00", 11.0)])
    # Two runs of ml_model.py: the newer one (created later) must win
    connection.executemany("INSERT INTO predictions VALUES (?, ?, ?)",
                           [("2026-11-29 12:00", "2026-12-01 12:00", 99.0),
                            ("2026-11-30 12:00", "2026-12-01 12:00", 12.5)])
    connection.commit()
    connection.close()

    start = pd.Timestamp("2026-12-01 10:00", tz="UTC").tz_convert(daten.TZ)
    prices = daten.get_market_prices(start, start + pd.Timedelta(hours=3))
    assert list(prices["market_rp"]) == [10.0, 11.0, 12.5]
    assert list(prices["is_forecast"]) == [False, False, True]
    assert daten.ml_forecast_until() == pd.Timestamp("2026-12-01 12:00", tz="UTC")


def test_day_stop_is_saved():
    """The day stop: empty for the sample vans, and it comes back after saving."""
    from datetime import time
    fleet = daten.get_fleet()
    assert fleet["stop_from"].isna().all() and fleet["stop_until"].isna().all()
    fleet.loc[0, "stop_from"], fleet.loc[0, "stop_until"] = time(12, 0), time(13, 30)
    daten.save_fleet(fleet, daten.get_vehicle_types())
    again = daten.get_fleet()
    assert again.loc[0, "stop_from"] == time(12, 0) and again.loc[0, "stop_until"] == time(13, 30)
    assert again.loc[1, "stop_from"] is None


def test_old_database_gets_the_day_stop_columns():
    """The table vehicles as BuildDB.py makes it has no day stop columns: daten.py adds them."""
    connection = sqlite3.connect(daten.DATABASE)
    daten.BuildDB.create_app_tables(connection)       # the table vehicles as BuildDB.py makes it
    connection.commit()
    connection.close()
    fleet = daten.get_fleet()
    assert "stop_from" in fleet and fleet["stop_until"].isna().all()


def test_new_database_starts_without_vans(monkeypatch):
    """A new user starts with an empty fleet, the sample comes with a button."""
    monkeypatch.setattr(daten, "START_EMPTY", True)
    assert daten.get_fleet().empty
    daten.load_sample_fleet()                       # the button "Load the sample fleet"
    fleet = daten.get_fleet()
    assert list(fleet["name"]) == ["Van 1", "Van 2", "Transporter 1", "Tricycle 1"]
    assert fleet.loc[0, "km_mon"] == 70
    assert len(daten.get_fleet()) == 4              # only emptied once, not every time


def test_own_vans_are_never_emptied(monkeypatch):
    fleet = daten.get_fleet()                       # an older database that still has the sample
    fleet.loc[0, "name"] = "Our van"                # somebody changed the fleet
    daten.save_fleet(fleet, daten.get_vehicle_types())
    monkeypatch.setattr(daten, "START_EMPTY", True)
    assert list(daten.get_fleet()["name"])[0] == "Our van"


def test_sample_fleet_brings_back_a_deleted_type():
    fleet = daten.get_fleet()
    daten.save_fleet(fleet.iloc[:0], daten.get_vehicle_types())     # no vans
    types = daten.get_vehicle_types()
    daten.save_vehicle_types(types[types["name"] != "Electric tricycle"])
    daten.load_sample_fleet()
    fleet = daten.get_fleet()
    assert len(fleet) == 4
    assert fleet.loc[3, "type"] == "Electric tricycle"
