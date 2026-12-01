"""
Page 3 · Plan - when each vehicle charges, from tonight until the end of day 3 (role B, Cosmo).

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
The page never computes a plan itself: it calls plan_fleet() from ladeplanung.py
and only shows the results. Since 30 Nov 2026 (added with Claude): the switch "Winter mode", and the plan
comes from ui_helpers.fleet_plan(), the same plan as on the Tonight and Depot pages.
Since 1 Dec 2026 (added with Claude): the vehicles share the chargers (ui_helpers.charger_note()),
and a first sentence says what the page shows. Later on 1 Dec 2026 (changed with Claude): the units of
the key figures are in their labels, so "CHF 42.48" is no longer cut off, and the button that opens the
Depot page is called "Start tonight", like on the Tonight page.
"""

from datetime import datetime, time, timedelta

import pandas as pd
import streamlit as st

import grafiken
from checks import check_fleet
from daten import TZ, get_prices, get_vehicle_types, ml_forecast_until, save_setting
from ladeplanung import ETA, sessions
from ui_helpers import (LEAVE_CHOICES, charger_note, complete_rows, departure_of, fleet_plan, init_state,
                        start_night, with_types)

init_state()
types = get_vehicle_types()

st.title("Plan")
st.markdown("When each vehicle charges, from tonight until the end of the plan, and what that saves. "
            "The two settings below change the plan right away.")


def remember_leave_with():
    """Callback of the slider: keep the choice in electricity_prices.db for next time."""
    save_setting("leave_with_percent", st.session_state.leave_with)


def remember_winter_mode():
    """Callback of the switch: keep the choice in electricity_prices.db for next time."""
    save_setting("winter_mode", "1" if st.session_state.winter_mode else "0")


# The rule of the linear program: before every departure, the next tour plus the
# reserve are in the battery. The slider can ask for more, e.g. as a buffer for detours.
left, right = st.columns([2, 3], vertical_alignment="bottom")
left.select_slider("Vans leave with", options=LEAVE_CHOICES, key="leave_with",
                   format_func=lambda p: "next tour + reserve" if p == 0 else f"at least {p} %",
                   on_change=remember_leave_with,
                   help="Every vehicle always leaves with enough for its next tour plus its reserve. "
                        "Choose more if the vans should leave fuller, e.g. for detours.")
# Winter mode: on cold days the tours need more energy (ladeplanung.winter_factor)
right.toggle("Winter mode", key="winter_mode", on_change=remember_winter_mode,
             help="In the cold, vehicles use more energy per km (heating, cold battery). Below 15 °C "
                  "every degree colder adds 1.5 %, at most 50 %, with the temperature forecast for each day.")

# Stop if there is no information to plan
fleet = st.session_state.fleet.dropna(subset=["name"])
if fleet.empty:
    st.info("No vehicles yet. Add them on the Fleet page.")
    st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/local_shipping:")
    st.stop()

errors = check_fleet(fleet, types)  # the same checks as on the Fleet page
if errors:
    st.error("Please fix the table of vehicles first:\n\n- " + "\n- ".join(errors))
    st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/local_shipping:")
    st.stop()

# Battery consumption and charger power depend on the values of its dedicated type
vehicles = complete_rows(with_types(fleet, types))

# The plan from tonight until the end of day 3: the linear program for every vehicle
# (ui_helpers.fleet_plan() calls plan_fleet() from ladeplanung.py)
plan = fleet_plan()
start, end, prices, factors, results = plan["start"], plan["end"], plan["prices"], plan["factors"], plan["results"]
hours = list(prices["ts"])
price_of = dict(zip(prices["ts"], prices["rp_kwh"]))          # hour -> Rp./kWh
forecast_of = dict(zip(prices["ts"], prices["is_forecast"]))  # hour -> True if forecast

# The chargers: a warning if there are too few, or a note that the vehicles share them
note = charger_note(plan)
if note and note[0] == "warning":
    st.warning(note[1])
elif note:
    st.caption(note[1])

