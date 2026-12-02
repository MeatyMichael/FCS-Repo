"""
grafiken.py - the Altair charts of the Plan, Depot and Forecast pages (role D, Charts).

AI notice: Code created with Claude (Anthropic).
Every function takes DataFrames and returns an Altair chart; the page shows
it with st.altair_chart(chart). D can improve these functions and keep the names.
The price chart of the Prices page is in pages/1_Prices.py.
Added with Claude on 1 Dec 2026: hour_strip(), the small row of hours on each card of the Tonight page.
Redesigned with Claude on 1 Dec 2026 (Cosmo's design brief): the colours of the VOLT design system
(design.py), night_price_chart() and battery_bar() for the Tonight page, a departure mark on the
timeline, and a calmer hour-by-hour chart (legend under it, clearer price line).
Added with Claude on 2 Dec 2026 (Cosmo's mockup): vehicle_timeline(), the charging bars of Home.
Later on 2 Dec 2026 (Cosmo: make all charts more appealing, and every charging bar in our blue tone): charging is
the blue-to-teal gradient of the design in every chart (charging_fill(), and gradient_bars() for the Matplotlib
chart of the Prices page), rounded bars, soft
gradient areas under lines, dashed light help lines and 24-hour times everywhere.
"""

import altair as alt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

# The colours of the VOLT design system (design.py and .streamlit/config.toml, since 1 Dec 2026).
# They are picked so that they can be seen on a light page and on a dark page,
# because the charts do not know which mode the viewer uses.
GREEN = "#20A46A"   # saved money, cheap hours
BLUE = "#2878E3"    # our plan, charging (since 2 Dec 2026), "now", buttons
GREY = "#9AA8B6"    # plugged in, normal hours, forecast
LINE = "#7D8DA0"    # lines and text in charts: mid slate, readable on light and on dark
IDLE = "rgba(125, 141, 160, 0.18)"   # a light slate that lets the page shine through
# Vehicles: blues, slate, violet and teal, no green (green means saving)
VAN_COLOURS = [BLUE, "#5B6B7F", "#7DB3F0", "#8B6CC9", "#2A9DA8", "#B0BCC8"]


# The charts let the page or the card shine through (the theme would paint them in the page colour)
TEAL = "#1FBFA9"     # the end of the blue-teal gradient (design.py), since 2 Dec 2026
BACKGROUND = "transparent"
# Help lines: light and dashed, so the data stands out (since 2 Dec 2026)
GRID_DASH = [2, 3]


def charging_fill(upright=False):
    """The fill of a charging bar: the blue-to-teal gradient of the design (Cosmo, 2 Dec 2026: our blue tone).

    Left to right for lying bars (timelines); upright=True: blue at the top, teal at the bottom (standing bars).
    """
    # The same stops as the gradient of the cards (design.GRADIENT): mostly blue, teal only at the end
    stops = [alt.GradientStop(color="#1D5FD8", offset=0), alt.GradientStop(color=BLUE, offset=0.42),
             alt.GradientStop(color=TEAL, offset=1)]
    if upright:
        return alt.Gradient(gradient="linear", x1=0, x2=0, y1=0, y2=1, stops=stops)
    return alt.Gradient(gradient="linear", x1=0, x2=1, y1=0, y2=0, stops=stops)


def soft_area(colour_rgb):
    """A gradient under a line: the colour (e.g. "40, 120, 227") at the top, fading to nothing at the bottom."""
    return alt.Gradient(gradient="linear", x1=1, x2=1, y1=1, y2=0,
                        stops=[alt.GradientStop(color=f"rgba({colour_rgb}, 0.0)", offset=0),
                               alt.GradientStop(color=f"rgba({colour_rgb}, 0.22)", offset=1)])


def gradient_bars(ax, bars):
    """Matplotlib (Prices page): fill the given bars with the blue-to-teal gradient (blue at the top)."""
    limits = ax.get_xlim(), ax.get_ylim()      # imshow would move the axes to the last picture
    colours = LinearSegmentedColormap.from_list("charging", [(0, TEAL), (0.58, BLUE), (1, "#1D5FD8")])   # bottom to top
    steps = np.linspace(0, 1, 256).reshape(-1, 1)
    for bar in bars:
        x, y, width, height = bar.get_x(), bar.get_y(), bar.get_width(), bar.get_height()
        picture = ax.imshow(steps, cmap=colours, origin="lower", aspect="auto", zorder=bar.get_zorder(),
                            extent=(x, x + width, y, y + height))
        picture.set_clip_path(bar)              # only inside the bar
        bar.set_facecolor("none")
    ax.set_xlim(limits[0])
    ax.set_ylim(limits[1])


