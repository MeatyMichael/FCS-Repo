"""
Page 2 · Fleet - the vehicles, editable like a spreadsheet (role B, Cosmo).

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
The vans are read from and saved to the tables vehicles and schedule in
electricity_prices.db. The input checks are in checks.py.
Since 29/30 Nov 2026 (added with Claude): a read-only Overview and two views to edit
(vehicles / weekly routes), sort by clicking a column name, "Add a van" button, and
download / load the fleet as a CSV file. Since 30 Nov 2026 (added with Claude): the
vehicle types (battery, consumption, charging power) can be added and changed, and with
winter mode on, Range and the summary use tomorrow's temperature. Since 1 Dec 2026 (added
with Claude): a third view to edit the day stop (a van comes back during the day).
Redesigned with Claude on 1 Dec 2026 (Cosmo's design brief): the page header of design.py.
Changed with Claude on 2 Dec 2026 (Cosmo: arrival and departure could be changed in two views): the view
"Day stops" is gone; its two columns "Stop from" / "Stop until" (the day stop) are now in the view "Vehicles".
Later on 2 Dec 2026 (with Claude): a "Delete a van" button (on a Mac the delete key does not delete rows in the
table), and while there are no vehicles a button "Load the sample fleet" (a new database starts empty).
"""

from datetime import datetime, time, timedelta

import pandas as pd
import streamlit as st

from checks import check_fleet, check_vehicle_types
from daten import KM_COLUMNS, TZ, get_fleet, get_vehicle_types, save_fleet, save_vehicle_types
from design import badge, page_header
from ui_helpers import (complete_rows, fleet_from_csv, fleet_overview, fleet_to_csv, init_state, load_sample,
                        no_fleet_yet, route_kwh, type_renames, winter_mode_factors, with_types)

init_state()
types = get_vehicle_types()

vehicles = len(st.session_state.fleet.dropna(subset=["name"]))
page_header("Fleet", subtitle="Your vehicles and their usual week (km per weekday). Each evening, update how full "
                              "each battery is. Changes count right away; **Save changes** keeps them for next time.",
            status=badge(f"{vehicles} vehicles", "info", "local_shipping"))

# A message from the last click on Save (shown once, after the page reloads)
if "fleet_message" in st.session_state:
    st.success(st.session_state.pop("fleet_message"))

# The table editor below needs a fixed starting table (fleet_base). Streamlit keeps the
# user's edits under the key "fleet_editor", so the start is only set again when the
# editor starts fresh (first visit, or after Save / Undo).
if "fleet_editor" not in st.session_state:
    st.session_state.fleet_base = st.session_state.fleet.copy()


# Three views of the same table. "Overview" is read-only and easy to read (no edit
# icons, battery bars, a small chart of the week). The two other views are for changes;
# together their 13 columns were too wide for the screen, so they are split in two.
OVERVIEW = ":material/dashboard: Overview"
EDIT_VEHICLES = ":material/local_shipping: Vehicles"
VIEWS = {
    OVERVIEW: None,
    # Since 2 Dec 2026 (with Claude): the optional day stop is part of this view, so arrival and departure
    # can be changed in one place only
    EDIT_VEHICLES: ["name", "type", "depot_arrival", "depot_departure", "stop_from", "stop_until",
                    "battery_percent", "min_reserve_percent"],
    ":material/route: Weekly routes (km)": ["name"] + KM_COLUMNS,
}
if st.session_state.get("fleet_view") not in VIEWS:   # e.g. the old view "Day stops" from before 2 Dec 2026
    st.session_state.pop("fleet_view", None)


def start_editor_again():
    """Show st.session_state.fleet in a fresh table editor (after Add, Load, Save or Undo)."""
    st.session_state.fleet_base = st.session_state.fleet.copy()
    st.session_state.pop("fleet_editor", None)   # the editor starts again from fleet_base


def add_van():
    """Add a van at the end of the table. It is only saved with Save changes."""
    fleet = st.session_state.fleet.reset_index(drop=True)
    number = len(fleet) + 1
    while f"Van {number}" in set(fleet["name"]):   # find a name that nobody has yet
        number += 1
    new_van = {"vehicle_id": float("nan"), "name": f"Van {number}", "type": types["name"].iloc[0],
               "depot_arrival": time(18, 0), "depot_departure": time(7, 0), "stop_from": None, "stop_until": None,
               "battery_percent": 50, "min_reserve_percent": 30}
    new_van.update({column: 0 for column in KM_COLUMNS})   # no route yet: the user types the km in
    fleet.loc[len(fleet)] = pd.Series(new_van)
    st.session_state.fleet = fleet
    start_editor_again()
    st.session_state.fleet_view = EDIT_VEHICLES   # open the view where the new van can be filled in


