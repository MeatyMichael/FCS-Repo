"""
Page 3 · Plan - when each vehicle charges, from tonight until the end of day 3 (role B, Cosmo).

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
The page never computes a plan itself: it calls plan_fleet() from ladeplanung.py
and only shows the results. Since 30 Nov 2026 (added with Claude): the switch "Winter mode", and the plan
comes from ui_helpers.fleet_plan(), the same plan as on the Tonight and Depot pages.
Since 1 Dec 2026 (added with Claude): the vehicles share the chargers (ui_helpers.charger_note()),
and a first sentence says what the page shows. Later on 1 Dec 2026 (changed with Claude): the units of
the key figures are in their labels, so "CHF 42.48" is no longer cut off, and the button that opens the
Depot page is called "Start tonight", like on the Tonight page. Later still (with Claude): the answer as one
sentence in the same box as on the other pages, the two settings in one box under it, and two cards per row.
Redesigned with Claude on 1 Dec 2026 (Cosmo's design brief): the settings first in one compact card, four key
figure cards, the plan night by night, one compact row per vehicle and a calmer hour-by-hour chart. The plan
and all numbers are computed exactly as before.
Changed with Claude on 2 Dec 2026: before about 13:00 the note under the vehicles says which days use the ML
forecast and which use last week's prices (it said "no ML forecast" although there was one).
"""

from datetime import datetime, time, timedelta

import pandas as pd
import streamlit as st

import grafiken
from checks import check_fleet
from daten import TZ, get_prices, get_vehicle_types, ml_forecast_until, published_until, save_setting
from design import badge, card, kpi_row, page_header, section
from ladeplanung import ETA, sessions
from ui_helpers import (LEAVE_CHOICES, charger_note, complete_rows, data_badges, departure_of, fleet_plan,
                        init_state, start_night, with_types)

init_state()
types = get_vehicle_types()
TITLE = "Charging plan"
INTRO = "When each vehicle charges from tonight until the end of the plan, and what that saves."
header = st.container()   # the title comes first on the page, but its badges need the prices (filled below)


def remember_leave_with():
    """Callback of the slider: keep the choice in electricity_prices.db for next time."""
    save_setting("leave_with_percent", st.session_state.leave_with)


def remember_winter_mode():
    """Callback of the switch: keep the choice in electricity_prices.db for next time."""
    save_setting("winter_mode", "1" if st.session_state.winter_mode else "0")


# Stop if there is no information to plan
fleet = st.session_state.fleet.dropna(subset=["name"])
if fleet.empty:
    with header:
        page_header(TITLE, INTRO)
    st.info("No vehicles yet. Add them on the Fleet page.", icon=":material/local_shipping:")
    st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/arrow_forward:")
    st.stop()

errors = check_fleet(fleet, types)  # the same checks as on the Fleet page
if errors:
    with header:
        page_header(TITLE, INTRO)
    st.error("Please fix the table of vehicles first:\n\n- " + "\n- ".join(errors))
    st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/arrow_forward:")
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
until = f"{end - timedelta(hours=1):%a} 24:00"                # the end of the plan, e.g. "Fri 24:00"
problems = [r for r in results if r["error"]]
with header:
    page_header(TITLE, f"When each vehicle charges from tonight until {until}, and what that saves compared "
                       "with charging on arrival.",
                status=data_badges(prices) + " " + (badge(f"{len(problems)} not ready", "bad", "error") if problems
                                                    else badge("Optimized", "good", "check_circle")))

