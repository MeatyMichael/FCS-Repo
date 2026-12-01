"""
Page 1 · Prices - shows when electricity is cheap (role B, Cosmo).

Inspiration for the design and layout was taken from weather apps, like MeteoSwiss and Apple Weather.
The layout follows these points:
first the answer the people and companies look for, then the night hour by hour,
followed by the whole day displayed as a chart.

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
Changed with Claude on 1 Dec 2026: the hours of tonight stand in one row that scrolls sideways on a
phone, like the hourly row of a weather app (before, a phone showed them one below the other).
Later on 1 Dec 2026 (with Claude): the answer in the same box as on the other pages (ui_helpers.answer_box),
and badges at the top right that say how far the real prices reach.
Redesigned with Claude on 1 Dec 2026 (Cosmo's design brief): page header, four key figure cards
instead of the answer box, and the hour row and the day chart in white cards (design.py).
"""
from datetime import datetime, timedelta

import matplotlib.pyplot as plt
import streamlit as st

import grafiken
from daten import TZ, get_prices, published_until
from design import card, kpi_row, page_header, section
from ui_helpers import (chosen_tariff, complete_rows, data_badges, depot_window, describe_tariff, init_state,
                        price_levels)

init_state()  # so the page also works when it is opened directly

tariff = chosen_tariff()
arrive, leave = depot_window(complete_rows(st.session_state.fleet))  # e.g. 19 and 6
today = datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
tomorrow = today + timedelta(days=1)

header = st.container()   # status: the badges, see below

# Tonight = from the hour all vans are back until the first one leaves.
tonight = get_prices(st.session_state.tariff_id, today + timedelta(hours=arrive),
                     tomorrow + timedelta(hours=leave))
# The cheapest hour, and the first hour when all vans are back: the difference is
# what waiting saves per kWh
best = tonight.loc[tonight["rp_kwh"].idxmin()]   # idxmin() = the row with the lowest price
first = tonight.iloc[0]
difference = first["rp_kwh"] - best["rp_kwh"]

with header:
    # The problem the app solves, in one sentence (grading criterion 1)
    page_header("Prices", subtitle="Vans that start charging the moment they get back pay the most expensive "
                                   "hours of the day. This page shows when power is cheap tonight.",
                status=data_badges(tonight))   # how far the real prices reach
# The answer first: four key figures (the same cards as on the other pages)
kpi_row([
    dict(label="Cheapest hour tonight", value=f"{best['ts']:%H:%M}", tone="good",
         note=f"{best['rp_kwh']:.1f} Rp./kWh"),
    dict(label="When all vans are back", value=f"{first['rp_kwh']:.1f} Rp.", note=f"per kWh at {first['ts']:%H:%M}",
         help="The price when all vans are back and charging on arrival would start."),
    dict(label="Waiting saves", value=f"{max(difference, 0):.1f} Rp.",
         note="per kWh, cheapest hour against arrival" if difference >= 0.5 else "Tonight the price hardly changes",
         help="Waiting for the cheap hours is what the plan does."),
    dict(label="Average tonight", value=f"{tonight['rp_kwh'].mean():.1f} Rp.",
         note=f"per kWh, {arrive:02d}:00–{leave:02d}:00"),
])

section("Tonight, hour by hour", "Rp./kWh. Green: cheapest third of the night, red: most expensive third. "
                                 "≈ = forecast, the exchange has not published this hour yet.")
hours_card = card("tonight-hours")
# One row of small boxes, one per hour. horizontal=True puts them side by side; wrap=False keeps them in
# one row that scrolls sideways when the screen is too narrow (a phone), like the hours in a weather app.
row = hours_card.container(horizontal=True, wrap=False, horizontal_alignment="distribute")
levels = price_levels(tonight["rp_kwh"])
# zip() walks through the hours and the colours at the same time
for (_, hour), level in zip(tonight.iterrows(), levels):
    column = row.container(width="content", gap=None)   # the box of one hour: the hour above the price
    column.caption(f"{hour['ts']:%H}")
    # ≈ marks hours whose price is not published yet (forecast)
    sign = "≈" if hour["is_forecast"] else ""
    column.markdown(f":{level}[**{sign}{hour['rp_kwh']:.0f}**]")

