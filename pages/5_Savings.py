"""
Page 5 · Savings - what smart charging would have saved with real prices.

AI notice: Idea and requirements by the team; code and comments generated with Claude (Anthropic); tested in
the running app, reviewed and commented by Cosmo.
It replays the last weeks night by night with the real exchange prices from
electricity_prices.db and the fleet from the Fleet page: once charging the
moment each van is plugged in, once with the linear program in ladeplanung.py
(the same as on the Plan page). With winter mode on, cold days need more energy
(measured temperatures from the table weather). The page shows four key figure cards,
the running total and a price heatmap (the charts are in grafiken.py).
"""

from datetime import datetime, time, timedelta

import pandas as pd
import streamlit as st

import grafiken
from daten import TZ, database_ready, get_prices, get_temperatures, get_vehicle_types
from ladeplanung import charge_on_arrival, plan_vehicle, winter_factors
from design import badge, card, card_colour, dark_mode, kpi_row, page_header, section
from ui_helpers import complete_rows, init_state, next_departure, route_kwh, with_types

init_state()

# Before `python BuildDB.py` has run, daten.py makes the prices up: say so, like the sidebar
real_prices = database_ready()  # true once BuildDB.py has filled the database
# The business case first (grading criterion 1)
page_header("Savings",  # the page header, the badge says whether the prices are real or made up
            subtitle="What would smart charging have saved? The app replays past nights with the exchange "
                     "prices and your fleet: once charging the moment each van is plugged in, once with our plan.",
            status=badge("Real exchange prices", "good", "check") if real_prices else
            badge("Made-up prices: no database yet", "warn", "schedule"))
if not real_prices:  # made up prices give a yellow warning
    st.warning("No real prices in electricity_prices.db yet, so these numbers use made-up prices. "
               "Run `python BuildDB.py` once to see the real saving.", icon=":material/warning:")

# the complete vans with their type data
vans = complete_rows(with_types(st.session_state.fleet.dropna(subset=["name"]), get_vehicle_types()))
if vans.empty:
    st.info("No vehicles yet. Add them on the Fleet page.")
    st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/local_shipping:")
    st.stop()

# short names: one row on a phone too: The choices of periods and their number of days
PERIODS = {"4 weeks": 28, "3 months": 91, "12 months": 364}
period = st.segmented_control("Period", list(PERIODS), default="12 months", required=True,
                              label_visibility="collapsed", help="How many past nights the app replays.")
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
    first_night = last_night - timedelta(days=days - 1)  # the first night of the period
    start = datetime.combine(first_night, time(0, 0), tzinfo=TZ)  # midnight in Swiss time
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
            # when a vehicle is plugged in that evening
            plug_in = datetime.combine(night, van["depot_arrival"], tzinfo=TZ)
            departure = next_departure(van["depot_departure"], plug_in)  # when it leaves the next day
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
    prices["weekday"] = prices["ts"].dt.strftime("%a")   # Mon, Tue, ... A new column with the weekday name
    prices["hour"] = prices["ts"].dt.hour
    return prices.groupby(["weekday", "hour"], as_index=False)["rp_kwh"].mean()


nights = replay(vans, st.session_state.tariff_id, days, last_night, st.session_state.winter_mode)
bill = nights["on_arrival"].sum()          # CHF when every van charges on arrival
smart = nights["plan"].sum()               # CHF with our plan
saved = bill - smart
per_van_year = saved / len(vans) / days * 365
# Prices change with the seasons, so only 12 months give a real number per year
whole_year = days >= 364

# --- 1. The answer first: four key figures ---------------------------------------------------
prices_text = "real exchange prices" if real_prices else "made-up prices"
winter_text = ", winter mode on (Plan page)" if st.session_state.winter_mode else ""
nights_charged = int((nights["kwh"] > 0).sum())   # nights with a route the next day
if bill > 0:  # shows the four key figure cards, only if something was charged
    kpi_row([
        dict(label="Total saved", value=f"CHF {saved:,.0f}", tone="good" if saved > 0 else None,
             note=f"{saved / bill:.0%} less than on arrival",
             help=f"Charging on arrival minus our plan, last {period}."),
        dict(label="Cost with the plan", value=f"CHF {smart:,.0f}", note=f"CHF {bill:,.0f} on arrival"),
        dict(label="Energy charged", value=f"{nights['kwh'].sum():,.0f} kWh",
             note=f"{nights_charged} nights with tours"),
        dict(label="Per van and year", value=f"CHF {per_van_year:,.0f}",
             note="From 12 months of prices" if whole_year else f"Estimated from {period}",
             help="Saved per van and year." + ("" if whole_year else " Estimated from a shorter period, "
                                               "so 12 months are more exact.")),
    ])
else:
    st.info("Your vans have no routes in this period, so there was nothing to charge.",
            icon=":material/info:")
st.caption(f"Last {period}, {len(vans)} vans, {prices_text} + your tariff{winter_text}.")

# --- 2. The saving growing night by night -------------------------------------------
section("Saved so far", "Each night the plan moves the same kWh into cheaper hours. Nights without routes "
                        "the next day (Sundays) add nothing.")
nights["saved"] = nights["on_arrival"] - nights["plan"]
nights["saved_so_far"] = nights["saved"].cumsum()   # running total
with card("growth"):
    st.altair_chart(grafiken.savings_growth(nights), width="stretch")

# --- 3. Why it works: the price pattern of a week ---------------------------------------
section("When power is cheap", f"Average price per hour and weekday, last {period}. The evening, when vans "
                               "come back, is the most expensive time of the day; the night is cheaper.")
week = average_week(st.session_state.tariff_id, days, last_night)
with card("heatmap"):
    # Green = cheap, red = expensive; the gaps between the boxes have the colour of the card
    st.altair_chart(grafiken.price_heatmap(week, card_colour(), "#2E3B4B" if dark_mode() else "#EEF1F4"),
                    width="stretch")

# --- 4. The same for a bigger depot -----------------------------------------------------
section("For a bigger depot", "For example a parcel depot with 40 electric vans. "
        + ("Based on the last 12 months." if whole_year else
           f"Based on the last {period}; prices change with the seasons, so 12 months are more exact."))
with card("bigger-depot"):
    # Scale the saving per van and year up to the number of vans on the slider
    slider, result = st.columns([2, 1], vertical_alignment="center")
    size = slider.slider("Vans in the depot", min_value=1, max_value=200, value=40,
                         help="Vans with routes and batteries like yours, on average.")
    result.metric(f"Saved per year with {size} vans", f"CHF {per_van_year * size:,.0f}")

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
    # Add up the nights per month ("2026-11") for the table
    months = nights.groupby(nights["night"].dt.strftime("%Y-%m"))[["kwh", "on_arrival", "plan", "saved"]].sum()
    st.dataframe(months.reset_index(), hide_index=True, width="stretch",
                 column_config={"night": "Month",
                                "kwh": st.column_config.NumberColumn("kWh", format="%.0f"),
                                "on_arrival": st.column_config.NumberColumn("On arrival (CHF)", format="%.2f"),
                                "plan": st.column_config.NumberColumn("Our plan (CHF)", format="%.2f"),
                                "saved": st.column_config.NumberColumn("Saved (CHF)", format="%.2f")})
