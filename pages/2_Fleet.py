"""
Page 2 · Fleet - the vehicles, editable like a spreadsheet (role B, Cosmo).

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
The vans are read from and saved to the tables vehicles and schedule in
electricity_prices.db. The input checks are in checks.py.
"""

from datetime import datetime, time, timedelta

import streamlit as st

from checks import check_fleet
from daten import KM_COLUMNS, TZ, get_fleet, get_vehicle_types, save_fleet
from ui_helpers import complete_rows, init_state, route_kwh, with_types

init_state()
types = get_vehicle_types()

st.title("Fleet")
st.markdown("Your vehicles and their usual week (km per weekday). Each evening, update how full each battery is. "
            "Changes count right away; **Save changes** keeps them for next time.")

# A message from the last click on Save (shown once, after the page reloads)
if "fleet_message" in st.session_state:
    st.success(st.session_state.pop("fleet_message"))

# The table editor below needs a fixed starting table (fleet_base). Streamlit keeps the
# user's edits under the key "fleet_editor", so the start is only set again when the
# editor starts fresh (first visit, or after Save / Undo).
if "fleet_editor" not in st.session_state:
    st.session_state.fleet_base = st.session_state.fleet.copy()

columns = {
    "vehicle_id": None,  # None hides the column: the database needs the number, the user does not
    "name": st.column_config.TextColumn("Van", required=True),
    "type": st.column_config.SelectboxColumn("Type", options=list(types["name"]), required=True),
    "depot_arrival": st.column_config.TimeColumn("Arrives", format="HH:mm", default=time(18, 0)),
    "depot_departure": st.column_config.TimeColumn("Leaves", format="HH:mm", default=time(7, 0)),
    "battery_percent": st.column_config.NumberColumn(
        "Charge %", min_value=0, max_value=100, step=1,
        help="How full the battery is when the van comes back. Update it every evening."),
    "min_reserve_percent": st.column_config.NumberColumn(
        "Reserve %", min_value=0, max_value=100, step=1, default=30,
        help="The battery never goes below this, for detours and cold days."),
}
# One km column per weekday: "Mon", "Tue", ... (short names, so the whole week fits on the screen)
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
for column, day in zip(KM_COLUMNS, DAYS):
    columns[column] = st.column_config.NumberColumn(day[:3], min_value=0, step=1, help=f"km driven on {day}")

edited = st.data_editor(
    st.session_state.fleet_base,
    key="fleet_editor",
    num_rows="dynamic",          # lets the user add and delete vans
    hide_index=True,
    width="stretch",
    column_config=columns,
)
st.session_state.fleet = edited   # the other pages use the edited table at once, even before saving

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
    st.session_state.fleet_base = st.session_state.fleet.copy()
    del st.session_state["fleet_editor"]  # the editor starts again from fleet_base
    st.rerun()


# Summary in one sentence
tomorrow = datetime.now(TZ).date() + timedelta(days=1)
vans = complete_rows(with_types(edited, types))
st.markdown(f"**{len(vans)} vans.** {tomorrow:%A}'s routes need "
            f"**{route_kwh(vans, tomorrow).sum():.0f} kWh** (km × what the vehicle type uses).")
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

# Permanent changes to the settings
with st.expander("Vehicle types"):
    st.dataframe(types.drop(columns="type_id"), hide_index=True, width="stretch",
                 column_config={"name": "Type", "battery_kwh": "Battery (kWh)",
                                "consumption_kwh_100km": "Uses (kWh per 100 km)",
                                "charging_power_kw": "Charger (kW)"})
    st.caption("Typical values for each vehicle type, from BuildDB.py.")
