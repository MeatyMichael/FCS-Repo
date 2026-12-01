"""
Page 6 · Forecast - how good is our price forecast? (role B shows it, C computes it)

AI notice: Code created with Claude (Anthropic).
The forecast itself comes from ml_model.py (C), which stores it in the table
predictions. modell.py measures how good it is: the test from the notebook
02_ml_model.ipynb, and a live check of the stored forecasts against the real
prices once the exchange has published them.
"""

import pandas as pd
import streamlit as st

import grafiken
import modell
from daten import database_ready, get_forecast_history, ml_forecast_until
from ui_helpers import complete_rows, init_state

init_state()  # so the page also works when it is opened directly

HORIZON_NAMES = {"D+2": "The day after tomorrow", "D+3": "The day after that"}

st.title("Forecast")
# The question of this page in one sentence
st.markdown("The exchange publishes prices only until tomorrow night. For the two days after that, "
            "the Plan page uses our own forecast (a LightGBM model, `ml_model.py`). "
            "How close does it get to the real price?")

# --- 1. The answer first: the test on days the model had never seen ------------------
holdout = modell.notebook_results("Hold-out")
ours = holdout[holdout["model"] == "LightGBM"].set_index("horizon")
d2, d3 = ours.loc["D+2"], ours.loc["D+3"]
with st.container(border=True):
    st.caption(f"Test on days the model had never seen ({modell.PERIODS['Hold-out']}), in the hours the vans charge")
    st.markdown(f"# Off by {d2['mae']:.1f} Rp./kWh")
    st.markdown(f"On average, the forecast for the day after tomorrow misses the real price by "
                f"**{d2['mae']:.2f} Rp./kWh**, about 9% of the price. That is **{d2['improvement']:.0%} closer** "
                f"than simply copying tomorrow's prices. For the day after that it misses by "
                f"{d3['mae']:.2f} Rp./kWh, {d3['improvement']:.0%} closer than the prices of last week.")

# --- 2. The notebook test: all five models side by side ----------------------------
st.subheader("Tested on 1½ years of past days")
period = st.segmented_control("Period", list(modell.PERIODS), default="Hold-out", required=True,
                              label_visibility="collapsed")
results = modell.notebook_results(period)
lightgbm = results[results["model"] == "LightGBM"].set_index("horizon")

c1, c2, c3 = st.columns(3)
for column, horizon in [(c1, "D+2"), (c2, "D+3")]:
    row = lightgbm.loc[horizon]
    column.metric(f"{HORIZON_NAMES[horizon]} ({horizon})", f"{row['mae']:.2f} Rp./kWh",
                  delta=f"{row['improvement']:+.0%} vs the better rule", delta_color="normal",
                  help="Average error of LightGBM in the charging hours. The percentage says how much "
                       "smaller it is than the error of the better of the two simple rules.")
c3.metric("Days on which LightGBM wins",
          f"{lightgbm.loc['D+2', 'days_better']:.0%} / {lightgbm.loc['D+3', 'days_better']:.0%}",
          help="Share of the days on which LightGBM was closer than the better simple rule "
               "(day after tomorrow / the day after that). Above 50 % means it wins on most days, "
               "not only thanks to a few lucky ones.")
st.altair_chart(grafiken.forecast_errors(results), width="stretch")
st.caption(f"{period}: {modell.PERIODS[period]}. Charging hours = from the earliest arrival to the latest "
           "departure of the sample fleet, plus days on which a van does not drive. "
           "Source: 02_ml_model.ipynb, cell “Development vs. hold-out”.")
with st.expander("What the five models are"):
    st.table({"Model": list(modell.MODEL_TEXT), "What it does": list(modell.MODEL_TEXT.values())})


# --- 3. The live check: the stored forecasts against the real prices ----------------
# ttl=600: read the database again after 10 minutes (ml_model.py may have run)
@st.cache_data(ttl=600)
def load_history():
    """Cached, so the database is not read again on every click."""
    return get_forecast_history()


st.subheader("Live check")
st.markdown("Every day, the app runs `ml_model.py` and stores a new forecast. Once the exchange has published the real "
            "prices of those days, the app compares the two.")
forecasts, actual = load_history()
checked = modell.check_forecasts(forecasts, actual)

if not database_ready():
    st.info("No real prices in electricity_prices.db yet. Run `python BuildDB.py` once. "
            "After that, the app makes a new forecast by itself every day.", icon=":material/info:")
elif forecasts.empty:
    st.info("No forecasts stored yet. The app makes one by itself every day once the new prices are in "
            "(this needs the packages in requirements.txt: `pip install -r requirements.txt`). Two days later "
            "the first forecast can be "
            "checked here.", icon=":material/info:")