# Room for the names on the left of the timeline (and the price axis above it), in pixels
LABEL_ROOM = 104


def _local(values):
    """Swiss time without the time-zone label.

    The browser draws times in the viewer's own time zone. Without the
    label, 02:00 stays 02:00 on every computer (and on the screenshots).
    """
    values = pd.to_datetime(pd.Series(values))
    if values.dt.tz is not None:
        values = values.dt.tz_convert("Europe/Zurich").dt.tz_localize(None)
    return values


def _vega_time(ts):
    """A time for Altair's axis settings (start and end of an axis)."""
    return alt.DateTime(year=ts.year, month=ts.month, date=ts.day, hours=ts.hour, minutes=ts.minute)


def fleet_load_chart(load, prices):
    """Stacked bars: kWh per hour per van, with the price as a line on top.

    load: columns ts, ts_end, name, kwh
    prices: columns ts, rp_kwh, is_forecast (every hour of the plan)
    """
    # Each hour's bar ends 6 minutes early, so there is a small gap between the hours
    load = load.assign(ts=_local(load["ts"]).values, ts_end=(_local(load["ts_end"]) - pd.Timedelta(minutes=6)).values)
    prices = prices.reset_index(drop=True)
    prices = prices.assign(ts=_local(prices["ts"]).values,
                           price=prices["is_forecast"].map({False: "real price", True: "forecast"}).values)
    # The dashed forecast line starts at the last real price, so the two lines touch
    first_forecast = prices.index[prices["price"] == "forecast"]
    if len(first_forecast) and first_forecast[0] > 0:
        bridge = prices.loc[[first_forecast[0] - 1]].assign(price="forecast")
        prices = pd.concat([prices, bridge])
    bars = alt.Chart(load).mark_bar().encode(
        x=alt.X("ts:T", title=None, axis=alt.Axis(format="%a %H:%M", tickCount=8, grid=False, labelColor=LINE,
                                                  domain=False, ticks=False)),
        x2="ts_end:T",
        y=alt.Y("sum(kwh):Q", title="Charging (kWh per hour)", stack=True,
                axis=alt.Axis(titleColor=LINE, labelColor=LINE, tickCount=5, domain=False, ticks=False,
                              gridDash=GRID_DASH)),
        color=alt.Color("name:N", title="Vehicle", scale=alt.Scale(range=VAN_COLOURS)),
        tooltip=[alt.Tooltip("name:N", title="Van"),
                 alt.Tooltip("ts:T", title="Hour", format="%a %H:%M"),
                 alt.Tooltip("kwh:Q", title="kWh", format=".1f")],
    )
    line = alt.Chart(prices).mark_line(color="#6B7C90", strokeWidth=2.2, interpolate="step-after",
                                       strokeCap="round").encode(
        x="ts:T",
        y=alt.Y("rp_kwh:Q", title="Price (Rp./kWh)", axis=alt.Axis(titleColor=LINE, labelColor=LINE, grid=False,
                                                                   domain=False, ticks=False)),
        strokeDash=alt.StrokeDash("price:N", title="Price", legend=alt.Legend(symbolType="stroke"), scale=alt.Scale(
            domain=["real price", "forecast"], range=[[1, 0], [5, 4]])),
        tooltip=[alt.Tooltip("ts:T", title="Hour", format="%a %H:%M"),
                 alt.Tooltip("rp_kwh:Q", title="Rp./kWh", format=".1f"),
                 alt.Tooltip("price:N", title="Price")],
    )
    # Since 1 Dec 2026: the legends under the chart, so the bars get the whole width
    return (alt.layer(bars, line).resolve_scale(y="independent").properties(background=BACKGROUND, height=300)
            .configure_legend(orient="bottom", direction="vertical", titleColor=LINE, labelColor=LINE,
                              symbolType="circle"))


