"""
ladeplanung.py - the charging plan of every vehicle as a linear program.

AI notice: Idea and requirements by the team (starting skeleton in the team plan); code and comments
generated with Claude (Anthropic); tested in the running app and reviewed by Cosmo.
plan_vehicle() completes the team's skeleton; the rules follow ML_CONCEPT.md, step 6.

The idea in one sentence: for every hour we decide how many kWh a vehicle
charges, so that the bill is as small as possible and the battery is always
full enough for the next tour.

    minimise    the sum over all hours of  price x kWh
    such that   before every departure, the tour plus the reserve are in the battery
                the battery is never fuller than 100 %
                a vehicle charges only in the depot, at most with its charger's power

The plan runs from tonight until the end of day 3 (day 0 = today). Day 0 and
day 1 have real exchange prices, day 2 and day 3 the forecast of ml_model.py
(daten.get_prices() puts them together). Only tonight's part is carried out:
tomorrow after 13:00 the app plans again with the new prices.
The plan ends where the prices end (ui_helpers.plan_end()):
before about 13:00 that is the end of day 2, because the newest forecast covers day 1 and day 2.

What the pages use:
    plan_fleet(vehicles, prices, leave_with_percent, factors, chargers) -> one result per vehicle
    winter_factors(temperatures) -> how much more the vehicles use on each day (winter mode)
    charger_use(results)    -> how many chargers the plan uses in every hour
    swap_hours(hours)       -> the hours in which somebody can move a van to another charger
    plan_vehicle(...)       the linear program for one vehicle
    plan_together(...)      one linear program for vehicles that share the chargers
    charge_on_arrival(...)  the comparison: charge from arrival until the next tour fits
"""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from scipy.optimize import linprog

from daten import KM_COLUMNS, TZ

ETA = 0.9   # 90 % of the energy from the grid ends up in the battery (charging losses, ML_CONCEPT.md)

# Winter mode: in the cold a vehicle uses more energy per km,
# for the heating and because a cold battery works less well. Our rule: below 15 °C every
# degree colder adds 1.5 % (at most 50 %). 15 °C is the same base as the "heating degrees"
# of the ML model. Source for the size: AAA (2019, newsroom.aaa.com) measured that at -7 °C
# electric cars lost 12 % of their range without heating and 41 % with the heater on,
# compared with 24 °C. That is about 14 % and 70 % more energy per km. Our rule gives +33 %
# at -7 °C, in between: delivery vans heat the cabin, but not at full power all day.
WARM_FROM = 15.0           # °C: no extra above this temperature
EXTRA_PER_DEGREE = 0.015   # +1.5 % per °C below WARM_FROM
MAX_EXTRA = 0.5            # never more than +50 %
DAYTIME = range(7, 19)     # 07:00-18:59: the hours the vehicles are on the road

# Moving a van to another charger (Cosmo's rule): somebody has to
# unplug one van and plug in the next, and that only happens during working hours, from 07:30
# to 17:00. At night a van keeps its charger until it leaves, and a van without a charger waits
# for the morning. A driver who comes back at night plugs the van in at a free charger.
SWAP_FROM = 7.5      # 07:30
SWAP_UNTIL = 17.0    # 17:00


