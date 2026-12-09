"""
Page 00 · Home - the landing page: only what matters tonight, in a few seconds.

AI notice: Idea and requirements by the team, layout from Cosmo's mockup; code and comments generated with
Claude (Anthropic); tested in the running app, reviewed and commented by Cosmo.
It shows one answer in a blue-teal card (when to charge tonight, what it costs and saves, whether every vehicle
is ready, and a ring with the saving in %), one button to start the night, four key figures, when each vehicle
charges, what needs attention, and the price curve: tonight, or the next days, where the prices come from the
ML forecast of ml_model.py. The numbers come from ui_helpers.tonight_overview(), the same as on the Tonight page.
Without vehicles, Home shows three set-up steps instead (company, tariff, vehicles, ui_helpers.set_up_steps()).
"""
# This fetches data from other files.
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

import grafiken
import modell
# TZ is the Swiss time zone which determines how far real prices reach
from daten import TZ, database_ready, ml_forecast_until, published_until
from design import badge, card, kpi_row, page_header, ring, section
from ui_helpers import (ask_for_fleet, charger_note, charging_windows, company, data_badges, fleet_plan, init_state,
                        no_fleet_yet, start_night, tonight_overview)

init_state()  # fills st.session_state with start values (only the first time)
now = datetime.now(TZ)  # Current time in Switzerland
profile = company()
# chained conditional for the greeting line
greeting = "Good morning" if 5 <= now.hour < 12 else "Good afternoon" if 12 <= now.hour < 18 else "Good evening"
# The small line above the title, e.g.
# "Saturday 05 December · Post Filiale". %A =weekday, %d = day, %B = month.
eyebrow = f"{now:%A %d %B}" + (f" · {profile['company_name']}" if profile["company_name"] else "")
SUBTITLE = "Tonight at a glance. Everything else is in the menu on the left."

plan = fleet_plan()   # None: no vans yet, or the fleet table has mistakes
if plan is None:  # if there is no plan, show something else and stop
    # A new user gets a sentence about the set-up steps instead of "Tonight at a glance"
    page_header(greeting, "Set up VOLT once, then this page shows tonight's plan." if no_fleet_yet() else SUBTITLE,
                eyebrow)
    if no_fleet_yet():   # a new user: add your own vehicles or load the sample fleet
        ask_for_fleet("home", steps=True)   # step 1 company, step 2 tariff, step 3 vehicles
    else:
        with card("hero"):
            st.markdown("### Fix the fleet table to get tonight's plan")
            st.markdown("Some vehicles have empty or impossible values. The Fleet page says which.")
            st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/arrow_forward:")
    st.stop()  # This stops the page. Nothing further is drawn

overview = tonight_overview(plan)  # shows tonight's numbers from the plan
prices, problems, hours = plan["prices"], overview["problems"], overview["charging_hours"]
page_header(greeting, SUBTITLE, eyebrow, status=data_badges(prices))

