"""
Page 0 · Tonight - the start page: tonight in the depot at a glance (role B, Cosmo).

AI notice: Code created with Claude (Anthropic) on 30 Nov 2026 (the charger note and the first
sentence for new visitors on 1 Dec 2026).
Rebuilt with Claude on 1 Dec 2026 after team feedback (the start page should show the saving at once and
the status of every vehicle, so nobody has to look for it in the app) and a design proposal from the
team: what tonight costs and saves at the top, then one card per vehicle with its battery on arrival
(it can be changed right here), when it charges and how full it leaves. A big fleet gets a list instead.
It shows the plan of ui_helpers.fleet_plan(), the same plan as on the Plan page.
"""

from datetime import datetime, time, timedelta

import pandas as pd
import streamlit as st

import grafiken
from daten import TZ, database_ready, ml_forecast_until, published_until
from ladeplanung import sessions
from ui_helpers import (charger_note, company, departure_of, fleet_plan, init_state, night_plans, set_battery,
                        start_night)

init_state()
now = datetime.now(TZ)
profile = company()
BIG_FLEET = 6   # more vehicles than this: a list instead of cards, so the page stays short

title, status = st.columns([1, 2], vertical_alignment="bottom")
title.caption(f"{now:%A %d %B}" + (f" · {profile['company_name']}" if profile["company_name"] else ""))
title.title("Tonight")
# One sentence for someone who opens the app for the first time: what VOLT does
st.caption("VOLT charges your electric vans in the cheapest hours of the night, and every van is still "
           "ready for its next tour.")

plan = fleet_plan()   # None: no vans yet, or the fleet table has mistakes
if plan is None:
    st.info("Add your vans on the Fleet page, then tonight's plan appears here.")
    st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/local_shipping:")
    st.stop()

prices = plan["prices"]
hours = list(prices["ts"])
rp_kwh = list(prices["rp_kwh"])
is_forecast = list(prices["is_forecast"])

# --- Top right: how up to date the prices are, like the status bar of an app -------------
if database_ready():
    badges = [f":green-badge[:material/check: Prices known until {published_until() - timedelta(hours=1):%a %H:%M}]"]
    ml_until = ml_forecast_until()
    if ml_until is not None and ml_until >= hours[-1]:
        badges.append(f":green-badge[:material/check: ML forecast until {ml_until:%a %H:%M}]")
    else:
        badges.append(":orange-badge[:material/schedule: Later days: last week's prices]")
else:
    badges = [":orange-badge[:material/schedule: Made-up prices: no database yet]"]
status.markdown(" ".join(badges), text_alignment="right")

# --- Each vehicle tonight: everything the cards, the list and the numbers on top need -----------
night_end = datetime.combine(plan["start"].date() + timedelta(days=1), time(12, 0), tzinfo=TZ)
vehicles = []
for r in plan["results"]:
    departure, dep_index = departure_of(r, plan)
    x = r["plan_kwh"]
    # "Tonight" = the hours before it leaves next. Less than 0.05 kWh is rounding noise from the solver.
    tonight = [i for i in range(dep_index) if x[i] >= 0.05]
    kwh = sum(x[i] for i in tonight)
    # Charge level when it leaves = battery at the end of the last hour before the departure
    energy = r["curve"][dep_index - 1] if dep_index > 0 else r["battery_percent"] / 100 * r["battery_kwh"]
    vehicles.append({
        "r": r, "name": r["name"], "departure": departure, "dep_index": dep_index,
        "sessions": sessions(hours[:dep_index], x[:dep_index], is_forecast[:dep_index]),
        "kwh": kwh, "chf": sum(x[i] * rp_kwh[i] / 100 for i in tonight),
        "arrival_kwh": float(sum(r["arrival_kwh"][:dep_index])),
        "arrival_chf": sum(r["arrival_kwh"][i] * rp_kwh[i] / 100 for i in range(dep_index)),
        "kwh_later": float(sum(x[dep_index:])),
        "soc": energy / r["battery_kwh"] * 100,
        # The next tour in % of the battery, e.g. 55 km of a 75 kWh van = 15 %
        "tour": r["trips"][0][2] / r["battery_kwh"] * 100 if r["trips"] else 0,
    })