def battery_chart(hours, percent, reserve_percent):
    """Charge level of one vehicle over the whole plan, with its reserve as a dashed line.

    hours: the start of every hour of the plan
    percent: charge level (%) at the end of each hour (from ladeplanung.battery_curve)
    reserve_percent: the vehicle's reserve; the line must never go below it after a tour
    """
    df = pd.DataFrame({"ts": _local(pd.Series(hours) + pd.Timedelta(hours=1)).values, "percent": percent})
    # Since 2 Dec 2026: a soft blue area under the line and the reserve with its name
    line = alt.Chart(df).mark_area(color=soft_area("40, 120, 227"), line={"color": BLUE, "strokeWidth": 2.5}).encode(
        x=alt.X("ts:T", title=None, axis=alt.Axis(format="%a %H:%M", grid=False, labelColor=LINE, domain=False,
                                                  ticks=False)),
        y=alt.Y("percent:Q", title="Charge level (%)", scale=alt.Scale(domain=[0, 100]),
                axis=alt.Axis(titleColor=LINE, labelColor=LINE, domain=False, ticks=False, gridDash=GRID_DASH)),
        tooltip=[alt.Tooltip("ts:T", title="Time", format="%a %H:%M"),
                 alt.Tooltip("percent:Q", title="Charge level (%)", format=".0f")],
    )
    reserve_data = pd.DataFrame({"reserve": [reserve_percent], "label": [f"reserve {reserve_percent:.0f} %"]})
    reserve = alt.Chart(reserve_data).mark_rule(color=LINE, strokeDash=[4, 4]).encode(y="reserve:Q")
    name = alt.Chart(reserve_data).mark_text(align="right", baseline="bottom", dy=-4, color=LINE, fontSize=11).encode(
        y="reserve:Q", x=alt.value("width"), text="label:N")
    return alt.layer(line, reserve, name).properties(background=BACKGROUND, height=240)


def timeline_chart(plans, now=None, domain=None):
    """One bar per charging session of each van, and a line at `now` (no line if now is None).

    Since 30 Nov 2026: a light grey bar under them shows when each van is plugged in.
    Since 1 Dec 2026: a small mark when each van leaves, and domain=(first, last) to line it up
    with night_price_chart() on the Tonight page.
    """
    rows = []
    for p in plans:
        # Plans from make_plan() have sessions; a van with nothing to charge gets an empty row
        for begin, finish, _ in p.get("sessions") or [(p["start"], p["end"], 0)]:
            rows.append({"name": p["name"], "start": begin, "end": finish})
    df = pd.DataFrame(rows)
    df["start"], df["end"] = _local(df["start"]).values, _local(df["end"]).values
    # Plugged in: from plug_in to departure (plans made before 30 Nov 2026 do not have plug_in)
    plugged = pd.DataFrame([{"name": p["name"], "start": p["plug_in"], "end": p["departure"]}
                            for p in plans if "plug_in" in p and "departure" in p])
    times = [df["start"].min(), df["end"].max()] + ([_local([now])[0]] if now is not None else [])
    if not plugged.empty:
        plugged["start"], plugged["end"] = _local(plugged["start"]).values, _local(plugged["end"]).values
        times += [plugged["start"].min(), plugged["end"].max()]
    # Show one extra hour after the last bar, so it is not cut off
    last = max(times) + pd.Timedelta(hours=1)
    first = min(times)   # so the blue line also shows before the first van starts
    if domain is not None:
        first, last = _local(list(domain))
    domain = [_vega_time(first), _vega_time(last)]
    # A long night (e.g. a weekend) needs the weekday on the axis
    axis_format = "%a %H:%M" if last - first > pd.Timedelta(hours=20) else "%H:%M"
    bars = alt.Chart(df).mark_bar(color=charging_fill(), cornerRadius=7, height=14).encode(
        x=alt.X("start:T", title=None, axis=alt.Axis(format=axis_format, grid=False, labelColor=LINE),
                scale=alt.Scale(domain=domain)),
        x2="end:T",
        # minExtent: the names take the same room as the price axis of night_price_chart(), so both line up
        y=alt.Y("name:N", title=None, axis=alt.Axis(minExtent=LABEL_ROOM, maxExtent=LABEL_ROOM,
                                                    labelLimit=LABEL_ROOM - 8, domain=False, ticks=False)),
        tooltip=["name", alt.Tooltip("start:T", format="%a %H:%M"), alt.Tooltip("end:T", format="%a %H:%M")],
    )
    layers = [bars]
    if not plugged.empty:
        layers.insert(0, alt.Chart(plugged).mark_bar(color=IDLE, cornerRadius=7, height=14).encode(
            x="start:T", x2="end:T", y="name:N",
            tooltip=[alt.Tooltip("name:N", title="Plugged in"), alt.Tooltip("start:T", format="%a %H:%M"),
                     alt.Tooltip("end:T", title="leaves", format="%a %H:%M")]))
        # When each van leaves: a short dark mark at the end of its grey bar
        layers.append(alt.Chart(plugged).mark_tick(color=LINE, thickness=2, size=20).encode(
            x="end:T", y="name:N",
            tooltip=[alt.Tooltip("name:N", title="Vehicle"), alt.Tooltip("end:T", title="Leaves", format="%a %H:%M")]))
    if now is not None:
        layers.append(alt.Chart(pd.DataFrame({"now": _local([now])})).mark_rule(
            color=BLUE, strokeWidth=2).encode(x="now:T"))
    return alt.layer(*layers).properties(background=BACKGROUND, height=40 + 32 * len(plans))


