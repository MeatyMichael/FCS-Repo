"""
grafiken.py - the Altair charts of the Plan, Depot and Forecast pages (role D, Charts).

AI notice: Code created with Claude (Anthropic).
Every function takes DataFrames and returns an Altair chart; the page shows
it with st.altair_chart(chart). D can improve these functions and keep the names.
The price chart of the Prices page is in pages/1_Prices.py.
Added with Claude on 1 Dec 2026: hour_strip(), the small row of hours on each card of the Tonight page.
"""

import altair as alt
import pandas as pd

# Apple's system colours, the same as in .streamlit/config.toml (new look, 27 Nov 2026).
# They are picked so that they can be seen on a white page (light mode) and on
# a black page (dark mode), because Python does not know which mode the viewer uses.
GREEN = "#34C759"   # cheap / charging
BLUE = "#0A84FF"    # scheduled / buttons / "now"
GREY = "#AEAEB2"    # normal hours / ready / forecast
LINE = "#8E8E93"    # lines and text in charts: mid grey, readable on white and on black
VAN_COLOURS = [BLUE, GREEN, "#FF9500", "#AF52DE", "#5AC8FA", "#8E8E93"]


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
    load = load.assign(ts=_local(load["ts"]).values, ts_end=_local(load["ts_end"]).values)
    prices = prices.reset_index(drop=True)
    prices = prices.assign(ts=_local(prices["ts"]).values,
                           price=prices["is_forecast"].map({False: "real price", True: "forecast"}).values)
    # The dashed forecast line starts at the last real price, so the two lines touch
    first_forecast = prices.index[prices["price"] == "forecast"]
    if len(first_forecast) and first_forecast[0] > 0:
        bridge = prices.loc[[first_forecast[0] - 1]].assign(price="forecast")
        prices = pd.concat([prices, bridge])
    bars = alt.Chart(load).mark_bar(opacity=0.9).encode(
        x=alt.X("ts:T", title=None, axis=alt.Axis(format="%a %H:%M")),
        x2="ts_end:T",
        y=alt.Y("sum(kwh):Q", title="kWh per hour", stack=True),
        color=alt.Color("name:N", title="Van", scale=alt.Scale(range=VAN_COLOURS)),
        tooltip=[alt.Tooltip("name:N", title="Van"),
                 alt.Tooltip("ts:T", title="Hour", format="%a %H:%M"),
                 alt.Tooltip("kwh:Q", title="kWh", format=".1f")],
    )
    line = alt.Chart(prices).mark_line(color=LINE).encode(
        x="ts:T",
        y=alt.Y("rp_kwh:Q", title="Rp./kWh"),
        strokeDash=alt.StrokeDash("price:N", title="Price", scale=alt.Scale(
            domain=["real price", "forecast"], range=[[1, 0], [5, 4]])),
        tooltip=[alt.Tooltip("ts:T", title="Hour", format="%a %H:%M"),
                 alt.Tooltip("rp_kwh:Q", title="Rp./kWh", format=".1f"),
                 alt.Tooltip("price:N", title="Price")],
    )
    return alt.layer(bars, line).resolve_scale(y="independent").properties(height=320)


def battery_chart(hours, percent, reserve_percent):
    """Charge level of one vehicle over the whole plan, with its reserve as a dashed line.

    hours: the start of every hour of the plan
    percent: charge level (%) at the end of each hour (from ladeplanung.battery_curve)
    reserve_percent: the vehicle's reserve; the line must never go below it after a tour
    """
    df = pd.DataFrame({"ts": _local(pd.Series(hours) + pd.Timedelta(hours=1)).values, "percent": percent})
    line = alt.Chart(df).mark_line(color=BLUE).encode(
        x=alt.X("ts:T", title=None, axis=alt.Axis(format="%a %H:%M")),
        y=alt.Y("percent:Q", title="Charge level (%)", scale=alt.Scale(domain=[0, 100])),
        tooltip=[alt.Tooltip("ts:T", title="Time", format="%a %H:%M"),
                 alt.Tooltip("percent:Q", title="Charge level (%)", format=".0f")],
    )
    reserve = alt.Chart(pd.DataFrame({"reserve": [reserve_percent]})).mark_rule(
        color=LINE, strokeDash=[4, 4]).encode(y="reserve:Q")
    return alt.layer(line, reserve).properties(height=240)