# ---------------------------------------------------------------------------
# 1. The linear program for one vehicle
# ---------------------------------------------------------------------------
def lp_rules(available, trips, e_start, e_max, e_reserve, p_max, eta=ETA, e_leave=0.0):
    """The rules of one vehicle in the form linprog wants: (A, b, bounds), meaning "A times x <= b".

    Same arguments as plan_vehicle(), without the prices. plan_vehicle() and
    plan_together() both use it, so one vehicle has the same rules in both.
    """
    n = len(available)
    # Every hour: between 0 and p_max kWh, and 0 while the vehicle is on the road
    bounds = [(0, p_max * a) for a in available]
    # linprog wants the rules as "A times x <= b": one row of A and one number of b per rule
    A, b = [], []
    used = 0.0                                           # kWh the earlier tours have used
    for t_dep, kwh in trips:
        # Everything charged before the departure counts, times eta (the losses)
        row = [eta if t < t_dep else 0.0 for t in range(n)]
        # Enough for the tour:  e_start + eta * sum(x) - used >= tour + reserve
        # (or e_leave if that is more). linprog only knows "<=", so both sides are
        # multiplied by -1:     -eta * sum(x) <= e_start - used - need
        need = max(kwh + e_reserve, e_leave)
        A.append([-v for v in row])
        b.append(e_start - used - need)
        # Never over full when it leaves:  e_start + eta * sum(x) - used <= e_max
        A.append(row)
        b.append(e_max - e_start + used)
        used += kwh
    # Not over full at the end of the plan either. This matters when a price is
    # negative: then charging earns money and the program would charge without limit.
    A.append([eta] * n)
    b.append(e_max - e_start + used)
    return A, b, bounds


def plan_vehicle(prices, available, trips, e_start, e_max, e_reserve, p_max, eta=ETA, e_leave=0.0):
    """kWh from the grid in every hour, as cheap as possible.

    Args:
        prices: price of every hour in Rp./kWh (with the tariff), until the end of day 3
        available: 1 = the vehicle is in the depot, 0 = on the road (same length as prices)
        trips: list of (index of the departure hour, kWh the tour uses), in time order.
            The index is the first hour the vehicle is no longer in the depot.
        e_start: kWh in the battery at the start
        e_max: battery size in kWh (full)
        e_reserve: kWh that must be left after every tour
        p_max: charger power in kW, so at most p_max kWh per hour
        eta: share of the grid energy that ends up in the battery
        e_leave: the vehicle leaves with at least this many kWh (0 = no extra rule)

    Returns:
        numpy array with the kWh from the grid in each hour.

    Raises:
        ValueError: if no plan keeps all the rules (e.g. a tour longer than the battery allows).
    """
    A, b, bounds = lp_rules(available, trips, e_start, e_max, e_reserve, p_max, eta, e_leave)
    result = linprog(c=prices, A_ub=A, b_ub=b, bounds=bounds, method="highs")
    if not result.success:   # e.g. a tour longer than the battery and the charging time allow
        raise ValueError(f"No charging plan possible: {result.message}")
    return np.round(result.x, 2)


