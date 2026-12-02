"""
ui_helpers.py - small helpers shared by all pages (role B, Cosmo).

This file helps define code used by all pages of the app (mainly for UI (user interface) and UE (user experience)).
It continues to be improved and adapted depending on the needs of the team.

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
Added with Claude on 29/30 Nov 2026: fleet_overview, the CSV functions, type_renames, winter_mode_factors,
fleet_plan, departure_of, night_plans, start_night and download_prices.
Added with Claude on 1 Dec 2026: charger_note (the plan shares the chargers), and night_plans()
shares out the minutes of every hour with depot.share_chargers() (vans only change chargers 07:30-17:00).
Added with Claude on 1 Dec 2026 (later): set_battery() for the battery boxes on the Tonight page, and
answer_box() and data_badges(), so every page shows its answer and the state of the prices the same way.
Changed with Claude on 1 Dec 2026 (Cosmo's design brief): answer_box() and card_header() are replaced by the
page header, key figure cards and cards of design.py; data_badges() stays and uses design.badge().
Later on 1 Dec 2026 (with Claude): tonight_overview(), the numbers of tonight for the Tonight and the Home page.
Changed with Claude on 2 Dec 2026 (Cosmo: before 13:00 the badge said "last week's prices" although the ML
forecast covers the next two days): data_badges() shows the ML forecast and last week's prices separately.
Changed with Claude on 2 Dec 2026 (Cosmo: the plan should stop where the ML forecast ends, not plan charging with
last week's prices after it): plan_end() decides how far fleet_plan() looks ahead.
Added with Claude on 2 Dec 2026 (Cosmo: start with an empty fleet, with a button for the sample): no_fleet_yet(),
load_sample() and ask_for_fleet(). Later that day (Cosmo): on Home, ask_for_fleet(steps=True) shows three set-up
steps (company, tariff, vehicles) and ticks off the ones already done.
Changed with Claude on 2 Dec 2026 (Cosmo's mockup): set_up_steps() as a blue-teal welcome card with one card
per step.
Added with Claude on 2 Dec 2026 (review): charging_windows(), the charging hours as time windows.
"""

from datetime import datetime, time, timedelta

import math

import pandas as pd
import streamlit as st

import BuildDB
from checks import check_fleet
from design import badge, card
from daten import (KM_COLUMNS, STOP_COLUMNS, TZ, database_ready, get_fleet, get_prices, get_setting, get_tariffs,
                   get_temperatures, get_vehicle_types, load_sample_fleet, ml_forecast_until, published_until,
                   save_battery, save_charging_plan)
from depot import make_plan, share_chargers
from ladeplanung import ETA, SWAP_FROM, SWAP_UNTIL, charger_use, plan_fleet, sessions, swap_hours, winter_factors

# The choices of "Vans leave with" on the Plan page: 0 = just the next tour plus the
# reserve (the rule of the linear program), or at least 50 %, 60 %, ..., 100 %
LEAVE_CHOICES = [0, 50, 60, 70, 80, 90, 100]


def init_state():
    """Puts the default values into st.session_state, but only once.

    Streamlit runs the whole script again on every click, so normal variables start fresh each time.
    st.session_state works like a dictionary and is shared by all pages.
    The fleet, the tariffs, the number of chargers and "Vans leave with" come from electricity_prices.db
    """

    defaults = {
        "plans": [],                  # filled by "Start tonight" (Tonight, Plan or Depot page)
        "clock": None,                # simulated time on the Depot page
        "sim_start": None,            # when the simulation starts (first van plugged in)
        "pending_toasts": [],         # notifications to show after "+1 hour"
    }
    # Only set a value if the key is missing, so a click does not reset it
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    if "tariff_id" not in st.session_state:
        # The tariff chosen last time (table settings). If it was deleted since, take the first one.
        ids = [int(i) for i in get_tariffs()["tariff_id"]]
        saved = int(get_setting("selected_tariff", ids[0]))
        st.session_state.tariff_id = saved if saved in ids else ids[0]
    if "chargers" not in st.session_state:
        st.session_state.chargers = int(get_setting("num_charging_stations", 4))
    if "fleet" not in st.session_state:
        st.session_state.fleet = get_fleet()
    if "leave_with" not in st.session_state:
        # Saved in the table settings; rounded to the nearest choice of the slider (e.g. 83 -> 80)
        saved = float(get_setting("leave_with_percent", 0))
        st.session_state.leave_with = min(LEAVE_CHOICES, key=lambda choice: abs(choice - saved))
    if "winter_mode" not in st.session_state:
        # Winter mode (Plan page) is on unless the user turned it off ("0" in the table settings)
        st.session_state.winter_mode = get_setting("winter_mode", "1") == "1"