# Vehicles that cannot be ready first, then in the order they leave
vehicles.sort(key=lambda v: (v["r"]["error"] is None, v["departure"]))
planned = [v for v in vehicles if not v["r"]["error"]]
problems = [v for v in vehicles if v["r"]["error"]]

# --- The answer in big letters: what charging tonight costs and saves ---------------------------
kwh_tonight = sum(v["kwh"] for v in planned)
chf_tonight = sum(v["chf"] for v in planned)
arrival_kwh = sum(v["arrival_kwh"] for v in planned)
arrival_chf = sum(v["arrival_chf"] for v in planned)
# The same kWh at the average price "on arrival" (each van charges the moment it is plugged in)
on_arrival = kwh_tonight * arrival_chf / arrival_kwh if arrival_kwh > 0 else chf_tonight
saved_tonight = on_arrival - chf_tonight
whole_plan = sum(v["r"]["arrival_chf"] - v["r"]["plan_chf"] for v in planned)   # the same as on the Plan page
until = f"{plan['end'] - timedelta(hours=1):%a} 24:00"

with st.container(border=True):
    words, numbers = st.columns([2.5, 1.5], vertical_alignment="center")
    if kwh_tonight < 0.05:
        words.markdown("### No vehicle needs to charge tonight.")
    elif saved_tonight >= 0.01:
        words.markdown(f"### Charging tonight costs CHF {chf_tonight:.2f}, :green[CHF {saved_tonight:.2f} less] "
                       "than charging on arrival.")
    else:
        words.markdown(f"### Charging tonight costs CHF {chf_tonight:.2f}, as much as charging on arrival.")
    if not problems:
        everyone = "The vehicle" if len(vehicles) == 1 else f"All {len(vehicles)} vehicles"
        words.markdown(f"{everyone} will be ready for the next tour. Nothing to do except plug them in.")
    else:
        words.markdown(f":red[**{len(problems)} of {len(vehicles)} vehicles** cannot be ready in time.] "
                       "Their cards below say why.")
    if kwh_tonight >= 0.05:
        charging_hours = [hours[i] for v in planned for i in range(v["dep_index"]) if v["r"]["plan_kwh"][i] >= 0.05]
        first, last = min(charging_hours), max(charging_hours) + timedelta(hours=1)
        words.caption(f"Charging between {first:%H:%M} and {last:%H:%M}, for {chf_tonight / kwh_tonight * 100:.1f} "
                      f"Rp./kWh on average instead of {on_arrival / kwh_tonight * 100:.1f}. "
                      f"Until {until} the whole plan saves CHF {whole_plan:.2f}.")
    n1, n2 = numbers.columns(2)
    n1.metric("Saved tonight", f"−{saved_tonight / on_arrival:.0%}" if on_arrival > 0 and saved_tonight > 0 else "–")
    n2.metric("kWh tonight", f"{kwh_tonight:.0f}")

note = charger_note(plan)                      # too few chargers, or the vehicles share them
if note and note[0] == "warning":
    st.warning(note[1])

# --- One card per vehicle -------------------------------------------------------------------
head, hint = st.columns([1.3, 1.7], vertical_alignment="bottom")
head.subheader("Your vehicles tonight")
hint.caption("Change the battery on arrival, and the plan updates at once.", text_alignment="right")


def battery_changed(name):
    """Callback of a battery box: keep the new level, the page then plans again with it."""
    percent = st.session_state[f"battery {name}"]
    if percent is not None:
        set_battery(name, percent)
        st.toast(f"{name}: arrives with {percent:.0f} %. The plan is updated.", icon=":material/battery_charging_full:")


def list_changed(names):
    """Callback of the list (big fleets): the same for every battery that was changed in it."""
    for row, change in st.session_state.tonight_list["edited_rows"].items():
        if change.get("Arrives with") is not None:
            set_battery(names[row], change["Arrives with"])


def status(v):
    """The short status of a vehicle and its colour, e.g. ("Ready at 05:00", "green")."""
    if v["r"]["error"]:
        return "Not ready in time", "red"
    if v["sessions"]:
        return f"Ready at {v['sessions'][-1][1]:%H:%M}", "green"   # when its last session ends
    if v["kwh_later"] >= 0.05:
        return "Charges on a later night", "blue"
    return "Nothing to charge", "gray"


