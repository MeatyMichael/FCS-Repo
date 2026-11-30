"""
Tests for the charging plan in ladeplanung.py (the linear program).

AI notice: Code created with Claude (Anthropic).
Run them with:  pytest tests/test_ladeplanung.py
"""

from datetime import datetime, time, timedelta

import pandas as pd
import pytest

from daten import TZ
from ladeplanung import (battery_curve, charge_on_arrival, plan_fleet, plan_vehicle, sessions,
                         vehicle_hours, winter_factor, winter_factors)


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