# --- A. The settings, in one compact card --------------------------------------------------------
# Their values are in st.session_state already when the page starts, so the plan above uses them.
with card("settings"):
    left, middle, right = st.columns([2.2, 1.2, 1.6], vertical_alignment="center", gap="medium")
    # The rule of the linear program: before every departure, the next tour plus the
    # reserve are in the battery. The slider can ask for more, e.g. as a buffer for detours.
    left.select_slider("Vans leave with", options=LEAVE_CHOICES, key="leave_with",
                       format_func=lambda p: "next tour + reserve" if p == 0 else f"at least {p} %",
                       on_change=remember_leave_with,
                       help="Every vehicle always leaves with enough for its next tour plus its reserve. "
                            "Choose more if the vans should leave fuller, e.g. for detours.")
    # Winter mode: on cold days the tours need more energy (ladeplanung.winter_factor)
    middle.toggle("Winter mode", key="winter_mode", on_change=remember_winter_mode,
                  help="In the cold, vehicles use more energy per km (heating, cold battery). Below 15 °C "
                       "every degree colder adds 1.5 %, at most 50 %, with the temperature forecast for each day.")
    right.markdown(f":gray[Planning horizon]  \n**Tonight → {until}**",
                   help="The plan covers tonight and the next days with published or forecast prices.")
    # Winter mode in one sentence: the temperature on the road on each day with tours
    tour_days = [day for day in sorted(factors or {}) if start.date() < day < end.date()]
    if tour_days:
        st.markdown(":gray[:material/ac_unit: Winter mode: each tour needs more energy, the plan charges for it]  "
                    + " ".join(badge(f"{day:%a} {factors[day][0]:.0f} °C · +{factors[day][1] - 1:.0%}", "info")
                               for day in tour_days))
    elif factors is not None:
        st.caption(":material/ac_unit: Winter mode is on, but the database has no weather forecast yet "
                   "(run `python BuildDB.py`), so the plan uses the normal consumption of each type.")

# The chargers: a warning if there are too few, or a note that the vehicles share them
note = charger_note(plan)
if note and note[0] == "warning":
    st.warning(note[1], icon=":material/warning:")

# Collect what the page shows: cards -> one row per vehicle, rows -> the table
# "All numbers", load / arrival_load -> the fleet chart, csv_rows -> the download
cards, rows, load, arrival_load, csv_rows = [], [], [], [], []
planned = []
night_end = datetime.combine(start.date() + timedelta(days=1), time(12, 0), tzinfo=TZ)  # "tonight" ends
for r in results:
    if r["error"]:
        st.error(f"{r['name']} {r['error']}", icon=":material/error:")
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
# The price of the current hour, for the line under the key figures
now = datetime.now(TZ).replace(minute=0, second=0, microsecond=0)
price_now = get_prices(st.session_state.tariff_id, now, now + timedelta(hours=1))["rp_kwh"].iloc[0]

# --- B. How good the plan is: four key figures ---------------------------------------------------
# Show answer in a big number
# (since 1 Dec 2026, with Claude: as four key figure cards, the saving first)
saved_total = arrival_total - plan_total
share = saved_total / arrival_total if arrival_total > 0 and saved_total > 0 else 0
kwh_total = table["Before it leaves (kWh)"].sum() + table["Later nights (kWh)"].sum()
kpi_row([
    dict(label="Saved", value=f"CHF {saved_total:.2f}" if saved_total >= 0.01 else "CHF 0.00",
         note=f"{share:.0%} less than on arrival" if share else "Same as on arrival", tone="good" if share else None,
         help=f"From tonight until {until}, compared with charging as soon as the vans arrive."),
    dict(label="Cost with the plan", value=f"CHF {plan_total:.2f}", note=f"CHF {arrival_total:.2f} on arrival",
         help="Exchange price plus your tariff, for every kWh the plan charges."),
    dict(label="Energy planned", value=f"{kwh_total:.0f} kWh",
         note=f"{table['Before it leaves (kWh)'].sum():.0f} kWh before the vans leave {leave_text}",
         help="kWh from the grid, with charging losses."),
    dict(label="Fleet readiness", value=f"{len(rows)} / {len(vehicles)}",
         note="Enough for every tour" if not problems else f"{len(problems)} cannot be ready",
         tone="good" if not problems else "bad"),
])
st.caption(f"Price now: {price_now:.1f} Rp./kWh (exchange price plus your tariff, this hour).")