# --- 1. The answer in a blue-teal card: what tonight saves, when to charge, whether every vehicle is ready ----
# (the look is in design.py, key "hero")
vehicles = overview["vehicles"]
# e.g. 0.16 = 16 % less else function avoids dividing by 0.
share = overview["saved"] / overview["on_arrival"] if overview["on_arrival"] > 0 else 0
with st.container(key="hero"):
    words, picture = st.columns([2.7, 1], vertical_alignment="center", gap="medium")
    with words:
        st.caption("Tonight's plan")
        if overview["saved"] >= 0.01:
            st.markdown(f"# CHF {overview['saved']:.2f} saved")
        elif hours:
            st.markdown(f"# CHF {overview['chf']:.2f} tonight")
        else:
            st.markdown("# No charging needed tonight")
        if hours:
            window = f"Charge {charging_windows(hours)}"   # e.g. "Charge 23:00–00:00 and 03:00–04:00"
            if overview["saved"] >= 0.01:
                # If the fleet charges tonight: the charging windows and
                # what it costs compared with charging on arrival.
                st.markdown(f"{window} · costs CHF {overview['chf']:.2f} instead of {overview['on_arrival']:.2f}")
            else:
                st.markdown(f"{window} · the same as charging the moment the vans arrive")
        # Ready or not, as a small pill (red if a vehicle cannot be ready in time)
        if problems:
            st.html(f'<span class="pill bad">⚠ {len(problems)} of {len(vehicles)} vehicles cannot be ready '
                    'in time</span>')
        else:
            # All ready: name the first departure, so the user knows the deadline
            first = min(v["departure"] for v in vehicles)
            st.html(f'<span class="pill">✓ All {len(vehicles)} vehicles ready · first leaves '
                    f'{first:%a %H:%M}</span>')
        # The buttons in one row: start the night on the Live depot page, or open the details
        actions = st.container(horizontal=True, gap="small")
        if actions.button("Start tonight", type="primary", icon=":material/play_arrow:",
                          help="Send tonight's plan to the depot and watch each van charge, hour by hour."):
            start_night(plan)                          # tonight's plan goes to the Depot page
            st.switch_page("pages/4_Depot.py")
        if actions.button("See each vehicle", icon=":material/arrow_forward:"):
            st.switch_page("pages/0_Tonight.py")
    if hours:   # the ring: how much less than charging on arrival
        picture.html(ring(share, "vs. on arrival"))

# --- Four key figures with icons ------------------------------------------------------------------------
night = prices[(prices["ts"] >= plan["start"]) & (prices["ts"] < overview["night_end"])]
cheapest = night.loc[night["rp_kwh"].idxmin()]  # idxmin() gives the row of the smallest price
nights = (plan["end"].date() - plan["start"].date()).days          # e.g. Wed to Sat 00:00 = 3 nights
ours = modell.notebook_results("Hold-out")                          # the test of the ML model (Forecast page)
# shows the result of our LightGBM model for the day after tomorrow
lightgbm = ours[(ours["model"] == "LightGBM") & (ours["horizon"] == "D+2")].iloc[0]
kpi_row([
    dict(label="Cheapest hour", value=f"{cheapest['ts']:%H:%M}", note=f"{cheapest['rp_kwh']:.1f} Rp./kWh",
         tone="good"),
    dict(label="Energy tonight", value=f"{overview['kwh']:.0f} kWh", note=f"{len(overview['planned'])} vehicles",
         tone="info"),
    dict(label=f"Saved until {overview['until']}", value=f"CHF {overview['whole_plan']:.2f}",
         note=f"next {nights} nights", tone="good",
         help="Tonight and the next nights together, the same as on the Charging plan page."),
    dict(label="Forecast accuracy", value=f"±{lightgbm['mae']:.1f} Rp.",
         note=f"{lightgbm['improvement']:.0%} better than a simple rule", tone="good",  # shows 0.09 and 9%
         help="How far the ML forecast of the day after tomorrow was off on average, in a test on past days "
              "(Forecast page)."),
])

# --- When each vehicle charges tonight: blue-teal bars on the night ---------------------------------------
if vehicles:  # only if there are vehicles
    section("When each vehicle charges")
    with card("vehicle-timeline"):
        # vehicles that leave before noon tomorrow
        tonight = [v for v in vehicles if v["departure"] <= overview["night_end"]] or vehicles
        last_out = max(v["departure"] for v in tonight)  # when the last vehicle leaves
        # the next few rows show one row per vehicle for the chart.
        rows = [{"name": v["name"], "sessions": v["sessions"],
                 "label": f"{v['kwh']:.0f} kWh · CHF {v['chf']:.2f}"} for v in tonight]
        st.altair_chart(grafiken.vehicle_timeline(rows, (plan["start"], last_out)), width="stretch")
        st.caption("Blue-teal = charging. The plan picks each vehicle's hours so it is ready when it leaves.")