def plan_together(prices, rules, chargers, eta=ETA, swap=None):
    """One linear program for several vehicles that share `chargers` chargers.

    Args:
        prices: price of every hour in Rp./kWh, as for plan_vehicle()
        rules: one tuple per vehicle: (available, trips, e_start, e_max, e_reserve, p_max, e_leave)
        chargers: number of chargers in the depot
        swap: True for every hour in which somebody can move a van to another charger
            (swap_hours()). None = in every hour.

    The rules of every vehicle stay the same (lp_rules). New are the chargers:

    1. In the swap hours (07:30-17:00) one rule per hour:

        sum over the vehicles of  kWh / p_max  <=  chargers

       kWh / p_max is the share of the hour a vehicle needs a charger (11 kWh at 11 kW =
       the whole hour, 5.5 kWh = half of it). So never more than `chargers` vehicles
       charge at the same time; two vehicles may also use one charger one after the other
       within the same hour (someone moves the plug).

    2. At night nobody moves the plugs. So for every vehicle and every night there is one
       yes/no variable y: y = 1, the vehicle keeps a charger for the whole night, y = 0,
       it charges nothing that night:

        kWh of the vehicle that night  <=  p_max x hours of the night x y

       and in every night hour at most `chargers` vehicles in the depot have y = 1.
       Because y can only be 0 or 1, this is a mixed integer program; linprog solves it
       with the option integrality (same solver, HiGHS).

    The variables are the kWh of vehicle 1 in every hour, then those of vehicle 2, ...
    so A has one block of columns per vehicle. After them come the y of all the nights.

    Returns:
        A list with one numpy array per vehicle (kWh from the grid in each hour).

    Raises:
        ValueError: if the chargers are not enough for every tour.
    """
    n, k = len(prices), len(rules)
    swap = [True] * n if swap is None else list(swap)
    night_list = [(i, night) for i, rule in enumerate(rules) for night in nights(rule[0], swap)]
    m = len(night_list)          # one y per vehicle and night
    width = n * k + m            # number of variables
    rows, b, bounds = [], [], []
    for i, (available, trips, e_start, e_max, e_reserve, p_max, e_leave) in enumerate(rules):
        A_i, b_i, bounds_i = lp_rules(available, trips, e_start, e_max, e_reserve, p_max, eta, e_leave)
        block = np.zeros((len(A_i), width))
        block[:, i * n:(i + 1) * n] = A_i               # the vehicle's own rules, in its columns
        rows.append(block)
        b += b_i
        bounds += bounds_i
    # 1. The swap hours: one row per hour, 1 / p_max in the column of that hour of every vehicle
    day = [t for t in range(n) if swap[t]]
    shared = np.zeros((n, width))
    for i, rule in enumerate(rules):
        shared[:, i * n:(i + 1) * n] = np.eye(n) / rule[5]
    rows.append(shared[day])
    b += [chargers] * len(day)
    # 2. The nights: kWh that night - p_max x hours x y <= 0 ...
    link = np.zeros((m, width))
    for j, (i, night) in enumerate(night_list):
        link[j, [i * n + t for t in night]] = 1
        link[j, n * k + j] = -rules[i][5] * len(night)
    rows.append(link)
    b += [0] * m
    # ... and in every night hour, the sum of y of the vehicles in the depot <= chargers
    held = np.zeros((n, width))
    for j, (_, night) in enumerate(night_list):
        held[night, n * k + j] = 1
    # Keep only the night hours (outside 07:30-17:00) and allow at most `chargers` y = 1 in each
    night_hours = [t for t in range(n) if not swap[t]]
    rows.append(held[night_hours])
    b += [chargers] * len(night_hours)
    # Each y is between 0 and 1; integrality below makes it exactly 0 or 1
    bounds += [(0, 1)] * m

    costs = np.concatenate([np.tile(prices, k), np.zeros(m)])   # y itself costs nothing
    integer = [0] * (n * k) + [1] * m                             # the y are whole numbers (0 or 1)
    result = linprog(c=costs, A_ub=np.vstack(rows), b_ub=b, bounds=bounds, integrality=integer, method="highs")
    if not result.success:   # the vehicles need more charging time than the chargers have
        raise ValueError(f"No charging plan possible with {chargers} chargers: {result.message}")
    x = np.round(result.x[:n * k], 2)
    return [x[i * n:(i + 1) * n] for i in range(k)]


def swap_hours(hours):
    """True for every hour of the plan that lies completely between SWAP_FROM and SWAP_UNTIL (07:30-17:00).

    Example: 08:00-09:00 and 16:00-17:00 are True; 07:00-08:00 is False (until 07:30 it is still night).
    """
    return [SWAP_FROM <= hour.hour + hour.minute / 60 <= SWAP_UNTIL - 1 for hour in hours]


def nights(available, swap):
    """The nights of one vehicle: lists of hour positions in a row where it is in the depot outside the swap hours.

    Example: available = [1, 1, 1, 0, 1], swap = [True, False, False, False, False] -> [[1, 2], [4]]
    """
    found = []
    for t, (here, can_swap) in enumerate(zip(available, swap)):
        if here and not can_swap:
            if found and found[-1][-1] == t - 1:   # the next hour of the same night
                found[-1].append(t)
            else:
                found.append([t])
    return found