def leaves_text(v):
    """The last line of a card: how full it leaves, against what its next tour needs."""
    if v["r"]["error"]:
        return f":red[:material/error:] {v['name']} {v['r']['error']}"
    if not v["r"]["trips"]:
        return f":material/event_busy: No tour until {until}."
    return (f":green[:material/check_circle:] Leaves **{v['departure']:%a %H:%M}** with **{v['soc']:.0f} %** · "
            f"next tour needs {v['tour']:.0f} %")


# The hours of the small strip on each card: from the first arrival until the last vehicle leaves
leaving = [v["departure"] for v in vehicles if v["departure"] <= night_end] or [night_end]
strip_end = max(leaving).replace(minute=0) + (timedelta(hours=1) if max(leaving).minute else timedelta(0))
strip = [i for i, hour in enumerate(hours) if hour < strip_end]

choice = st.segmented_control("View", [":material/view_agenda: Cards", ":material/list: List"],
                              default=":material/list: List" if len(vehicles) > BIG_FLEET
                              else ":material/view_agenda: Cards",
                              required=True, label_visibility="collapsed")   # no key: new fleet size, new default

if choice.endswith("List"):
    # One row per vehicle; only "Arrives with" (the battery on arrival) can be changed
    rows = [{"Vehicle": v["name"], "Arrives with": int(round(v["r"]["battery_percent"])),
             "Charges": ", ".join(f"{b:%H:%M}–{e:%H:%M}" for b, e, _, _ in v["sessions"]) or "–",
             "kWh": v["kwh"], "CHF": v["chf"], "Leaves": f"{v['departure']:%a %H:%M}", "Leaves with": v["soc"],
             "Status": status(v)[0]}
            for v in vehicles]
    st.data_editor(pd.DataFrame(rows), key="tonight_list", hide_index=True, width="stretch",
                   disabled=["Vehicle", "Charges", "kWh", "CHF", "Leaves", "Leaves with", "Status"],
                   on_change=list_changed, args=([v["name"] for v in vehicles],),
                   column_config={   # widths in pixels, so every column fits on a laptop
                       "Vehicle": st.column_config.TextColumn(width=110),
                       "Arrives with": st.column_config.NumberColumn(min_value=0, max_value=100, step=5,
                                                                     format="%d %%", width=120,
                                                                     help="The battery when it arrives tonight."),
                       "Charges": st.column_config.TextColumn(width=185),
                       "kWh": st.column_config.NumberColumn(format="%.0f", width=45),
                       "CHF": st.column_config.NumberColumn(format="%.2f", width=55),
                       "Leaves": st.column_config.TextColumn(width=90),
                       "Leaves with": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f %%",
                                                                      width=100),
                       "Status": st.column_config.TextColumn(width=115),
                   })
else:
    for n, v in enumerate(vehicles):
        r = v["r"]
        if n % 2 == 0:
            columns = st.columns(2)   # a new row for every two cards, so a phone keeps the order
        with columns[n % 2].container(border=True):
            name, badge = st.columns([3, 2])
            name.markdown(f"**{v['name']}**")
            name.caption(f"{r['type']} · arrives {r['plug_in']:%H:%M}")
            text, colour = status(v)
            badge.markdown(f":{colour}-badge[{text}]", text_alignment="right")
            label, box = st.columns([3, 2], vertical_alignment="center")
            label.markdown("Battery on arrival (%)")
            box.number_input("Battery on arrival (%)", min_value=0, max_value=100, step=5,
                             value=int(round(r["battery_percent"])), key=f"battery {v['name']}",
                             label_visibility="collapsed", on_change=battery_changed, args=(v["name"],))
            st.caption("Charges automatically")
            if v["sessions"]:
                # e.g. ":green-badge[01:00–03:00] :green-badge[04:00–05:00] · 22 kWh · CHF 4.41"
                # ≈ = the hour's price is a forecast, the exchange has not published it yet
                times = " ".join(f":green-badge[{'≈ ' if forecast else ''}{b:%H:%M}–{e:%H:%M}]"
                                 for b, e, _, forecast in v["sessions"])
                st.markdown(f"{times} · {v['kwh']:.0f} kWh · CHF {v['chf']:.2f}")
            elif v["kwh_later"] >= 0.05:
                st.markdown(f"Not tonight: it charges {v['kwh_later']:.0f} kWh in a later, cheaper night.")
            else:
                st.markdown("Nothing to charge, the battery is full enough.")
            # The night hour by hour: on the road, in the depot, charging
            cells = pd.DataFrame({
                "ts": [hours[i] for i in strip],
                "state": ["charging" if i < v["dep_index"] and r["plan_kwh"][i] >= 0.05 else
                          "in the depot" if hours[i] + timedelta(hours=1) > r["plug_in"]
                          and hours[i] < v["departure"] else "on the road" for i in strip]})
            st.altair_chart(grafiken.hour_strip(cells), width="stretch")
            st.markdown(leaves_text(v))
    st.caption("Green: charging. Grey: in the depot. Light: on the road. ≈ = planned with a forecast price.")