def night_price_chart(prices, charging, domain):
    """Tonight's price hour by hour, as small bars above the timeline (Tonight page, 1 Dec 2026).

    prices: columns ts, rp_kwh, is_forecast; charging: the hours in which at least one vehicle charges
    (they are blue-teal, so you see that the plan uses the cheap hours); domain: (first, last) like the timeline.
    """
    df = prices.assign(ts=_local(prices["ts"]).values)
    df["end"] = df["ts"] + pd.Timedelta(minutes=50)                 # a small gap between the bars
    df["use"] = ["fleet charges" if hour in charging else "no charging" for hour in prices["ts"]]
    df["price"] = df["is_forecast"].map({True: "forecast", False: "published"})
    first, last = _local(list(domain))
    base = alt.Chart(df).encode(
        x=alt.X("ts:T", title=None, scale=alt.Scale(domain=[_vega_time(first), _vega_time(last)]),
                axis=alt.Axis(labels=False, ticks=False, domain=False, grid=False)),
        x2="end:T",
        y2=alt.datum(0),   # with x2 a bar needs its bottom too, otherwise it is a thin line
        # No axis title (it would push the bars to the right of the timeline): the unit is in the labels
        y=alt.Y("rp_kwh:Q", title=None,
                axis=alt.Axis(minExtent=LABEL_ROOM, maxExtent=LABEL_ROOM, tickCount=3, labelColor=LINE,
                              labelExpr="datum.value + ' Rp.'", domain=False, ticks=False, gridDash=GRID_DASH)),
        # Hours with forecast prices a little lighter (since 2 Dec 2026)
        opacity=alt.condition(alt.datum.price == "forecast", alt.value(0.6), alt.value(1)),
        tooltip=[alt.Tooltip("ts:T", title="Hour", format="%H:%M"),
                 alt.Tooltip("rp_kwh:Q", title="Rp./kWh", format=".1f"),
                 alt.Tooltip("price:N", title="Price"), alt.Tooltip("use:N", title="Fleet")],
    )
    # Two layers since 2 Dec 2026: grey bars, and the charging hours with the blue-to-teal gradient
    idle = base.transform_filter(alt.datum.use == "no charging").mark_bar(color="rgba(125, 141, 160, 0.32)",
                                                                          cornerRadius=3)
    charge = base.transform_filter(alt.datum.use == "fleet charges").mark_bar(color=charging_fill(upright=True),
                                                                              cornerRadius=3)
    return alt.layer(idle, charge).properties(background=BACKGROUND, height=90)


def battery_bar(arrives, leaves, needs):
    """One vehicle's battery as a thin bar (Tonight page, 1 Dec 2026): slate = how full it arrives,
    blue-teal = what it charges tonight, a dark mark = what its next tour needs. All in %."""
    parts = pd.DataFrame({"part": ["arrives with", "charges tonight"],
                          "start": [0, min(arrives, leaves)], "end": [arrives, max(arrives, leaves)]})
    scale = alt.Scale(domain=[0, 100])
    # Since 2 Dec 2026 two layers: slate for the arrival, the blue-to-teal gradient for tonight's charge
    base = alt.Chart(parts).encode(x=alt.X("start:Q", scale=scale, axis=None), x2="end:Q",
                                   tooltip=[alt.Tooltip("part:N", title=" "),
                                            alt.Tooltip("end:Q", title="%", format=".0f")])
    bar = alt.layer(
        base.transform_filter(alt.datum.part == "arrives with").mark_bar(height=10, cornerRadius=5, color="#5B6B7F"),
        base.transform_filter(alt.datum.part == "charges tonight").mark_bar(height=10, cornerRadius=5,
                                                                            color=charging_fill()))
    track = alt.Chart(pd.DataFrame({"start": [0], "end": [100]})).mark_bar(
        height=10, cornerRadius=5, color=IDLE).encode(x=alt.X("start:Q", scale=scale, axis=None), x2="end:Q")
    need = alt.Chart(pd.DataFrame({"needs": [needs]})).mark_tick(color=LINE, thickness=2, size=18).encode(
        x=alt.X("needs:Q", scale=scale), tooltip=[alt.Tooltip("needs:Q", title="Next tour needs (%)", format=".0f")])
    return alt.layer(track, bar, need).properties(background=BACKGROUND, height=28)


