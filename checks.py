"""
checks.py - input checks for the fleet table, the vehicle types and the tariffs.

AI notice: Idea and requirements by the team; code and comments generated with Claude (Anthropic); tested in
the running app, reviewed and commented by Cosmo.
Test: `pytest tests/test_checks.py`.
"""

import pandas as pd  # pd.isna(value) is True for an empty cell

from daten import KM_COLUMNS  # ["km_mon", "km_tue", ..., "km_sun"]


def check_fleet(fleet, types):  # the check of the fleet table. It needs the fleet and vehicle types
    """Check the fleet table and return one error message per problem.

    An empty list means everything is fine. The page shows each message with
    st.error(...), and the fleet is only saved and planned when the list is empty.

    fleet: one row per van with the columns name, type, depot_arrival,
        depot_departure, battery_percent, min_reserve_percent and the
        seven km columns in KM_COLUMNS (percentages are numbers from 0 to 100).
    types: the vehicle types with the columns name, battery_kwh,
        consumption_kwh_100km, charging_power_kw.

    Rules (one message per broken rule and van):
        1. Every van needs a name, and no two vans may have the same name.
        2. type must be one of the names in types.
        3. battery_percent and min_reserve_percent must be between 0 and 100.
        4. depot_arrival and depot_departure must be filled in.
        5. All seven km values must be filled in and not negative.
        6. The longest route must fit into the battery above the reserve:
               longest km x consumption_kwh_100km / 100
               must not be more than  battery_kwh x (100 - reserve) / 100
           Check rule 6 only if rules 2, 3 and 5 are fine for this van.
           With a day stop only the longer of the two tours of the day counts.
        7. The day stop (stop_from, stop_until) is optional. If it is
           used, both times are filled in, and leaving < stop_from < stop_until < coming back.
        (Empty cells in pandas are NaN or None: use pd.isna(value) to test.)

    Every message must contain the van's name, e.g.
        "Transporter 1: 250 km need 70.0 kWh, but only 56.0 kWh are usable"
    A van without a name is named by its row instead: "Row 3: ...".

    Example:
        A fleet where only Tricycle 1 has battery_percent 120 returns
        exactly one message, and "Tricycle 1" is in it.
    """
    errors = []
    type_names = list(types["name"])     # e.g. ["Small electric van", ...]
    type_of = types.set_index("name")    # look up a type by its name:
    #   type_of.loc["Electric tricycle", "battery_kwh"] is 7.0
    all_names = list(fleet["name"])      # to find names that appear twice

    row = 0  # a row counter for vans without a name
    for _, van in fleet.iterrows():      # one van (one row of the table) at a time
        row = row + 1                    # 1, 2, 3 ... for vans without a name
        ok = True                        # False if rule 2, 3 or 5 breaks (rule 6 needs them)

        # Rule 1: a name, and no name twice
        name = van["name"]
        if pd.isna(name) or str(name).strip() == "":
            errors.append(f"Row {row}: the van needs a name")
            name = f"Row {row}"          # so the next messages still say which van
        elif all_names.count(name) > 1:
            errors.append(f"{name}: two vans have this name")

        # Rule 2: a known vehicle type
        if pd.isna(van["type"]) or van["type"] not in type_names:
            errors.append(f"{name}: unknown type ({van['type']})")
            ok = False

        # Rule 3: charge and reserve between 0 and 100 %
        charge = van["battery_percent"]  # battery level
        reserve = van["min_reserve_percent"]
        # empty or not (a number between 0 and 100)
        if pd.isna(charge) or pd.isna(reserve) or not (0 <= charge <= 100 and 0 <= reserve <= 100):
            errors.append(f"{name}: charge and reserve must be between 0 and 100 %")
            ok = False

        # Rule 4: arrival and departure filled in
        if pd.isna(van["depot_arrival"]) or pd.isna(van["depot_departure"]):
            errors.append(f"{name}: arrival and departure must be filled in")

        # Rule 5: km for all seven weekdays, none negative
        km = van[KM_COLUMNS]             # the seven km values of this van
        if km.isna().any() or (km < 0).any():
            errors.append(f"{name}: every weekday needs km (0 or more)")
            ok = False

        # Rule 6: the longest route must fit into the battery above the reserve
        if ok:
            longest = km.max() * longest_part(van)   # with a day stop: the longer tour of the day
            need = longest * type_of.loc[van["type"], "consumption_kwh_100km"] / 100
            usable = type_of.loc[van["type"], "battery_kwh"] * (100 - reserve) / 100
            if need > usable:
                errors.append(f"{name}: {longest:.0f} km need {need:.1f} kWh, "
                              f"but only {usable:.1f} kWh are usable")

        # Rule 7: the day stop, if there is one
        stop_from, stop_until = van.get("stop_from"), van.get("stop_until")   # None if the column is missing
        # departure in the morning and arrival in the evening
        leave, back = van["depot_departure"], van["depot_arrival"]
        if pd.isna(stop_from) != pd.isna(stop_until):
            errors.append(f"{name}: the day stop needs both times, or none")
        elif not pd.isna(stop_from) and not pd.isna(leave) and not pd.isna(back):
            # times can be compared like numbers: 07:00 < 12:00 < 13:00 < 18:00
            if not leave < stop_from < stop_until < back:
                errors.append(f"{name}: the day stop must lie between leaving ({leave:%H:%M}) "
                              f"and coming back ({back:%H:%M})")
    return errors