def charge_on_arrival(available, trips, e_start, e_max, e_reserve, p_max, eta=ETA, e_leave=0.0):
    """The comparison ("sofort laden"): kWh from the grid in every hour if the vehicle
    charges at full power from the moment it arrives, until the next tour fits.

    Same arguments as plan_vehicle(), without the prices.
    """
    x = np.zeros(len(available))
    energy = e_start                     # kWh in the battery right now
    k = 0                                # number of the next tour in trips
    for t in range(len(available)):
        # The vehicle left in this hour: its tour uses the energy
        while k < len(trips) and trips[k][0] <= t:
            energy -= trips[k][1]
            k += 1
        if available[t] and k < len(trips):
            missing = max(trips[k][1] + e_reserve, e_leave) - energy   # what the next tour still needs
            if missing > 0:
                # Full power, but not more than missing, and never over full
                x[t] = max(0.0, min(p_max, missing / eta, (e_max - energy) / eta))
                energy += eta * x[t]
    return np.round(x, 2)


def battery_curve(x, trips, e_start, eta=ETA):
    """kWh in the battery at the end of every hour (for the chart "One vehicle in detail")."""
    energy, curve, k = e_start, [], 0
    for t in range(len(x)):
        while k < len(trips) and trips[k][0] <= t:   # a tour started: its energy is used
            energy -= trips[k][1]
            k += 1
        energy += eta * x[t]
        curve.append(energy)
    return curve


def winter_factor(temperature):
    """How much more energy a vehicle uses per km at this temperature (°C).

    1.0 = normal. Example: 5 °C -> 1 + (15 - 5) x 0.015 = 1.15, so 15 % more.
    An unknown temperature (NaN) counts as normal.
    """
    if pd.isna(temperature):
        return 1.0
    extra = (WARM_FROM - temperature) * EXTRA_PER_DEGREE
    return 1 + min(max(extra, 0.0), MAX_EXTRA)   # between +0 % and +50 %


def winter_factors(temperatures):
    """The winter factor of every day: {date: (average temperature on the road, factor)}.

    temperatures: Series of °C per hour with the hour (Swiss time) as index, from
        daten.get_temperatures(). Only the daytime hours count (DAYTIME).
    A day without temperatures is missing, and vehicle_hours() then uses factor 1.
    """
    daytime = temperatures[temperatures.index.hour.isin(DAYTIME)]
    factors = {}
    for day, values in daytime.groupby(daytime.index.date):
        average = float(values.mean())
        factors[day] = (average, winter_factor(average))
    return factors


# ---------------------------------------------------------------------------
# 2. When is a vehicle in the depot, and when does it leave?
# ---------------------------------------------------------------------------
def vehicle_hours(van, hours, factors=None):
    """Depot hours and tours of one vehicle during the plan.

    Args:
        van: one row of the fleet with depot_arrival and depot_departure (times),
            km_mon ... km_sun and consumption_kwh_100km
        hours: the start of every hour of the plan (Swiss time), one hour apart
        factors: winter mode, {date: (temperature, factor)} from winter_factors().
            A tour on a cold day uses factor times more kWh. None = winter mode off.

    Returns:
        available: 1 for every hour the vehicle spends completely in the depot, else 0
        trips: list of (departure time, index of the departure hour, kWh of the tour)

    The vehicle comes back tonight at depot_arrival. On every later day with km
    in the schedule it leaves at depot_departure and comes back at depot_arrival.
    A day with 0 km (e.g. Sunday) it stays in the depot, so it can charge all day.

    Day stop: if the van has stop_from and stop_until, it
    is back in the depot in between and can charge there (only full hours count). The day
    is then two tours, and the day's km are split by driving time: 07:00-12:00 and
    13:00-18:00 = 5 and 5 hours, so each tour gets half of the km.
    """
    start, end = hours[0], hours[-1] + timedelta(hours=1)
    # Times when the vehicle is on the road: from ... until ...
    away = [(start - timedelta(days=1), datetime.combine(start.date(), van["depot_arrival"], tzinfo=TZ))]
    # Go through the days of the plan and collect one tour per day with km > 0
    tours = []
    day = start.date() + timedelta(days=1)
    while day < end.date() or (day == end.date() and end.time() > van["depot_departure"]):
        km = van[KM_COLUMNS[day.weekday()]]
        if km > 0:
            leave = datetime.combine(day, van["depot_departure"], tzinfo=TZ)
            back = datetime.combine(day, van["depot_arrival"], tzinfo=TZ)
            # Winter mode: more kWh per km on cold days (1.0 = normal)
            factor = factors[day][1] if factors and day in factors else 1.0
            kwh = km * van["consumption_kwh_100km"] / 100 * factor
            stop_from, stop_until = van.get("stop_from"), van.get("stop_until")   # None = no day stop
            if pd.isna(stop_from) or pd.isna(stop_until):
                away.append((leave, back))
                tours.append((leave, kwh))
            else:
                pause = datetime.combine(day, stop_from, tzinfo=TZ)        # back in the depot
                again = datetime.combine(day, stop_until, tzinfo=TZ)       # leaves again
                away += [(leave, pause), (again, back)]
                morning = (pause - leave) / ((pause - leave) + (back - again))   # share of the driving time
                tours += [(leave, kwh * morning), (again, kwh * (1 - morning))]
        day += timedelta(days=1)

    # An hour counts only if the vehicle is in the depot for all of it:
    # it must not overlap any time on the road
    available = []
    for hour in hours:
        hour_end = hour + timedelta(hours=1)
        on_road = any(hour < back and hour_end > leave for leave, back in away)
        available.append(0 if on_road else 1)

    # The index of a departure = the number of hours that end before it
    trips = []
    for leave, kwh in tours:
        index = sum(1 for hour in hours if hour + timedelta(hours=1) <= leave)
        trips.append((leave, index, kwh))
    return available, trips