def no_fleet_yet():
    """True while there are no vehicles (since 2 Dec 2026 a new database starts without the sample fleet)."""
    return st.session_state.fleet.dropna(subset=["name"]).empty


def load_sample():
    """Button "Load the sample fleet": BuildDB.py's 4 sample vehicles into the database and the app."""
    load_sample_fleet()
    st.session_state.fleet = get_fleet()
    st.session_state.pop("fleet_editor", None)   # the table on the Fleet page starts again with the new vans
    st.session_state.plans = []                  # a night started with the old fleet no longer fits


def ask_for_fleet(page, steps=False):
    """What a page shows while there are no vehicles: add your own or load the sample (2 Dec 2026, Cosmo).

    page: a short unique name for the keys, e.g. "home".
    steps: True on Home: the three set-up steps (company, tariff, vehicles) instead of the short version.
    """
    if steps:
        set_up_steps(page)
        return
    with card(f"no-fleet-{page}"):
        st.markdown("### Add your fleet to start")
        st.markdown("VOLT plans each vehicle's charging into the cheapest hours of the night. For that it needs "
                    "your vehicles: add your own, or try VOLT with a sample fleet of 4 delivery vehicles "
                    "(you can change or delete them later).")
        left, right, _ = st.columns([1.2, 1.2, 1.6], vertical_alignment="center")
        left.button("Load the sample fleet", type="primary", icon=":material/science:", on_click=load_sample,
                    key=f"sample-{page}", width="stretch")
        right.page_link("pages/2_Fleet.py", label="Add your own vehicles", icon=":material/add:")


def set_up_steps(page):
    """Home for a new user: three steps to set up VOLT, each with a link or button (2 Dec 2026, Cosmo).

    A step that is already done gets a green tick. Steps 1 and 2 have example values, so only
    step 3 (the vehicles) is needed before Home shows tonight's plan.
    In the look of Cosmo's mockup (later on 2 Dec): a blue-teal welcome card, then one card per step.
    """
    profile = company()
    tariff = chosen_tariff()
    name = profile["company_name"]
    chargers = st.session_state.chargers
    has_tariff = tariff["source"] != "PLACEHOLDER"
    with st.container(key=f"hero-welcome-{page}"):     # "hero" = the blue-teal card of design.py
        st.caption("Welcome to VOLT")
        st.markdown("## Get started in 3 steps")
        st.markdown("VOLT plans each vehicle's charging into the cheapest hours of the night. Steps 1 and 2 "
                    "have example values, so you can also start with step 3 right away.")
        st.html(f'<span class="pill">{int(bool(name)) + int(has_tariff)} of 3 done</span>')
    columns = st.columns(3, gap="medium")

    def step(number, done, title, text):
        """One step in its own card: the number (a tick once done), the title and the text.
        Returns the card, for the button or link of the step."""
        box = card(f"step-{number}-{page}", columns[number - 1], height="stretch")
        mark = '<div class="step-mark done">check</div>' if done else f'<div class="step-mark">{number}</div>'
        box.html(mark)
        box.markdown(f"**{title}** {badge('Done', 'good', 'check')}" if done else f"**Step {number} · {title}**")
        box.markdown(text)
        return box

    action = step(1, bool(name), "Your company",
                  f"Saved: {name}, {chargers} chargers in the depot." if name else
                  f"Your company's name and how many chargers the depot has (now {chargers}).")
    action.page_link("pages/7_Company.py", label="Company", icon=":material/store:")

    action = step(2, has_tariff, "Your electricity tariff",
                  f"What you pay on top of the exchange price. Now: “{tariff['name']}”, "
                  f"{describe_tariff(tariff)}. Choose another one in the sidebar under Tariff, "
                  "or enter your own on the Company page.")
    action.page_link("pages/7_Company.py", label="Tariffs", icon=":material/payments:")

    action = step(3, False, "Your vehicles",
                  "Add your own vehicles on the Fleet page, or try VOLT with a sample fleet of 4 delivery "
                  "vehicles (you can change or delete them later). Then Home shows tonight's plan.")
    action.button("Load the sample fleet", type="primary", icon=":material/science:", on_click=load_sample,
                  key=f"sample-{page}", width="stretch")
    action.page_link("pages/2_Fleet.py", label="Add your own vehicles", icon=":material/add:")