# --- 2. Only what needs attention (nothing to show = a short green line) ---------------------------
todo = [(f"**{v['name']}** {v['r']['error']}", "pages/2_Fleet.py", "Change it on the Fleet page") for v in problems]
note = charger_note(plan)                       # too few chargers for the plan
if note and note[0] == "warning":
    todo.append((note[1], "pages/7_Company.py", "Chargers on the Company page"))
if not database_ready():  # if no database is ready; say that numbers are made up
    todo.append(("These numbers use made-up prices: no price database yet.", None, None))
if todo:
    section("Needs your attention")  # draws out what needs the user's attention
    with card("attention"):
        for text, page, label in todo:
            st.markdown(f":red[:material/error:] {text}")
            if page:
                st.page_link(page, label=label, icon=":material/arrow_forward:")
else:
    st.caption(":green[:material/check_circle:] Nothing needs your attention tonight.")  # if there is nothing to do

# --- 3. The price curve: why these hours, and how far VOLT looks ahead with its ML forecast -------------
section("Electricity price")
with card("price-curve"):
    # home view remembers the choice made above by the user
    view = st.segmented_control("Show", ["Tonight", "Next days · ML forecast"], default="Tonight",
                                required=True, label_visibility="collapsed", key="home_view")
    ml_until = ml_forecast_until()  # end of the ML forecast or none.
    start = pd.Timestamp(now).floor("h")
    if view == "Tonight":
        # From now (or the first arrival) until the last vehicle has left
        leaving = [v["departure"] for v in overview["vehicles"] if v["departure"] <= overview["night_end"]]
        domain = (min(start, pd.Timestamp(plan["start"])), max(leaving or [overview["night_end"]]))
        charging = hours
    else:
        domain = (start, plan["end"])
        # Every hour in which the plan charges, also in the next nights: the ML forecast decides those
        charging = sorted({prices["ts"].iloc[i] for v in overview["planned"]
                           for i, kwh in enumerate(v["r"]["plan_kwh"]) if kwh >= 0.05})
    st.altair_chart(grafiken.price_curve(prices, charging, domain, ml_until, now), width="stretch")
    # The legend names only what the curve shows: last week's prices appear only without a new forecast
    # Only the hours inside the chart decide which legend entries are needed
    shown = prices[(prices["ts"] >= domain[0]) & (prices["ts"] < domain[1])]
    stand_in = shown["is_forecast"] & (shown["ts"] > ml_until if ml_until is not None else True)
    legend = [":blue[■] the fleet charges", ":gray[━] published by the exchange"]
    if (shown["is_forecast"] & ~stand_in).any():
        legend.append(":blue[╍] ML forecast")
    if stand_in.any():
        legend.append(":gray[┈] last week's prices")
    st.caption(" · ".join(legend + [":blue[┆] now"]))
    if view != "Tonight":
        # Where the ML model comes in: the hours the exchange has not published yet
        ours = modell.notebook_results("Hold-out")
        mae = ours[(ours["model"] == "LightGBM") & (ours["horizon"] == "D+2")]["mae"].iloc[0]
        published = published_until()
        # shows a small text for where the ML forecast comes in, or a note that there is no forecast yet
        if ml_until is not None and ml_until >= published:
            st.markdown(f"{badge('ML forecast', 'info', 'auto_awesome')} The exchange has published prices "
                        f"until {published - timedelta(hours=1):%a %H:%M}. For the hours after that, VOLT's "
                        f"machine-learning model (LightGBM, from past prices and the wind and sun "
                        f"forecasts) predicts the price until {ml_until:%a %H:%M}, so the plan can already "
                        f"pick the cheapest night. In tests it was off by **{mae:.1f} Rp./kWh** on average.")
        else:
            st.markdown(f"{badge('ML forecast', 'warn', 'schedule')} No new ML forecast yet, so the plan uses "
                        "last week's prices for the days the exchange has not published. The app makes a "
                        "forecast by itself every day after the new prices are in (about 13:00).")
        # a link to the forecast page
        st.page_link("pages/6_Forecast.py", label="How good is the forecast?", icon=":material/insights:")