# Collect what the page shows: cards -> one row per vehicle, rows -> the table
# "All numbers", load / arrival_load -> the fleet chart, csv_rows -> the download
cards, rows, load, arrival_load, csv_rows = [], [], [], [], []
planned = []
night_end = datetime.combine(start.date() + timedelta(days=1), time(12, 0), tzinfo=TZ)  # "tonight" ends
for r in results:
    if r["error"]:
        st.error(f"{r['name']} {r['error']}")
        continue
    planned.append(r)
    x = r["plan_kwh"]
    # Its next departure. Hours before it are "now", hours after it are later nights.
    departure, dep_index = departure_of(r, plan)
    # x[:dep_index] = the hours before the departure, x[dep_index:] = the hours after it
    kwh_tonight, kwh_later = float(x[:dep_index].sum()), float(x[dep_index:].sum())
    # Charge level when it leaves = battery at the end of the last hour before the departure
    energy = r["curve"][dep_index - 1] if dep_index > 0 else r["battery_percent"] / 100 * r["battery_kwh"]
    soc_departure = energy / r["battery_kwh"] * 100
    saved = r["arrival_chf"] - r["plan_chf"]

    cards.append({"r": r, "sessions": sessions(hours, x, prices["is_forecast"]), "departure": departure,
                  "soc": soc_departure, "saved": saved})
    rows.append({
        "Vehicle": r["name"],
        "Tours (kWh)": sum(kwh for _, _, kwh in r["trips"]),
        "Before it leaves (kWh)": kwh_tonight,
        "Later nights (kWh)": kwh_later,
        "% when it leaves": soc_departure,
        "Plan (CHF)": r["plan_chf"],
        "On arrival (CHF)": r["arrival_chf"],
        "Saved (CHF)": round(saved, 2),
    })
    # One bar piece per charging hour for the fleet chart, and one line for the download
    for hour, kwh in zip(hours, x):
        if kwh >= 0.05:   # less is rounding noise from the solver
            load.append({"ts": hour, "ts_end": hour + timedelta(hours=1), "name": r["name"], "kwh": kwh})
            csv_rows.append({"Vehicle": r["name"], "Hour": f"{hour:%Y-%m-%d %H:%M}", "kWh": kwh,
                             "Rp./kWh": price_of[hour], "CHF": round(kwh * price_of[hour] / 100, 2),
                             "Price": "forecast" if forecast_of[hour] else "real"})
    # The same vehicle if it simply charged every time it arrives
    for hour, kwh in zip(hours, r["arrival_kwh"]):
        if kwh >= 0.05:
            arrival_load.append({"ts": hour, "ts_end": hour + timedelta(hours=1), "name": r["name"], "kwh": kwh})

if not rows:  # no vehicle could be planned (the errors are shown above)
    st.stop()

table = pd.DataFrame(rows)
plan_total, arrival_total = table["Plan (CHF)"].sum(), table["On arrival (CHF)"].sum()
# When the first vehicle leaves: "tomorrow morning", or e.g. "on Monday" after a Sunday without tours
first_leave = min(card["departure"] for card in cards)
leave_text = "tomorrow morning" if first_leave.date() == start.date() + timedelta(days=1) else f"on {first_leave:%A}"
# The price of the current hour, for the first tile below
now = datetime.now(TZ).replace(minute=0, second=0, microsecond=0)
price_now = get_prices(st.session_state.tariff_id, now, now + timedelta(hours=1))["rp_kwh"].iloc[0]

# Show answer in a big number
with st.container(border=True):
    st.caption(f"From tonight ({start:%a %d %b}) until {end - timedelta(hours=1):%a} 24:00, "
               "compared with charging as soon as the vans arrive")
    st.markdown(f"# Saves CHF {arrival_total - plan_total:.2f}")
    st.markdown(f"**{len(rows)} of {len(vehicles)} vehicles** have enough for every tour. Until the vans "
                f"leave {leave_text}, the fleet charges **{table['Before it leaves (kWh)'].sum():.0f} kWh**, "
                f"in the nights after that **{table['Later nights (kWh)'].sum():.0f} kWh**.")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Price now (Rp./kWh)", f"{price_now:.1f}", help="Exchange price plus your tariff, this hour.")
    m2.metric("Our plan (CHF)", f"{plan_total:.2f}")
    m3.metric("On arrival (CHF)", f"{arrival_total:.2f}",
              help="What the same vehicles would pay if each one charged the moment it is plugged in.")
    m4.metric("Saved", f"{(arrival_total - plan_total) / arrival_total:.0%}" if arrival_total > 0 else "–")

# Winter mode in one sentence: the temperature on the road on each day with tours
tour_days = [day for day in sorted(factors or {}) if start.date() < day < end.date()]
if tour_days:
    words = [f"{day:%a} {factors[day][0]:.0f} °C (+{factors[day][1] - 1:.0%})" for day in tour_days]
    st.caption(":material/ac_unit: Winter mode: on the road it will be about " + ", ".join(words)
               + ". Each tour needs that much more energy, and the plan charges for it.")
elif factors is not None:
    st.caption(":material/ac_unit: Winter mode is on, but the database has no weather forecast yet "
               "(run `python BuildDB.py`), so the plan uses the normal consumption of each type.")