def hour_strip(cells):
    """One vehicle's night as a row of small boxes, one per hour (Tonight page, added 1 Dec 2026 with Claude).

    cells: columns ts (the start of each hour) and state: "on the road", "in the depot" or "charging".
    Blue-teal = charging, grey = in the depot, very light = on the road.
    """
    df = cells.assign(ts=_local(cells["ts"]).values)
    # Each box ends 8 minutes before the next hour, so there is a small gap between the boxes
    df["ts_end"] = df["ts"] + pd.Timedelta(minutes=52)
    first, last = df["ts"].min(), df["ts"].max() + pd.Timedelta(hours=1)
    ticks = [_vega_time(t) for t in pd.date_range(first, last, freq="4h")]   # a label every 4 hours
    states = ["on the road", "in the depot", "charging"]
    base = alt.Chart(df).encode(
        x=alt.X("ts:T", title=None, scale=alt.Scale(domain=[_vega_time(first), _vega_time(last)]),
                axis=alt.Axis(format="%H:%M", values=ticks, grid=False, domain=False, ticks=False,
                              labelFontSize=10, labelColor=LINE)),
        x2="ts_end:T",
        tooltip=[alt.Tooltip("ts:T", title="Hour", format="%H:%M"), alt.Tooltip("state:N", title="Status")],
    )
    # rgba = grey that lets the page shine through, so it works on a white and on a black page
    waiting = base.mark_rect(cornerRadius=3, opacity=1).encode(color=alt.Color("state:N", legend=None, scale=alt.Scale(
        domain=states, range=["rgba(125, 141, 160, 0.14)", "rgba(125, 141, 160, 0.4)", BLUE])))
    # Since 2 Dec 2026 the charging hours on top with the blue-to-teal gradient
    charging = base.transform_filter(alt.datum.state == "charging").mark_rect(cornerRadius=3,
                                                                              color=charging_fill(upright=True))
    # Streamlit fits boxes and labels into 66 px: boxes about 18 px
    return alt.layer(waiting, charging).properties(background=BACKGROUND, height=66)


def forecast_errors(results):
    """Forecast page: average error (MAE) of every model, one bar per model and day.

    results: DataFrame model, horizon ("D+2"/"D+3"), mae, from modell.notebook_results().
    """
    bars = alt.Chart(results).encode(
        y=alt.Y("model:N", title=None, sort=list(results["model"].unique()),
                axis=alt.Axis(labelLimit=200)),   # room for "Benchmark profile"
        yOffset=alt.YOffset("horizon:N"),   # the two bars of a model sit next to each other
        x=alt.X("mae:Q", title="Average error in the charging hours (Rp./kWh)",
                axis=alt.Axis(titleColor=LINE, labelColor=LINE, domain=False, ticks=False, gridDash=GRID_DASH)),
        color=alt.Color("horizon:N", title="Forecast for", scale=alt.Scale(range=[BLUE, GREY]),
                        legend=alt.Legend(orient="top", symbolType="circle")),
        # Since 2 Dec 2026: our model (LightGBM) stands out, the four comparisons are lighter
        opacity=alt.condition(alt.datum.model == "LightGBM", alt.value(1), alt.value(0.45)),
        tooltip=[alt.Tooltip("model:N", title="Model"), alt.Tooltip("horizon:N", title="Forecast for"),
                 alt.Tooltip("mae:Q", title="MAE (Rp./kWh)", format=".2f")],
    )
    # The bars, and the number at the end of each bar
    labels = bars.mark_text(align="left", dx=4, color=LINE).encode(text=alt.Text("mae:Q", format=".2f"))
    return (bars.mark_bar(cornerRadiusEnd=5) + labels).properties(background=BACKGROUND, height=320)


