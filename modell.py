"""
modell.py - how good is the price forecast? The numbers for the Forecast page.

AI notice: Idea and requirements by the team; code and comments generated with Claude (Anthropic); tested in
the running app and reviewed by Cosmo.

The forecast itself comes from ml_model.py: every day after about 13:00
it predicts the two days after the last known day and appends them to the table
predictions. This file does not predict anything itself. It measures how good
those predictions are, in two ways:

1. NOTEBOOK_MAE / NOTEBOOK_DAYS_BETTER: the test from 02_ml_model.ipynb (cell
   "Development vs. hold-out"), copied here by hand because the notebook takes
   too long to run inside the app. The models were tested on 1.5 years of past
   days that they had not seen in training.
2. check_forecasts() and summary(): the live check. Once the exchange has
   published the real price of an hour that ml_model.py predicted, we compare
   the two, and also check two simple rules on the same hours.

3. forecast_due() and update_forecast(): the app starts ml_model.py by itself,
   once a day as soon as new prices are in, so nobody has to run it by hand.

Words used below (the same as in ml_model.py):
    known day   the last day whose prices are published (tomorrow after 13:00)
    D+2, D+3    the first and the second day after the known day, i.e. the
                forecast for the day after tomorrow and the day after that
"""

import threading
from datetime import timedelta

import pandas as pd

import BuildDB
from daten import KM_COLUMNS, TZ, database_ready, ml_forecast_until, published_until

HORIZONS = ["D+2", "D+3"]

# ---------------------------------------------------------------------------
# 1. The notebook test (02_ml_model.ipynb)
# ---------------------------------------------------------------------------
# Development = the period the models were built and tuned on, day by day with
# a monthly refit (walk-forward). Hold-out = later days, used only once at the end.
PERIODS = {"Development": "10 Mar 2025 – 19 May 2026",
           "Hold-out": "20 May – 28 Nov 2026"}

# Average error (MAE) in the charging hours, in Rp./kWh, per period and day.
# The first two are simple rules, the last two are trained models.
NOTEBOOK_MAE = {
    #                     Development      Hold-out
    #                     D+2    D+3       D+2    D+3
    "Copy of D+1":       (1.18, 1.65,     1.62, 2.38),
    "Last week":         (1.49, 1.49,     2.28, 2.29),
    "Benchmark profile": (1.50, 1.63,     2.86, 3.18),
    "Elastic Net":       (0.94, 1.12,     1.63, 1.96),
    "LightGBM":          (0.87, 1.05,     1.48, 1.79),
}
# Share of the days on which the model was closer than the better simple rule
NOTEBOOK_DAYS_BETTER = {
    "Elastic Net": (0.63, 0.70, 0.54, 0.62),
    "LightGBM":    (0.68, 0.77, 0.61, 0.65),
}
# What each model does, in one sentence (for the page)
MODEL_TEXT = {
    "Copy of D+1": "Rule: every hour costs the same as on the known day.",
    "Last week": "Rule: every hour costs the same as one week earlier.",
    "Benchmark profile": "The average daily shape for this kind of day (workday, Saturday, Sunday).",
    "Elastic Net": "A linear model with the same features as LightGBM.",
    "LightGBM": "Decision trees, one after the other. This is the model the app uses.",
}
RULES = ["Copy of D+1", "Last week"]


def notebook_results(period):
    """The notebook test of one period as a table: one row per model and day.

    period: "Development" or "Hold-out".
    Columns: model, horizon ("D+2" or "D+3"), mae, improvement (share by which
    the MAE is lower than the better of the two simple rules, e.g. 0.09 = 9 %),
    days_better (empty for the rules and the benchmark).
    """
    first = 0 if period == "Development" else 2   # where the period starts in the tuples above
    rows = []
    # For each horizon: the better of the two simple rules is the benchmark to beat
    for i, horizon in enumerate(HORIZONS):
        best_rule = min(NOTEBOOK_MAE[rule][first + i] for rule in RULES)
        for model, values in NOTEBOOK_MAE.items():
            mae = values[first + i]
            days_better = NOTEBOOK_DAYS_BETTER.get(model, (None,) * 4)[first + i]
            rows.append({"model": model, "horizon": horizon, "mae": mae,
                         "improvement": 1 - mae / best_rule, "days_better": days_better})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 2. The live check: stored forecasts against the real prices
