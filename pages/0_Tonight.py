"""
Page 0 · Tonight - the start page: tonight in the depot at a glance.

AI notice: Idea, requirements, feedback and a design proposal by the team; code and comments generated with
Claude (Anthropic); tested in the running app, reviewed and commented by Cosmo.
What tonight costs and saves at the top (four key figure cards), the charging schedule of the whole fleet
with tonight's prices above it, then one card per vehicle with its battery on arrival (it can be changed
right here), when it charges and how full it leaves. A big fleet gets a list instead.
It shows the plan of ui_helpers.fleet_plan(), the same plan as on the Plan page, and the numbers of
ui_helpers.tonight_overview(), which the Home page uses too.
"""

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

import grafiken
from daten import TZ
from design import badge, card, kpi_row, page_header, section
from ui_helpers import (ask_for_fleet, charger_note, charging_windows, company, data_badges, fleet_plan, init_state,
                        night_plans, no_fleet_yet, set_battery, start_night, tonight_overview)

init_state()
now = datetime.now(TZ)
profile = company()  # company profile for the header line
BIG_FLEET = 6   # more vehicles than this: a list instead of cards, so the page stays short
TITLE = "Tonight's charging plan"
# One sentence for someone who opens the app for the first time: what VOLT does
INTRO = "VOLT charges your vans in the cheapest hours of the night, and every van is still ready for its next tour."
eyebrow = f"{now:%A %d %B}" + (f" · {profile['company_name']}" if profile["company_name"] else "")

plan = fleet_plan()   # None: no vans yet, or the fleet table has mistakes
if plan is None:
    page_header(TITLE, INTRO, eyebrow)  # either add your fleet or a hint to fix the table
    if no_fleet_yet():
        ask_for_fleet("tonight")
    else:
        st.info("Some vehicles have empty or impossible values. Fix them on the Fleet page, then tonight's plan "
                "appears here.", icon=":material/local_shipping:")
        st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/arrow_forward:")
    st.stop()

prices = plan["prices"]
hours = list(prices["ts"])  # list of the prices hours

# --- Each vehicle tonight, and the numbers on top: what charging tonight costs and saves ----------
overview = tonight_overview(plan)   # ui_helpers.py, the same numbers as on the Home page
vehicles, planned, problems = overview["vehicles"], overview["planned"], overview["problems"]
kwh_tonight, chf_tonight = overview["kwh"], overview["chf"]
on_arrival, saved_tonight, whole_plan = overview["on_arrival"], overview["saved"], overview["whole_plan"]
until, charging_hours, night_end = overview["until"], overview["charging_hours"], overview["night_end"]

# --- Header: date, title, how up to date the prices are, and the status of the plan --------------
# red pill if there are problems otherwise green "optimized"
plan_status = (badge(f"{len(problems)} not ready", "bad", "error") if problems
               else badge("Optimized", "good", "check_circle"))
page_header(TITLE, INTRO, eyebrow, status=data_badges(prices) + " " + plan_status)

# --- Four key figures --------------------------------------------------------------------------
# savings as a share, 0 if there is nothing to compare
share = saved_tonight / on_arrival if on_arrival > 0 and saved_tonight > 0 else 0
ready = len(vehicles) - len(problems)  # how many vehicles will be ready
window = charging_windows(charging_hours) if charging_hours else "No charging needed"   # e.g. "23:00–00:00"
kpi_row([
    # the following are key figure cards (each a dictionary)
    dict(label="Charging cost tonight", value=f"CHF {chf_tonight:.2f}",
         note=f"CHF {on_arrival:.2f} on arrival",
         help="What tonight's charging costs with the plan: exchange price plus your tariff."),
    dict(label="Saved tonight", value=f"CHF {saved_tonight:.2f}" if saved_tonight >= 0.01 else "CHF 0.00",
         note=f"{share:.0%} less than on arrival" if share else "Same as on arrival", tone="good" if share else None,
         help="Charging on arrival = every van charges at full power the moment it is plugged in."),
    dict(label="Energy scheduled", value=f"{kwh_tonight:.0f} kWh",
         # average price of tonight
         note=f"{window} · {chf_tonight / kwh_tonight * 100:.1f} Rp./kWh" if kwh_tonight >= 0.05 else window,
         help="kWh from the grid tonight, and the average price of these kWh."),
    dict(label="Fleet readiness", value=f"{ready} / {len(vehicles)}",
         note="Ready before they leave" if not problems else f"{len(problems)} cannot be ready in time",
         tone="good" if not problems else "bad"),
])
if planned:
    # saving of the whole plan
    st.caption(f"Until {until} the whole plan saves CHF {whole_plan:.2f}, see the Charging plan page.")

note = charger_note(plan)                      # too few chargers, or the vehicles share them gives out a yellow warning
if note and note[0] == "warning":
    st.warning(note[1], icon=":material/warning:")