def timeline_chart(plans, now=None):
    """One bar per charging session of each van, and a line at `now` (no line if now is None).

    Since 30 Nov 2026: a light grey bar under them shows when each van is plugged in.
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
    domain = [_vega_time(first), _vega_time(last)]
    # A long night (e.g. a weekend) needs the weekday on the axis
    axis_format = "%a %H:%M" if last - first > pd.Timedelta(hours=20) else "%H:%M"
    bars = alt.Chart(df).mark_bar(color=GREEN, cornerRadius=9, height=18).encode(
        x=alt.X("start:T", title=None, axis=alt.Axis(format=axis_format), scale=alt.Scale(domain=domain)),
        x2="end:T",
        y=alt.Y("name:N", title=None),
        tooltip=["name", alt.Tooltip("start:T", format="%a %H:%M"), alt.Tooltip("end:T", format="%a %H:%M")],
    )
    layers = [bars]
    if not plugged.empty:
        layers.insert(0, alt.Chart(plugged).mark_bar(color=GREY, opacity=0.3, cornerRadius=9, height=18).encode(
            x="start:T", x2="end:T", y="name:N",
            tooltip=[alt.Tooltip("name:N", title="Plugged in"), alt.Tooltip("start:T", format="%a %H:%M"),
                     alt.Tooltip("end:T", title="leaves", format="%a %H:%M")]))
    if now is not None:
        layers.append(alt.Chart(pd.DataFrame({"now": _local([now])})).mark_rule(
            color=BLUE, strokeWidth=2).encode(x="now:T"))
    return alt.layer(*layers).properties(height=40 + 34 * len(plans))


def hour_strip(cells):
    """One vehicle's night as a row of small boxes, one per hour (Tonight page, added 1 Dec 2026 with Claude).

    cells: columns ts (the start of each hour) and state: "on the road", "in the depot" or "charging".
    Green = charging, grey = in the depot, very light = on the road.
    """
    df = cells.assign(ts=_local(cells["ts"]).values)
    # Each box ends 8 minutes before the next hour, so there is a small gap between the boxes
    df["ts_end"] = df["ts"] + pd.Timedelta(minutes=52)
    first, last = df["ts"].min(), df["ts"].max() + pd.Timedelta(hours=1)
    ticks = [_vega_time(t) for t in pd.date_range(first, last, freq="4h")]   # a label every 4 hours
    states = ["on the road", "in the depot", "charging"]
    return alt.Chart(df).mark_rect(cornerRadius=3, opacity=1).encode(
        x=alt.X("ts:T", title=None, scale=alt.Scale(domain=[_vega_time(first), _vega_time(last)]),
                axis=alt.Axis(format="%H:%M", values=ticks, grid=False, domain=False, ticks=False,
                              labelFontSize=10, labelColor=LINE)),
        x2="ts_end:T",
        # rgba = grey that lets the page shine through, so it works on a white and on a black page
        color=alt.Color("state:N", legend=None, scale=alt.Scale(
            domain=states, range=["rgba(142, 142, 147, 0.15)", "rgba(142, 142, 147, 0.45)", GREEN])),
        tooltip=[alt.Tooltip("ts:T", title="Hour", format="%H:%M"), alt.Tooltip("state:N", title="Status")],
    ).properties(height=66)   # Streamlit fits the boxes and the labels into this height: boxes about 18 px


def consumption_chart(meter):
    """kWh charged per night and van over the last days (stacked bars)."""
    return alt.Chart(meter).mark_bar().encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%d %b")),
        y=alt.Y("sum(kwh):Q", title="kWh per night"),
        color=alt.Color("name:N", title="Van", scale=alt.Scale(range=VAN_COLOURS)),
        tooltip=["name", alt.Tooltip("date:T", format="%a %d %b"), "kwh"],
    ).properties(height=260)


def forecast_errors(results):
    """Forecast page: average error (MAE) of every model, one bar per model and day.

    results: DataFrame model, horizon ("D+2"/"D+3"), mae, from modell.notebook_results().
    """
    bars = alt.Chart(results).encode(
        y=alt.Y("model:N", title=None, sort=list(results["model"].unique()),
                axis=alt.Axis(labelLimit=200)),   # room for "Benchmark profile"
        yOffset=alt.YOffset("horizon:N"),   # the two bars of a model sit next to each other
        x=alt.X("mae:Q", title="Average error in the charging hours (Rp./kWh)"),
        color=alt.Color("horizon:N", title="Forecast for", scale=alt.Scale(range=[BLUE, GREY]),
                        legend=alt.Legend(orient="top")),
        tooltip=[alt.Tooltip("model:N", title="Model"), alt.Tooltip("horizon:N", title="Forecast for"),
                 alt.Tooltip("mae:Q", title="MAE (Rp./kWh)", format=".2f")],
    )
    # The bars, and the number at the end of each bar
    labels = bars.mark_text(align="left", dx=4, color=LINE).encode(text=alt.Text("mae:Q", format=".2f"))
    return (bars.mark_bar(cornerRadiusEnd=3) + labels).properties(height=320)


def actual_vs_predicted(test):
    """Forecast page: the real price and our forecast, hour by hour."""
    test = test.assign(ts=_local(test["ts"]).values)
    long = test.melt(id_vars="ts", value_vars=["actual", "predicted"],
                     var_name="series", value_name="rp_kwh")
    return alt.Chart(long).mark_line().encode(
        x=alt.X("ts:T", title=None),
        y=alt.Y("rp_kwh:Q", title="Rp./kWh"),
        color=alt.Color("series:N", title=None, scale=alt.Scale(range=[LINE, BLUE])),
    ).properties(height=280)
