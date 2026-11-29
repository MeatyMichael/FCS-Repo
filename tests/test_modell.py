"""
Tests for modell.py: the notebook numbers and the live check of the forecasts.

AI notice: Code created with Claude (Anthropic).
Run them with:  pytest tests/test_modell.py
The live check is tested with made-up prices, so every expected number is known.
"""

import sqlite3

import pandas as pd
import pytest

import daten
import modell

TZ = "Europe/Zurich"


def made_up_prices():
    """Real prices for 15-30 Oct 2026 (the clocks go back on Sunday 25 Oct).

    Price = day of the month + hour / 100, e.g. 27 Oct 18:00 costs 27.18,
    so every price tells which day and hour it belongs to.
    """
    hours = pd.date_range("2026-10-15 00:00", "2026-10-30 23:00", freq="h", tz=TZ)
    return pd.Series(hours.day + hours.hour / 100, index=hours)


def one_run(created_at, first_day, error=0.5):
    """One run of ml_model.py: 48 hours for the two days from first_day on, `error` too high."""
    hours = pd.date_range(first_day, periods=48, freq="h", tz=TZ)
    return pd.DataFrame({"created_at": created_at, "ts": hours,
                         "predicted": hours.day + hours.hour / 100 + error})


def test_notebook_improvements_match_the_notebook():
    """The percentages computed from the MAE table are the ones printed in 02_ml_model.ipynb."""
    for period, expected in [("Development", [0.26, 0.30]), ("Hold-out", [0.09, 0.22])]:
        results = modell.notebook_results(period)
        lightgbm = results[results["model"] == "LightGBM"]
        assert list(lightgbm["improvement"].round(2)) == expected


def test_check_compares_with_the_real_price_and_both_rules():
    # Run on Mon 26 Oct: the known day is Tue 27 Oct, the forecast is for 28 and 29 Oct
    checked = modell.check_forecasts(one_run("2026-10-26 12:30", "2026-10-28 00:00"), made_up_prices())
    assert len(checked) == 48
    d2 = checked[checked["horizon"] == "D+2"]
    d3 = checked[checked["horizon"] == "D+3"]
    assert set(d2["ts"].dt.day) == {28} and set(d3["ts"].dt.day) == {29}
    row = d3[d3["hour"] == 18].iloc[0]
    assert row["actual"] == pytest.approx(29.18)
    assert row["predicted"] == pytest.approx(29.68)
    assert row["copy_rule"] == pytest.approx(27.18)    # same hour on the known day
    assert row["last_week"] == pytest.approx(22.18)    # same hour 7 days earlier


def test_rules_keep_the_clock_time_when_the_clocks_go_back():
    """Across 25 Oct, "same hour" still means the same time on the clock, not 24 hours earlier."""
    # Run on Fri 23 Oct after 13:00: known day Sat 24 Oct, forecast for Sun 25 and Mon 26 Oct
    checked = modell.check_forecasts(one_run("2026-10-23 12:30", "2026-10-25 00:00"), made_up_prices())
    monday = checked[(checked["ts"].dt.day == 26) & (checked["hour"] == 7)].iloc[0]
    assert monday["copy_rule"] == pytest.approx(24.07)


def test_newest_run_wins_and_unpublished_hours_are_left_out():
    old = one_run("2026-10-27 12:30", "2026-10-29 00:00", error=5.0)
    new = one_run("2026-10-27 14:00", "2026-10-29 00:00", error=1.0)     # ran again the same day
    later = one_run("2026-10-29 12:30", "2026-10-31 00:00")             # no real prices yet
    checked = modell.check_forecasts(pd.concat([old, new, later]), made_up_prices())
    assert len(checked) == 48                                            # 29 and 30 Oct, once each
    assert (checked["predicted"] - checked["actual"]).round(6).eq(1.0).all()


def test_summary_per_horizon():
    runs = pd.concat([one_run("2026-10-26 12:30", "2026-10-28 00:00"),
                      one_run("2026-10-27 12:30", "2026-10-29 00:00")])
    table = modell.summary(modell.check_forecasts(runs, made_up_prices()))
    assert list(table.index) == ["D+2", "D+3"]
    assert table.loc["D+2", "model"] == pytest.approx(0.5)
    assert table.loc["D+2", "copy_rule"] == pytest.approx(1.0)          # one day too early
    assert table.loc["D+3", "copy_rule"] == pytest.approx(2.0)          # two days too early
    assert table.loc["D+2", "last_week"] == pytest.approx(7.0)
    assert table.loc["D+2", "best_rule"] == "Copy of D+1"
    assert table.loc["D+2", "improvement"] == pytest.approx(0.5)
    assert table.loc["D+2", "days_better"] == 1.0
    assert table.loc["D+2", "days"] == 2


def test_nothing_to_check():
    empty = pd.DataFrame(columns=["created_at", "ts", "predicted"])
    assert modell.check_forecasts(empty, made_up_prices()).empty
    assert modell.summary(modell.check_forecasts(empty, made_up_prices())).empty


def test_charging_hours_of_the_sample_fleet():
    """Sample fleet: earliest arrival 16:00, latest departure 08:00, nobody drives on Sunday."""
    runs = pd.concat([one_run("2026-10-23 12:30", "2026-10-25 00:00"),    # Sun 25 + Mon 26 Oct
                      one_run("2026-10-24 12:30", "2026-10-26 00:00")])
    checked = modell.check_forecasts(runs, made_up_prices())
    checked["charging"] = modell.charging_hours(checked, daten.get_fleet())

    def is_charging(day, hour):
        """True/False for this day of October and hour (both runs give the same answer)."""
        rows = checked[(checked["ts"].dt.day == day) & (checked["hour"] == hour)]
        assert rows["charging"].nunique() == 1
        return rows["charging"].iloc[0]

    assert not is_charging(26, 12)                       # Monday noon: the vans are on the road
    assert is_charging(26, 16) and is_charging(26, 7)    # Monday evening and early morning
    assert is_charging(25, 12)                           # Sunday: the vans stay in the depot all day


def test_forecast_history_from_the_database():
    """daten.get_forecast_history() reads the predictions and the real prices with Swiss times."""
    forecasts, actual = daten.get_forecast_history()
    assert forecasts.empty and actual.empty                  # no prices downloaded yet
    connection = sqlite3.connect(daten.DATABASE)
    connection.execute("CREATE TABLE prices_ch (time_utc TEXT, price_rp_kwh REAL)")
    connection.executemany("INSERT INTO prices_ch VALUES (?, ?)",
                           [("2026-11-20 10:00", 8.0), ("2026-12-01 10:00", 10.0)])
    connection.commit()
    connection.close()
    daten.get_fleet()   # creates the app tables, among them predictions
    connection = sqlite3.connect(daten.DATABASE)
    connection.execute("INSERT INTO predictions VALUES ('2026-11-29 12:00', '2026-12-01 10:00', 11.0)")
    connection.commit()
    connection.close()

    forecasts, actual = daten.get_forecast_history()
    assert forecasts.loc[0, "ts"] == pd.Timestamp("2026-12-01 11:00", tz=TZ)   # 10:00 UTC = 11:00 in winter
    assert forecasts.loc[0, "predicted"] == 11.0
    # Only from 8 days before the first forecast hour: 20 Nov is too early
    assert list(actual) == [10.0]
    assert actual.index[0] == pd.Timestamp("2026-12-01 11:00", tz=TZ)
