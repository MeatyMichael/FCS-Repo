"""
modell.py - how good is the price forecast? The numbers for the Forecast page (task C).

AI notice: Code created with Claude (Anthropic).

The forecast itself comes from ml_model.py (role C): every day after about 13:00
it predicts the two days after the last known day and appends them to the table
predictions. This file does not predict anything. It only measures how good
those predictions are, in two ways:

1. NOTEBOOK_MAE / NOTEBOOK_DAYS_BETTER: the test from 02_ml_model.ipynb (cell
   "Development vs. hold-out"), copied here by hand because the notebook takes
   too long to run inside the app. The models were tested on 1.5 years of past
   days that they had not seen in training.
2. check_forecasts() and summary(): the live check. Once the exchange has
   published the real price of an hour that ml_model.py predicted, we compare
   the two, and also check two simple rules on the same hours.

Words used below (the same as in ml_model.py):
    known day   the last day whose prices are published (tomorrow after 13:00)
    D+2, D+3    the first and the second day after the known day, i.e. the
                forecast for the day after tomorrow and the day after that
"""

import pandas as pd

from daten import KM_COLUMNS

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
    arrival = min(t.hour for t in fleet["depot_arrival"])
    departure = max(t.hour for t in fleet["depot_departure"])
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
            "improvement": 1 - mae["predicted"] / mae[best] if mae[best] > 0 else 0.0,
            "days_better": (per_day["predicted"] < per_day[best]).mean(),
        })
    return pd.DataFrame(rows).set_index("horizon") if rows else pd.DataFrame()
