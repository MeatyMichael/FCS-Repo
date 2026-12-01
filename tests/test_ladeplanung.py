"""
Tests for the charging plan in ladeplanung.py (the linear program).

AI notice: Code created with Claude (Anthropic).
Run them with:  pytest tests/test_ladeplanung.py
"""

from datetime import datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest

from daten import TZ
from ladeplanung import (battery_curve, charge_on_arrival, charger_need, charger_use, nights, plan_fleet,
                         plan_together, plan_vehicle, sessions, swap_hours, vehicle_hours, winter_factor,
                         winter_factors)


def test_charges_in_the_cheapest_hours():
    # 4 hours in the depot, the tour leaves after hour 3 and needs 9 kWh in the battery.
    # With 90 % efficiency that is 10 kWh from the grid: 6 in the cheapest hour, 4 in the next.
    x = plan_vehicle([30, 10, 20, 5], [1, 1, 1, 1], [(4, 9.0)],
                     e_start=0, e_max=50, e_reserve=0, p_max=6)
    assert list(x) == [0, 4, 0, 6]


def test_reserve_counts():
    # 5 kWh for the tour + 4 kWh reserve, 3 kWh are already in the battery: 6 kWh missing
    x = plan_vehicle([10, 10], [1, 1], [(2, 5.0)], e_start=3, e_max=50, e_reserve=4, p_max=11, eta=1)
    assert x.sum() == pytest.approx(6)


def test_nothing_to_charge_when_the_battery_is_full_enough():
    x = plan_vehicle([10, 10], [1, 1], [(2, 5.0)], e_start=40, e_max=50, e_reserve=10, p_max=11)
    assert x.sum() == 0


def test_only_while_in_the_depot():
    # The cheapest hour (1 Rp.) is while the vehicle is on the road: it must not be used
    x = plan_vehicle([20, 1, 30], [1, 0, 1], [(3, 5.0)], e_start=0, e_max=50, e_reserve=0, p_max=11, eta=1)
    assert x[1] == 0
    assert x.sum() == pytest.approx(5)


def test_the_cheaper_night_takes_the_next_tour():
    # Night 1 (hours 0-1) costs 30, night 2 (hours 3-4) costs 10. Hour 2 is the first tour.
    # The first tour (5 kWh) must be charged in night 1, the second one (8 kWh) is cheaper in night 2.
    prices = [30, 30, 99, 10, 10]
    available = [1, 1, 0, 1, 1]
    x = plan_vehicle(prices, available, [(2, 5.0), (5, 8.0)], e_start=0, e_max=50, e_reserve=0,
                     p_max=11, eta=1)
    assert x[0] + x[1] == pytest.approx(5)
    assert x[3] + x[4] == pytest.approx(8)


def test_a_cheap_night_fills_up_for_later():
    # Now the first night is cheaper: it charges both tours, up to the battery size
    x = plan_vehicle([10, 10, 99, 30, 30], [1, 1, 0, 1, 1], [(2, 5.0), (5, 8.0)],
                     e_start=0, e_max=50, e_reserve=0, p_max=11, eta=1)
    assert x[0] + x[1] == pytest.approx(13)
    assert x[3] + x[4] == pytest.approx(0)


def test_never_over_full_even_with_negative_prices():
    # Negative prices: charging earns money, but the battery holds only 20 kWh
    x = plan_vehicle([-5, -5, -5], [1, 1, 1], [], e_start=10, e_max=20, e_reserve=0, p_max=11, eta=1)
    assert x.sum() == pytest.approx(10)


def test_leave_with_at_least():
    # The tour needs only 2 kWh, but the vehicle must leave with 30 kWh
    x = plan_vehicle([10, 10, 10], [1, 1, 1], [(3, 2.0)], e_start=0, e_max=50, e_reserve=0,
                     p_max=11, eta=1, e_leave=30)
    assert x.sum() == pytest.approx(30)


def test_impossible_tour_raises():
    # One hour at 11 kW cannot give 40 kWh
    with pytest.raises(ValueError):
        plan_vehicle([10], [1], [(1, 40.0)], e_start=0, e_max=50, e_reserve=0, p_max=11)


def test_charge_on_arrival_starts_at_once():
    # Same situation as the first test: on arrival it charges 6 + 4 kWh in the first two hours
    x = charge_on_arrival([1, 1, 1, 1], [(4, 9.0)], e_start=0, e_max=50, e_reserve=0, p_max=6)
    assert list(x) == [6, 4, 0, 0]


