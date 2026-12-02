"""
Page 00 · Home - the landing page: only what matters tonight, in a few seconds (role B, Cosmo).

AI notice: Code created with Claude (Anthropic) on 1 Dec 2026, from Cosmo's request for a lean and
intuitive landing page. Everything else stays on the other pages in the menu.
It shows one answer (when to charge tonight, what it costs and saves, whether every vehicle is ready),
one button to start the night, what needs attention, and the price curve: tonight, or the next days,
where the prices come from the ML forecast of ml_model.py. The numbers come from
ui_helpers.tonight_overview(), the same as on the Tonight page.
Changed with Claude on 2 Dec 2026: the price curve ends where the plan ends (ui_helpers.plan_end(): where the ML
forecast ends), and its legend only names the kinds of prices the curve shows.
Later on 2 Dec 2026 (Cosmo: the app starts with an empty fleet): without vehicles, Home asks for the fleet and
offers "Load the sample fleet" (ui_helpers.ask_for_fleet()).
"""

from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

import grafiken
import modell
from daten import TZ, database_ready, ml_forecast_until, published_until
from design import badge, card, page_header, section
from ui_helpers import (ask_for_fleet, charger_note, company, data_badges, fleet_plan, init_state, no_fleet_yet,
                        start_night, tonight_overview)

# The lean version without the price curve: False. The team chooses (1 Dec 2026).
SHOW_PRICE_CURVE = True

init_state()
now = datetime.now(TZ)
profile = company()
greeting = "Good morning" if 5 <= now.hour < 12 else "Good afternoon" if 12 <= now.hour < 18 else "Good evening"
eyebrow = f"{now:%A %d %B}" + (f" · {profile['company_name']}" if profile["company_name"] else "")
SUBTITLE = "Tonight at a glance. Everything else is in the menu on the left."

plan = fleet_plan()   # None: no vans yet, or the fleet table has mistakes
if plan is None:
    page_header(greeting, SUBTITLE, eyebrow)
    if no_fleet_yet():   # a new user: add your own vehicles or load the sample fleet
        ask_for_fleet("home")
    else:
        with card("hero"):
            st.markdown("### Fix the fleet table to get tonight's plan")
            st.markdown("Some vehicles have empty or impossible values. The Fleet page says which.")
            st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/arrow_forward:")
    st.stop()

overview = tonight_overview(plan)
prices, problems, hours = plan["prices"], overview["problems"], overview["charging_hours"]
page_header(greeting, SUBTITLE, eyebrow, status=data_badges(prices))

# --- 1. The answer: when to charge, what it costs and saves, and whether every vehicle is ready ---------
with card("hero"):
    words, figures = st.columns([1.7, 1], vertical_alignment="center", gap="medium")
    with words:
        if hours:
            st.markdown(f"## Charge tonight from {hours[0]:%H:%M} to {hours[-1] + timedelta(hours=1):%H:%M}")
        else:
            st.markdown("## No charging needed tonight")
        if overview["saved"] >= 0.01:
            st.markdown(f"It costs **CHF {overview['chf']:.2f}**, :green[**CHF {overview['saved']:.2f} less**] "
                        "than charging the moment the vans arrive.")
        elif hours:
            st.markdown(f"It costs **CHF {overview['chf']:.2f}**, the same as charging on arrival.")
        vehicles = overview["vehicles"]
        if problems:
            st.markdown(badge(f"{len(problems)} of {len(vehicles)} vehicles cannot be ready in time", "bad", "error"))
        else:
            first = min(v["departure"] for v in vehicles)
            st.markdown(badge(f"All {len(vehicles)} vehicles ready · the first leaves {first:%a %H:%M}",
                              "good", "check_circle"))
        actions = st.container(horizontal=True, gap="small")
        if actions.button("Start tonight", type="primary", icon=":material/play_arrow:",
                          help="Send tonight's plan to the depot and watch each van charge, hour by hour."):
            start_night(plan)                          # tonight's plan goes to the Depot page
            st.switch_page("pages/4_Depot.py")
        if actions.button("See each vehicle", icon=":material/arrow_forward:"):
            st.switch_page("pages/0_Tonight.py")
    with figures:
        # Two numbers that answer "is it worth it?": the saving of the whole plan and the cheapest hour
        st.metric(f"Saved until {overview['until']}", f"CHF {overview['whole_plan']:.2f}",
                  help="Tonight and the next nights together, the same as on the Charging plan page.")
        night = prices[(prices["ts"] >= plan["start"]) & (prices["ts"] < overview["night_end"])]
        cheapest = night.loc[night["rp_kwh"].idxmin()]
        st.metric("Cheapest hour tonight", f"{cheapest['ts']:%H:%M}", f"{cheapest['rp_kwh']:.1f} Rp./kWh",
                  delta_color="green", delta_arrow="off")

# --- 2. Only what needs attention (nothing to show = a short green line) ---------------------------
todo = [(f"**{v['name']}** {v['r']['error']}", "pages/2_Fleet.py", "Change it on the Fleet page") for v in problems]
note = charger_note(plan)                       # too few chargers for the plan
if note and note[0] == "warning":
    todo.append((note[1], "pages/7_Company.py", "Chargers on the Company page"))
if not database_ready():
    todo.append(("These numbers use made-up prices: no price database yet.", None, None))
if todo:
    section("Needs your attention")
    with card("attention"):
        for text, page, label in todo:
            st.markdown(f":red[:material/error:] {text}")
            if page:
                st.page_link(page, label=label, icon=":material/arrow_forward:")
else:
    st.caption(":green[:material/check_circle:] Nothing needs your attention tonight.")

# --- 3. The price curve: why these hours, and how far VOLT looks ahead with its ML forecast -------------
if SHOW_PRICE_CURVE:
    section("Electricity price")
    with card("price-curve"):
        view = st.segmented_control("Show", ["Tonight", "Next days · ML forecast"], default="Tonight",
                                    required=True, label_visibility="collapsed", key="home_view")
        ml_until = ml_forecast_until()
        start = pd.Timestamp(now).floor("h")
        if view == "Tonight":
            # From now (or the first arrival) until the last vehicle has left
            leaving = [v["departure"] for v in overview["vehicles"] if v["departure"] <= overview["night_end"]]
            domain = (min(start, pd.Timestamp(plan["start"])), max(leaving or [overview["night_end"]]))
            green = hours
        else:
            domain = (start, plan["end"])
            # Every hour in which the plan charges, also in the next nights: the ML forecast decides those
            green = sorted({prices["ts"].iloc[i] for v in overview["planned"]
                            for i, kwh in enumerate(v["r"]["plan_kwh"]) if kwh >= 0.05})
        st.altair_chart(grafiken.price_curve(prices, green, domain, ml_until, now), width="stretch")
        # The legend names only what the curve shows: last week's prices appear only without a new forecast
        shown = prices[(prices["ts"] >= domain[0]) & (prices["ts"] < domain[1])]
        stand_in = shown["is_forecast"] & (shown["ts"] > ml_until if ml_until is not None else True)
        legend = [":green[■] the fleet charges", ":gray[━] published by the exchange"]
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
            st.page_link("pages/6_Forecast.py", label="How good is the forecast?", icon=":material/insights:")