def winter_mode_factors(start, end):
    """Winter mode: {date: (temperature on the road, factor)} from start to end, or None if it is off.

    The factors come from the temperatures in electricity_prices.db (ladeplanung.winter_factors()).
    Without weather data (BuildDB.py not run yet) the dictionary is empty and nothing changes.
    """
    if not st.session_state.winter_mode:
        return None
    return winter_factors(get_temperatures(start, end))


# --- The plan of the whole fleet, shared by the Tonight, Plan and Depot pages ---
def plan_end(start):
    """Where the plan ends: as far as the exchange has published prices or the ML forecast reaches.

    Added with Claude on 2 Dec 2026 (Cosmo): the plan should not charge in hours whose price nobody knows.
    After about 13:00 the plan reaches the end of day 3 (day 0 = today): real prices for day 0 and day 1,
    the ML forecast for day 2 and day 3. Before 13:00 only day 0 is published and the newest forecast covers
    day 1 and day 2, so the plan ends after day 2. It always covers tonight and tomorrow, even without any
    forecast (then with last week's prices for the missing hours), and never goes beyond day 3.
    """
    shortest = datetime.combine(start.date() + timedelta(days=2), time(0, 0), tzinfo=TZ)   # end of tomorrow
    longest = datetime.combine(start.date() + timedelta(days=4), time(0, 0), tzinfo=TZ)    # end of day 3
    known = pd.Timestamp(published_until())      # the first hour without a real price
    ml_until = ml_forecast_until()               # the last hour of the ML forecast, or None
    if ml_until is not None and ml_until >= known:
        known = ml_until + timedelta(hours=1)    # the forecast continues where the real prices end
    end = min(max(known, pd.Timestamp(shortest)), pd.Timestamp(longest))
    return end.tz_convert(TZ).to_pydatetime()


# Added on 30 Nov 2026 (created with Claude). All three pages call fleet_plan(),
# so they always show the same plan with the same settings.
def fleet_plan():
    """The charging plan of every vehicle, from tonight until the prices end (plan_end(), at most day 3).

    It uses the settings of the app: the fleet, the tariff, "Vans leave with", winter mode
    and the number of chargers (Company page).
    Returns a dictionary with start, end, vehicles, prices, factors (winter mode) and
    results (one per vehicle, from ladeplanung.plan_fleet()), or None if the fleet
    table is empty or has mistakes (the Fleet page says which).
    """
    types = get_vehicle_types()
    fleet = st.session_state.fleet.dropna(subset=["name"])
    if fleet.empty or check_fleet(fleet, types):
        return None
    vehicles = complete_rows(with_types(fleet, types))
    # The plan: from the first arrival tonight until the published and forecast prices end (2 Dec 2026)
    start = plug_in_tonight(min(vehicles["depot_arrival"]))
    end = plan_end(start)
    # Real prices first, then the ML forecast (daten.py puts them together)
    prices = get_prices(st.session_state.tariff_id, start, end)
    # Winter mode: how much more the vehicles use on each day (None = switched off)
    factors = winter_mode_factors(start, end)
    # The linear program for every vehicle (ladeplanung.py)
    results = plan_fleet(vehicles, prices, st.session_state.leave_with, factors, st.session_state.chargers)
    return {"start": start, "end": end, "vehicles": vehicles, "prices": prices,
            "factors": factors, "results": results}


