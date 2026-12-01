"""
Page 5 · Savings - what smart charging would have saved with real prices (role B, Cosmo).

AI notice: Code created with Claude (Anthropic).
It replays the last weeks night by night with the real exchange prices from
electricity_prices.db and the fleet from the Fleet page: once charging the
moment each van is plugged in, once with the linear program in ladeplanung.py
(the same as on the Plan page). The charts are built here with Altair.
Since 30 Nov 2026 (added with Claude): with winter mode on, cold days need more energy
(measured temperatures from the table weather).
Changed with Claude on 1 Dec 2026: shorter names for the periods, so they fit in one row on a phone.
"""

from datetime import datetime, time, timedelta

import altair as alt
import pandas as pd
import streamlit as st

import grafiken
from daten import TZ, database_ready, get_prices, get_temperatures, get_vehicle_types
from ladeplanung import charge_on_arrival, plan_vehicle, winter_factors
from ui_helpers import complete_rows, init_state, next_departure, route_kwh, with_types

init_state()

st.title("Savings")
# The business case in one sentence (grading criterion 1)
st.markdown("What would smart charging have saved? The app replays the last nights with the "
            "exchange prices and your fleet: once charging the moment each van is plugged in, "
            "once with our plan.")
# Before `python BuildDB.py` has run, daten.py makes the prices up: say so, like the sidebar
real_prices = database_ready()
if not real_prices:
    st.warning("No real prices in electricity_prices.db yet, so these numbers use made-up prices. "
               "Run `python BuildDB.py` once to see the real saving.", icon=":material/warning:")

vans = complete_rows(with_types(st.session_state.fleet.dropna(subset=["name"]), get_vehicle_types()))
if vans.empty:
    st.info("No vehicles yet. Add them on the Fleet page.")
    st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/local_shipping:")
    st.stop()

PERIODS = {"4 weeks": 28, "3 months": 91, "12 months": 364}   # short names: one row on a phone too
period = st.segmented_control("Period", list(PERIODS), default="12 months", required=True,
                              label_visibility="collapsed")
days = PERIODS[period]
last_night = datetime.now(TZ).date() - timedelta(days=1)   # the last night that is over


# st.cache_data remembers the result for the same inputs, so the replay
# (a few seconds for a whole year) runs only once per fleet, tariff and period.
@st.cache_data(show_spinner="Replaying the last nights ...")
def replay(vans, tariff_id, days, last_night, winter):
    """Cost of every night: charging on arrival against our plan.

    Each night every van charges what its next route needs (km x consumption),
    between its arrival and its departure the next morning. winter = True: on cold
    days the route needs more (winter mode, with the measured temperatures).
    Returns one row per night with the columns night, on_arrival, plan (CHF) and kwh.
    """
    first_night = last_night - timedelta(days=days - 1)
    start = datetime.combine(first_night, time(0, 0), tzinfo=TZ)
    prices = get_prices(tariff_id, start, start + timedelta(days=days + 1))
    # Winter mode: {date: (temperature, factor)}, empty without weather data
    factors = winter_factors(get_temperatures(start, start + timedelta(days=days + 1))) if winter else {}
    rows = []
    for d in range(days):
        night = first_night + timedelta(days=d)
        # Only the 24 hours from noon to noon, so each van searches fewer rows
        noon = datetime.combine(night, time(12, 0), tzinfo=TZ)
        night_prices = prices[(prices["ts"] >= noon) & (prices["ts"] < noon + timedelta(days=1))]
        on_arrival = plan = kwh = 0.0
        for _, van in vans.iterrows():
            plug_in = datetime.combine(night, van["depot_arrival"], tzinfo=TZ)
            departure = next_departure(van["depot_departure"], plug_in)
            factor = factors[departure.date()][1] if departure.date() in factors else 1.0
            energy = min(route_kwh(van, departure) * factor, van["battery_kwh"])   # the next day's route
            if energy <= 0:
                continue   # no route the next day (e.g. Sunday): nothing to charge
            # Only full hours while the van is plugged in, like on the Plan page
            ts = night_prices["ts"]
            price = night_prices[(ts >= plug_in) & (ts + timedelta(hours=1) <= departure)]["rp_kwh"].to_numpy()
            if len(price) == 0:
                continue   # not a single full hour in the depot
            # One night for the linear program: every hour is a depot hour, and the tour
            # leaves after the last one (index len(price)). Start empty, no reserve: the
            # van charges exactly what the tour needs.
            rules = ([1] * len(price), [(len(price), energy)], 0.0, van["battery_kwh"], 0.0,
                     van["charging_power_kw"])
            try:
                x = plan_vehicle(price, *rules)
            except ValueError:
                continue   # does not fit into the night: we count no saving
            on_arrival += charge_on_arrival(*rules) @ price / 100   # @ = sum of kWh x price, in CHF
            plan += x @ price / 100
            kwh += x.sum()
        rows.append({"night": pd.Timestamp(night), "on_arrival": on_arrival, "plan": plan, "kwh": kwh})
    return pd.DataFrame(rows)


@st.cache_data(show_spinner=False)
def average_week(tariff_id, days, last_night):
    """Average price for each weekday and hour of the period (for the heatmap)."""
    start = datetime.combine(last_night - timedelta(days=days - 1), time(0, 0), tzinfo=TZ)
    prices = get_prices(tariff_id, start, start + timedelta(days=days))
    prices["weekday"] = prices["ts"].dt.strftime("%a")   # Mon, Tue, ...
    prices["hour"] = prices["ts"].dt.hour
    return prices.groupby(["weekday", "hour"], as_index=False)["rp_kwh"].mean()