# --- The charging schedule of the whole fleet ----------------------------------------------------
# The hours shown: from the first arrival until the last vehicle leaves
# when the vehicles that leave before noon tomorrow, leave.
leaving = [v["departure"] for v in vehicles if v["departure"] <= night_end] or [night_end]
# last departure rounded up to a full hour
strip_end = max(leaving).replace(minute=0) + (timedelta(hours=1) if max(leaving).minute else timedelta(0))
strip = [i for i, hour in enumerate(hours) if hour < strip_end]
plans_tonight = night_plans(plan)[0]
if plans_tonight:
    section("Charging schedule", "Top: the price of each hour, blue-teal where the fleet charges. Below: each "
                                 "vehicle, grey while plugged in, blue-teal while charging, a mark when it leaves.")
    with card("schedule"):  # time range of both charts so they line up.
        domain = (hours[0], strip_end)
        night_prices = prices.iloc[strip]
        st.altair_chart(grafiken.night_price_chart(night_prices, set(charging_hours), domain), width="stretch")
        st.altair_chart(grafiken.timeline_chart(plans_tonight, domain=domain), width="stretch")
        if night_prices["is_forecast"].any():  # a note if some prices are forecasts
            st.caption("Some hours are planned with forecast prices (≈): the exchange publishes "
                       "tomorrow's prices at about 13:00.")

# --- One card per vehicle -------------------------------------------------------------------
section("Vehicles", "Type in how full each van arrives; the plan updates at once.")


def battery_changed(name):  # gets vehicle name through args (line 167).
    """Callback of a battery box: keep the new level, the page then plans again with it."""
    percent = st.session_state[f"battery {name}"]  # value the user typed
    if percent is not None:
        set_battery(name, percent)
        st.toast(f"{name}: arrives with {percent:.0f} %. The plan is updated.", icon=":material/battery_charging_full:")


def list_changed(names):
    """Callback of the list (big fleets): the same for every battery that was changed in it."""
    for row, change in st.session_state.tonight_list["edited_rows"].items():
        # if that has been changed, save the new battery level for that vehicle.
        if change.get("Arrives with") is not None:
            set_battery(names[row], change["Arrives with"])


def status(v):  # short status check and its colour
    """The short status of a vehicle and its meaning, e.g. ("Ready 05:00", "good")."""
    if v["r"]["error"]:
        return "Not ready in time", "bad"
    if v["sessions"]:
        return f"Ready {v['sessions'][-1][1]:%H:%M}", "good"   # when its last session ends
    if v["kwh_later"] >= 0.05:
        return "Charges a later night", "info"
    return "Nothing to charge", "idle"


def leaves_text(v):
    """The last line of a card: when it leaves and how full, against what its next tour needs."""
    if v["r"]["error"]:  # show the reason in red
        return f":red[:material/error:] {v['name']} {v['r']['error']}"
    if not v["r"]["trips"]:  # no tour until the plan ends
        return f":material/event_busy: No tour until {until}."
    return (f":green[:material/check_circle:] Leaves **{v['departure']:%a %H:%M}** with **{v['soc']:.0f} %** · "
            f"next tour needs {v['tour']:.0f} %")  # what the next tour needs, when it leaves and how full it leaves


def vehicle_card(v, parent):
    """One vehicle: name and status, battery, when it charges, the night hour by hour, departure."""
    r = v["r"]
    with card(f"vehicle-{v['name']}", parent):
        # Header: name, type and arrival on the left, the status on the right (one row, also on a phone)
        # the following display the header row, name and type on the left, status badge on the right
        head = st.container(horizontal=True, vertical_alignment="top")
        left = head.container(gap=None)
        left.markdown(f"**{v['name']}**")
        left.caption(f"{r['type']} · arrives {r['plug_in']:%H:%M}")
        text, tone = status(v)
        head.markdown(badge(text, tone), width="content")
        # Battery: the box for the level on arrival, how full it leaves, and the bar
        line = st.container(horizontal=True, vertical_alignment="center", gap="small")
        line.caption("Battery on arrival")
        line.number_input("Battery on arrival (%)", min_value=0, max_value=100, step=5,
                          value=int(round(r["battery_percent"])), key=f"battery {v['name']}",
                          label_visibility="collapsed", on_change=battery_changed, args=(v["name"],), width=120)
        line.markdown(f"% → **{v['soc']:.0f} %**", width="content")
        # a small bar displaying: on arrival, charged tonight and what the next tour needs
        st.altair_chart(grafiken.battery_bar(r["battery_percent"], v["soc"], v["tour"]), width="stretch")
        # When it charges, how much and what it costs
        if v["sessions"]:
            # ≈ = the hour's price is a forecast, the exchange has not published it yet
            times = ", ".join(f"{'≈ ' if forecast else ''}{b:%H:%M}–{e:%H:%M}" for b, e, _, forecast in v["sessions"])
            st.markdown(f":gray[Charges] **{times}**  \n"
                        f":gray[Energy] **{v['kwh']:.0f} kWh** · :gray[Cost] **CHF {v['chf']:.2f}**")
        elif v["kwh_later"] >= 0.05:  # Otherwise later charge during the night or nothing to charge
            st.markdown(f"Not tonight: it charges {v['kwh_later']:.0f} kWh in a later, cheaper night.")
        else:
            st.markdown("Nothing to charge, the battery is full enough.")
        # The night hour by hour: on the road, in the depot, charging
        # (charging if the plan charges then, in the depot between arrival and departure, otherwise on the road)
        cells = pd.DataFrame({
            "ts": [hours[i] for i in strip],
            "state": ["charging" if i < v["dep_index"] and r["plan_kwh"][i] >= 0.05 else
                      "in the depot" if hours[i] + timedelta(hours=1) > r["plug_in"]
                      and hours[i] < v["departure"] else "on the road" for i in strip]})
        st.altair_chart(grafiken.hour_strip(cells), width="stretch")
        st.markdown(leaves_text(v))
        if v["r"]["error"]:   # what to do about it: the km, the reserve and the type are on the Fleet page
            st.page_link("pages/2_Fleet.py", label="Change it on the Fleet page", icon=":material/edit:")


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
    # the following code lists the tables that cannot be changed, only "arrives with" can be changed.
    st.data_editor(pd.DataFrame(rows), key="tonight_list", hide_index=True, width="stretch",
                   disabled=["Vehicle", "Charges", "kWh", "CHF", "Leaves", "Leaves with", "Status"],
                   on_change=list_changed, args=([v["name"] for v in vehicles],),
                   # Only "Arrives with" can be edited; list_changed() saves it and plans again
                   column_config={   # widths in pixels, so every column fits on a laptop
                       "Vehicle": st.column_config.TextColumn(width=110),
                       "Arrives with": st.column_config.NumberColumn(min_value=0, max_value=100, step=5,
                                                                     format="%d %%", width=110,
                                                                     help="The battery when it arrives tonight."),
                       "Charges": st.column_config.TextColumn(width=185),
                       "kWh": st.column_config.NumberColumn(format="%.0f", width=50),
                       "CHF": st.column_config.NumberColumn(format="%.2f", width=60),
                       "Leaves": st.column_config.TextColumn(width=90),
                       "Leaves with": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f %%",
                                                                      width=110),
                       "Status": st.column_config.TextColumn(width=125),
                   })