# ---------------------------------------------------------------------------
def check_forecasts(forecasts, actual):
    """Put every forecast hour next to the real price and the two simple rules.

    Args:
        forecasts: DataFrame created_at, ts, predicted from daten.get_forecast_history().
        actual: Series of real prices (Rp./kWh) with the hour (Swiss time) as index.

    Returns:
        DataFrame with one row per forecast hour that has a real price:
        ts, date, hour, horizon ("D+2"/"D+3"), predicted, actual, copy_rule, last_week.
        If an hour was forecast twice for the same horizon, only the newest counts.
    """
    columns = ["ts", "date", "hour", "horizon", "predicted", "actual", "copy_rule", "last_week"]
    if forecasts.empty or actual.empty:
        return pd.DataFrame(columns=columns)

    checked = forecasts.copy()
    # Swiss calendar day (midnight, without the time zone) and hour 0-23, like the notebook
    checked["date"] = checked["ts"].dt.tz_localize(None).dt.normalize()
    checked["hour"] = checked["ts"].dt.hour
    # Each run of ml_model.py predicts two days: rank 1 = the first day after
    # the known day (D+2), rank 2 = the second (D+3). The known day is then
    # "date - rank days", even if the script ran before 13:00.
    checked["days_ahead"] = checked.groupby("created_at")["date"].rank(method="dense").astype(int)
    checked["horizon"] = "D+" + (checked["days_ahead"] + 1).astype(str)

    # Newest forecast per hour and horizon (created_at is text like "2026-11-29 12:30",
    # so sorting it as text also sorts it by time)
    checked = (checked.sort_values("created_at")
                      .drop_duplicates(["date", "hour", "horizon"], keep="last"))

    # The real prices as a table "(day, hour) -> price". On the day the clocks go
    # back, 02:00 exists twice: mean() turns it into one value.
    local = actual.index.tz_localize(None)
    price_at = actual.groupby([local.normalize(), local.hour]).mean()

    def look_up(days):
        """The real price on these days, at each row's hour (NaN if not published)."""
        return price_at.reindex(pd.MultiIndex.from_arrays([days, checked["hour"]])).to_numpy()

    checked["actual"] = look_up(checked["date"])
    # Rule "copy of D+1": the same hour on the known day
    checked["copy_rule"] = look_up(checked["date"] - pd.to_timedelta(checked["days_ahead"], unit="D"))
    # Rule "last week": the same hour seven days before the forecast day
    checked["last_week"] = look_up(checked["date"] - pd.Timedelta(days=7))

    # Only hours whose real price is published (the rest is still in the future)
    checked = checked.dropna(subset=["actual", "copy_rule", "last_week"])
    return checked.sort_values(["horizon", "ts"])[columns].reset_index(drop=True)


def charging_hours(checked, fleet):
    """True for the rows that are charging hours of the fleet, as in the notebook.

    A charging hour is any hour from the earliest arrival to the latest departure
    (e.g. 16:00 to 08:00), or any hour of a weekday on which some van does not
    drive (0 km), because that van can charge all day.
    """
    if fleet.empty:
        return pd.Series(True, index=checked.index)
    # The charging hours run from the earliest arrival in the evening to the latest departure in the morning
    arrival = min(t.hour for t in fleet["depot_arrival"])
    departure = max(t.hour for t in fleet["depot_departure"])
    # On a weekday where some van does not drive (0 km), the whole day counts
    free_weekdays = [day for day, column in enumerate(KM_COLUMNS) if (fleet[column] == 0).any()]
    hour = checked["hour"]
    return (hour >= arrival) | (hour < departure) | checked["date"].dt.day_of_week.isin(free_weekdays)