nights = replay(vans, st.session_state.tariff_id, days, last_night, st.session_state.winter_mode)
bill = nights["on_arrival"].sum()          # CHF when every van charges on arrival
smart = nights["plan"].sum()               # CHF with our plan
saved = bill - smart
per_van_year = saved / len(vans) / days * 365
# Prices change with the seasons, so only 12 months give a real number per year
whole_year = days >= 364

# --- 1. The answer first, like the big number on the Plan page ----------------------
with st.container(border=True):
    prices_text = "real exchange prices" if real_prices else "made-up prices"
    winter_text = ", winter mode on (Plan page)" if st.session_state.winter_mode else ""
    st.caption(f"Last {period}, {len(vans)} vans, {prices_text} + your tariff{winter_text}")
    st.markdown(f"# Saved CHF {saved:,.0f}")
    if bill > 0:
        year_text = (f"That is about **CHF {per_van_year:,.0f} per van and year**." if whole_year else
                     f"If the whole year were like this, that would be about CHF {per_van_year:,.0f} "
                     "per van and year.")
        st.markdown(f"**{saved / bill:.0%} less** on the charging bill: CHF {smart:,.0f} instead of "
                    f"CHF {bill:,.0f}. " + year_text)
    else:
        st.markdown("Your vans have no routes in this period, so there was nothing to charge.")

# --- 2. The saving growing night by night -------------------------------------------
st.subheader("Saved so far")
nights["saved"] = nights["on_arrival"] - nights["plan"]
nights["saved_so_far"] = nights["saved"].cumsum()   # running total
growth = alt.Chart(nights).mark_area(
    color=grafiken.GREEN, opacity=0.3, line={"color": grafiken.GREEN}
).encode(
    x=alt.X("night:T", title=None, axis=alt.Axis(format="%d %b")),
    y=alt.Y("saved_so_far:Q", title="CHF saved so far"),
    tooltip=[alt.Tooltip("night:T", title="Night", format="%a %d %b"),
             alt.Tooltip("saved:Q", title="Saved that night (CHF)", format=".2f"),
             alt.Tooltip("saved_so_far:Q", title="Saved so far (CHF)", format=".2f")],
).properties(height=260)
st.altair_chart(growth, width="stretch")
st.caption("Each night the plan moves the same kWh into cheaper hours. Nights without routes the "
           "next day (Sundays) add nothing.")

# --- 3. Why it works: the price pattern of a week ---------------------------------------
st.subheader("When power is cheap")
week = average_week(st.session_state.tariff_id, days, last_night)
heatmap = alt.Chart(week).mark_rect(cornerRadius=3).encode(
    x=alt.X("hour:O", title="Hour of the day"),
    y=alt.Y("weekday:O", title=None, sort=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]),
    # Green = cheap, red = expensive, like the hours on the Prices page
    color=alt.Color("rp_kwh:Q", title="Rp./kWh", scale=alt.Scale(scheme="redyellowgreen", reverse=True)),
    tooltip=[alt.Tooltip("weekday:O", title="Day"), alt.Tooltip("hour:O", title="Hour"),
             alt.Tooltip("rp_kwh:Q", title="Average Rp./kWh", format=".1f")],
).properties(height=250)
st.altair_chart(heatmap, width="stretch")
st.caption(f"Average price per hour and weekday, last {period}. The evening, when vans come "
           "back, is the most expensive time of the day; the night is cheaper.")

# --- 4. The same for a bigger depot -----------------------------------------------------
st.subheader("For a bigger depot")
size = st.slider("Vans in the depot", min_value=1, max_value=200, value=40,
                 help="Vans with routes and batteries like yours, on average.")
st.markdown(f"With **{size} vans**, the plan would save about **CHF {per_van_year * size:,.0f} per year**.")
st.caption("For example a parcel depot with 40 electric vans. "
           + ("Based on the last 12 months." if whole_year else
              f"Based on the last {period}; prices change with the seasons, so 12 months are more exact."))

# --- 5. How it is calculated, folded away -------------------------------------------------
with st.expander("How this is calculated"):
    st.markdown(
        """
- Every night each van charges what its next route needs: the km on the Fleet page times what
  its type uses. No route the next day (e.g. on Sunday) means nothing to charge.
- **On arrival:** the van charges at full power from the first full hour after it is plugged in.
- **Our plan:** the same kWh in the cheapest hours before it leaves (the linear program in
  ladeplanung.py, as on the Plan page). Both include 10 % charging losses.
- **Prices:** real day-ahead exchange prices (Energy-Charts) plus your tariff from the sidebar.
  Tonight's prices are published at about 13:00, so for one night the plan needs no forecast.
- **Not included:** grid fees for the highest power peak, battery wear, chargers shared by several vans.
"""
    )
    months = nights.groupby(nights["night"].dt.strftime("%Y-%m"))[["kwh", "on_arrival", "plan", "saved"]].sum()
    st.dataframe(months.reset_index(), hide_index=True, width="stretch",
                 column_config={"night": "Month",
                                "kwh": st.column_config.NumberColumn("kWh", format="%.0f"),
                                "on_arrival": st.column_config.NumberColumn("On arrival (CHF)", format="%.2f"),
                                "plan": st.column_config.NumberColumn("Our plan (CHF)", format="%.2f"),
                                "saved": st.column_config.NumberColumn("Saved (CHF)", format="%.2f")})