def charger_note(plan):
    """One sentence about the chargers for the Tonight and Plan pages: ("warning", text), ("caption", text) or None.

    "warning": the chargers are not enough for every tour. "caption": the vehicles share
    the chargers (more vehicles than chargers). None: every vehicle has its own charger.
    """
    chargers = st.session_state.chargers
    have = "1 charger" if chargers == 1 else f"{chargers} chargers"
    use = charger_use(plan["results"])        # chargers in use in every hour
    swap = f"{clock(SWAP_FROM)} and {clock(SWAP_UNTIL)}"   # "07:30 and 17:00"
    if len(use) and use.max() > chargers + 0.01:
        return "warning", (f"{have} {'is' if chargers == 1 else 'are'} not enough to charge every vehicle in "
                           f"time: this plan needs up to {math.ceil(use.max() - 0.01)} at the same time "
                           f"(vans only change chargers between {swap}). Add chargers on the Company page, "
                           "or check the km of the vehicles.")
    if len(plan["vehicles"]) > chargers:
        return "caption", (f":material/ev_station: {len(plan['vehicles'])} vehicles share {have}: "
                           f"the plan never charges more than {chargers} at the same time, and vans only "
                           f"change chargers between {swap}. At night every van keeps its charger.")
    return None


def clock(hours):
    """7.5 -> "07:30" (added 1 Dec 2026)."""
    return f"{int(hours):02d}:{round(hours % 1 * 60):02d}"


def departure_of(result, plan):
    """When a vehicle leaves next, and the position of that hour in the plan.

    result["trips"] = [(departure, position in hours, kWh), ...]. A vehicle
    without a tour in the plan "leaves" at the end of the plan.
    """
    if result["trips"]:
        return result["trips"][0][0], result["trips"][0][1]
    return plan["end"], len(plan["prices"])


def tonight_overview(plan):
    """Tonight for every vehicle and for the whole fleet, from the plan of fleet_plan().

    Moved here from the Tonight page on 1 Dec 2026 (with Claude), so the Home page shows the same numbers.
    Returns a dictionary: vehicles (one dictionary per vehicle, those that cannot be ready first, then in the
    order they leave), planned, problems, kwh and chf (tonight with the plan), on_arrival (the same kWh when
    every van charges the moment it is plugged in), saved, whole_plan (saved until the end of the plan, as on
    the Plan page), until (e.g. "Fri 24:00"), charging_hours (the hours in which the fleet charges tonight)
    and night_end (noon tomorrow).
    """
    prices = plan["prices"]
    hours = list(prices["ts"])
    rp_kwh = list(prices["rp_kwh"])
    is_forecast = list(prices["is_forecast"])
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
    kwh_tonight = sum(v["kwh"] for v in planned)
    chf_tonight = sum(v["chf"] for v in planned)
    arrival_kwh = sum(v["arrival_kwh"] for v in planned)
    arrival_chf = sum(v["arrival_chf"] for v in planned)
    # The same kWh at the average price "on arrival" (each van charges the moment it is plugged in)
    on_arrival = kwh_tonight * arrival_chf / arrival_kwh if arrival_kwh > 0 else chf_tonight
    return {"vehicles": vehicles, "planned": planned, "problems": [v for v in vehicles if v["r"]["error"]],
            "kwh": kwh_tonight, "chf": chf_tonight, "on_arrival": on_arrival, "saved": on_arrival - chf_tonight,
            "whole_plan": sum(v["r"]["arrival_chf"] - v["r"]["plan_chf"] for v in planned),
            "until": f"{plan['end'] - timedelta(hours=1):%a} 24:00",
            "charging_hours": sorted({hours[i] for v in planned for i in range(v["dep_index"])
                                      if v["r"]["plan_kwh"][i] >= 0.05}),
            "night_end": night_end}