else:
    for n, v in enumerate(vehicles):
        if n % 2 == 0:
            columns = st.columns(2)   # a new row for every two cards, so a phone keeps the order
        vehicle_card(v, columns[n % 2])
    # explains the colours
    st.caption("Battery bar: slate = on arrival, blue-teal = charged tonight, mark = what the next tour needs. "
               "Hour row: blue-teal = charging, grey = in the depot, light = on the road.")

if note and note[0] == "caption":
    st.caption(note[1])

# --- The details, folded away ------------------------------------------------------------------
with st.expander("More about tonight", icon=":material/info:"):
    first_leave = min([v["departure"] for v in vehicles] + [night_end])
    # prices from the start until the first departure
    night = prices[(prices["ts"] >= plan["start"]) & (prices["ts"] < first_leave)]
    m1, m2, m3 = st.columns(3)
    if not night.empty:  # cheapest hour tonight shows a label a value and a small text underneath
        cheapest = night.loc[night["rp_kwh"].idxmin()]
        m1.metric("Cheapest hour tonight", f"{cheapest['ts']:%H:%M}", f"{cheapest['rp_kwh']:.1f} Rp./kWh",
                  delta_color="off", delta_arrow="off")
    leaves_first = min(vehicles, key=lambda v: v["departure"])   # the vehicle that leaves first
    m2.metric("First vehicle leaves", f"{leaves_first['departure']:%H:%M}" if leaves_first["departure"] < night_end
              else f"{leaves_first['departure']:%a %H:%M}", leaves_first["name"],
              delta_color="off", delta_arrow="off")
    # Winter mode: the temperature on the road on the day of the first tour, is
    # important because the weather can impact how effective the battery of an EV is.
    # factors = {date: (temperature, factor)} from winter mode, or None if it is switched off
    factors = plan["factors"]
    day = first_leave.date()
    if factors is None:
        m3.metric("Winter mode", "Off", "switch it on on the Charging plan page", delta_color="off", delta_arrow="off")
    elif day in factors:
        temperature, factor = factors[day]
        m3.metric(f"On the road {day:%a}", f"{temperature:.0f} °C", f"+{factor - 1:.0%} energy",
                  delta_color="off", delta_arrow="off",
                  help="Winter mode (Charging plan page): in the cold every tour needs more energy, and the plan "
                       "charges for it.")
    else:
        m3.metric("Winter mode", "On", "no weather forecast yet", delta_color="off", delta_arrow="off")

# --- Where to go next ------------------------------------------------------------------------
# the following lines of code create three buttons at the bottom
# of the page, start the night, charging plan page and prices page
actions = st.container(horizontal=True, gap="small")
if actions.button("Start tonight", type="primary", icon=":material/play_arrow:",
                  help="Watch tonight's plan in the simulated depot, hour by hour."):
    start_night(plan)                          # tonight's plan goes to the Depot page
    st.switch_page("pages/4_Depot.py")
if actions.button("Charging plan", icon=":material/battery_charging_full:"):
    st.switch_page("pages/3_Plan.py")
if actions.button("Prices", icon=":material/show_chart:"):
    st.switch_page("pages/1_Prices.py")