def delete_vans():
    """Delete the vans chosen in "Delete a van". Like a new van, this is only saved with Save changes."""
    gone = st.session_state.pop("vans_to_delete", [])
    st.session_state.fleet = st.session_state.fleet[~st.session_state.fleet["name"].isin(gone)].reset_index(drop=True)
    start_editor_again()
    st.session_state.fleet_message = f"Deleted {', '.join(gone)}. Press Save changes to keep it."


# on_change: the edits so far go into the new view as well (see start_editor_again)
view = st.segmented_control("Show", list(VIEWS), default=list(VIEWS)[0], required=True, key="fleet_view",
                            label_visibility="collapsed", on_change=start_editor_again)

# width in pixels, chosen so that both views fill the width of the page
columns = {
    "vehicle_id": None,  # None hides the column: the database needs the number, the user does not
    "name": st.column_config.TextColumn("Van", required=True, width=110),
    "type": st.column_config.SelectboxColumn("Type", options=list(types["name"]), required=True, width=190),
    "depot_arrival": st.column_config.TimeColumn("Arrives", format="HH:mm", default=time(18, 0), width=85,
                                                 help="When the van comes back in the evening."),
    "depot_departure": st.column_config.TimeColumn("Leaves", format="HH:mm", default=time(7, 0), width=85,
                                                   help="When the van leaves in the morning."),
    # The day stop (1 Dec 2026): empty = the van stays out all day (since 2 Dec 2026 in the view "Vehicles")
    "stop_from": st.column_config.TimeColumn(
        "Stop from", format="HH:mm", width=105,
        help="Optional day stop: the van comes back to the depot during the day, e.g. for lunch or to restock, "
             "and can charge there. Leave both stop cells empty if it stays out all day."),
    "stop_until": st.column_config.TimeColumn(
        "Stop until", format="HH:mm", width=105,
        help="Day stop: when it leaves again. Only full hours in between count for charging."),
    # format "%d %%" shows 55 as "55 %" (%% is how a % sign is written in a format)
    "battery_percent": st.column_config.NumberColumn(
        "Charge", min_value=0, max_value=100, step=1, format="%d %%", width=85,
        help="How full the battery is when the van comes back. Update it every evening."),
    "min_reserve_percent": st.column_config.NumberColumn(
        "Reserve", min_value=0, max_value=100, step=1, default=30, format="%d %%", width=90,
        help="The battery never goes below this, for detours and cold days."),
}
# One km column per weekday: "Mon", "Tue", ... with the full name when you point at it
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
for column, day in zip(KM_COLUMNS, DAYS):
    columns[column] = st.column_config.NumberColumn(day[:3], min_value=0, step=1, format="%d km", width=100,
                                                    help=f"km driven on {day}")

tomorrow = datetime.now(TZ).date() + timedelta(days=1)
# Winter mode (Plan page): on a cold day the vans use more per km, e.g. factor 1.15 = 15 % more
midnight = datetime.combine(tomorrow, time(0, 0), tzinfo=TZ)
factors = winter_mode_factors(midnight, midnight + timedelta(days=1))
temperature, factor = factors[tomorrow] if factors and tomorrow in factors else (None, 1.0)
cold_text = f" at {temperature:.0f} °C" if factor > 1 else ""