# ---------------------------------------------------------------------------
# 3. The whole fleet
# ---------------------------------------------------------------------------
def sessions(hours, x, is_forecast):
    """Group the charging hours into sessions: [(start, end, kWh, forecast), ...].

    One session = hours in a row with charging. forecast = True if at least one
    of its hours has a forecast price (day 2 and day 3).
    """
    found = []
    for hour, kwh, forecast in zip(hours, x, is_forecast):
        if kwh < 0.05:                       # less than 0.05 kWh: rounding noise, not charging
            continue
        if found and found[-1][1] == hour:   # continues the last session
            begin, _, total, fc = found[-1]
            found[-1] = (begin, hour + timedelta(hours=1), total + kwh, fc or forecast)
        else:
            found.append((hour, hour + timedelta(hours=1), kwh, forecast))
    return found


def charger_need(x, available, power, swap):
    """How much of a charger one vehicle needs in every hour of its plan x.

    In the swap hours: kWh / power (11 kWh at 11 kW = 1, the whole hour; vans can take turns).
    At night: 1 in every hour of the night if the vehicle charges at all that night,
    because nobody unplugs it before it leaves.
    """
    need = np.where(swap, np.asarray(x) / power, 0.0)
    for night in nights(available, swap):
        if np.asarray(x)[night].sum() >= 0.05:      # less is rounding noise, not charging
            need[night] = 1.0
    return need


def charger_use(results):
    """How many chargers the plan uses in every hour: the sum of charger_need() of all vehicles.

    Example in a swap hour: two vans with 11 kW chargers, one charges 11 kWh and one 5.5 kWh:
    1 + 0.5 = 1.5 chargers. At night every van that charges that night counts 1 for the whole
    night. Vehicles without a plan (error) do not count.
    """
    planned = [r for r in results if not r["error"]]
    if not planned:
        return np.zeros(0)
    return sum(r["charger_need"] for r in planned)


