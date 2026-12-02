"""
Page 4 · Depot - the depot displayed like a smart home app (role B, Cosmo).

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
It uses soc_at(), status_at(), changes(), events_until() and load_kw() from depot.py.
Since 30 Nov 2026 (added with Claude): without a plan, the page can start tonight's plan itself.
Since 1 Dec 2026 (added with Claude): the simulated meter data is folded away, so the night comes first.
Since 1 Dec 2026 (added with Claude): a van that waits for a free charger says so, a van that is not
back yet says "On the road", and the button on the empty page is called "Start tonight" like everywhere.
Redesigned with Claude on 1 Dec 2026 (Cosmo's design brief): the page header of design.py, called
"Live depot" like in the menu, with a badge that says the night is simulated.
Removed with Claude on 2 Dec 2026 (team decision): the folded "Depot consumption, last 30 days" with simulated
meter data. It was made up, and the plan, the savings and the forecast never used it.
Changed with Claude on 2 Dec 2026 (Cosmo): without vehicles the page offers "Load the sample fleet"
(ui_helpers.ask_for_fleet()).
Changed with Claude on 2 Dec 2026 (Cosmo: every charging bar in our blue tone): the caption of the timeline.
"""

from datetime import timedelta

import streamlit as st

import grafiken
from depot import changes, events_until, load_kw, soc_at, status_at, waits_for_charger
from design import badge, card, page_header
from ui_helpers import ask_for_fleet, fleet_plan, init_state, no_fleet_yet, start_night

init_state()

# The plans come from the "Start tonight" button on the Tonight page or the Plan page
# (or the button below)
plans = st.session_state.plans
if not plans:
    page_header("Live depot", subtitle="A simulated night in your depot, hour by hour.")
    if no_fleet_yet():   # no vehicles yet: add your own or load the sample fleet
        ask_for_fleet("depot")
        st.stop()
    plan = fleet_plan()   # the same plan as on the Plan page (None: the fleet table is not complete)
    with card("empty"):
        if plan is None:
            st.markdown("**No vehicles to plan yet.**")
            st.caption("Add your vans on the Fleet page, then the depot can simulate tonight.")
            st.page_link("pages/2_Fleet.py", label="Go to Fleet", icon=":material/local_shipping:")
        else:
            st.markdown("**No night is running yet.**")
            st.caption("Start tonight's plan and watch each van charge, hour by hour.")
            if st.button("Start tonight", type="primary", icon=":material/play_arrow:"):
                start_night(plan)
                st.rerun()
            st.page_link("pages/3_Plan.py", label="Or change the plan first", icon=":material/battery_charging_full:")
    st.stop()

night_end = max(plan["end"] for plan in plans)   # when the last van is ready
# How far "Play the night" moves the clock each time: 30 minutes, or 1 hour for a
# long night (a weekend plan can last until Monday morning)
long_night = night_end - st.session_state.sim_start > timedelta(hours=18)
STEP = timedelta(hours=1) if long_night else timedelta(minutes=30)
SPEED = 0.8                    # seconds between two steps while it plays

if "playing" not in st.session_state:
    st.session_state.playing = False


def move_clock(step):
    """Move the simulated clock forward and remember a pop-up for every van that changed."""
    old = st.session_state.clock
    new = old + step
    st.session_state.clock = new
    # changes() gives e.g. ["Van 1 started charging"], shown as pop-ups below
    st.session_state.pending_toasts += changes(plans, old, new)


def advance_clock():
    """Button callback: one hour forward (this also stops the playback).

    A callback runs BEFORE the page is drawn again, so the tiles already
    show the new time.
    """
    st.session_state.playing = False
    move_clock(timedelta(hours=1))


def reset_clock():
    """Button callback: back to the moment the first van was plugged in."""
    st.session_state.playing = False
    st.session_state.clock = st.session_state.sim_start
    st.session_state.pending_toasts = []


def toggle_play():
    """Button callback: start or pause the playback. After the end of the night it starts over."""
    if not st.session_state.playing and st.session_state.clock >= night_end:
        reset_clock()
    st.session_state.playing = not st.session_state.playing


page_header("Live depot", subtitle="A simulated night in your depot. Press “Play the night” and watch the vans "
                                   "charge, or go forward one hour at a time.",
            status=badge("Simulated night", "info", "science"))
# Buttons on the left: pop-ups appear on the right and would cover them there.
b1, b2, b3, _ = st.columns([1.4, 1, 1, 2.6])
if st.session_state.playing:
    b1.button("Pause", on_click=toggle_play, icon=":material/pause:", type="primary", width="stretch")
