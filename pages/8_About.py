"""
Page 8 · About - what the app does, how, and with which data (Cosmo).

AI notice: Code created with Claude (Anthropic). Reviewed and edited by the team. The texts are original, but some sentences are inspired by the README.md of the GitHub repository.
The texts sum up README.md, so the problem, the data and the method can also
be shown in the app and in the video (grading criteria 1, 2 and 5).
"""

import streamlit as st

st.title("About VOLT") # a big title of the page 
st.markdown("### Charge your electric vans when power is cheap.")
# The problem and the solution in a few sentences (grading criterion 1)
st.markdown("Delivery companies plug in their electric vans when they come back in the evening. "
            "That is exactly when electricity costs the most. VOLT plans each van's charging "
            "into the cheapest hours of the night, and still makes sure that every van has enough "
            "battery for its next route.")

st.subheader("How it works")
# Four steps side by side, one bordered box each: (icon and title, text)
STEPS = [
    (":material/show_chart: **1 · Prices**",
     "Swiss day-ahead prices for every hour. The exchange publishes the next day at about 13:00."),
    (":material/insights: **2 · Forecast**",
     "Our own machine-learning model (LightGBM) predicts the prices of the two days after that."),
    (":material/battery_charging_full: **3 · Plan**",
     "A linear program plans every van as far as the prices and the forecast reach (up to 3 days): the cheapest hours, and before "
     "every departure its next tour plus a reserve in the battery."),
    (":material/ev_station: **4 · Depot**",
     "Simulated chargers show what each van is doing and send a notification when it changes."),
]
for column, (title, text) in zip(st.columns(4), STEPS):
    with column.container(border=True, height="stretch"):
        st.markdown(title)
        st.caption(text)

st.subheader("Where the data comes from")
st.markdown( # markdown table 
    """
| Data | Source |
|---|---|
| Day-ahead prices CH and DE | [Energy-Charts API](https://api.energy-charts.info), Fraunhofer ISE, CC BY 4.0 |
| Price forecast for day 2 and day 3 | Our LightGBM model (`ml_model.py`), table `predictions` |
| Weather (measured and forecast) | [Open-Meteo](https://open-meteo.com) APIs, CC BY 4.0 |
| Public holidays | Python package `holidays` |
| Fleet, tariffs, settings and plans | SQLite database `electricity_prices.db`, built by `BuildDB.py` |
"""
)

st.subheader("What we simplify")
st.markdown( # the simplficiation as a bullet list 
    """
- Chargers: the plan never needs more chargers at once than the depot has. Vans only change chargers during working hours (07:30–17:00), when two vans may also take turns on one charger within an hour; at night every van keeps its charger until it leaves. The comparison “charging on arrival” and the Savings page still give every van its own charger.
- Day stop (optional, Fleet page): a vehicle can come back during the day and leave again. The day's km are split by driving time before and after the stop, and it can charge in the full hours in between. “Vans leave with” counts for that departure too. The Savings page only replays the nights.
- The tariffs start as example values. Enter the real surcharges of your utility on the Company page (see ElCom).
- One fixed exchange rate: 0.94 CHF per euro.
- Charging losses are a fixed 10 %: 90 % of the energy from the grid reaches the battery.
- Only tonight's part of the plan is carried out. The next day the app plans again with new prices.
"""
)

st.subheader("Who made it")
st.markdown("A group project in Fundamentals and Methods of Computer Science at the "
            "University of St. Gallen (HSG), fall 2026. The group: Pauline Lily Schneider, Michael Brauss, Bianca Burri, Enya Guntli and Cosmo Leander Flury.")