def test_charge_on_arrival_tops_up_every_evening():
    x = charge_on_arrival([1, 1, 0, 1, 1], [(2, 5.0), (5, 8.0)], e_start=0, e_max=50, e_reserve=0,
                          p_max=11, eta=1)
    assert list(x) == [5, 0, 0, 8, 0]


def test_battery_curve_goes_down_with_the_tour():
    curve = battery_curve([5, 0, 0], [(1, 4.0)], e_start=10, eta=1)
    assert curve == [15, 11, 11]


# ---------------------------------------------------------------------------
# One vehicle of the sample fleet, over a fixed weekend (not today, so the test
# gives the same result on every day)
# ---------------------------------------------------------------------------
SATURDAY = datetime(2026, 12, 5, 18, 0, tzinfo=TZ)    # Saturday 5 Dec 2026, 18:00
VAN = pd.Series({"name": "Van 1", "type": "Small electric van", "vehicle_id": 1,
                 "depot_arrival": time(18, 0), "depot_departure": time(7, 0),
                 "battery_percent": 55, "min_reserve_percent": 30,
                 "battery_kwh": 45, "consumption_kwh_100km": 20, "charging_power_kw": 11,
                 "km_mon": 70, "km_tue": 60, "km_wed": 60, "km_thu": 60, "km_fri": 65,
                 "km_sat": 35, "km_sun": 0})


def plan_hours():
    """Every hour from Saturday 18:00 until Tuesday 24:00 (the end of day 3)."""
    end = datetime(2026, 12, 9, 0, 0, tzinfo=TZ)
    return list(pd.date_range(SATURDAY, end, freq="h", inclusive="left"))


def test_sunday_without_km_stays_in_the_depot():
    hours = plan_hours()
    available, trips = vehicle_hours(VAN, hours)
    # Tours on Monday and Tuesday at 07:00, none on Sunday (0 km)
    assert [leave.strftime("%a %H:%M") for leave, _, _ in trips] == ["Mon 07:00", "Tue 07:00"]
    assert trips[0][2] == pytest.approx(14)                # 70 km x 20 kWh/100 km
    # Sunday noon is a depot hour, Monday noon is not
    sunday_noon = hours.index(datetime(2026, 12, 6, 12, 0, tzinfo=TZ))
    monday_noon = hours.index(datetime(2026, 12, 7, 12, 0, tzinfo=TZ))
    assert available[sunday_noon] == 1
    assert available[monday_noon] == 0
    # The departure hour itself (Monday 07:00-08:00) is on the road
    assert available[trips[0][1]] == 0
    assert available[trips[0][1] - 1] == 1


def test_plan_fleet_is_never_more_expensive():
    hours = plan_hours()
    # Expensive evenings, cheap nights: like a real winter day
    prices = pd.DataFrame({"ts": hours,
                           "rp_kwh": [30 if 17 <= h.hour <= 21 else 12 for h in hours],
                           "is_forecast": [h.date() > SATURDAY.date() for h in hours]})
    [result] = plan_fleet(pd.DataFrame([VAN]), prices)
    assert result["error"] is None
    assert result["plan_chf"] < result["arrival_chf"]
    # Both charge the same energy, only at other times
    assert result["plan_kwh"].sum() == pytest.approx(result["arrival_kwh"].sum(), abs=0.05)
    # The battery never drops below the reserve (30 % of 45 kWh) after a tour
    assert min(result["curve"]) >= 0.3 * 45 - 0.05


def test_sessions_group_hours_in_a_row():
    hours = [SATURDAY + timedelta(hours=h) for h in range(5)]
    found = sessions(hours, [0, 3, 3, 0, 2], [False, False, False, True, True])
    assert [(s.hour, e.hour, kwh, fc) for s, e, kwh, fc in found] == [(19, 21, 6, False), (22, 23, 2, True)]


# ---------------------------------------------------------------------------
# Winter mode
# ---------------------------------------------------------------------------
def test_winter_factor():
    assert winter_factor(20) == 1.0                       # warm: no extra
    assert winter_factor(15) == 1.0
    assert winter_factor(5) == pytest.approx(1.15)        # 10 degrees x 1.5 %
    assert winter_factor(-7) == pytest.approx(1.33)
    assert winter_factor(-40) == 1.5                      # never more than +50 %
    assert winter_factor(float("nan")) == 1.0             # unknown: normal


