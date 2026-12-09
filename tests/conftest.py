"""
Shared setup for all tests (pytest reads this file by itself).

AI notice: Tests generated with Claude (Anthropic) from the team's requirements; reviewed by Cosmo.
Every test runs in a new, empty folder. So the app makes a fresh
electricity_prices.db with the sample fleet there, the prices are made up, and
your real electricity_prices.db is never changed by a test.
Every test also runs at the same date and time (TEST_TIME), so the results do not depend on the day.
"""

from datetime import datetime

import pytest
import time_machine

import daten

# Wednesday evening: the sample vans are back and must charge tonight. With the real clock, a Friday or
# Saturday night needs no charging (the weekend tours are short), and several page tests would fail then.
TEST_TIME = datetime(2026, 12, 2, 19, 0, tzinfo=daten.TZ)


@pytest.fixture(autouse=True)
def same_time():
    with time_machine.travel(TEST_TIME, tick=True):   # tick=True: the clock keeps running from there
        yield


@pytest.fixture(autouse=True)
def empty_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # A new database starts without vans (daten.START_EMPTY). Most tests use
    # BuildDB.py's sample fleet, so they switch that off; the tests of the empty start switch it on again.
    monkeypatch.setattr(daten, "START_EMPTY", False)