def _minutes(t):
    """time(12, 30) -> 750 minutes after midnight."""
    return t.hour * 60 + t.minute


def longest_part(van):
    """1.0, or with a day stop the share of the day's km on the longer of its two tours.

    The km are split by driving time, as in ladeplanung.vehicle_hours(): out 07:00-12:00 and
    13:00-18:00 = 5 and 5 hours, so the longer tour has 0.5 of the km.
    """
    stop_from, stop_until = van.get("stop_from"), van.get("stop_until")
    leave, back = van["depot_departure"], van["depot_arrival"]
    if any(pd.isna(t) for t in [stop_from, stop_until, leave, back]) or not leave < stop_from < stop_until < back:
        return 1.0   # no day stop (or a wrong one: rule 7 says so)
    before = _minutes(stop_from) - _minutes(leave)
    after = _minutes(back) - _minutes(stop_until)
    return max(before, after) / (before + after)


def check_vehicle_types(edited, stored, fleets):
    """Check the table of vehicle types and return one error message per problem.

    An empty list means everything is fine, and only then can the types be saved.

    edited: the types as the user changed them, with the columns type_id (empty for
        a new type), name, battery_kwh, consumption_kwh_100km, charging_power_kw.
    stored: the types as they are in the database right now.
    fleets: a list of fleet tables whose vans need their type: the saved fleet and
        the table that is being edited (it may hold vans that are not saved yet).

    Rules:
        1. Every type needs a name, and no two types may have the same name.
        2. Battery, consumption and charging power must be filled in and more than 0.
        3. A type that a van still uses cannot be deleted.
        4. At least one type must be left.
    """
    if len(edited) == 0:
        return ["Keep at least one vehicle type."]                 # rule 4

    errors = []  # list of messages
    names = [str(name).strip() for name in edited["name"] if not pd.isna(name)]
    numbers = {"battery_kwh": "battery", "consumption_kwh_100km": "consumption",
               "charging_power_kw": "charging power"}

    row = 0
    for _, vehicle_type in edited.iterrows():
        row = row + 1
        # Rule 1: a name, and no name twice
        name = vehicle_type["name"]
        if pd.isna(name) or str(name).strip() == "":
            errors.append(f"Row {row}: the type needs a name")
            name = f"Row {row}"
        elif names.count(str(name).strip()) > 1:
            errors.append(f"{name}: two types have this name")
        # Rule 2: the three numbers
        for column, label in numbers.items():
            value = vehicle_type[column]
            if pd.isna(value) or value <= 0:
                errors.append(f"{name}: the {label} must be more than 0")

    # Rule 3: a deleted type (in the database, but no longer in the table) must not be used
    # The type numbers that are still in the edited table
    kept = [int(i) for i in edited["type_id"].dropna()]
    for _, vehicle_type in stored.iterrows():
        if int(vehicle_type["type_id"]) in kept:
            continue
        # Collect the names of all vans (in any fleet table) that still use this deleted type
        vans = []
        for fleet in fleets:
            for van, type_name in zip(fleet["name"], fleet["type"]):
                if type_name == vehicle_type["name"] and str(van) not in vans:
                    vans.append(str(van))
        if vans:
            errors.append(f"{vehicle_type['name']} is still used by {', '.join(vans)}. "
                          "Give these vans another type (and press Save changes) before deleting it.")
    return errors