elif checked.empty:
    first = forecasts["ts"].min()
    st.info(f"{forecasts['created_at'].nunique()} forecast(s) stored. The first one is for "
            f"{first:%A %d %B}; its real prices are published the day before at about 13:00.",
            icon=":material/info:")
else:
    hours_choice = st.segmented_control("Hours", ["Charging hours", "All hours"], default="Charging hours",
                                        required=True, label_visibility="collapsed")
    fleet = complete_rows(st.session_state.fleet.dropna(subset=["name"]))
    if hours_choice == "Charging hours":
        checked = checked[modell.charging_hours(checked, fleet)]
    table = modell.summary(checked)

    columns = st.columns(len(table))
    for column, (horizon, row) in zip(columns, table.iterrows()):
        # Our error minus the error of the better rule: below 0 means we were closer
        difference = row["model"] - min(row["copy_rule"], row["last_week"])
        # delta_color="inverse": a smaller error is good, so a minus is shown in green
        column.metric(f"{HORIZON_NAMES[horizon]} ({horizon})", f"{row['model']:.2f} Rp./kWh",
                      delta=f"{difference:+.2f} Rp./kWh vs {row['best_rule']}",
                      delta_color="inverse",
                      help=f"Checked on {row['days']} days ({row['hours']} hours). "
                           f"Copy of D+1: {row['copy_rule']:.2f}, last week: {row['last_week']:.2f} Rp./kWh. "
                           f"Our forecast was closer on {row['days_better']:.0%} of the days.")

    # The real price and our forecast, hour by hour, for the last two weeks
    horizon = st.segmented_control("Forecast for", list(table.index), default=table.index[0], required=True,
                                   format_func=lambda h: f"{HORIZON_NAMES[h]} ({h})")
    shown = checked[checked["horizon"] == horizon]
    shown = shown[shown["ts"] > shown["ts"].max() - pd.Timedelta(days=14)]
    st.altair_chart(grafiken.actual_vs_predicted(shown), width="stretch")
    st.caption("Exchange price without your tariff, in Rp./kWh. A few days are not enough for a fair "
               "comparison: the notebook test above covers 1½ years.")

# --- 4. Where the forecast is used --------------------------------------------------
st.subheader("Where the app uses it")
until = ml_forecast_until()
if until is not None:
    st.markdown(f"The newest forecast reaches until **{until:%a %d %b %H:00}**. The Plan page uses it for "
                "the hours after the published prices and marks them with ≈.")
else:
    st.markdown("No forecast is stored yet, so the Plan page uses the price of the same hour one week "
                "earlier for the hours after the published prices (marked with ≈).")

# --- 5. The method in plain words, folded away ----------------------------------------
with st.expander("How the model works"):
    st.markdown(
        """
- **Question:** at about 13:00 the exchange publishes tomorrow's prices. What will the prices be on the
  two days after that (D+2 and D+3), hour by hour?
- **Data:** hourly prices for Switzerland and Germany (Energy-Charts) and weather *forecasts* from
  Open-Meteo: wind at three places in northern Germany (Hamburg, Husum, Emden), where the big wind farms
  are, sun in Germany and Switzerland, and the temperature. All in the table ml_data.
- **What it predicts:** not the price itself, but how much each hour differs from the average of the
  known day (tomorrow). The prices are scaled first (asinh / MAD), so that spikes and negative prices
  do not dominate. That is why the model keeps working when the price level changes.
- **Features:** hour, kind of day (workday, Saturday, Sunday or holiday) of the target day and of the
  known day, month, the known day's price in the same hour, the price one week earlier, wind and
  sun as a share of capacity and heating degrees (each for the hour, the day, and the change from the
  known day), the price gap to Germany and the trend from today to tomorrow. More wind or sun may only
  lower the forecast (monotone constraint).
- **No data leakage:** the model only uses what is known at 13:00 on the day of the forecast. Training
  uses the weather as it was *forecast* 2 or 3 days ahead, not as it was measured.
- **Model:** one LightGBM per day (31 leaves, depth 6; tuned in the notebook), trained on the
  latest 365 days. `ml_model.py` trains it again every day and stores the new forecast.
- **Test:** walk-forward, month by month: the model only knows the days before the month it predicts.
  Compared with two simple rules, an average profile and an Elastic Net, by the average error in the
  charging hours. The last six months (hold-out) were used only once, at the very end.
- **Limits:** extremes are squashed (negative prices come out too high, the most expensive hours too
  low). Since summer 2026 prices are higher and jumpier, so the lead over the simple rules has shrunk.
"""
    )