def actual_vs_predicted(test):
    """Forecast page: the real price and our forecast, hour by hour."""
    test = test.assign(ts=_local(test["ts"]).values)
    long = test.melt(id_vars="ts", value_vars=["actual", "predicted"],
                     var_name="series", value_name="rp_kwh")
    # Since 2 Dec 2026: 24-hour times, the forecast dashed with a soft blue area, the axis starts near the prices
    x = alt.X("ts:T", title=None, axis=alt.Axis(format="%a %H:%M", tickCount=6, grid=False, labelColor=LINE,
                                                domain=False, ticks=False))
    y = alt.Y("rp_kwh:Q", title="Rp./kWh", scale=alt.Scale(zero=False, nice=True),
              axis=alt.Axis(titleColor=LINE, labelColor=LINE, domain=False, ticks=False, gridDash=GRID_DASH))
    # The area ends a little under the lowest price (an area would otherwise make the axis start at 0)
    bottom = float(np.floor(long["rp_kwh"].min())) - 1
    area = alt.Chart(test).mark_area(color=soft_area("40, 120, 227")).encode(
        x=x, y=alt.Y("predicted:Q"), y2=alt.datum(bottom))
    lines = alt.Chart(long).mark_line(strokeWidth=2.2, strokeCap="round").encode(
        x=x, y=y,
        color=alt.Color("series:N", title=None,
                        scale=alt.Scale(domain=["actual", "predicted"], range=["#6B7C90", BLUE]),
                        legend=alt.Legend(orient="top", symbolType="stroke", labelColor=LINE)),
        strokeDash=alt.StrokeDash("series:N", legend=None,
                                  scale=alt.Scale(domain=["actual", "predicted"], range=[[1, 0], [6, 4]])),
        tooltip=[alt.Tooltip("ts:T", title="Hour", format="%a %H:%M"), alt.Tooltip("series:N", title=" "),
                 alt.Tooltip("rp_kwh:Q", title="Rp./kWh", format=".1f")],
    )
    return alt.layer(area, lines).properties(background=BACKGROUND, height=280)


def savings_growth(nights):
    """Savings page (1 Dec 2026): the money saved so far, night by night, as a green area.

    nights: columns night, saved (CHF that night) and saved_so_far (running total).
    Pointing at the chart shows a line and the numbers of the nearest night.
    """
    fill = alt.Gradient(gradient="linear", x1=1, x2=1, y1=1, y2=0,   # light at the bottom, stronger at the top
                        stops=[alt.GradientStop(color="rgba(32, 164, 106, 0.02)", offset=0),
                               alt.GradientStop(color="rgba(32, 164, 106, 0.28)", offset=1)])
    base = alt.Chart(nights).encode(
        x=alt.X("night:T", title=None, axis=alt.Axis(format="%d %b", grid=False, labelColor=LINE, tickCount=6)),
        y=alt.Y("saved_so_far:Q", title=None,
                axis=alt.Axis(labelExpr="'CHF ' + datum.label", labelColor=LINE, domain=False, ticks=False,
                              tickCount=4, gridDash=[2, 3])))
    area = base.mark_area(color=fill, line={"color": GREEN, "strokeWidth": 2}, interpolate="monotone")
    nearest = alt.selection_point(nearest=True, on="pointerover", fields=["night"], empty=False)
    tooltip = [alt.Tooltip("night:T", title="Night", format="%a %d %b %Y"),
               alt.Tooltip("saved:Q", title="Saved that night (CHF)", format=".2f"),
               alt.Tooltip("saved_so_far:Q", title="Saved so far (CHF)", format=",.2f")]
    # Invisible points that catch the pointer, and a thin line plus a dot on the night it points at
    catch = base.mark_point(opacity=0, size=200).encode(tooltip=tooltip).add_params(nearest)
    rule = base.mark_rule(color=LINE, strokeDash=[3, 3]).encode(
        opacity=alt.condition(nearest, alt.value(0.8), alt.value(0)))
    dot = base.mark_point(filled=True, color=GREEN, size=60).encode(
        opacity=alt.condition(nearest, alt.value(1), alt.value(0)))
    return alt.layer(area, rule, dot, catch).properties(background=BACKGROUND, height=280)