# Displayment of the Fleet
for card in cards:
    r = card["r"]
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([2, 4, 3, 1.3], vertical_alignment="center")   # 1.3: room for "CHF 12.34"
        c1.markdown(f"**{r['name']}**")
        c1.caption(r["type"])
        # The charging sessions in words, one per line, e.g. "Tonight 01:00–04:00" and "≈ Sun 12:00–14:00"
        words = []
        for begin, finish, _, forecast in card["sessions"][:3]:
            day = "Tonight" if begin < night_end else f"{begin:%a}"
            words.append(("≈ " if forecast else "") + f"{day} {begin:%H:%M}–{finish:%H:%M}")
        if len(card["sessions"]) > 3:
            words.append(f"+{len(card['sessions']) - 3} more")
        c2.markdown("  \n".join(words) if words else "No charging needed")   # one session per line (1 Dec 2026)
        c3.progress(min(1.0, card["soc"] / 100),
                    text=f"{card['soc']:.0f} % when it leaves {card['departure']:%a %H:%M}")
        c4.markdown(f"**CHF\u00a0{card['saved']:.2f}**")   # \u00a0: "CHF 2.93" stays on one line
        c4.caption("saved")

# Where the forecast prices come from: our ML model, or a stand-in while it has not run
if prices["is_forecast"].any():
    forecast_end = ml_forecast_until()
    if forecast_end is not None and forecast_end >= hours[-1]:
        st.caption("≈ = planned with forecast prices: our ML model (ml_model.py) predicts day 2 and day 3.")
    else:
        st.caption("≈ = planned with stand-in prices (the same hour one week earlier), because the "
                   "database has no ML forecast for these days yet. The app makes one by itself once the new "
                   "prices are in (after about 13:00).")

# Fleet per hour
st.subheader("Hour by hour")
# The switch shows the same kWh twice: in our plan, and if every vehicle charged on arrival.
view = st.segmented_control("Show", ["Our plan", "Charging on arrival"], default="Our plan",
                            required=True, label_visibility="collapsed")
shown = arrival_load if view == "Charging on arrival" else load
shown = pd.DataFrame(shown, columns=["ts", "ts_end", "name", "kwh"])  # columns also when empty
st.altair_chart(grafiken.fleet_load_chart(shown, prices), width="stretch")
if view == "Charging on arrival":
    st.caption("Bars: what the vehicles would charge if each one started the moment it is plugged in, "
               "in the expensive evening hours. Line: price in Rp./kWh, dashed = forecast.")
else:
    st.caption("Bars: kWh per vehicle and hour in our plan. Line: price in Rp./kWh, dashed = forecast. "
               "The plan uses the cheapest hours of all nights, as long as every tour is covered.")

# Details, hidden but clickable
with st.expander("All numbers"):
    # Number formats: 1 decimal for kWh, 2 for CHF. The | joins the dictionaries.
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={c: st.column_config.NumberColumn(format="%.1f") for c in
                                ["Tours (kWh)", "Before it leaves (kWh)", "Later nights (kWh)"]}
                 | {c: st.column_config.NumberColumn(format="%.2f") for c in
                    ["Plan (CHF)", "On arrival (CHF)", "Saved (CHF)"]}
                 | {"% when it leaves": st.column_config.NumberColumn(format="%.0f %%")})
    st.caption(f"kWh from the grid, with {1 - ETA:.0%} charging losses. Tours: what the tours in the plan use.")

with st.expander("One vehicle in detail"):
    chosen = st.selectbox("Vehicle", [r["name"] for r in planned])
    r = next(r for r in planned if r["name"] == chosen)   # next() = the first result with that name
    percent = [energy / r["battery_kwh"] * 100 for energy in r["curve"]]
    st.altair_chart(grafiken.battery_chart(hours, percent, r["reserve_percent"]), width="stretch")
    st.caption("Charge level over the whole plan: it rises while the vehicle charges and drops when it "
               "leaves for a tour. Dashed line: its reserve, which the plan never goes below.")

# Make the plan visible on the depot page
# (or download it as a CSV file for the people in the depot)
b1, b2, _ = st.columns([1, 1.3, 2])
b2.download_button("Download plan (CSV)", data=pd.DataFrame(csv_rows).to_csv(index=False),
                   file_name=f"charging-plan-{start:%Y-%m-%d}.csv", mime="text/csv",
                   icon=":material/download:", on_click="ignore", width="stretch")
if b1.button("Start tonight", type="primary", icon=":material/play_arrow:", width="stretch"):
    # Tonight's part goes to the Depot page, the whole plan into the table charging_plan
    # (ui_helpers.start_night), and the app opens the Depot page right away
    start_night(plan)
    st.switch_page("pages/4_Depot.py")