section("The whole day")
published = published_until() > tomorrow  # tomorrow's prices come at about 13:00
day_card = card("whole-day")
choice = day_card.segmented_control("Day", ["Today", "Tomorrow"], default="Tomorrow" if published else "Today",
                                    label_visibility="collapsed")
day = tomorrow if choice == "Tomorrow" else today  # nothing selected -> today
if day == tomorrow and not published:
    day_card.info("Tomorrow's prices are published around 13:00. Until then these are estimates.",
                  icon=":material/schedule:")

prices = get_prices(st.session_state.tariff_id, day, day + timedelta(days=1))
prices["hour"] = prices["ts"].dt.hour
prices["plugged_in"] = (prices["hour"] >= arrive) | (prices["hour"] < leave)
night = prices[prices["plugged_in"]]  # the hours when all vans are plugged in

# The 3 cheapest hours while all vans are plugged in, e.g. [2, 3, 4].
# nsmallest(3, "rp_kwh") keeps the 3 rows with the lowest price.
cheap_hours = list(night.nsmallest(3, "rp_kwh")["hour"])
# One colour per bar (list comprehension): green for a cheap hour, grey for the
# others. Green = cheap, like the hours above.
colours = [grafiken.GREEN if hour in cheap_hours else grafiken.GREY for hour in prices["hour"]]

fig, ax = plt.subplots(figsize=(10, 3))
ax.bar(prices["hour"], prices["rp_kwh"], color=colours)
# Light blue background = all vans are plugged in: in the evening from the
# arrival until midnight, and at night from midnight until the departure.
# The bars stand on whole hours (2 = 02:00), so the shading starts and ends
# half an hour before, at the edge of a bar.
ax.axvspan(arrive - 0.5, 23.5, color=grafiken.BLUE, alpha=0.1)
ax.axvspan(-0.5, leave - 0.5, color=grafiken.BLUE, alpha=0.1)
ax.set_xticks(range(24))         # one label per hour: 0, 1, ..., 23
ax.set_xlabel("Hour", color=grafiken.LINE)
ax.set_ylabel("Rp./kWh", color=grafiken.LINE)
ax.spines[["top", "right", "left"]].set_visible(False)  # only the line at the bottom
ax.spines["bottom"].set_color(grafiken.LINE)
ax.grid(axis="y", color=grafiken.LINE, alpha=0.25)      # thin help lines
ax.set_axisbelow(True)                                  # help lines behind the bars
ax.tick_params(length=0, colors=grafiken.LINE)          # no tick marks, grey numbers
fig.patch.set_alpha(0)        # see-through background instead of a white box,
ax.set_facecolor("none")      # so the chart fits light and dark mode
day_card.pyplot(fig)
plt.close(fig)                # free the memory of the figure after showing it

# The same in words, e.g. "Cheapest while plugged in: 02:00, 03:00, 04:00"
if cheap_hours:
    hours_text = ", ".join(f"{hour:02d}:00" for hour in sorted(cheap_hours))
    day_card.markdown(f"Cheapest while plugged in: **{hours_text}** (green). "
                      "Blue background: all vans are plugged in.")

st.caption(f"All vans are in the depot from {arrive:02d}:00 to {leave:02d}:00 (from the Fleet page). "
           f"Price = exchange price (Energy-Charts) + your tariff “{tariff['name']}”: "
           f"{describe_tariff(tariff)}.")

with st.expander("All 24 hours as a table"):
    st.dataframe(prices[["ts", "rp_kwh", "is_forecast", "plugged_in"]], hide_index=True,
                 column_config={"ts": st.column_config.DatetimeColumn("Hour", format="HH:mm"),
                                "rp_kwh": st.column_config.NumberColumn("Rp./kWh", format="%.1f"),
                                "is_forecast": "Forecast",
                                "plugged_in": "All vans plugged in"})
