"""
Tests for status_at and changes in depot.py.

AI notice: Code created with Claude (Anthropic).
Run them with:  pytest tests/test_depot.py
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from depot import changes, status_at

TZ = ZoneInfo("Europe/Zurich")
NIGHT = datetime(2026, 12, 2, 18, 0, tzinfo=TZ)   # plug-in time


def at(hours: float) -> datetime:
    """NIGHT + some hours, e.g. at(8) = 02:00 the next morning."""
    return NIGHT + timedelta(hours=hours)


PLANS = [
    {"name": "Van 1", "start": at(8), "end": at(10)},   # charges 02:00-04:00
    {"name": "Van 2", "start": at(9), "end": at(11)},   # charges 03:00-05:00
]


def test_before_start_is_scheduled():
    assert status_at(PLANS, at(7)) == {"Van 1": "scheduled", "Van 2": "scheduled"}


def test_during_charging_is_charging():
    assert status_at(PLANS, at(9.5))["Van 1"] == "charging"


def test_start_time_itself_counts_as_charging():
    assert status_at(PLANS, at(8))["Van 1"] == "charging"


def test_end_time_itself_counts_as_ready():
    assert status_at(PLANS, at(10))["Van 1"] == "ready"


def test_mixed_states():
    assert status_at(PLANS, at(10.5)) == {"Van 1": "ready", "Van 2": "charging"}


def test_works_across_midnight():
    # 23:00 is before the 02:00 start, even though 23 > 2 as a number
    assert status_at(PLANS, at(5))["Van 1"] == "scheduled"


def test_nothing_to_charge_is_ready_at_once():
    plans = [{"name": "Van 3", "start": NIGHT, "end": NIGHT}]
    assert status_at(plans, NIGHT) == {"Van 3": "ready"}


def test_empty_plan_list():
    assert status_at([], at(1)) == {}


def test_changes_one_van_starts():
    messages = changes(PLANS, at(7.5), at(8.5))
    assert len(messages) == 1
    assert "Van 1" in messages[0]


def test_changes_one_starts_one_finishes():
    messages = changes(PLANS, at(9.5), at(10.5))   # Van 1 ready, Van 2 still charging
    assert len(messages) == 1 and "Van 1" in messages[0]


def test_no_changes_no_messages():
    assert changes(PLANS, at(1), at(2)) == []


# --- events_until() and load_kw(), added on 27 Nov 2026 (second round) --------------

from depot import events_until, load_kw   # noqa: E402  (kept next to their tests)

# The same two vans as PLANS, with the keys make_plan() adds
FULL_PLANS = [dict(PLANS[0], soc_end=80, power_kw=11), dict(PLANS[1], soc_end=90, power_kw=7)]


def test_no_events_before_the_first_start():
    assert events_until(FULL_PLANS, at(7)) == []


def test_events_in_time_order():
    texts = [text for _, text in events_until(FULL_PLANS, at(12))]
    assert texts[0] == "Van 1 started charging"
    assert len(texts) == 4          # each van: started and ready


def test_van_without_charging_gets_one_event():
    plans = [{"name": "Van 3", "start": NIGHT, "end": NIGHT, "soc_end": 80}]
    assert events_until(plans, at(1)) == [(NIGHT, "Van 3 does not need to charge tonight")]


def test_load_counts_only_charging_vans():
    assert load_kw(FULL_PLANS, at(7)) == 0           # nobody charges yet
    assert load_kw(FULL_PLANS, at(9.5)) == 18        # both charge
    assert load_kw(FULL_PLANS, at(10.5)) == 7        # Van 1 is ready


def test_van_that_waits_for_the_next_night():
    plans = [{"name": "Van 4", "start": NIGHT, "end": NIGHT, "soc_end": 60, "kwh_later": 12}]
    assert events_until(plans, at(1)) == [(NIGHT, "Van 4 charges on a later night, when it is cheaper")]


# --- Sessions with a pause, added on 28 Nov 2026 (third round, linear program) -------

from depot import make_plan, soc_at   # noqa: E402

# Van 1 charges 02:00-04:00 at 11 kW, pauses, and charges 5.5 kWh more at 06:00 (30 minutes)
SPLIT = make_plan("Van 1", [(at(8), 11), (at(9), 11), (at(12), 5.5)], battery_kwh=55, soc_now=20,
                  power_kw=11, plug_in=NIGHT, departure=at(13))


def test_hours_in_a_row_are_one_session():
    assert SPLIT["sessions"] == [(at(8), at(10), 22), (at(12), at(12.5), 5.5)]
    assert SPLIT["start"] == at(8) and SPLIT["end"] == at(12.5)
    assert SPLIT["soc_end"] == 70                    # 20 % + 27.5 kWh of 55 kWh


def test_between_two_sessions_the_van_pauses():
    assert status_at([SPLIT], at(9))["Van 1"] == "charging"
    assert status_at([SPLIT], at(11))["Van 1"] == "paused"
    assert status_at([SPLIT], at(12.25))["Van 1"] == "charging"
    assert status_at([SPLIT], at(12.5))["Van 1"] == "ready"
    assert load_kw([SPLIT], at(11)) == 0             # a paused van draws no power


def test_charge_level_stays_the_same_during_the_pause():
    assert soc_at(SPLIT, at(10)) == soc_at(SPLIT, at(11.9)) == 20 + 22 / 27.5 * 50


def test_pause_and_restart_messages():
    assert changes([SPLIT], at(9.5), at(10.5)) == ["Van 1 pauses until the price drops"]
    assert changes([SPLIT], at(11), at(12.2)) == ["Van 1 charges again"]
    texts = [text for _, text in events_until([SPLIT], at(13))]
    assert texts == ["Van 1 started charging", "Van 1 pauses until the price drops",
                     "Van 1 charges again", "Van 1 is ready (70 %)"]