def charging_windows(hours):
    """The hours in which the fleet charges tonight as time windows (2 Dec 2026, review with Claude).

    E.g. "23:00–00:00 and 03:00–04:00" instead of "23:00 to 04:00", which would sound like 5 hours in a row.
    More than two windows: "in 3 windows between 22:00 and 05:00". hours: sorted, one entry per hour.
    """
    windows = []
    for hour in hours:
        if windows and windows[-1][1] == hour:          # continues the last window
            windows[-1][1] = hour + timedelta(hours=1)
        else:
            windows.append([hour, hour + timedelta(hours=1)])
    if len(windows) > 2:
        return f"in {len(windows)} windows between {windows[0][0]:%H:%M} and {windows[-1][1]:%H:%M}"
    return " and ".join(f"{start:%H:%M}–{end:%H:%M}" for start, end in windows)


def night_plans(plan):
    """Tonight's part of the plan for the Depot page, and the whole plan for the table charging_plan.

    Returns (plans, blocks_of_van_id): plans = one dictionary per vehicle from
    depot.make_plan(); blocks_of_van_id = vehicle_id -> [(hour, kWh), ...].
    """
    hours = list(plan["prices"]["ts"])
    planned = [r for r in plan["results"] if not r["error"]]   # vehicles that could not be planned are left out
    # Every hour with at least 0.05 kWh (less is rounding noise from the solver)
    blocks_of = {r["name"]: [(hour, float(kwh)) for hour, kwh in zip(hours, r["plan_kwh"]) if kwh >= 0.05]
                 for r in planned}
    # Fewer chargers than vehicles (added 1 Dec 2026): the minutes of every hour are shared out,
    # so the Depot page never shows more vehicles charging than there are chargers.
    chargers = st.session_state.chargers
    note = charger_note(plan)                 # "caption": the vehicles share enough chargers
    sessions_of = {}
    if len(planned) > chargers and note and note[0] == "caption":
        swap = {hour for hour, can_swap in zip(hours, swap_hours(hours)) if can_swap}   # 07:30-17:00
        sessions_of = share_chargers(blocks_of, {r["name"]: r["power_kw"] for r in planned}, chargers, swap)
    plans, blocks_of_van_id = [], {}
    for r in planned:
        departure, _ = departure_of(r, plan)
        blocks = blocks_of[r["name"]]
        plans.append(make_plan(r["name"], blocks, r["battery_kwh"], r["battery_percent"], r["power_kw"],
                               r["plug_in"], departure, eta=ETA, sessions=sessions_of.get(r["name"])))
        if not pd.isna(r["vehicle_id"]):      # vans not saved yet have no number
            blocks_of_van_id[r["vehicle_id"]] = blocks
    return plans, blocks_of_van_id


# --- The state of the prices, the same on every page (added on 1 Dec 2026, created with Claude) ---
def data_badges(prices):
    """Small badges for the top right of a page: how far the real prices and the ML forecast reach.

    prices: the prices a page shows (daten.get_prices()), so the badge knows how far the page looks ahead.
    """
    if not database_ready():
        return badge("Made-up prices: no database yet", "warn", "schedule")
    badges = [badge(f"Prices known until {published_until() - timedelta(hours=1):%a %H:%M}", "good", "check")]
    if prices["is_forecast"].any():   # the page needs hours the exchange has not published yet
        ml_until = ml_forecast_until()
        # Before about 13:00 the newest forecast covers tomorrow and the day after, but the plan looks one day
        # further ahead; that last day uses last week's prices until the next forecast (2 Dec 2026)
        if ml_until is not None and ml_until >= published_until():   # the ML forecast covers the next hours
            badges.append(badge(f"ML forecast until {ml_until:%a %H:%M}", "good", "check"))
            if ml_until < prices["ts"].iloc[-1]:                      # the page looks further ahead than that
                badges.append(badge("After that: last week's prices", "info", "schedule"))
        else:
            badges.append(badge("No new ML forecast yet: last week's prices", "warn", "schedule"))
    return " ".join(badges)


