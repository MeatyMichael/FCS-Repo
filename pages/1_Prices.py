"""
Page 1 · Prices - shows when electricity is cheap (role B, Cosmo).

Inspiration for the design and layout was taken from weather apps, like MeteoSwiss and Apple Weather.
The layout follows these points:
first the answer the people and companies look for, then the night hour by hour,
followed by the next night displayed as a chart.

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
Changed with Claude on 1 Dec 2026: the hours of tonight stand in one row that scrolls sideways on a
phone, like the hourly row of a weather app (before, a phone showed them one below the other).
Later on 1 Dec 2026 (with Claude): the answer in the same box as on the other pages (ui_helpers.answer_box),
and badges at the top right that say how far the real prices reach.
Redesigned with Claude on 1 Dec 2026 (Cosmo's design brief): page header, four key figure cards
instead of the answer box, and the hour row and the day chart in white cards (design.py).
Changed with Claude on 2 Dec 2026 (Cosmo's idea: only the coming night matters): instead of choosing Today or
Tomorrow, one chart of the next night across midnight. Published prices are solid bars, hours the exchange has
not published yet (ML forecast, ≈) are light and hatched, blue = the hours the plan really charges.
Changed with Claude on 2 Dec 2026 (Cosmo: every charging bar in our blue tone): the charging hours are blue,
the published ones with the blue-to-teal gradient of the other charts (grafiken.gradient_bars()).
"""
from datetime import datetime, timedelta

import matplotlib.pyplot as plt
import streamlit as st
from matplotlib.colors import to_rgba
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import grafiken
from daten import TZ, get_prices, ml_forecast_until
from design import card, kpi_row, page_header, section
from ladeplanung import sessions
from ui_helpers import (chosen_tariff, complete_rows, data_badges, depot_window, describe_tariff, fleet_plan,
                        init_state, price_levels, tonight_overview)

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
         note=f"per kWh, {best['ts']:%H:%M} instead of {first['ts']:%H:%M}" if difference >= 0.5
         else "Tonight the price hardly changes",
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

# The next night: from the first van back tonight until the last one leaves tomorrow, e.g. 16:00 to 08:00.
# Only this night matters for the plan, so there is no choice of Today / Tomorrow (Cosmo, 2 Dec 2026).
vans = complete_rows(st.session_state.fleet)
if vans.empty:
    first_in, last_out = arrive, leave
else:
    first_in = min(vans["depot_arrival"]).hour
    last_departure = max(vans["depot_departure"])
    last_out = last_departure.hour + (1 if last_departure.minute > 0 else 0)   # leaves 07:30 -> until 08:00
night = get_prices(st.session_state.tariff_id, today + timedelta(hours=first_in),
                   tomorrow + timedelta(hours=last_out))
# All vans plugged in = from the hour all are back until the first one leaves (the blue background)
night["plugged_in"] = ((night["ts"] >= today + timedelta(hours=arrive))
                       & (night["ts"] < tomorrow + timedelta(hours=leave)))
# The hours in which the plan really charges: the same plan as on the Tonight page (None = mistakes in the fleet)
plan = fleet_plan()
charging_hours = tonight_overview(plan)["charging_hours"] if plan else []
night["charging"] = night["ts"].isin(charging_hours)

# Forecast hours: the exchange publishes the prices of tomorrow at about 13:00. Until then our ML model
# (ml_model.py) fills them in; if there is no ML forecast yet, daten.py takes last week's prices.
ml_until = ml_forecast_until()
forecast = night[night["is_forecast"]]
stand_in = forecast["ts"] > ml_until if ml_until is not None else forecast["is_forecast"]
forecast_label = "≈ estimate (last week's prices)" if stand_in.any() else "≈ ML forecast"
if forecast.empty:
    night_note = "Rp./kWh. The exchange has published every hour of this night."
else:
    what = "an estimate from last week's prices" if stand_in.any() else "our ML forecast"
    night_note = (f"Rp./kWh. Solid bars: published by the exchange. Light, hatched bars (≈): {what}, "
                  "because the exchange publishes these hours at about 13:00.")
section("The next night", night_note)
night_card = card("next-night")

# The hours run over midnight (20, 21, ..., 23, 0, 1, ...), so the bars stand on 0, 1, 2, ... instead of the hour
night["x"] = range(len(night))
# One colour per bar (list comprehension): blue = the fleet charges in this hour, grey = it does not
night["colour"] = [grafiken.BLUE if charging else grafiken.GREY for charging in night["charging"]]
published = night[~night["is_forecast"]]
forecast = night[night["is_forecast"]]

fig, ax = plt.subplots(figsize=(10, 3.2))
published_bars = ax.bar(published["x"], published["rp_kwh"], color=published["colour"])
# Not published yet: the same colour but light (30 %) and hatched, with ≈ on top like in the hour row above
ax.bar(forecast["x"], forecast["rp_kwh"], color=[to_rgba(c, 0.3) for c in forecast["colour"]],
       edgecolor=list(forecast["colour"]), hatch="///", linewidth=0)