def test_winter_factors_use_the_daytime():
    """Cold nights do not count: the vans are on the road from 07:00 to 19:00."""
    hours = pd.date_range(datetime(2026, 12, 7, 0, 0, tzinfo=TZ), periods=48, freq="h")
    temperatures = pd.Series([5.0 if 7 <= h.hour < 19 else -10.0 for h in hours], index=hours)
    factors = winter_factors(temperatures)
    assert list(factors) == [datetime(2026, 12, 7).date(), datetime(2026, 12, 8).date()]
    temperature, factor = factors[datetime(2026, 12, 7).date()]
    assert temperature == 5.0 and factor == pytest.approx(1.15)


def test_a_cold_day_needs_more_for_its_tour():
    monday = datetime(2026, 12, 7).date()
    available, trips = vehicle_hours(VAN, plan_hours(), {monday: (5.0, 1.15)})
    assert trips[0][2] == pytest.approx(14 * 1.15)        # Monday: 70 km x 20 kWh/100 km, +15 %
    assert trips[1][2] == pytest.approx(12)               # Tuesday: no temperature, normal


def test_winter_plan_charges_more():
    hours = plan_hours()
    prices = pd.DataFrame({"ts": hours, "rp_kwh": [30 if 17 <= h.hour <= 21 else 12 for h in hours],
                           "is_forecast": [False] * len(hours)})
    cold = {day: (0.0, winter_factor(0.0)) for day in {h.date() for h in hours}}   # 0 °C every day
    [normal] = plan_fleet(pd.DataFrame([VAN]), prices)
    [winter] = plan_fleet(pd.DataFrame([VAN]), prices, factors=cold)
    assert winter["error"] is None
    assert winter["plan_kwh"].sum() > normal["plan_kwh"].sum()


# --- Shared chargers (added 1 Dec 2026) ---
def test_two_vans_take_turns_on_one_charger():
    # Both vans need 11 kWh before hour 3. On their own, both would charge in the cheapest
    # hour (10 Rp.). With one charger, one of them has to take the next cheapest hour (20 Rp.).
    van = ([1, 1, 1], [(3, 11.0)], 0, 50, 0, 11, 0.0)   # available, trips, e_start, e_max, reserve, kW, e_leave
    first, second = plan_together([30, 10, 20], [van, van], chargers=1, eta=1)
    assert first.sum() == pytest.approx(11) and second.sum() == pytest.approx(11)
    assert list(first / 11 + second / 11) == pytest.approx([0, 1, 1])   # never more than 1 charger
    assert (first + second) @ [30, 10, 20] == pytest.approx(11 * 10 + 11 * 20)


def test_too_few_chargers_is_not_possible():
    # Two vans need 22 kWh each (2 hours at 11 kW), but there are only 2 hours and 1 charger
    van = ([1, 1], [(2, 22.0)], 0, 50, 0, 11, 0.0)
    with pytest.raises(ValueError):
        plan_together([10, 10], [van, van], chargers=1, eta=1)


def test_fleet_shares_the_chargers():
    hours = plan_hours()
    prices = pd.DataFrame({"ts": hours, "rp_kwh": [30 if 17 <= h.hour <= 21 else 12 - h.hour % 3 for h in hours],
                           "is_forecast": [False] * len(hours)})
    vans = pd.DataFrame([VAN, VAN]).assign(name=["Van 1", "Van 2"])
    alone = plan_fleet(vans, prices)
    shared = plan_fleet(vans, prices, chargers=1)
    assert charger_use(alone).max() > 1.01            # on their own they charge at the same time
    assert charger_use(shared).max() <= 1.01          # sharing one charger: never more than one
    for a, s in zip(alone, shared):
        assert s["error"] is None
        assert s["plan_kwh"].sum() == pytest.approx(a["plan_kwh"].sum(), abs=0.05)   # the same energy
    # Sharing can only cost the same or more
    assert sum(s["plan_chf"] for s in shared) >= sum(a["plan_chf"] for a in alone) - 0.01


def test_enough_chargers_change_nothing():
    hours = plan_hours()
    prices = pd.DataFrame({"ts": hours, "rp_kwh": [12.0] * len(hours), "is_forecast": [False] * len(hours)})
    vans = pd.DataFrame([VAN, VAN]).assign(name=["Van 1", "Van 2"])
    alone = plan_fleet(vans, prices)
    with_two = plan_fleet(vans, prices, chargers=2)
    assert [list(r["plan_kwh"]) for r in with_two] == [list(r["plan_kwh"]) for r in alone]