def price_heatmap(week, gap_colour, neutral):
    """Savings page (1 Dec 2026): the average price of each weekday and hour.

    week: columns weekday (Mon ...), hour (0-23) and rp_kwh. Green = cheap, neutral = middle,
    muted red = expensive; the middle is the median of the period, so the colours come from the data.
    gap_colour: the card colour (the small gaps between the boxes), neutral: the middle colour.
    """
    low, mid, high = week["rp_kwh"].min(), week["rp_kwh"].median(), week["rp_kwh"].max()
    hours = "(datum.value < 10 ? '0' : '') + datum.value + ':00'"   # 7 -> "07:00"
    return alt.Chart(week).mark_rect(cornerRadius=3, stroke=gap_colour, strokeWidth=2).encode(
        x=alt.X("hour:O", title=None,
                axis=alt.Axis(labelAngle=0, labelExpr=hours, values=list(range(0, 24, 3)), labelColor=LINE,
                              domain=False, ticks=False)),
        y=alt.Y("weekday:O", title=None, sort=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                axis=alt.Axis(labelColor=LINE, domain=False, ticks=False, labelOverlap=False)),
        color=alt.Color("rp_kwh:Q", title="Average price (Rp./kWh)",
                        scale=alt.Scale(domain=[low, mid, high], range=[GREEN, neutral, "#C2413B"],
                                        interpolate="lab"),   # lab: no purple or teal on the way
                        legend=alt.Legend(orient="bottom", direction="horizontal", gradientLength=220,
                                          titleColor=LINE, labelColor=LINE, format=".0f")),
        tooltip=[alt.Tooltip("weekday:O", title="Day"),
                 alt.Tooltip("hour:O", title="Hour (start)"),
                 alt.Tooltip("rp_kwh:Q", title="Average price (Rp./kWh)", format=".1f")],
    ).properties(background=BACKGROUND, height=330)   # Streamlit fits boxes, hours and legend into it


def price_curve(prices, charging, domain, ml_until=None, now=None):
    """Home page (1 Dec 2026): the price hour by hour as a line, blue-teal where the fleet charges tonight.

    prices: columns ts, rp_kwh, is_forecast. charging: the hours in which the fleet charges tonight.
    domain: (first, last) of the time axis. ml_until: the last hour of the ML forecast (daten.ml_forecast_until()):
    forecast hours up to it come from ml_model.py (blue, dashed, on a light blue band), later forecast hours
    are last week's prices (grey, dotted). now: a thin blue line at the current time.
    """
    df = prices.assign(ts=_local(prices["ts"]).values)
    first, last = _local(list(domain))
    df = df[(df["ts"] >= first.floor("h")) & (df["ts"] < last)]
    ml_end = None if ml_until is None else _local([ml_until])[0]
    df["source"] = ["Published" if not forecast else "ML forecast" if ml_end is not None and ts <= ml_end
                    else "Last week's prices" for ts, forecast in zip(df["ts"], df["is_forecast"])]
    # Each hour as a short flat line from its start to its end, so the curve shows the steps of hourly prices
    points = []
    for n, (ts, price, source) in enumerate(zip(df["ts"], df["rp_kwh"], df["source"])):
        points += [{"ts": ts, "rp_kwh": price, "source": source, "order": 2 * n},
                   {"ts": ts + pd.Timedelta(hours=1), "rp_kwh": price, "source": source, "order": 2 * n + 1}]
    line_data = pd.DataFrame(points)
    scale_x = alt.Scale(domain=[_vega_time(first), _vega_time(last)])
    long_range = last - first > pd.Timedelta(hours=20)
    x_axis = alt.Axis(format="%a %H:%M" if long_range else "%H:%M", grid=False, labelColor=LINE, tickCount=6)
    sources = ["Published", "ML forecast", "Last week's prices"]
    line = alt.Chart(line_data).mark_line(strokeWidth=2.5, strokeCap="round").encode(
        x=alt.X("ts:T", title=None, scale=scale_x, axis=x_axis),
        y=alt.Y("rp_kwh:Q", title=None, scale=alt.Scale(zero=False, nice=True),
                axis=alt.Axis(labelExpr="datum.label + ' Rp.'", labelColor=LINE, domain=False, ticks=False,
                              tickCount=4, gridDash=[2, 3])),
        color=alt.Color("source:N", legend=None, scale=alt.Scale(domain=sources, range=["#6B7C90", BLUE, GREY])),
        strokeDash=alt.StrokeDash("source:N", legend=None,
                                  scale=alt.Scale(domain=sources, range=[[1, 0], [6, 4], [2, 3]])),
        detail="source:N", order="order:Q",
        tooltip=[alt.Tooltip("ts:T", title="Hour", format="%a %H:%M"),
                 alt.Tooltip("rp_kwh:Q", title="Rp./kWh", format=".1f"), alt.Tooltip("source:N", title="Price")])
    layers = []
    # The hours of the ML forecast: a light blue band with its name on top
    ml = df[df["source"] == "ML forecast"]
    if not ml.empty:
        band = pd.DataFrame({"start": [ml["ts"].min()], "end": [ml["ts"].max() + pd.Timedelta(hours=1)],
                             "label": ["ML forecast"]})
        layers.append(alt.Chart(band).mark_rect(color=BLUE, opacity=0.08).encode(
            x=alt.X("start:T", scale=scale_x), x2="end:T"))
        layers.append(alt.Chart(band).mark_text(align="left", baseline="top", dx=6, dy=6, color=BLUE,
                                                fontWeight=600).encode(x="start:T", y=alt.value(0), text="label:N"))
    # The hours in which the fleet charges tonight: blue-teal bands
    charged = df[df["ts"].isin(list(_local(list(charging))))] if charging else df.iloc[:0]   # same time format as df
    if not charged.empty:
        hours = pd.DataFrame({"start": charged["ts"], "end": charged["ts"] + pd.Timedelta(hours=1)})
        layers.append(alt.Chart(hours).mark_rect(color=charging_fill(upright=True), opacity=0.28).encode(
            x=alt.X("start:T", scale=scale_x), x2="end:T",
            tooltip=[alt.Tooltip("start:T", title="The fleet charges", format="%a %H:%M")]))
    # A soft area under the curve (since 2 Dec 2026), down to a little under the lowest price
    bottom = float(np.floor(line_data["rp_kwh"].min())) - 1 if not line_data.empty else 0
    area = alt.Chart(line_data[["ts", "rp_kwh"]]).mark_area(color=soft_area("40, 120, 227"))
    layers.append(area.encode(
        x=alt.X("ts:T", scale=scale_x), y=alt.Y("rp_kwh:Q"), y2=alt.datum(bottom)))
    layers.append(line)
    if now is not None:
        layers.append(alt.Chart(pd.DataFrame({"now": _local([now])})).mark_rule(
            color=BLUE, strokeWidth=1.5, strokeDash=[2, 2]).encode(x=alt.X("now:T", scale=scale_x)))
    return alt.layer(*layers).properties(background=BACKGROUND, height=230)