def set_battery(name, percent):
    """How full one van's battery is when it arrives: into the fleet (the plan uses it at once)
    and into electricity_prices.db (still there next time). For the Tonight page (1 Dec 2026)."""
    fleet = st.session_state.fleet
    row = fleet.index[fleet["name"] == name][0]   # the row of this van
    fleet.loc[row, "battery_percent"] = float(percent)
    if not pd.isna(fleet.loc[row, "vehicle_id"]):  # a van that is not saved yet has no number
        save_battery(fleet.loc[row, "vehicle_id"], percent)


def start_night(plan):
    """Send tonight's plan to the Depot page and keep the whole plan in electricity_prices.db.

    Used by the "Start tonight" buttons on the Tonight page, the Plan page and
    the empty Depot page.
    """
    plans, blocks_of_van_id = night_plans(plan)
    st.session_state.plans = plans
    st.session_state.sim_start = plan["start"]   # the simulation starts when the first van arrives
    st.session_state.clock = plan["start"]
    st.session_state.playing = False
    # Shown as a pop-up on the Depot page
    st.session_state.pending_toasts = [f"Tonight's plan is ready: {len(plans)} vehicles. Press “Play the night”."]
    save_charging_plan(blocks_of_van_id)        # table charging_plan


def download_prices():
    """Build electricity_prices.db with BuildDB.py (a few minutes), for the button in the sidebar.

    Added on 30 Nov 2026 (created with Claude), e.g. for Streamlit Cloud, where the database
    from GitHub has no prices. Returns None if it worked, otherwise what went wrong.
    """
    with st.spinner("Downloading prices and weather since 2024. This takes a few minutes ..."):
        try:
            BuildDB.build_database()
        except Exception as error:   # e.g. no internet: say so instead of crashing
            return str(error).split(" for url")[0]   # without the long web address
    st.cache_data.clear()            # forget the made-up prices
    return None


# The company profile (Company page). Stored in the table settings, like the tariff.
COMPANY_FIELDS = ["company_name", "depot_address", "contact_name", "contact_email", "contact_phone"]


def company():
    """The company profile as a dictionary, e.g. {"company_name": "Post Filiale St. Gallen", ...}.

    A field that was never filled in is an empty string "".
    """
    profile = {}
    for field in COMPANY_FIELDS:
        profile[field] = get_setting(field, "")
    return profile


def chosen_tariff():
    """The row of the table tariffs that is chosen in the sidebar."""
    tariffs = get_tariffs()
    return tariffs[tariffs["tariff_id"] == st.session_state.tariff_id].iloc[0]


def describe_tariff(tariff):
    """The tariff in one short sentence, e.g. for the sidebar."""
    text = f"+{tariff['surcharge_rp_kwh']:.1f} Rp./kWh on the exchange price"
    if not pd.isna(tariff["peak_surcharge_rp_kwh"]):
        text += (f", +{tariff['peak_surcharge_rp_kwh']:.1f} from "
                 f"{int(tariff['peak_start'])}:00 to {int(tariff['peak_end'])}:00")
    if tariff["source"] == "PLACEHOLDER":
        text += " (example values)"
    return text


def price_levels(prices):
    """'green', 'orange' or 'red' for each price: cheapest, middle or most expensive third.

    Like the traffic lights on a smart meter: the colours are relative to
    the hours shown, not fixed limits.
    """
    low = prices.quantile(1 / 3)
    high = prices.quantile(2 / 3)
    levels = []
    for price in prices:
        if price <= low:
            levels.append("green")
        elif price >= high:
            levels.append("red")
        else:
            levels.append("orange")
    return levels


def depot_window(fleet):
    """The full hours when ALL vans are in the depot: (arrive, leave), e.g. (19, 6).

    From the last arrival until the first departure. Times can be compared
    like numbers, so max() and min() work on them.
    """
    if fleet.empty:
        return 18, 7
    last_arrival = max(fleet["depot_arrival"])
    first_departure = min(fleet["depot_departure"])
    # 18:30 -> the first full hour is 19:00
    arrive = last_arrival.hour + 1 if last_arrival.minute > 0 else last_arrival.hour
    return min(arrive, 23), first_departure.hour  # a van back at 23:30 still counts from 23:00


