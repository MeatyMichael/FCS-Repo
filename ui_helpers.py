"""
ui_helpers.py - small helpers shared by all pages (role B, Cosmo).

This file helps define code used by all pages of the app (mainly for UI (user interface) and UE (user experience)).
It continues to be improved and adapted depending on the needs of the team.

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
Added with Claude on 29/30 Nov 2026: fleet_overview, the CSV functions and type_renames.
"""

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from daten import KM_COLUMNS, TZ, get_fleet, get_setting, get_tariffs

# The choices of "Vans leave with" on the Plan page: 0 = just the next tour plus the
# reserve (the rule of the linear program), or at least 50 %, 60 %, ..., 100 %
LEAVE_CHOICES = [0, 50, 60, 70, 80, 90, 100]


def init_state():
    """Puts the default values into st.session_state, but only once.

    Streamlit runs the whole script again on every click, so normal variables start fresh each time.
    st.session_state works like a dictionary and is shared by all pages.
    The fleet, the tariffs, the number of chargers and "Vans leave with" come from electricity_prices.db
    """

    defaults = {
        "plans": [],                  # filled by "Simulate tonight" on the Plan page
        "clock": None,                # simulated time on the Depot page
        "sim_start": None,            # when the simulation starts (first van plugged in)
        "pending_toasts": [],         # notifications to show after "+1 hour"
    }
    # Only set a value if the key is missing, so a click does not reset it
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    if "tariff_id" not in st.session_state:
        # The tariff chosen last time (table settings). If it was deleted since, take the first one.
        ids = [int(i) for i in get_tariffs()["tariff_id"]]
        saved = int(get_setting("selected_tariff", ids[0]))
        st.session_state.tariff_id = saved if saved in ids else ids[0]
    if "chargers" not in st.session_state:
        st.session_state.chargers = int(get_setting("num_charging_stations", 4))
    if "fleet" not in st.session_state:
        st.session_state.fleet = get_fleet()
    if "leave_with" not in st.session_state:
        # Saved in the table settings; rounded to the nearest choice of the slider (e.g. 83 -> 80)
        saved = float(get_setting("leave_with_percent", 0))
        st.session_state.leave_with = min(LEAVE_CHOICES, key=lambda choice: abs(choice - saved))


# The company profile (Company page). Stored in the table settings, like the tariff.
COMPANY_FIELDS = ["company_name", "depot_address", "contact_name", "contact_email", "contact_phone"]


def company():
    """The company profile as a dictionary, e.g. {"company_name": "Post Filiale St. Gallen", ...}.

    A field that was never filled in is an empty string "".
    """
    profile = {}
    for field in COMPANY_FIELDS:
        profile[field] = get_setting(field, "")
    return profile


def chosen_tariff():
    """The row of the table tariffs that is chosen in the sidebar."""
    tariffs = get_tariffs()
    return tariffs[tariffs["tariff_id"] == st.session_state.tariff_id].iloc[0]


def describe_tariff(tariff):
    """The tariff in one short sentence, e.g. for the sidebar."""
    text = f"+{tariff['surcharge_rp_kwh']:.1f} Rp./kWh on the exchange price"
    if not pd.isna(tariff["peak_surcharge_rp_kwh"]):
        text += (f", +{tariff['peak_surcharge_rp_kwh']:.1f} from "
                 f"{int(tariff['peak_start'])}:00 to {int(tariff['peak_end'])}:00")
    if tariff["source"] == "PLACEHOLDER":
        text += " (example values)"
    return text


def price_levels(prices):
    """'green', 'orange' or 'red' for each price: cheapest, middle or most expensive third.

    Like the traffic lights on a smart meter: the colours are relative to
    the hours shown, not fixed limits.
    """
    low = prices.quantile(1 / 3)
    high = prices.quantile(2 / 3)
    levels = []
    for price in prices:
        if price <= low:
            levels.append("green")
        elif price >= high:
            levels.append("red")
        else:
            levels.append("orange")
    return levels


def depot_window(fleet):
    """The full hours when ALL vans are in the depot: (arrive, leave), e.g. (19, 6).

    From the last arrival until the first departure. Times can be compared
    like numbers, so max() and min() work on them.
    """
    if fleet.empty:
        return 18, 7
    last_arrival = max(fleet["depot_arrival"])
    first_departure = min(fleet["depot_departure"])
    # 18:30 -> the first full hour is 19:00
    arrive = last_arrival.hour + 1 if last_arrival.minute > 0 else last_arrival.hour
    return min(arrive, 23), first_departure.hour  # a van back at 23:30 still counts from 23:00


def complete_rows(fleet):
    """Only the vans where every cell is filled in (new rows often are not yet)."""
    columns = [c for c in fleet.columns if c != "vehicle_id"]
    return fleet.dropna(subset=columns)


def with_types(fleet, types):
    """Add the battery, consumption and charger power of each van's type.

    merge() works like a lookup: the column type of the fleet is matched with
    the name of the vehicle type.
    """
    type_data = types.rename(columns={"name": "type"})
    type_data = type_data[["type", "battery_kwh", "consumption_kwh_100km", "charging_power_kw"]]
    return fleet.merge(type_data, on="type", how="left")