def vehicle_timeline(rows, domain):
    """Home (2 Dec 2026, Cosmo's mockup): one row per vehicle, a light track for the night and a bar
    for each time it charges (blue to teal, like every charging bar), with its kWh and cost above the right end
    of the track (there it also fits on a phone).

    rows: one dictionary per vehicle: name, sessions [(start, end, kWh, forecast), ...] and label
    (e.g. "36 kWh · CHF 12.91"). domain: (first, last) of the time axis, e.g. 16:00 to 08:00.
    """
    first, last = _local(list(domain))
    names = [row["name"] for row in rows]
    scale_x = alt.Scale(domain=[_vega_time(first), _vega_time(last)])
    x_axis = alt.Axis(format="%H:%M", grid=False, domain=False, ticks=False, labelColor=LINE, tickCount=5,
                      labelPadding=8)
    y = alt.Y("name:N", sort=names, title=None,
              axis=alt.Axis(domain=False, ticks=False, labelFontWeight=600, labelPadding=12, labelLimit=110))
    track = pd.DataFrame({"name": names, "start": first, "end": last})
    bars = pd.DataFrame([{"name": row["name"], "start": start, "end": end, "kwh": kwh}
                         for row in rows for start, end, kwh, _ in row["sessions"]],
                        columns=["name", "start", "end", "kwh"])
    bars = bars.assign(start=_local(bars["start"]).values, end=_local(bars["end"]).values)
    labels = pd.DataFrame({"name": names, "label": [row["label"] for row in rows], "at": last})
    layers = [
        alt.Chart(track).mark_bar(color=IDLE, cornerRadius=7, size=14).encode(
            x=alt.X("start:T", title=None, scale=scale_x, axis=x_axis), x2="end:T", y=y),
        alt.Chart(bars).mark_bar(color=charging_fill(), cornerRadius=7, size=14).encode(
            x=alt.X("start:T", scale=scale_x), x2="end:T", y=y,
            tooltip=[alt.Tooltip("name:N", title="Vehicle"), alt.Tooltip("start:T", title="From", format="%H:%M"),
                     alt.Tooltip("end:T", title="Until", format="%H:%M"),
                     alt.Tooltip("kwh:Q", title="kWh", format=".1f")]),
        # kWh and cost just above the right end of the track
        alt.Chart(labels).mark_text(align="right", baseline="bottom", dy=-10, color=LINE, fontSize=11.5).encode(
            x=alt.X("at:T", scale=scale_x), y=y, text="label:N"),
    ]
    return alt.layer(*layers).properties(background=BACKGROUND, height=46 * len(rows),
                                         padding={"left": 0, "top": 8, "right": 4, "bottom": 0})
