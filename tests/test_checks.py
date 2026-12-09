"""
Tests for check_fleet, check_vehicle_types and check_tariffs in checks.py.

AI notice: Tests generated with Claude (Anthropic) from the team's requirements; reviewed by Cosmo.
Run them with:  pytest tests/test_checks.py
"""

from datetime import time

import pandas as pd

from checks import check_fleet, check_tariffs, check_vehicle_types


def vehicle_types():
    """The three sample types from BuildDB.py."""
    return pd.DataFrame({
        "type_id": [1, 2, 3],
        "name": ["Small electric van", "Large electric transporter", "Electric tricycle"],
        "battery_kwh": [45.0, 80.0, 7.0],
        "consumption_kwh_100km": [20.0, 28.0, 8.0],
        "charging_power_kw": [11.0, 11.0, 3.7],
    })


def good_fleet():
    """Three vans like the sample fleet in BuildDB.py. Nothing is wrong here."""
    return pd.DataFrame({
        "vehicle_id": [1, 2, 3],
        "name": ["Van 1", "Transporter 1", "Tricycle 1"],
        "type": ["Small electric van", "Large electric transporter", "Electric tricycle"],
        "depot_arrival": [time(18, 0), time(17, 30), time(16, 0)],
        "depot_departure": [time(7, 0), time(6, 30), time(8, 0)],
        "battery_percent": [55.0, 60.0, 50.0],
        "min_reserve_percent": [30.0, 30.0, 25.0],
        "km_mon": [70.0, 110.0, 30.0],
        "km_tue": [60.0, 95.0, 25.0],
        "km_wed": [60.0, 95.0, 25.0],
        "km_thu": [60.0, 95.0, 25.0],
        "km_fri": [65.0, 100.0, 28.0],
        "km_sat": [35.0, 50.0, 15.0],
        "km_sun": [0.0, 0.0, 0.0],
    })


def test_good_fleet_has_no_errors():
    assert check_fleet(good_fleet(), vehicle_types()) == []


def test_percent_out_of_range():
    fleet = good_fleet()
    fleet.loc[2, "battery_percent"] = 120     # Tricycle 1: 120 % charged
    errors = check_fleet(fleet, vehicle_types())
    assert len(errors) == 1
    assert "Tricycle 1" in errors[0]


def test_missing_departure():
    fleet = good_fleet()
    fleet.loc[1, "depot_departure"] = None
    errors = check_fleet(fleet, vehicle_types())
    assert len(errors) == 1 and "Transporter 1" in errors[0]


def test_negative_km():
    fleet = good_fleet()
    fleet.loc[0, "km_wed"] = -5
    errors = check_fleet(fleet, vehicle_types())
    assert len(errors) == 1 and "Van 1" in errors[0]


def test_route_too_long_for_the_battery():
    fleet = good_fleet()
    fleet.loc[1, "km_fri"] = 250                 # 250 km x 28 / 100 = 70 kWh, usable 56 kWh
    errors = check_fleet(fleet, vehicle_types())
    assert len(errors) == 1 and "Transporter 1" in errors[0]


def test_unknown_type():
    fleet = good_fleet()
    fleet.loc[2, "type"] = "Cargo bike"          # not in the table of types
    errors = check_fleet(fleet, vehicle_types())
    assert len(errors) == 1 and "Tricycle 1" in errors[0]


def test_duplicate_names():
    fleet = good_fleet()
    fleet.loc[2, "name"] = "Van 1"
    errors = check_fleet(fleet, vehicle_types())
    assert len(errors) >= 1
    assert any("Van 1" in e for e in errors)


def test_two_problems_two_messages():
    fleet = good_fleet()
    fleet.loc[0, "battery_percent"] = -10     # rule 3
    fleet.loc[2, "km_sat"] = 100                 # rule 6: 8 kWh, only 5.25 kWh usable
    assert len(check_fleet(fleet, vehicle_types())) == 2


# --- check_vehicle_types ---------------------------------------------------------

def test_good_types():
    types = vehicle_types()
    assert check_vehicle_types(types, types, [good_fleet()]) == []


def test_new_type_is_fine():
    new = pd.DataFrame([{"type_id": None, "name": "VW ID. Buzz Cargo", "battery_kwh": 77.0,
                         "consumption_kwh_100km": 22.0, "charging_power_kw": 11.0}])
    edited = pd.concat([vehicle_types(), new], ignore_index=True)
    assert check_vehicle_types(edited, vehicle_types(), [good_fleet()]) == []


def test_type_needs_a_name_and_numbers_above_0():
    edited = vehicle_types()
    edited.loc[1, "name"] = " "                    # rule 1
    edited.loc[2, "charging_power_kw"] = 0         # rule 2
    edited.loc[0, "battery_kwh"] = None            # rule 2: an empty cell
    errors = check_vehicle_types(edited, vehicle_types(), [good_fleet()])
    assert len(errors) == 3
    assert any("Row 2" in e for e in errors)
    assert any("Electric tricycle" in e and "charging power" in e for e in errors)
    assert any("Small electric van" in e and "battery" in e for e in errors)


def test_two_types_with_the_same_name():
    edited = vehicle_types()
    edited.loc[2, "name"] = "Small electric van "  # the space at the end does not count
    errors = check_vehicle_types(edited, vehicle_types(), [good_fleet()])
    assert len(errors) == 2 and all("two types have this name" in e for e in errors)


def test_type_in_use_cannot_be_deleted():
    edited = vehicle_types().drop(index=2)         # delete the tricycle type
    errors = check_vehicle_types(edited, vehicle_types(), [good_fleet()])
    assert len(errors) == 1 and "Tricycle 1" in errors[0]