if note and note[0] == "caption":
    st.caption(note[1])

# --- The details, folded away ------------------------------------------------------------------
with st.expander("More about tonight", icon=":material/info:"):
    first_leave = min([v["departure"] for v in vehicles] + [night_end])
    night = prices[(prices["ts"] >= plan["start"]) & (prices["ts"] < first_leave)]
    m1, m2, m3, m4 = st.columns(4)
    if not night.empty:
        cheapest = night.loc[night["rp_kwh"].idxmin()]
        m1.metric("Cheapest hour tonight", f"{cheapest['ts']:%H:%M}", f"{cheapest['rp_kwh']:.1f} Rp./kWh",
                  delta_color="off", delta_arrow="off", border=True)
    leaves_first = min(vehicles, key=lambda v: v["departure"])   # the vehicle that leaves first
    m2.metric("First vehicle leaves", f"{leaves_first['departure']:%H:%M}" if leaves_first["departure"] < night_end
              else f"{leaves_first['departure']:%a %H:%M}", leaves_first["name"],
              delta_color="off", delta_arrow="off", border=True)
    m3.metric("Charged tonight", f"{kwh_tonight:.0f} kWh", f"CHF {chf_tonight:.2f}",
              delta_color="off", delta_arrow="off", border=True)
    # Winter mode: the temperature on the road on the day of the first tour
    factors = plan["factors"]
    day = first_leave.date()
    if factors is None:
        m4.metric("Winter mode", "Off", "switch it on on the Plan page", delta_color="off", delta_arrow="off",
                  border=True)
    elif day in factors:
        temperature, factor = factors[day]
        m4.metric(f"On the road {day:%a}", f"{temperature:.0f} °C", f"+{factor - 1:.0%} energy",
                  delta_color="off", delta_arrow="off", border=True,
                  help="Winter mode (Plan page): in the cold every tour needs more energy, and the plan charges "
                       "for it.")
    else:
        m4.metric("Winter mode", "On", "no weather forecast yet", delta_color="off", delta_arrow="off",
                  border=True)
    # When each vehicle charges tonight (the same chart as on the Depot page, without the clock)
    st.altair_chart(grafiken.timeline_chart(night_plans(plan)[0]), width="stretch")
    caption = "Grey: plugged in. Green: when it charges, in the cheapest hours before it leaves."
    if night["is_forecast"].any():
        caption += (" Some of tonight's hours are planned with forecast prices: the exchange publishes "
                    "tomorrow's prices at about 13:00.")
    st.caption(caption)

# --- Where to go next ------------------------------------------------------------------------
b1, b2, b3, _ = st.columns([1.2, 1.5, 1.5, 1])
if b1.button("Start tonight", type="primary", icon=":material/play_arrow:", width="stretch",
             help="Watch tonight's plan in the simulated depot, hour by hour."):
    start_night(plan)                          # tonight's plan goes to the Depot page
    st.switch_page("pages/4_Depot.py")
if b2.button("Plan for the next days", icon=":material/battery_charging_full:", width="stretch"):
    st.switch_page("pages/3_Plan.py")
if b3.button("Prices and forecast", icon=":material/show_chart:", width="stretch"):
    st.switch_page("pages/1_Prices.py")