for _, hour in forecast.iterrows():
    ax.text(hour["x"], hour["rp_kwh"], "≈", ha="center", va="bottom", color=grafiken.LINE, fontsize=9)
# Light blue background = all vans are plugged in. The bars stand on whole numbers, so the shading
# starts and ends half a bar before and after, at the edge of a bar.
plugged = night[night["plugged_in"]]
if not plugged.empty:
    ax.axvspan(plugged["x"].iloc[0] - 0.5, plugged["x"].iloc[-1] + 0.5, color=grafiken.BLUE, alpha=0.1)
# A dotted line at midnight, between 23:00 and 00:00
after_midnight = night[night["ts"] >= tomorrow]
if not after_midnight.empty:
    ax.axvline(after_midnight["x"].iloc[0] - 0.5, color=grafiken.LINE, linestyle=":", linewidth=1)
# "Now", if the night has already started
now = datetime.now(TZ)
started = night[night["ts"] <= now]
show_now = not started.empty and now < night["ts"].iloc[-1] + timedelta(hours=1)
if show_now:
    ax.axvline(started["x"].iloc[-1] - 0.5 + now.minute / 60, color=grafiken.BLUE, linewidth=1.5)

# Since 2 Dec 2026 (with Claude): the published hours in which the fleet charges get the blue-to-teal gradient of
# the other charts (grafiken.gradient_bars()), after all bars are drawn
grafiken.gradient_bars(ax, [bar for bar, charging in zip(published_bars, published["charging"]) if charging])

# One label per hour, e.g. "17"; the first hour and midnight also get the weekday ("00" and "Thu" below it)
labels = [f"{ts:%H}\n{ts:%a}" if i == 0 or ts.hour == 0 else f"{ts:%H}" for i, ts in enumerate(night["ts"])]
ax.set_xticks(night["x"], labels)
ax.set_ylabel("Rp./kWh", color=grafiken.LINE)
ax.spines[["top", "right", "left"]].set_visible(False)  # only the line at the bottom
ax.spines["bottom"].set_color(grafiken.LINE)
ax.grid(axis="y", color=grafiken.LINE, alpha=0.25)      # thin help lines
ax.set_axisbelow(True)                                  # help lines behind the bars
ax.tick_params(length=0, colors=grafiken.LINE)          # no tick marks, grey numbers
# The legend under the chart: only what the chart shows
legend = [Patch(color=grafiken.GREY, label="published price")]
if not forecast.empty:
    legend.append(Patch(facecolor=to_rgba(grafiken.GREY, 0.3), edgecolor=grafiken.GREY, hatch="///",
                        linewidth=0, label=forecast_label))
if night["charging"].any():
    legend.append(Patch(color=grafiken.BLUE, label="the fleet charges"))
legend.append(Patch(color=grafiken.BLUE, alpha=0.1, label="all vans in the depot"))
if show_now:
    legend.append(Line2D([], [], color=grafiken.BLUE, linewidth=1.5, label="now"))
ax.legend(handles=legend, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=len(legend), frameon=False,
          labelcolor=grafiken.LINE, handlelength=1.2, columnspacing=1.5)
fig.patch.set_alpha(0)        # see-through background instead of a white box,
ax.set_facecolor("none")      # so the chart fits light and dark mode
night_card.pyplot(fig)
plt.close(fig)                # free the memory of the figure after showing it

# The same in words, e.g. "The fleet charges tonight: 23:00–00:00, ≈01:00–04:00"
if plan is None:
    night_card.caption("The blue hours appear when the fleet table has no mistakes (Fleet page).")
elif not night["charging"].any():
    night_card.markdown("Tonight no van needs to charge.")
else:
    # sessions() from ladeplanung.py groups hours in a row: [(start, end, kWh, forecast), ...]
    blocks = sessions(list(night["ts"]), list(night["charging"].astype(float)), list(night["is_forecast"]))
    blocks_text = ", ".join(f"{'≈' if fc else ''}{begin:%H:%M}–{end:%H:%M}" for begin, end, _, fc in blocks)
    night_card.markdown(f"The fleet charges tonight: **{blocks_text}** (blue, the plan of the Tonight page). "
                        "Blue background: all vans are in the depot.")

st.caption(f"All vans are in the depot from {arrive:02d}:00 to {leave:02d}:00 (from the Fleet page). "
           f"Price = exchange price (Energy-Charts) + your tariff “{tariff['name']}”: "
           f"{describe_tariff(tariff)}.")

with st.expander("The night as a table"):
    st.dataframe(night[["ts", "rp_kwh", "is_forecast", "plugged_in", "charging"]], hide_index=True,
                 column_config={"ts": st.column_config.DatetimeColumn("Hour", format="ddd HH:mm"),
                                "rp_kwh": st.column_config.NumberColumn("Rp./kWh", format="%.1f"),
                                "is_forecast": "≈ Forecast",
                                "plugged_in": "All vans plugged in",
                                "charging": "The fleet charges"})