def complete_rows(fleet):
    """Only the vans where every cell is filled in (new rows often are not yet).

    The day stop may stay empty (most vans have none), so it does not count (1 Dec 2026).
    """
    columns = [c for c in fleet.columns if c != "vehicle_id" and c not in STOP_COLUMNS]
    return fleet.dropna(subset=columns)


def with_types(fleet, types):
    """Add the battery, consumption and charger power of each van's type.

    merge() works like a lookup: the column type of the fleet is matched with
    the name of the vehicle type.
    """
    type_data = types.rename(columns={"name": "type"})
    type_data = type_data[["type", "battery_kwh", "consumption_kwh_100km", "charging_power_kw"]]
    return fleet.merge(type_data, on="type", how="left")


def type_renames(stored, edited):
    """{old name: new name} for every vehicle type that got a new name in the table.

    A type is found by its number (type_id), which never changes. The Fleet page
    uses this to give the vans in the table the new name of their type.
    """
    new_name = {}                            # type_id -> name in the edited table
    for type_id, name in zip(edited["type_id"], edited["name"]):
        if not pd.isna(type_id):             # new types have no number yet
            new_name[int(type_id)] = str(name).strip()
    renames = {}
    for type_id, old in zip(stored["type_id"], stored["name"]):
        if int(type_id) in new_name and new_name[int(type_id)] != old:
            renames[old] = new_name[int(type_id)]
    return renames


def route_kwh(van, day):
    """kWh a van needs for its route on `day`: km of that weekday x consumption.

    Works for one van (a row) and for the whole table at once.
    """
    km = van[KM_COLUMNS[day.weekday()]]
    return km * van["consumption_kwh_100km"] / 100


def plug_in_tonight(arrival):
    """Today's date at the arrival time, e.g. today 18:00 (Swiss time)."""
    today = datetime.now(TZ).date()
    return datetime.combine(today, arrival, tzinfo=TZ)


def next_departure(departure, after):
    """The first time `departure` happens after `after` (normally tomorrow morning)."""
    candidate = datetime.combine(after.date(), departure, tzinfo=TZ)
    if candidate <= after:
        candidate += timedelta(days=1)
    return candidate


def fleet_overview(fleet, types, day, factor=1.0):
    """The fleet as a read-only table for the view "Overview" on the Fleet page.

    One row per complete van (added on 30 Nov 2026, created with Claude). Columns:
    Van, Type, Depot (e.g. "18:00 – 07:00"), Battery (%), Range (km the van can still
    drive before it reaches its reserve), Next route (km on `day`) and Week (the km of
    Monday to Sunday as a list, for the small bar chart).
    factor: winter mode, how much more the vans use per km on `day` (1.0 = normal).
    """
    vans = with_types(complete_rows(fleet), types)
    # kWh above the reserve, e.g. (55 % - 30 %) of 45 kWh = 11.25 kWh
    usable_kwh = (vans["battery_percent"] - vans["min_reserve_percent"]).clip(lower=0) / 100 * vans["battery_kwh"]
    return pd.DataFrame({
        "Van": vans["name"],
        "Type": vans["type"],
        "Depot": [depot_text(van) for _, van in vans.iterrows()],
        "Battery": vans["battery_percent"],
        "Range": usable_kwh / (vans["consumption_kwh_100km"] * factor) * 100,   # kWh / (kWh per km) = km
        "Next route": vans[KM_COLUMNS[day.weekday()]],
        "Week": vans[KM_COLUMNS].values.tolist(),
    })


def depot_text(van):
    """When a van is in the depot, e.g. "18:00 – 07:00", with a day stop "18:00 – 07:00, 12–13" (1 Dec 2026)."""
    text = f"{van['depot_arrival']:%H:%M} – {van['depot_departure']:%H:%M}"
    stop_from, stop_until = van.get("stop_from"), van.get("stop_until")
    if not pd.isna(stop_from) and not pd.isna(stop_until):
        text += f", {short_time(stop_from)}–{short_time(stop_until)}"
    return text