if VIEWS[view] is None:
    # Overview: st.dataframe only shows the table (it cannot be edited), so it has no edit
    # icons and no column to tick rows, and it can show bars and small charts
    edited = st.session_state.fleet
    overview = fleet_overview(edited, types, tomorrow, factor)
    # The longest day of any van: every small chart uses the same scale, so weeks can be compared
    longest_day = max([km for week in overview["Week"] for km in week], default=0)
    st.dataframe(
        overview, hide_index=True, width="stretch", row_height=40,
        column_config={
            # Narrow enough that all 7 columns fit next to the menu (1 Dec 2026, with Claude)
            # (1 Dec 2026: "In the depot" wider, for a day stop like "18:00 – 07:00, 12–13")
            "Van": st.column_config.TextColumn("Van", width=95),
            "Type": st.column_config.TextColumn("Type", width=180),
            "Depot": st.column_config.TextColumn("In the depot", width=150,
                                                 help="Arrives in the evening – leaves in the morning, "
                                                      "and the day stop if there is one (e.g. 12–13)"),
            "Battery": st.column_config.ProgressColumn("Battery", min_value=0, max_value=100, format="%d %%",
                                                       width=105, help="How full it is when it comes back"),
            "Range": st.column_config.NumberColumn("Range", format="%d km", width=70,
                                                   help="How far it can drive before it reaches its reserve"
                                                        + (f", on {tomorrow:%A}{cold_text}" if cold_text else "")),
            "Next route": st.column_config.NumberColumn(f"{tomorrow:%a}", format="%d km", width=60,
                                                        help=f"km on {tomorrow:%A}'s route"),
            "Week": st.column_config.BarChartColumn("Week", y_min=0, y_max=max(longest_day, 1), width=95,
                                                    help="km per day, Monday to Sunday"),
        },
    )
    tip = "Click a column name to sort. To change something, open one of the other views above."
else:
    edited = st.data_editor(
        st.session_state.fleet_base,
        key="fleet_editor",
        # "delete": vans can be deleted in the table, and a click on a column name sorts it.
        # (With "dynamic" the table could also add rows, but Streamlit then turns sorting off,
        # so new vans come from the button "Add a van" below instead.)
        num_rows="delete",
        hide_index=True,
        width="stretch",
        row_height=40,                 # a little more space than the default 35 pixels
        column_order=VIEWS[view],      # the columns of the chosen view; the others are kept, just not shown
        column_config=columns,
    )
    st.session_state.fleet = edited   # the other pages use the edited table at once, even before saving
    tip = "Click a column name to sort. Changes count right away; Save changes keeps them."

a1, a2, a3 = st.columns([1, 1.1, 3], vertical_alignment="center")
a1.button("Add a van", icon=":material/add:", on_click=add_van, width="stretch")
# Delete with a list of names: the tick box + Delete key of the table is easy to miss, and on a Mac the
# delete key (Backspace) does not delete rows there
with a2.popover("Delete a van", icon=":material/delete:", width="stretch"):
    names = list(edited["name"].dropna())
    st.multiselect("Which vehicles?", names, key="vans_to_delete", placeholder="Choose vehicles")
    st.button("Delete", type="primary", on_click=delete_vans, disabled=not st.session_state.get("vans_to_delete"))
a3.caption(tip)
if no_fleet_yet():   # a new database starts without vehicles (2 Dec 2026)
    s1, s2 = st.columns([1.2, 3], vertical_alignment="center")
    s1.button("Load the sample fleet", type="primary", icon=":material/science:", on_click=load_sample,
              width="stretch")
    s2.caption("No vehicles yet. Add your own with Add a van, or try VOLT with 4 sample delivery vehicles.")

# check_fleet() (checks.py) returns a list of messages; an empty list means all is fine.
errors = check_fleet(edited, types)
if errors:
    for message in errors:
        st.error(message)
else:
    st.success("All vehicles look fine.")


def reload_from_database():
    """Show the fleet exactly as it is stored in electricity_prices.db."""
    st.session_state.fleet = get_fleet()
    start_editor_again()
    st.rerun()


# Summary in one sentence
vans = complete_rows(with_types(edited, types))
winter_text = f", +{factor - 1:.0%} for {temperature:.0f} °C" if factor > 1 else ""
st.markdown(f"**{len(vans)} vehicle{'s' if len(vans) != 1 else ''}.** {tomorrow:%A}'s routes need "
            f"**{route_kwh(vans, tomorrow).sum() * factor:.0f} kWh** (km × what the vehicle type uses{winter_text}).")
# Save to the database
complete = complete_rows(edited)
b1, b2, _ = st.columns([1, 1, 3])   # two narrow columns for the buttons, the wide third stays empty
# Saving is only allowed when the checks found nothing (errors is empty)
if b1.button("Save changes", type="primary", disabled=bool(errors), width="stretch"):
    save_fleet(complete, types)
    st.session_state.fleet_message = f"Saved {len(complete)} vehicles."
    reload_from_database()
if b2.button("Undo changes", width="stretch"):
    reload_from_database()
if len(complete) < len(edited):
    st.caption("Rows with empty cells are not saved and not planned.")