# --- C. Night by night -------------------------------------------------------------------------------
section("Night by night", "What the fleet charges in each night of the plan. The plan moves energy into the "
                          "cheapest nights, as long as every tour is covered.")


def night_of(hour):
    """The night an hour belongs to: from noon to noon, so 02:00 on Thursday is Wednesday night."""
    day = (hour - timedelta(hours=12)).date()
    return "Tonight" if day <= start.date() else f"{day:%a} night"


nights = pd.DataFrame(load)
nights["night"] = [night_of(hour) for hour in nights["ts"]]
nights["chf"] = [kwh * price_of[hour] / 100 for hour, kwh in zip(nights["ts"], nights["kwh"])]
by_night = nights.groupby("night", sort=False).agg(kwh=("kwh", "sum"), chf=("chf", "sum"),
                                                   vehicles=("name", "nunique")).reset_index()
by_night["rp_kwh"] = by_night["chf"] / by_night["kwh"] * 100
with card("nights"):
    st.dataframe(by_night, hide_index=True, width="stretch",
                 column_config={"night": st.column_config.TextColumn("Night"),
                                "kwh": st.column_config.ProgressColumn("Energy (kWh)", format="%.0f", min_value=0,
                                                                       max_value=float(by_night["kwh"].max())),
                                "chf": st.column_config.NumberColumn("Cost (CHF)", format="%.2f"),
                                "vehicles": st.column_config.NumberColumn("Vehicles charging", format="%d"),
                                "rp_kwh": st.column_config.NumberColumn("Average price (Rp./kWh)", format="%.1f")})

# --- D. Each vehicle, one compact row ---------------------------------------------------------------
# Displayment of the Fleet
# (since 1 Dec 2026, with Claude: one row per vehicle, its charging night by night)
section("Vehicles", "When each vehicle charges, how full it leaves next, and what the plan saves on it.")
WIDTHS = [1.4, 2.8, 1.5, 0.9]
with card("vehicles"):
    # key="table-head": design.py hides this row on a phone, where the columns stand one below the other
    head = st.container(key="table-head").columns(WIDTHS)
    for column, text in zip(head, ["Vehicle", "Charging", "Next departure", "Saved"]):
        column.caption(text)
    for card_data in cards:
        r = card_data["r"]
        c1, c2, c3, c4 = st.columns(WIDTHS, vertical_alignment="center")
        c1.markdown(f"**{r['name']}**  \n:gray[{r['type']}]")
        # The charging sessions night by night, e.g. "Tonight 01:00–03:00 04:00–05:00"
        by_night_text = {}
        for begin, finish, _, forecast in card_data["sessions"]:
            label = "Tonight" if begin < night_end else (f"{begin:%a}" if 8 <= begin.hour < 17   # during a day stop
                                                         else night_of(begin))
            # ≈ = the price of that hour is a forecast
            by_night_text.setdefault(label, []).append(f"{'≈ ' if forecast else ''}{begin:%H:%M}–{finish:%H:%M}")
        c2.markdown("  \n".join(f":gray[{label}] " + ", ".join(times) for label, times in by_night_text.items())
                    if by_night_text else ":gray[No charging needed]")
        c3.progress(min(1.0, card_data["soc"] / 100),
                    text=f"{card_data['departure']:%a %H:%M} · {card_data['soc']:.0f} %")
        c4.markdown(badge(f"CHF {card_data['saved']:.2f}", "good") if card_data["saved"] >= 0.01
                    else badge("CHF 0.00", "idle"))

if note and note[0] == "caption":
    st.caption(note[1])