def short_time(t):
    """time(12, 0) -> "12", time(12, 30) -> "12:30"."""
    return f"{t.hour}" if t.minute == 0 else f"{t:%H:%M}"


# --- The fleet as a CSV file (Fleet page: download it, or load vans from Excel) ---
# Added on 29 Nov 2026 (created with Claude). The columns in the file have the same
# names as in the table on the Fleet page, so the file is easy to fill in by hand.
CSV_NAMES = {"name": "Van", "type": "Type", "depot_arrival": "Arrives", "depot_departure": "Leaves",
             "battery_percent": "Charge %", "min_reserve_percent": "Reserve %"}
CSV_NAMES.update(zip(KM_COLUMNS, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]))
# The day stop (1 Dec 2026): two more columns at the end. A file without them still loads.
CSV_OPTIONAL = {"stop_from": "Stop from", "stop_until": "Stop until"}
TIME_COLUMNS = ["Arrives", "Leaves", "Stop from", "Stop until"]


def fleet_to_csv(fleet):
    """The fleet as the text of a CSV file, with the column names of the table."""
    fleet = fleet.copy()
    for column in CSV_OPTIONAL:
        if column not in fleet:
            fleet[column] = None
    names = {**CSV_NAMES, **CSV_OPTIONAL}
    table = fleet[list(names)].rename(columns=names)
    for column in TIME_COLUMNS:
        table[column] = [t.strftime("%H:%M") if not pd.isna(t) else "" for t in table[column]]
    return table.to_csv(index=False)


def _read_time(text):
    """"18:00" or "18:00:00" -> time(18, 0). Anything else -> None (an empty cell)."""
    for pattern in ["%H:%M", "%H:%M:%S"]:
        try:
            return datetime.strptime(str(text).strip(), pattern).time()
        except ValueError:
            pass
    return None


def fleet_from_csv(file):
    """Read vans from a CSV file, e.g. one made with fleet_to_csv() or saved from Excel.

    Returns (fleet, problem): the vans as the Fleet page needs them and None,
    or None and one sentence that says what is wrong with the file.
    Wrong values in single cells (e.g. "abc" as km) become empty cells,
    so the checks on the Fleet page point them out.
    """
    try:
        # sep=None: pandas finds out if the values are separated by "," or by ";"
        # (Excel in Switzerland saves CSV files with ";")
        table = pd.read_csv(file, sep=None, engine="python", dtype=str)
    except Exception:   # an empty or broken file raises different errors in pandas
        return None, "This file could not be read. Is it a CSV file?"
    table.columns = [str(name).strip() for name in table.columns]
    missing = [name for name in CSV_NAMES.values() if name not in table.columns]
    if missing:
        return None, "These columns are missing in the file: " + ", ".join(missing) + "."
    table = table.dropna(how="all")   # empty lines at the end, as Excel sometimes adds them
    if table.empty:
        return None, "The file has no vans in it."

    for csv_name in CSV_OPTIONAL.values():   # no day stop in the file: empty columns
        if csv_name not in table.columns:
            table[csv_name] = None
    # Back to the column names of the database
    names = {**CSV_NAMES, **CSV_OPTIONAL}
    fleet = table[list(names.values())].rename(columns={csv: ours for ours, csv in names.items()})
    fleet["name"] = fleet["name"].str.strip()
    fleet["type"] = fleet["type"].str.strip()
    for column in ["depot_arrival", "depot_departure"] + list(CSV_OPTIONAL):
        fleet[column] = fleet[column].map(_read_time).astype(object)
    for column in ["battery_percent", "min_reserve_percent"] + KM_COLUMNS:
        # "55,5" (decimal comma) also counts; text that is no number becomes empty
        fleet[column] = pd.to_numeric(fleet[column].str.replace(",", "."), errors="coerce")
    fleet.insert(0, "vehicle_id", float("nan"))   # new vans: the database numbers them when saving
    return fleet.reset_index(drop=True), None
