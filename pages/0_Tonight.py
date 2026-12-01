"""
Page 0 · Tonight - the start page: tonight in the depot at a glance (role B, Cosmo).

AI notice: Code created with Claude (Anthropic) on 30 Nov 2026 (the charger note and the first
sentence for new visitors on 1 Dec 2026).
It shows the plan of ui_helpers.fleet_plan() (the same plan as on the Plan page) in a few
numbers, and starts the night on the Depot page with one button.
"""

from datetime import datetime, time, timedelta

import streamlit as st

import grafiken
from daten import TZ
from ui_helpers import charger_note, company, departure_of, fleet_plan, init_state, night_plans, start_night

init_state()
now = datetime.now(TZ)
profile = company()

st.title("Tonight")
st.caption(f"{now:%A %d %B}" + (f" · {profile['company_name']}" if profile["company_name"] else ""))
# One sentence for someone who opens the app for the first time: what VOLT does
st.markdown("VOLT charges your electric vans in the cheapest hours of the night, and every van is still "
            "ready for its next tour. This is tonight's plan.")

plan = fleet_plan()   # None: no vans yet, or the fleet table has mistakes
if plan is None:
    st.info("Add your vans on the Fleet page, then tonight's plan appears here.")
    st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/local_shipping:")
    st.stop()

prices = plan["prices"]
hours = list(prices["ts"])
rp_kwh = list(prices["rp_kwh"])
planned = [r for r in plan["results"] if not r["error"]]
problems = [r for r in plan["results"] if r["error"]]

# "Tonight" = the hours before each vehicle leaves next. Add up what the plan charges in
# them, and what the same vehicles would charge if they started the moment they arrive.
kwh_tonight = chf_tonight = arrival_kwh = arrival_chf = 0.0
charging_hours, departures = set(), []
for r in planned:
    departure, dep_index = departure_of(r, plan)
    departures.append((departure, r["name"]))
    for i in range(dep_index):
        if r["plan_kwh"][i] >= 0.05:          # less is rounding noise from the solver
            kwh_tonight += r["plan_kwh"][i]
            chf_tonight += r["plan_kwh"][i] * rp_kwh[i] / 100
            charging_hours.add(hours[i])
        arrival_kwh += r["arrival_kwh"][i]
        arrival_chf += r["arrival_kwh"][i] * rp_kwh[i] / 100

# The night: from the first arrival until the first van leaves (at the latest tomorrow 12:00)
night_end = datetime.combine(plan["start"].date() + timedelta(days=1), time(12, 0), tzinfo=TZ)
first_leave = min([departure for departure, _ in departures] + [night_end])
night = prices[(prices["ts"] >= plan["start"]) & (prices["ts"] < first_leave)]

# The answer in a big number: the same saving as on the Plan page
saved = sum(r["arrival_chf"] for r in planned) - sum(r["plan_chf"] for r in planned)
with st.container(border=True):
    st.caption(f"Tonight's plan, until {plan['end'] - timedelta(hours=1):%a} 24:00, "
               "compared with charging as soon as the vans arrive")
    st.markdown(f"# Saves CHF {saved:.2f}")
    if charging_hours:
        first, last = min(charging_hours), max(charging_hours) + timedelta(hours=1)
        sentence = (f"Tonight they charge **{kwh_tonight:.0f} kWh**, between **{first:%H:%M} and {last:%H:%M}**, "
                    f"for **{chf_tonight / kwh_tonight * 100:.1f} Rp./kWh** on average")
        if arrival_kwh > 0:
            sentence += f" instead of {arrival_chf / arrival_kwh * 100:.1f} if they charged on arrival"
    else:
        sentence = "No vehicle needs to charge before it leaves"
    st.markdown(f"**{len(planned)} of {len(plan['results'])} vehicles** are ready for their next tour. "
                + sentence + ".")
    b1, b2, _ = st.columns([1.2, 1.4, 2])
    if b1.button("Start tonight", type="primary", icon=":material/play_arrow:", width="stretch"):
        start_night(plan)                      # tonight's plan goes to the Depot page
        st.switch_page("pages/4_Depot.py")
    if b2.button("See the whole plan", icon=":material/battery_charging_full:", width="stretch"):
        st.switch_page("pages/3_Plan.py")

for r in problems:                             # e.g. "Van 2 cannot reach 60 km before 07:00"
    st.warning(f"{r['name']} {r['error']}")
note = charger_note(plan)                      # too few chargers, or the vehicles share them
if note and note[0] == "warning":
    st.warning(note[1])

# Four tiles, like the widgets of a phone
m1, m2, m3, m4 = st.columns(4)
if not night.empty:
    cheapest = night.loc[night["rp_kwh"].idxmin()]
    m1.metric("Cheapest hour tonight", f"{cheapest['ts']:%H:%M}", f"{cheapest['rp_kwh']:.1f} Rp./kWh",
              delta_color="off", delta_arrow="off", border=True)
if departures:
    departure, name = min(departures)          # the vehicle that leaves first
    m2.metric("First vehicle leaves", f"{departure:%H:%M}" if departure < night_end else f"{departure:%a %H:%M}",
              name, delta_color="off", delta_arrow="off", border=True)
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
    m4.metric(f"On the road {day:%a}", f"{temperature:.0f} °C", f"+{factor - 1:.0%} energy (winter mode)",
              delta_color="off", delta_arrow="off", border=True)
else:
    m4.metric("Winter mode", "On", "no weather forecast yet", delta_color="off", delta_arrow="off", border=True)

# When each vehicle charges tonight (the same chart as on the Depot page, without the clock)
st.subheader("When each vehicle charges")
st.altair_chart(grafiken.timeline_chart(night_plans(plan)[0]), width="stretch")
caption = "Grey: plugged in. Green: when it charges, in the cheapest hours before it leaves."
if night["is_forecast"].any():
    caption += (" Some of tonight's hours are planned with forecast prices: the exchange publishes "
                "tomorrow's prices at about 13:00.")
st.caption(caption)
if note and note[0] == "caption":
    st.caption(note[1])