def type_renames(stored, edited):
    """{old name: new name} for every vehicle type that got a new name in the table.

    A type is found by its number (type_id), which never changes. The Fleet page
    uses this to give the vans in the table the new name of their type.
    """
    new_name = {}                            # type_id -> name in the edited table
    for type_id, name in zip(edited["type_id"], edited["name"]):
        if not pd.isna(type_id):             # new types have no number yet
            new_name[int(type_id)] = str(name).strip()
    renames = {}
    for type_id, old in zip(stored["type_id"], stored["name"]):
        if int(type_id) in new_name and new_name[int(type_id)] != old:
            renames[old] = new_name[int(type_id)]
    return renames


def route_kwh(van, day):
    """kWh a van needs for its route on `day`: km of that weekday x consumption.

    Works for one van (a row) and for the whole table at once.
    """
    km = van[KM_COLUMNS[day.weekday()]]
    return km * van["consumption_kwh_100km"] / 100


def plug_in_tonight(arrival):
    """Today's date at the arrival time, e.g. today 18:00 (Swiss time)."""
    today = datetime.now(TZ).date()
    return datetime.combine(today, arrival, tzinfo=TZ)


def next_departure(departure, after):
    """The first time `departure` happens after `after` (normally tomorrow morning)."""
    candidate = datetime.combine(after.date(), departure, tzinfo=TZ)
    if candidate <= after:
        candidate += timedelta(days=1)
    return candidate


def fleet_overview(fleet, types, day):
    """The fleet as a read-only table for the view "Overview" on the Fleet page.

    One row per complete van (added on 30 Nov 2026, created with Claude). Columns:
    Van, Type, Depot (e.g. "18:00 – 07:00"), Battery (%), Range (km the van can still
    drive before it reaches its reserve), Next route (km on `day`) and Week (the km of
    Monday to Sunday as a list, for the small bar chart).
    """
    vans = with_types(complete_rows(fleet), types)
    # kWh above the reserve, e.g. (55 % - 30 %) of 45 kWh = 11.25 kWh
    usable_kwh = (vans["battery_percent"] - vans["min_reserve_percent"]).clip(lower=0) / 100 * vans["battery_kwh"]
    return pd.DataFrame({
        "Van": vans["name"],
        "Type": vans["type"],
        "Depot": [f"{a:%H:%M} – {d:%H:%M}" for a, d in zip(vans["depot_arrival"], vans["depot_departure"])],
        "Battery": vans["battery_percent"],
        "Range": usable_kwh / vans["consumption_kwh_100km"] * 100,   # kWh / (kWh per km) = km
        "Next route": vans[KM_COLUMNS[day.weekday()]],
        "Week": vans[KM_COLUMNS].values.tolist(),
    })


# --- The fleet as a CSV file (Fleet page: download it, or load vans from Excel) ---
# Added on 29 Nov 2026 (created with Claude). The columns in the file have the same
# names as in the table on the Fleet page, so the file is easy to fill in by hand.
CSV_NAMES = {"name": "Van", "type": "Type", "depot_arrival": "Arrives", "depot_departure": "Leaves",
             "battery_percent": "Charge %", "min_reserve_percent": "Reserve %"}
CSV_NAMES.update(zip(KM_COLUMNS, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]))


def fleet_to_csv(fleet):
    """The fleet as the text of a CSV file, with the column names of the table."""
    table = fleet[list(CSV_NAMES)].rename(columns=CSV_NAMES)
    for column in ["Arrives", "Leaves"]:
        table[column] = [t.strftime("%H:%M") if not pd.isna(t) else "" for t in table[column]]
    return table.to_csv(index=False)


def _read_time(text):
    """"18:00" or "18:00:00" -> time(18, 0). Anything else -> None (an empty cell)."""
    for pattern in ["%H:%M", "%H:%M:%S"]:
        try:
            return datetime.strptime(str(text).strip(), pattern).time()
        except ValueError:
            pass
    return None


def fleet_from_csv(file):
    """Read vans from a CSV file, e.g. one made with fleet_to_csv() or saved from Excel.

    Returns (fleet, problem): the vans as the Fleet page needs them and None,
    or None and one sentence that says what is wrong with the file.
    Wrong values in single cells (e.g. "abc" as km) become empty cells,
    so the checks on the Fleet page point them out.
    """
    try:
        # sep=None: pandas finds out if the values are separated by "," or by ";"
        # (Excel in Switzerland saves CSV files with ";")
        table = pd.read_csv(file, sep=None, engine="python", dtype=str)
    except Exception:   # an empty or broken file raises different errors in pandas
        return None, "This file could not be read. Is it a CSV file?"
    table.columns = [str(name).strip() for name in table.columns]
    missing = [name for name in CSV_NAMES.values() if name not in table.columns]
    if missing:
        return None, "These columns are missing in the file: " + ", ".join(missing) + "."
    table = table.dropna(how="all")   # empty lines at the end, as Excel sometimes adds them
    if table.empty:
        return None, "The file has no vans in it."

    # Back to the column names of the database
    fleet = table[list(CSV_NAMES.values())].rename(columns={csv: ours for ours, csv in CSV_NAMES.items()})
    fleet["name"] = fleet["name"].str.strip()
    fleet["type"] = fleet["type"].str.strip()
    for column in ["depot_arrival", "depot_departure"]:
        fleet[column] = fleet[column].map(_read_time)
    for column in ["battery_percent", "min_reserve_percent"] + KM_COLUMNS:
        # "55,5" (decimal comma) also counts; text that is no number becomes empty
        fleet[column] = pd.to_numeric(fleet[column].str.replace(",", "."), errors="coerce")
    fleet.insert(0, "vehicle_id", float("nan"))   # new vans: the database numbers them when saving
    return fleet.reset_index(drop=True), None