# --- No moving of plugs at night (added 1 Dec 2026 with Claude) ---
def test_swap_hours_are_working_hours():
    day = datetime(2026, 12, 2, tzinfo=TZ)
    hours = [day + timedelta(hours=h) for h in (3, 7, 8, 16, 17, 23)]
    assert swap_hours(hours) == [False, False, True, True, False, False]   # 07:00-08:00 is still night until 07:30


def test_nights_of_a_vehicle():
    assert nights([1, 1, 1, 0, 1], [True, False, False, False, False]) == [[1, 2], [4]]


def test_no_taking_turns_at_night():
    # The same two vans as in test_two_vans_take_turns_on_one_charger, but all three hours are
    # at night: nobody moves the plug, so only one van can charge and the other cannot leave.
    van = ([1, 1, 1], [(3, 11.0)], 0, 50, 0, 11, 0.0)
    with pytest.raises(ValueError):
        plan_together([30, 10, 20], [van, van], chargers=1, eta=1, swap=[False, False, False])


def test_taking_turns_only_in_working_hours():
    # Hours 0 and 1 are night, 2 and 3 working hours. One charger: one van keeps it all night,
    # the other has to wait for the morning, when somebody can plug it in.
    van = ([1, 1, 1, 1], [(4, 11.0)], 0, 50, 0, 11, 0.0)
    prices = [10, 10, 30, 40]
    first, second = plan_together(prices, [van, van], chargers=1, eta=1, swap=[False, False, True, True])
    night = sorted([first[:2].sum(), second[:2].sum()])
    assert night == pytest.approx([0, 11])                                 # only one van charges at night
    assert (first + second) @ prices == pytest.approx(11 * 10 + 11 * 30)   # the other one at 30 Rp.
    # Without the rule they would take turns at night, for 10 Rp. both
    a, b = plan_together(prices, [van, van], chargers=1, eta=1)
    assert (a + b) @ prices == pytest.approx(2 * 11 * 10)


def test_a_van_keeps_its_charger_all_night():
    # 5.5 kWh at night = the charger is taken for the whole night; in a working hour only half of it
    need = charger_need(np.array([0, 5.5, 0, 5.5]), [1, 1, 1, 1], 11, [False, False, False, True])
    assert list(need) == pytest.approx([1, 1, 1, 0.5])


# --- The day stop (added 1 Dec 2026 with Claude) ---
def test_day_stop_splits_the_tour():
    # Monday: out 07:00-12:00, back in the depot 12:00-13:00, out again 13:00-18:00.
    # 5 + 5 hours of driving, so each tour gets half of the 70 km (7 kWh each).
    van = VAN.copy()
    van["stop_from"], van["stop_until"] = time(12, 0), time(13, 0)
    hours = plan_hours()
    available, trips = vehicle_hours(van, hours)
    assert [leave.strftime("%a %H:%M") for leave, _, _ in trips][:2] == ["Mon 07:00", "Mon 13:00"]
    assert trips[0][2] == pytest.approx(7) and trips[1][2] == pytest.approx(7)
    monday_noon = hours.index(datetime(2026, 12, 7, 12, 0, tzinfo=TZ))
    assert available[monday_noon] == 1                       # it can charge during the stop
    assert available[monday_noon - 1] == 0 and available[monday_noon + 1] == 0


def test_day_stop_makes_a_long_day_possible():
    # 200 km on Monday need 40 kWh, more than the 31.5 kWh above the reserve. Without a stop
    # there is no plan; with a stop at noon the van charges at noon and both tours fit.
    van = VAN.copy()
    van["km_mon"] = 200
    hours = plan_hours()
    prices = pd.DataFrame({"ts": hours, "rp_kwh": [20.0] * len(hours), "is_forecast": [False] * len(hours)})
    [without] = plan_fleet(pd.DataFrame([van]), prices)
    assert without["error"] is not None
    van["stop_from"], van["stop_until"] = time(12, 0), time(13, 0)
    [with_stop] = plan_fleet(pd.DataFrame([van]), prices)
    assert with_stop["error"] is None
    monday_noon = hours.index(datetime(2026, 12, 7, 12, 0, tzinfo=TZ))
    assert with_stop["plan_kwh"][monday_noon] > 0