# Where the forecast prices come from: our ML model, or a stand-in while it has not run
if prices["is_forecast"].any():
    forecast_end = ml_forecast_until()
    if forecast_end is not None and forecast_end >= hours[-1]:
        st.caption("≈ = planned with forecast prices: our ML model (ml_model.py) predicts day 2 and day 3.")
    elif forecast_end is not None and forecast_end >= published_until():
        # Before about 13:00: the ML forecast covers the next two days, the last day of the plan does not
        st.caption(f"≈ = planned with forecast prices: our ML model (ml_model.py) until {forecast_end:%a %H:%M}, "
                   "after that the same hour one week earlier. Once tomorrow's prices are in (about 13:00), "
                   "the app forecasts the following days as well.")
    else:
        st.caption("≈ = planned with stand-in prices (the same hour one week earlier), because the "
                   "database has no ML forecast for these days yet. The app makes one by itself once the new "
                   "prices are in (after about 13:00).")

# --- E. Hour by hour -------------------------------------------------------------------------------
# Fleet per hour
section("Hour by hour", "Bars: kWh per vehicle and hour. Line: price in Rp./kWh, dashed = forecast.")
# The switch shows the same kWh twice: in our plan, and if every vehicle charged on arrival.
view = st.segmented_control("Show", ["Our plan", "Charging on arrival"], default="Our plan",
                            required=True, label_visibility="collapsed")
shown = arrival_load if view == "Charging on arrival" else load
shown = pd.DataFrame(shown, columns=["ts", "ts_end", "name", "kwh"])  # columns also when empty
with card("hour-by-hour"):
    st.altair_chart(grafiken.fleet_load_chart(shown, prices), width="stretch")
    if view == "Charging on arrival":
        st.caption("What the vehicles would charge if each one started the moment it is plugged in, "
                   "in the expensive evening hours.")
    else:
        st.caption("The plan uses the cheapest hours of all nights, as long as every tour is covered.")

# Details, hidden but clickable
with st.expander("All numbers", icon=":material/table:"):
    # Number formats: 1 decimal for kWh, 2 for CHF. The | joins the dictionaries.
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={c: st.column_config.NumberColumn(format="%.1f") for c in
                                ["Tours (kWh)", "Before it leaves (kWh)", "Later nights (kWh)"]}
                 | {c: st.column_config.NumberColumn(format="%.2f") for c in
                    ["Plan (CHF)", "On arrival (CHF)", "Saved (CHF)"]}
                 | {"% when it leaves": st.column_config.NumberColumn(format="%.0f %%")})
    st.caption(f"kWh from the grid, with {1 - ETA:.0%} charging losses. Tours: what the tours in the plan use.")

with st.expander("One vehicle in detail", icon=":material/battery_charging_full:"):
    chosen = st.selectbox("Vehicle", [r["name"] for r in planned])
    r = next(r for r in planned if r["name"] == chosen)   # next() = the first result with that name
    percent = [energy / r["battery_kwh"] * 100 for energy in r["curve"]]
    st.altair_chart(grafiken.battery_chart(hours, percent, r["reserve_percent"]), width="stretch")
    st.caption("Charge level over the whole plan: it rises while the vehicle charges and drops when it "
               "leaves for a tour. Dashed line: its reserve, which the plan never goes below.")

# Make the plan visible on the depot page
# (or download it as a CSV file for the people in the depot)
actions = st.container(horizontal=True, gap="small")
if actions.button("Start tonight", type="primary", icon=":material/play_arrow:",
                  help="Watch tonight's part of the plan in the simulated depot, hour by hour."):
    # Tonight's part goes to the Depot page, the whole plan into the table charging_plan
    # (ui_helpers.start_night), and the app opens the Depot page right away
    start_night(plan)
    st.switch_page("pages/4_Depot.py")
actions.download_button("Download plan (CSV)", data=pd.DataFrame(csv_rows).to_csv(index=False),
                        file_name=f"charging-plan-{start:%Y-%m-%d}.csv", mime="text/csv",
                        icon=":material/download:", on_click="ignore")