def check_tariffs(edited, chosen_id):
    """Check the table of tariffs (Company page) and return one error message per problem.

    An empty list means everything is fine, and only then can the tariffs be saved.

    edited: the tariffs as the user changed them, with the columns tariff_id (empty for
        a new tariff), name, surcharge_rp_kwh, peak_surcharge_rp_kwh, peak_start, peak_end.
    chosen_id: the tariff that is chosen in the sidebar right now.

    Rules:
        1. Every tariff needs a name, and no two tariffs may have the same name.
        2. The surcharge must be filled in and at least 0 (0 = the exchange price only).
        3. A peak tariff needs all three: the peak surcharge (at least 0), "from" and "until"
           as whole hours with 0 <= from < until <= 24. Or none of the three: no peak tariff.
        4. The tariff chosen in the sidebar cannot be deleted.
        5. At least one tariff must be left.
    """
    if len(edited) == 0:
        return ["Keep at least one tariff."]                        # rule 5

    errors = []
    names = [str(name).strip() for name in edited["name"] if not pd.isna(name)]
    peak_columns = ["peak_surcharge_rp_kwh", "peak_start", "peak_end"]

    row = 0
    for _, tariff in edited.iterrows():
        row = row + 1
        # Rule 1: a name, and no name twice
        name = tariff["name"]
        if pd.isna(name) or str(name).strip() == "":
            errors.append(f"Row {row}: the tariff needs a name")
            name = f"Row {row}"
        elif names.count(str(name).strip()) > 1:
            errors.append(f"{name}: two tariffs have this name")
        # Rule 2: the surcharge
        if pd.isna(tariff["surcharge_rp_kwh"]) or tariff["surcharge_rp_kwh"] < 0:
            errors.append(f"{name}: the surcharge must be filled in (0 or more)")
        # Rule 3: all three peak columns, or none of them
        filled = [not pd.isna(tariff[column]) for column in peak_columns]
        if any(filled) and not all(filled):
            errors.append(f"{name}: a peak tariff needs the peak surcharge, “from” and “until” "
                          "(or leave all three empty)")
        elif all(filled):
            # All three peak columns are filled: check the surcharge and that the peak hours make sense
            start, end = tariff["peak_start"], tariff["peak_end"]
            if tariff["peak_surcharge_rp_kwh"] < 0:
                errors.append(f"{name}: the peak surcharge must be 0 or more")
            if start != int(start) or end != int(end) or not 0 <= start < end <= 24:
                errors.append(f"{name}: the peak hours must be whole hours, “from” before “until”, "
                              "between 0 and 24")

    # Rule 4: the tariff chosen in the sidebar must still be there
    kept = [int(i) for i in edited["tariff_id"].dropna()]
    if chosen_id not in kept:
        errors.append("The tariff chosen in the sidebar cannot be deleted. Choose another one there first.")
    return errors  # returns the list