def summary(checked):
    """How good the forecast was, per horizon: one row each for D+2 and D+3.

    Columns: days, hours, model, copy_rule, last_week (MAE in Rp./kWh of each),
    best_rule (the name of the better rule), improvement (share by which our MAE is
    lower than the better rule) and days_better (share of the days on which our
    forecast was closer than the better rule). Same method as the notebook.
    """
    rows = []
    for horizon, part in checked.groupby("horizon"):
        # Absolute error of every hour, for our forecast and both rules
        errors = pd.DataFrame({name: (part[name] - part["actual"]).abs()
                               for name in ["predicted", "copy_rule", "last_week"]})
        mae = errors.mean()
        best = "copy_rule" if mae["copy_rule"] <= mae["last_week"] else "last_week"
        per_day = errors.groupby(part["date"]).mean()   # average error per day
        rows.append({
            "horizon": horizon,
            "days": part["date"].nunique(),
            "hours": len(part),
            "model": mae["predicted"],
            "copy_rule": mae["copy_rule"],
            "last_week": mae["last_week"],
            "best_rule": "Copy of D+1" if best == "copy_rule" else "Last week",
            # improvement 0.2 = the model's error is 20 % smaller than the better rule's
            "improvement": 1 - mae["predicted"] / mae[best] if mae[best] > 0 else 0.0,
            "days_better": (per_day["predicted"] < per_day[best]).mean(),
        })
    return pd.DataFrame(rows).set_index("horizon") if rows else pd.DataFrame()


# ---------------------------------------------------------------------------
# 3. Make a new forecast by itself, once a day (app.py calls this)
# ---------------------------------------------------------------------------
# Works like BuildDB.update_if_needed() for the prices: at most one try every
# 30 minutes, and never an error that stops the app.
RETRY_MINUTES = 30
_last_try = None          # when the app last started ml_model.py (None = not yet)
_problem = None           # (sentence, reason) if the last try failed, shown in the sidebar
_lock = threading.Lock()  # two people clicking at once must not start it twice


def forecast_up_to_date():
    """True if the stored forecast already covers the two days after the known day."""
    if not database_ready():
        return True       # no real prices yet, so there is nothing to forecast from
    last = pd.Timestamp(published_until()) - pd.Timedelta(hours=1)   # last hour with a real price
    # ml_model.py starts from the last COMPLETE day (all hours until 23:00)
    known_day = last.date() if last.hour == 23 else last.date() - timedelta(days=1)
    until = ml_forecast_until()   # last hour in the table predictions, or None
    return until is not None and until.date() >= known_day + timedelta(days=2)


def forecast_due():
    """True if the app should run ml_model.py now: new prices are in and it did not just try."""
    if forecast_up_to_date():
        return False
    return _last_try is None or pd.Timestamp.now(tz=TZ) - _last_try >= pd.Timedelta(minutes=RETRY_MINUTES)


def update_forecast():
    """Run ml_model.py: train the model and store the forecast in the table predictions.

    Can take a minute (it trains the model). Call it only when forecast_due() is True.
    Never raises an error: if something is missing (e.g. LightGBM is not
    installed, or the weather forecast is not loaded yet), the Plan page simply
    keeps using last week's prices, and forecast_problem() says why.
    """
    global _last_try, _problem
    with _lock:
        if not forecast_due():          # someone else did it in the meantime
            return
        _last_try = pd.Timestamp.now(tz=TZ)
        try:
            # Imported here and not at the top: ml_model needs LightGBM, and the
            # rest of the app must also work on a computer without it
            import ml_model
        except (ImportError, OSError):  # OSError: on a Mac LightGBM also needs `brew install libomp`
            _problem = ("No price forecast: LightGBM is not installed (`pip install -r requirements.txt`).",
                        "On a Mac also run `brew install libomp`. Until then the plan uses last week's prices.")
            return
        try:
            ml_model.store(ml_model.forecast())
            _problem = None
            return
        except Exception as error:      # deliberately broad: the app must never crash here
            reason = error
        if "Features missing" in str(reason):
            # The Swiss prices are in, but another input of the forecast is not, e.g. the German prices or
            # the weather forecast were not published yet when BuildDB.py downloaded at 13:00 (or the API
            # was busy). BuildDB.update_if_needed() only checks the Swiss prices, so it would not download
            # again until tomorrow. So: download all market data again now, then try once more.
            try:
                with BuildDB._lock:     # never two downloads at the same time
                    BuildDB.build_database()
                ml_model.store(ml_model.forecast())
                _problem = None
                return
            except Exception as error:
                reason = error
        _problem = (f"No new price forecast yet, so the plan uses last week's prices. "
                    f"Next try in {RETRY_MINUTES} minutes.", f"ml_model.py says: {reason}")


def forecast_problem():
    """Why the newest forecast is missing, as (sentence, reason) for the sidebar, or None."""
    return None if forecast_up_to_date() else _problem