def test_unused_type_can_be_deleted():
    fleet = good_fleet()
    fleet = fleet[fleet["type"] != "Electric tricycle"]   # nobody uses the tricycle type
    edited = vehicle_types().drop(index=2)
    assert check_vehicle_types(edited, vehicle_types(), [fleet]) == []


def test_van_that_is_not_saved_yet_counts_too():
    saved = good_fleet()
    saved = saved[saved["type"] != "Electric tricycle"]   # saved fleet: no tricycle
    table = good_fleet()                                  # but the table being edited has one
    edited = vehicle_types().drop(index=2)
    errors = check_vehicle_types(edited, vehicle_types(), [saved, table])
    assert len(errors) == 1 and "Tricycle 1" in errors[0]


def test_keep_at_least_one_type():
    edited = vehicle_types().iloc[0:0]             # all rows deleted
    assert check_vehicle_types(edited, vehicle_types(), []) == ["Keep at least one vehicle type."]


# --- check_tariffs (Company page) ---------------------------------------------------------

def tariffs():
    """The three example tariffs from BuildDB.py."""
    return pd.DataFrame({
        "tariff_id": [1, 2, 3],
        "name": ["Exchange price only", "Standard", "High tariff"],
        "surcharge_rp_kwh": [0.0, 15.0, 12.0],
        "peak_surcharge_rp_kwh": [None, None, 18.0],
        "peak_start": [None, None, 7.0],
        "peak_end": [None, None, 20.0],
    })


def test_good_tariffs():
    assert check_tariffs(tariffs(), 2) == []


def test_new_tariff_is_fine():
    edited = tariffs()
    edited.loc[3] = [None, "EW Muster business", 14.2, 19.5, 6, 22]   # a new row has no number yet
    assert check_tariffs(edited, 2) == []


def test_tariff_needs_a_name_and_a_surcharge():
    edited = tariffs()
    edited.loc[0, "name"] = "  "
    edited.loc[1, "surcharge_rp_kwh"] = None
    edited.loc[2, "surcharge_rp_kwh"] = -1
    errors = check_tariffs(edited, 2)
    assert errors == ["Row 1: the tariff needs a name",
                      "Standard: the surcharge must be filled in (0 or more)",
                      "High tariff: the surcharge must be filled in (0 or more)"]


def test_two_tariffs_with_the_same_name():
    edited = tariffs()
    edited.loc[2, "name"] = "Standard "            # spaces at the end do not make it different
    assert len(check_tariffs(edited, 2)) == 2      # one message for each of the two rows


def test_peak_needs_all_three_or_none():
    edited = tariffs()
    edited.loc[1, "peak_start"] = 7                # "from" without surcharge and "until"
    errors = check_tariffs(edited, 2)
    assert len(errors) == 1 and errors[0].startswith("Standard: a peak tariff needs")


def test_peak_hours_in_the_right_order():
    edited = tariffs()
    edited.loc[2, ["peak_start", "peak_end"]] = [20, 7]   # "from" after "until"
    assert len(check_tariffs(edited, 2)) == 1
    edited.loc[2, ["peak_start", "peak_end"]] = [7.5, 20]  # not a whole hour
    assert len(check_tariffs(edited, 2)) == 1
    edited.loc[2, ["peak_start", "peak_end"]] = [0, 24]    # the whole day is allowed
    assert check_tariffs(edited, 2) == []


def test_chosen_tariff_cannot_be_deleted():
    edited = tariffs().drop(index=1)               # "Standard" is chosen in the sidebar
    errors = check_tariffs(edited, 2)
    assert errors == ["The tariff chosen in the sidebar cannot be deleted. Choose another one there first."]
    assert check_tariffs(edited, 3) == []          # another tariff may be deleted


def test_keep_at_least_one_tariff():
    assert check_tariffs(tariffs().iloc[0:0], 2) == ["Keep at least one tariff."]


# --- The day stop (rule 7) ---
def test_day_stop_is_fine():
    fleet = good_fleet()
    fleet["stop_from"] = [time(12, 0), None, None]
    fleet["stop_until"] = [time(13, 0), None, None]
    assert check_fleet(fleet, vehicle_types()) == []


def test_day_stop_needs_both_times():
    fleet = good_fleet()
    fleet["stop_from"] = [time(12, 0), None, None]
    fleet["stop_until"] = [None, None, None]
    errors = check_fleet(fleet, vehicle_types())
    assert len(errors) == 1 and "Van 1" in errors[0] and "both times" in errors[0]


def test_day_stop_must_be_between_leaving_and_coming_back():
    fleet = good_fleet()
    fleet["stop_from"] = [time(19, 0), None, None]    # Van 1 is already back at 18:00
    fleet["stop_until"] = [time(20, 0), None, None]
    errors = check_fleet(fleet, vehicle_types())
    assert len(errors) == 1 and "Van 1" in errors[0] and "between leaving (07:00)" in errors[0]


def test_day_stop_lets_a_longer_day_fit():
    # Van 1: 45 kWh, 30 % reserve -> 31.5 kWh usable = 157 km. 200 km do not fit into one tour,
    # but with a stop 12:00-13:00 the day is two tours of 5 hours, 100 km each.
    fleet = good_fleet()
    fleet.loc[0, "km_mon"] = 200
    assert any("Van 1" in e for e in check_fleet(fleet, vehicle_types()))
    fleet["stop_from"] = [time(12, 0), None, None]
    fleet["stop_until"] = [time(13, 0), None, None]
    assert check_fleet(fleet, vehicle_types()) == []