def use_loaded_vans(vans, file_name):
    """Put the vans from the CSV file into the table (saved only with Save changes)."""
    st.session_state.fleet = vans
    start_editor_again()
    st.session_state.fleet_uploads = st.session_state.get("fleet_uploads", 0) + 1   # empties the upload box
    st.session_state.fleet_message = (f"Loaded {len(vans)} vans from {file_name}. "
                                      "Check them, then press Save changes to keep them.")


# Permanent changes to the settings
# The vehicle types: the company's own models with their battery, consumption and charging
# power. The vans only name their type, so these numbers are entered once per model.
# expanded: stays open after Save types (the message at the top would otherwise close it)
with st.expander("Vehicle types: battery, consumption, charging power",
                 expanded=st.session_state.get("types_open", False)):
    st.caption("Your vehicle models, from their data sheets. Every van in the table above has one of these "
               "types. Add a type in the empty last row; to delete one, tick its row and press Delete.")
    edited_types = st.data_editor(
        types,                         # as stored in the database (the start of the editor)
        # A new key after Save or Undo starts the editor again (like the upload box below)
        key=f"types_editor_{st.session_state.get('types_version', 0)}",
        num_rows="dynamic",            # rows can be added and deleted (only a few types, no need to sort)
        hide_index=True,
        width="stretch",
        column_config={
            "type_id": None,           # hidden: the database needs the number, the user does not
            "name": st.column_config.TextColumn("Type", required=True, width=220),
            "battery_kwh": st.column_config.NumberColumn(
                "Battery (kWh)", min_value=0.1, max_value=1000, step=0.1, format="%g", width=120,
                help="Usable battery size from the data sheet, e.g. 45 kWh."),
            "consumption_kwh_100km": st.column_config.NumberColumn(
                "kWh per 100 km", min_value=0.1, max_value=200, step=0.1, format="%g", width=140,
                help="What the vehicle uses per 100 km. Vans use more in winter, "
                     "so a higher value plans on the safe side."),
            "charging_power_kw": st.column_config.NumberColumn(
                "Charging (kW)", min_value=0.1, max_value=400, step=0.1, format="%g", width=120,
                help="Charging power one van of this type gets at your depot: the lower of the charger's power "
                     "and what the van accepts (often 11 kW with AC)."),
        },
    )
    # check_vehicle_types() (checks.py): names, numbers above 0, no deleting a type a van still uses
    type_errors = check_vehicle_types(edited_types, types, [get_fleet(), st.session_state.fleet])
    for message in type_errors:
        st.error(message)
    c1, c2, _ = st.columns([1, 1, 3])
    if c1.button("Save types", type="primary", disabled=bool(type_errors), width="stretch"):
        renames = type_renames(types, edited_types)   # e.g. {"Small electric van": "VW ID. Buzz Cargo"}
        save_vehicle_types(edited_types)
        # The vans in the table above get the new names of their types (saved or not)
        fleet = st.session_state.fleet.copy()
        fleet["type"] = fleet["type"].replace(renames)
        st.session_state.fleet = fleet
        st.session_state.types_version = st.session_state.get("types_version", 0) + 1   # a fresh types editor
        st.session_state.fleet_message = f"Saved {len(edited_types)} vehicle types."
        st.session_state.types_open = True
        start_editor_again()
        st.rerun()
    if c2.button("Undo", key="undo_types", width="stretch"):
        st.session_state.types_version = st.session_state.get("types_version", 0) + 1
        st.rerun()
    st.caption("Changes to the types count after **Save types**.")

# Download the table, or load vans from a file (e.g. a list of 40 vans from Excel)
with st.expander("Download or load the fleet (CSV file, e.g. for Excel)"):
    st.download_button("Download the fleet as CSV", fleet_to_csv(edited), file_name="fleet.csv",
                       mime="text/csv", icon=":material/download:")
    # A new key after each load gives an empty upload box again
    upload = st.file_uploader("Load vans from a CSV file", type="csv",
                              key=f"fleet_upload_{st.session_state.get('fleet_uploads', 0)}",
                              help="The file needs the same columns as the table: Van, Type, Arrives, Leaves, "
                                   "Charge %, Reserve %, Mon ... Sun. Download the fleet first to get an example.")
    if upload is not None:
        vans, problem = fleet_from_csv(upload)
        if problem:
            st.error(problem)
        else:
            st.button(f"Replace the table with the {len(vans)} vans from {upload.name}", type="primary",
                      on_click=use_loaded_vans, args=(vans, upload.name))