else:
    b1.button("Play the night", on_click=toggle_play, icon=":material/play_arrow:", type="primary",
              width="stretch")
b2.button("+1 hour", on_click=advance_clock, width="stretch")
b3.button("Reset", on_click=reset_clock, width="stretch")

# What each status looks like: text and badge colour
LOOK = {
    "scheduled": ("Starts {start:%a %H:%M}", "blue"),
    "charging": ("Charging", "green"),                       # green like a charging phone
    "paused": ("Waits for a cheaper hour", "violet"),        # between two charging sessions
    "ready": ("Ready", "gray"),
    "away": ("On the road, back {plug_in:%H:%M}", "orange"),   # not plugged in yet (1 Dec 2026)
}


# A fragment is a part of the page that can be redrawn on its own. While
# "Play the night" is on, Streamlit runs this function again every SPEED
# seconds by itself (run_every), so the clock moves without any click.
@st.fragment(run_every=SPEED if st.session_state.playing else None)
def live_depot():
    """The clock, one tile per van, the timeline and the notifications."""
    if st.session_state.playing:
        if st.session_state.clock >= night_end:   # all vans are ready: stop playing
            st.session_state.playing = False
            st.rerun()                             # redraw the whole page, the button says "Play" again
        move_clock(STEP)

    # Pop-ups for the vans that changed (after "+1 hour" or a step of "Play")
    for message in st.session_state.pending_toasts:
        st.toast(message, icon=":material/ev_station:")
    st.session_state.pending_toasts = []

    clock = st.session_state.clock
    # status_at() says for each van: "scheduled", "charging", "paused" or "ready",
    # e.g. {"Van 1": "charging", "Van 2": "ready"}
    statuses = status_at(plans, clock)
    for plan in plans:   # a van that is not back yet is "away"
        if "plug_in" in plan and clock < plan["plug_in"]:
            statuses[plan["name"]] = "away"
    counts = list(statuses.values())

    # The simulated time big, and the depot in one line, like the top of a smart-home app
    st.markdown(f"## {clock:%a %H:%M}", anchors=False)
    away = f":orange-badge[{counts.count('away')} on the road] " if "away" in counts else ""
    st.markdown(away + f":green-badge[{counts.count('charging')} charging] "
                f":blue-badge[{counts.count('scheduled') + counts.count('paused')} waiting] "
                f":gray-badge[{counts.count('ready')} ready] "
                f"  The depot draws **{load_kw(plans, clock):.0f} kW** right now.")

    # One tile per vehicle, two per row. Like the battery widget on a phone:
    # the name and what it is doing on the left, the charge level big on the right.
    columns = st.columns(2)
    for i, plan in enumerate(plans):
        with columns[i % 2].container(border=True):
            status = statuses.get(plan["name"])
            text, colour = LOOK.get(status, ("?", "gray"))
            if status == "paused" and waits_for_charger(plan, clock):   # another van uses the charger
                text = "Waits for a free charger"
            soc = soc_at(plan, clock)
            left, right = st.columns([2, 1], vertical_alignment="center")   # 2:1 leaves room for "55 %"
            left.markdown(f"**{plan['name']}**")
            left.badge(text.format(**plan), color=colour)
            # \u00a0 = a space that never breaks, so "55 %" stays on one line in a narrow tile (1 Dec 2026)
            right.markdown(f"## {soc:.0f}\u00a0%", text_alignment="right", anchors=False)
            st.progress(min(1.0, soc / 100))
            if "departure" in plan:   # plans made before this version have no departure
                st.caption(f"Leaves {plan['departure']:%a %H:%M}")

    # The whole night as a timeline
    st.subheader("Tonight's plan")
    st.altair_chart(grafiken.timeline_chart(plans, clock), width="stretch")
    st.caption("Grey: plugged in. Blue-teal bars: when each vehicle charges. Thin blue line: the simulated time.")

    # Notifications, newest first, like the notification centre of a phone.
    # events_until() works them out from the plans, so "Reset" empties the list by itself.
    st.subheader("Notifications")
    events = events_until(plans, clock)
    with st.container(border=True):
        if not events:
            st.caption("Nothing has happened yet tonight.")
        for time, text in reversed(events[-6:]):   # the last 6, newest on top
            st.markdown(f":material/ev_station: **{time:%H:%M}**  {text}")


live_depot()