def plan_fleet(vehicles, prices, leave_with_percent=0, factors=None, chargers=None):
    """Plan every vehicle, and make them share the chargers if there are fewer chargers than vehicles.

    First each vehicle is planned on its own (ML_CONCEPT.md step 6). If the plans then
    need more chargers at the same time than there are (charger_use(): at night a van
    keeps its charger all night), all vehicles are planned again together with
    plan_together(). If even that is not possible, the plans on their
    own are kept and charger_use() shows that they need more chargers (the pages warn).

    Args:
        vehicles: the fleet with the type data (battery_kwh, consumption_kwh_100km,
            charging_power_kw), battery_percent and min_reserve_percent
        prices: DataFrame from daten.get_prices(): ts, rp_kwh, is_forecast, one row per hour
        leave_with_percent: every vehicle leaves with at least this charge (0 = tour + reserve)
        factors: winter mode, {date: (temperature, factor)} from winter_factors(), or None
        chargers: number of chargers in the depot (None = one charger per vehicle)

    Returns:
        A list with one dictionary per vehicle: name, the plan and the comparison
        (kWh per hour as numpy arrays), their cost in CHF, the tours, the battery curve
        and error (None, or the reason why no plan was possible).
    """
    hours = list(prices["ts"])
    price = prices["rp_kwh"].to_numpy()
    swap = swap_hours(hours)      # the hours in which somebody can move a van to another charger
    results, rules_of = [], []
    for _, van in vehicles.iterrows():
        # Turn the percentages of the fleet table into kWh for the linear program
        battery = van["battery_kwh"]
        e_start = van["battery_percent"] / 100 * battery
        e_reserve = van["min_reserve_percent"] / 100 * battery
        e_leave = leave_with_percent / 100 * battery
        available, trips = vehicle_hours(van, hours, factors)
        lp_trips = [(index, kwh) for _, index, kwh in trips]   # the linear program only needs these two
        rules = (available, lp_trips, e_start, battery, e_reserve, van["charging_power_kw"])

        arrival = charge_on_arrival(*rules, e_leave=e_leave)
        try:
            plan = plan_vehicle(price, *rules, e_leave=e_leave)
            error = None
        except ValueError:
            # Not possible: show the comparison instead, and say why on the page
            plan = arrival
            first_kwh = trips[0][2] if trips else 0
            error = (f"needs {first_kwh + e_reserve:.0f} kWh for its next tour with the reserve, "
                     f"more than it can charge in time. Check its km, reserve or charger.")
        # Everything the pages need about this vehicle, in one dictionary
        results.append({
            "name": van["name"],
            "vehicle_id": van.get("vehicle_id"),
            "type": van.get("type", ""),
            "battery_kwh": battery,
            "battery_percent": van["battery_percent"],
            "reserve_percent": van["min_reserve_percent"],
            "power_kw": van["charging_power_kw"],
            "plug_in": datetime.combine(hours[0].date(), van["depot_arrival"], tzinfo=TZ),
            "trips": trips,                                   # [(departure, index, kWh), ...]
            "plan_kwh": plan,                                 # kWh per hour, our plan
            "arrival_kwh": arrival,                           # kWh per hour, charging on arrival
            "plan_chf": round(float(plan @ price) / 100, 2),  # @ = sum of kWh x price
            "arrival_chf": round(float(arrival @ price) / 100, 2),
            "curve": battery_curve(plan, lp_trips, e_start),
            "charger_need": charger_need(plan, available, van["charging_power_kw"], swap),
            "error": error,
        })
        rules_of.append(rules + (e_leave,))   # for plan_together() below

    # Shared chargers: only if the plans above charge more vehicles at once than there are chargers
    use = charger_use(results)
    if chargers is not None and len(use) and use.max() > chargers + 0.01:
        ok = [i for i, r in enumerate(results) if not r["error"]]
        try:
            plans = plan_together(price, [rules_of[i] for i in ok], chargers, swap=swap)
        except ValueError:
            return results   # not enough chargers for every tour: charger_use() shows it
        # Replace the single plans with the shared ones and recompute their cost and battery curve
        for i, plan in zip(ok, plans):
            r = results[i]
            r["plan_kwh"] = plan
            r["plan_chf"] = round(float(plan @ price) / 100, 2)
            r["curve"] = battery_curve(plan, rules_of[i][1], rules_of[i][2])
            r["charger_need"] = charger_need(plan, rules_of[i][0], r["power_kw"], swap)
    return results
