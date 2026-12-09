# Smart Charging for Electric Fleets

A Streamlit app that plans **when** a company's electric vehicles should charge so that charging is as cheap as possible, while every vehicle still has enough battery for its next trip.

## The problem

Companies with electric vans (e.g. parcel services) usually charge their vehicles overnight in the depot. Electricity prices on the Swiss day-ahead market change every hour and can differ by a factor of ten within a single day. Some nights are cheap, others are not.

The exchange only publishes prices **up to tomorrow** (around 13:00). To plan charging over a weekend or for vehicles that stand in the depot for several days, the app also needs prices for the **day after tomorrow** and the **day after that**. Our own machine-learning model predicts these two days.

**Terms used throughout the project:**

| Term | Meaning |
|---|---|
| Day 0 | today |
| Day 1 | tomorrow, prices known from approx. 13:00 |
| Day 2, Day 3 | predicted by the ML model |

---

## Installation and start

Requirements: **Python 3.11 or newer** (Streamlit 1.67 does not install on older versions).

```bash
pip install -r requirements.txt

python -m streamlit run app.py         # starts the app
```
`BuildDB.py` and `ml_model.py` do **not** need to be run. The repository includes a prebuilt `electricity_prices.db`, and the app updates it by itself while running: it downloads the new prices (`BuildDB.update_if_needed()`) and then runs the forecast once a day (`modell.update_forecast()`, can take a minute). The page appears at once and is drawn again when the new data is in. Tomorrow's prices are published around 13:00, so the full forecast is available only after that. If the forecast stops because an input is missing (e.g. the German prices or the weather forecast were not published yet at the 13:00 download), the app downloads all market data again and tries once more, every 30 minutes until it works.

**Optional: manual update.** To rebuild the database from scratch or refresh it without starting the app, run after approx. 13:00:

```bash
python BuildDB.py                     # first full build: a few minutes
python ml_model.py                    # predicts D+2 and D+3, writes them to the table "predictions"
```
All files must be in the same folder as `electricity_prices.db`. Run `BuildDB.py` and then `ml_model.py` daily after approx. 13:00. Before that, tomorrow's prices are not published yet. While the app is running it does both by itself: it downloads the new prices (`BuildDB.update_if_needed()`) and then runs the forecast once a day (`modell.update_forecast()`, can take a minute). If the forecast stops because an input is missing (e.g. the German prices or the weather forecast were not published yet at the 13:00 download), the app downloads all market data again and tries once more, every 30 minutes until it works (2 Dec 2026). Running them by hand still works.

---

## Part 1: Data preparation (`BuildDB.py`)

`BuildDB.py` downloads all market and weather data, prepares the features for the ML model and stores everything in one SQLite database, `electricity_prices.db`. It also creates the tables the app works with.

### How the database works

**What it is based on.** The database is [SQLite](https://www.sqlite.org): one file, no database server, built into Python (`sqlite3`). `BuildDB.py` fills it with `pandas` (`DataFrame.to_sql()`), and the app and `ml_model.py` read it with SQL queries (`pd.read_sql()`). The data comes from two free public APIs: day-ahead prices from Energy-Charts (Fraunhofer ISE) and weather from Open-Meteo (see the table below).

**How it is built.** `build_database()` runs five steps:

1. **Prices** (`load_prices()`): Swiss and German day-ahead prices, in blocks of 90 days with a pause between requests (the API allows only a few per minute). 15-minute prices are averaged to hours and converted from €/MWh to Rp./kWh (÷ 10 × 0.94). Example: 100 €/MWh = 9.4 Rp./kWh.
2. **Measured weather** (`load_weather()`): one request for all 15 locations, then averaged per group.
3. **Past weather forecasts** (`load_weather_forecasts()`): the weather as it was forecast 1, 2 and 3 days before each hour.
4. **ML table** (`build_ml_data()`): one row per hour from 2024 until 3 days ahead. Prices, weather and forecasts are joined on the hour, then the calendar (hour, weekday, holidays) and the earlier prices (24, 48 and 168 hours before) are added. Hours in the future have no price yet: these are the hours the model predicts.
5. **Write** all market tables (replaced each time) and create the app tables if they are missing.

**Updating only what is missing.** A daily run does not download two years again. Each step first reads what is already stored and asks the API only from 14 days before the last stored day (the exchange sometimes corrects recent values). Old and new rows are joined; where they overlap, the new value wins.

**How the app keeps it up to date.** On every page load the app asks `BuildDB.is_up_to_date()` (one SQL query: do the Swiss prices reach the end of today, or the end of tomorrow after 13:00?). If not, `update_if_needed()` runs `build_database()` in a background thread. A lock makes sure only one update runs at a time, it tries at most every 30 minutes, and it never raises an error: without internet the app keeps the old data.

**How the app tables are linked.** Every van has a type (`vehicles.type_id` → `vehicle_types`) and one row of km per weekday (`schedule`, deleted together with the van). Charging plans and forecasts keep the time they were made (`created_at`) in their key, so old ones are kept and can be compared later. The app reads and writes these tables only through `daten.py`, with `?` placeholders in every SQL statement (no SQL injection). All times are stored in UTC.

### Data sources

| Data | Source | License |
|---|---|---|
| Day-ahead prices Switzerland (`CH`) and Germany/Luxembourg (`DE-LU`) | [Energy-Charts API](https://api.energy-charts.info), Fraunhofer ISE | CC BY 4.0 |
| Measured weather (archive) | [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api) | CC BY 4.0 |
| Current weather forecast | [Open-Meteo Forecast API](https://open-meteo.com/en/docs) | CC BY 4.0 |
| Weather as it was forecast in the past | [Open-Meteo Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api) | CC BY 4.0 |
| Public holidays CH (canton of Zurich) and DE (nationwide) | Python package [`holidays`](https://pypi.org/project/holidays/) | MIT |

Prices are converted from €/MWh to **Rp./kWh**, the unit on every Swiss electricity bill, with a fixed exchange rate of 0.94 CHF/EUR. Since October 2025 the exchange publishes 15-minute prices; we average them to hourly values.

### Weather locations

| Group | Locations | Use |
|---|---|---|
| Switzerland | Zurich, Bern, Geneva, Basel, Lugano | temperature, wind at 100 m, solar radiation, **averaged** |
| Northern Germany | Hamburg, Husum (North Sea coast), Emden (East Frisia) | wind at 100 m only, **one column per location** |
| German solar regions | Bavaria, Baden-Württemberg, North Rhine-Westphalia, Saxony | solar radiation only, **averaged** (`solar_de`) |
| German cities | Frankfurt, Berlin, Munich | temperature only, **averaged** (`temperature_de`) |

Germany has by far the most solar capacity in the coupled market; sunny days there push midday prices down, often below zero. German heating demand moves prices as well. The German averages are only filled when all locations of the group are present.

The large German wind farms are in the north. Strong wind there lowers prices across central Europe, including Switzerland. The three locations are kept separate so that the model can decide which region matters most. Wind is taken at 100 m (hub height of wind turbines) and always in m/s.

### Tables in `electricity_prices.db`

**Market data:** updated on every run. Stored values are reused and only the last 14 days are reloaded.

| Table | Content |
|---|---|
| `prices_ch` | Swiss day-ahead price per hour |
| `prices_de` | German day-ahead price per hour |
| `weather` | measured weather (forecast for hours not yet in the archive) |
| `weather_forecasts` | weather as it was forecast 1, 2 and 3 days in advance |
| `ml_data` | everything the ML model needs, one row per hour |

**App tables:** filled with sample data on the first run only, never overwritten afterwards.

| Table | Content |
|---|---|
| `vehicles`, `vehicle_types`, `schedule` | fleet, vehicle models, km per weekday |
| `tariffs`, `settings` | surcharges of the local utility, user settings |
| `predictions` | ML predictions with creation time (written by the ML script) |
| `charging_plan` | saved charging plans |

All times are stored in **UTC** as text (`YYYY-MM-DD HH:MM`). Calendar features use Swiss local time.

### Columns in `ml_data`

| Column(s) | Meaning |
|---|---|
| `time_utc`, `time_local` | hour (not features) |
| `price_rp_kwh` | **label**: Swiss price of this hour, empty for hours still to be predicted |
| `hour`, `weekday`, `weekend`, `month` | calendar |
| `holiday_ch`, `holiday_de` | 1 = public holiday (CH: canton of Zurich; DE: nationwide) |
| `price_lag_24h`, `price_lag_48h`, `price_lag_168h` | Swiss price 1, 2 and 7 days earlier |
| `price_de_lag_24h`, `price_de_lag_48h`, `price_de_lag_168h` | German price 1, 2 and 7 days earlier |
| `temperature`, `wind_100m`, `solar`, `wind_de_hamburg`, `wind_de_husum`, `wind_de_emden`, `solar_de`, `temperature_de` | **measured** weather (for comparison only) |
| same columns with suffix `_fc_d1` / `_fc_d2` / `_fc_d3` | weather as it was **forecast** 1 / 2 / 3 days in advance. `_fc_d1` serves the known day (day 1), so the model can compare the target day with it. |
| `is_forecast` | 1 = weather of this hour is only a forecast (not a feature) |

### Avoiding data leakage

The model may only use information that is known at **13:00 on day 0**:

- **No same-hour prices.** The Swiss or German price of the target hour is never stored as a feature, only shifted prices.
- **Two models.** The model for day 2 uses `*_lag_24h` (= tomorrow's known price). The model for day 3 must use `*_lag_48h` instead, because for day 3 the 24 h lag would be day 2, which is still unknown.
- **Forecast instead of measured weather.** At decision time only a weather *forecast* exists for days 2 and 3. Training on measured weather would make the model look better in the test than it really is. The `_fc_d2` / `_fc_d3` columns therefore contain historical forecasts from the Previous Runs API. For future hours they are filled with the current forecast.

### Design decisions

| Decision | Choice | Reason |
|---|---|---|
| Weather model | `ecmwf_ifs025` (fixed, not "best match") | A fixed model keeps the source consistent over time. |
| Forecast lead time | `_fc_d1` / `_fc_d2` / `_fc_d3` = forecast from 1 / 2 / 3 days before the target hour | "2 days before" means 48 h before the target hour. For day 2 at 18:00 this is day 0 at 18:00, a few hours **after** the decision at 13:00. For weather forecasts the difference is small. The strict variant (3 and 4 days) can be set in `FORECAST_DAYS_AHEAD`. |
| Start of data | 1 January 2024 | One full year for training plus test months, so the model sees every season. |
| Storage | SQLite, prices in Rp./kWh | Shared by app, ML script and BuildDB without extra tools. |

### Automatic update

The app calls `BuildDB.update_if_needed()` when it opens. If prices are missing (before 13:00: until end of today; after 13:00: until end of tomorrow), the database is updated in the background. Without internet, or if prices are not published yet, the app keeps running with the last known data and tries again after 30 minutes at the earliest. Requests that hit the API limit (HTTP 429) are retried automatically.

### Known limitations

- **Forecast data starts late.** In the Previous Runs API, `ecmwf_ifs025` provides temperature from 5 Feb 2024, but wind at 100 m and solar radiation only from **9 Mar 2024** (checked on 24 Nov 2026). Before that, the `_fc` columns are empty and these rows are dropped from training.
- **Daylight saving time.** Days with a time change have 23 or 25 hours; we do not force a 24-hour grid. This affects 2 days per year.
- **Radiation timestamp.** Open-Meteo reports solar radiation as the average of the *preceding* hour, so there may be an offset of one hour.
- **Fixed exchange rate.** EUR→CHF is fixed at 0.94.
- **Very first hour.** The weather of 1 Jan 2024, 00:00 (local time) is missing because the archive starts later.

### Deliberately not implemented

| Item | Reason |
|---|---|
| EEX futures | Not available. The ML script compares against simple baselines instead. |
| More wind locations (6 instead of 3) | The three northern German wind locations cover the most important effect. |
| Parquet files, raw data copies | Would break app, ML script and checks; SQLite is enough. |
| Prices in €/MWh | App and model work with Rp./kWh. |
| Gap log, number of quarter-hours per hour | Little benefit given very few gaps. |
| Prices from 2023 | Weather forecasts only start in 2024 anyway. |
| `price_lag_72h` (use before 13:00) | The app is used after 13:00. |

---

## Part 2: Machine-learning model

The full plan (grid, features, models, walk-forward evaluation, charging LP, policy backtest) is in [`ML_CONCEPT.md`](ML_CONCEPT.md).

| File | Content |
|---|---|
| `01_data_analysis.ipynb` | preliminary data analysis: data quality, price drivers, where the savings are |
| `02_ml_model.ipynb` | features, five models, walk-forward evaluation, error analysis, hold-out |
| `ml_model.py` | daily run: trains the final LightGBM on the latest 365 days and appends D+2 / D+3 predictions to `predictions` |
| `modell.py` | part of the app: starts `ml_model.py` once a day by itself and checks the stored forecasts against the real prices (Forecast page) |

**Nothing to run by hand:** the app starts `ml_model.py` by itself once a day after the new prices are in (via `modell.py`). `modell.py` is not a script; the app imports it.

**Approach:** the model predicts all 24 hourly prices of D+2 and D+3 as the change vs. the last known day (D+1), from weather forecasts (wind and solar proxies, heating degrees), recent price shapes and the calendar. Prices are scaled robustly (asinh/MAD); all fitted parts are refitted monthly on the previous 365 days (walk-forward), so no test data leaks into training.

### How the model works

**What it is based on.** The model is [LightGBM](https://lightgbm.readthedocs.io), a gradient-boosting model: many small decision trees, each one correcting the errors of the trees before it. `02_ml_model.ipynb` compared it with two simple rules ("copy of D+1", "last week"), an average daily profile and a linear model (Elastic Net, scikit-learn); LightGBM had the smallest error. It learns from `ml_data` in `electricity_prices.db`.

**Three words used throughout:** issue date **D** = the day the forecast is made (about 13:00); anchor **D+1** = tomorrow, the last day whose prices are known; target **D+h** = the day to predict (h = 2 or 3).

**What `ml_model.py` does every day:**

1. **Grid.** Prices and weather become one row per day and one column per hour (local time). On the 25-hour day the two 02:00 values are averaged; on the 23-hour day the missing 02:00 is filled from its neighbours.
2. **Weather features.** Wind speed becomes a rough share of turbine capacity (speed³ ÷ 12³, 0 below 3 m/s and above 25 m/s), radiation a share of solar capacity (÷ 1000 W/m²), temperature heating degrees (how far it is below 15 °C). Each comes as the value of the hour, the daily average and the change from D+1.
3. **Price scaling.** Prices are scaled with asinh((price − median) ÷ (1.4826 × MAD)). Median and MAD are hardly moved by a few extreme hours, and asinh also works for negative prices, so spikes do not dominate the training.
4. **Target.** The model does not predict the price itself, but how far each hour is from the average of D+1. Tomorrow's level is already known; only the change has to be learned. The price features are relative to that average too: the same hour on D+1, the same hour a week before, the German price gap, and whether the level rose from D to D+1.
5. **Training.** One model per horizon, on the 365 days before D. Monotone constraints: more wind or sun may only lower the predicted price, more heating demand may only raise it. Early stopping on the last 60 days decides the number of trees; then the model is trained again on all days.
6. **No leakage.** Only rows whose target day is at most D+1 are used for training: those prices were known at 13:00 on day D. If an input for today is missing (e.g. the weather forecast), the script stops with "Features missing" instead of guessing.
7. **Store.** The prediction is turned back into Rp./kWh and appended to the table `predictions` with the time it was made. Old forecasts are never overwritten, so the Forecast page can compare them with the real prices later.

**How the app uses it.** `daten.get_prices()` takes real prices where they exist and the newest forecast after that; the Plan page marks forecast hours with ≈. The app starts `ml_model.py` by itself once a day when new prices are in (`modell.update_forecast()`); until a forecast exists, the price of the same hour one week earlier stands in.

**Results** (MAE in Rp./kWh in the fleet's charging hours; improvement over the better simple rule, "copy of D+1" or "last week"):

| | Development (Mar 2025 – May 2026) | Hold-out (May – Nov 2026, run once) |
|---|---|---|
| D+2, LightGBM | 0.87 (+26 %) | 1.48 (+9 %) |
| D+3, LightGBM | 1.05 (+30 %) | 1.79 (+22 %) |

The hold-out includes a doubling of the price level. Relative to the price level the error stays at about 9 % (D+2) and 11 % (D+3); the lead over copying the known day shrinks because that period was driven more by a persistent price level than by weather. Known weak spots: sunny spring Sundays and holidays with negative prices, and sudden level jumps. Details and possible improvements: `02_ml_model.ipynb`.

## Part 3: App

The app is a Streamlit multipage app: `app.py` sets up the page, the menu and the sidebar, and each page is one file in `pages/`. Start it with `python -m streamlit run app.py` (the repository includes a prebuilt `electricity_prices.db`). Without the database the app still runs, with made-up prices, and says so in the sidebar. The fleet starts empty: Home, Tonight, Charging plan and Live depot ask for the vehicles and offer **Load the sample fleet** (BuildDB.py's 4 sample vehicles, `daten.load_sample_fleet()`), so a new user does not mistake the sample for their own fleet. The app takes BuildDB.py's sample vans out only once, and only while they are unchanged (`daten._start_empty()`).

### Pages

The app opens on **Home**, the landing page at the top of the menu. Below it the menu has three groups, every page one click away: **Operations** (Tonight, Charging plan, Live depot, Fleet), **Insights** (Prices, Forecast, Savings) and **Settings** (Company, which shows the company's name once it is saved, the "Tariff" dropdown, the switch "Dark mode" and the dropdown "Data and sources": how far the real prices go, whether the ML forecast is up to date, the data licences). "About" stands alone at the bottom left. Streamlit has no Python command for the theme, so the switch saves "Light" or "Dark" in the browser the same way Streamlit's own ⋮ menu does, and loads the page again (`design.dark_mode_switch()`). Every page starts the same way: title, status badges on the right (e.g. how far the real prices reach), one short sentence, then key figure cards and the details in white cards. The look is in `design.py` and `.streamlit/config.toml`.

| Page | What it shows | Grading point |
|---|---|---|
| **Home** | The landing page: only what matters tonight. One sentence (when the fleet charges tonight, what it costs and how much less than charging on arrival), whether every vehicle is ready, the button "Start tonight", the saving until the end of the plan, the cheapest hour, and only the things that need attention (a vehicle that cannot be ready, too few chargers, made-up prices). Below it the price curve: tonight, or the next days, where a blue band shows which hours come from the ML forecast of `ml_model.py` and the green bands show when the plan charges. | 1, 3, 5 |
| **Tonight** | "Tonight's charging plan": four key figures (charging cost tonight, saved compared with charging on arrival, energy scheduled, fleet readiness), the charging schedule (tonight's price hour by hour, green where the fleet charges, above a timeline of every vehicle: plugged in, charging, leaving), and one card per vehicle with its battery on arrival (it can be changed right there and is saved), a battery bar, when it charges, a small strip of the night hour by hour and how full it leaves. More than 6 vehicles: a list instead of cards. Folded away: the cheapest hour, the first departure, winter mode. Buttons "Start tonight" (Live depot page), "Charging plan" and "Prices". | 1, 3, 4 |
| **Prices** | Four key figures (the cheapest hour tonight, the price when all vans are back, what waiting saves per kWh, the average tonight), tonight hour by hour in traffic-light colours (one row that scrolls sideways on a phone, like a weather app), and the next night as one chart across midnight (published prices solid, hours the exchange publishes only at about 13:00 light and hatched with ≈ = ML forecast, the hours the plan charges in green, all vans in the depot shaded blue). | 1, 3 |
| **Fleet** | The vehicles as an editable table (arrival, departure, charge on arrival, reserve, km per weekday) with input checks: a read-only Overview (battery, range, next route, week chart) and two views to edit (vehicles with their optional day stop / weekly routes). A day stop (columns "Stop from" / "Stop until") is optional: the vehicle comes back to the depot during the day (e.g. 12:00–13:00) and leaves again. Sort by clicking a column name; download the fleet as a CSV file or load vans from one (e.g. from Excel). The buttons "Add a van" and "Delete a van" (on a Mac the delete key does not delete rows in the table), and "Load the sample fleet" while there are no vehicles. The company can add its own vehicle types (battery, consumption, charging power). Saved to the tables `vehicles`, `schedule` and `vehicle_types`. | 2, 4 |
| **Plan** | The charging plan of each vehicle from tonight until the prices end (`ui_helpers.plan_end()`: the end of day 3 after about 13:00, the end of day 2 before), from the linear program in `ladeplanung.py`. At the top the settings in one card, then four key figures (saved until the end of the plan, cost with the plan, energy planned, fleet readiness), a table "Night by night" (energy, cost, vehicles charging and average price of each night) and one row per vehicle with its charging night by night, how full it leaves and its saving. Setting "Vans leave with", a switch "Winter mode" (on cold days each tour needs more energy, from the temperature forecast in the table `weather`: +1.5 % per degree below 15 °C, at most +50 %), a switch "Our plan / Charging on arrival" for the chart, the charge level of one vehicle over the whole plan, CSV download. "Start tonight" saves the plan in `charging_plan` and opens the Depot page with it. | 3, 4, 5 |
| **Live depot** | The simulated depot: a clock that runs by itself ("Play the night") or hour by hour, one tile per van (on the road, waiting, charging, paused, ready), the live power and notifications. | 4 |
| **Savings** | The last 4 weeks, 3 months or 12 months replayed night by night with the real prices and the same linear program: four key figures (total saved, cost with the plan, energy charged, saving per van and year), the saving growing night by night, a heatmap of the average price by weekday and hour (green = cheap, red = expensive), and the saving for a bigger depot. | 1, 2, 3 |
| **Forecast** | How good the price forecast is: the notebook test (1.5 years) and a live check of the stored forecasts against the real prices (`modell.py`). | 5 |
| **Company** | The company profile, the number of chargers (saved in `settings`) and the electricity tariffs of the company as an editable table (surcharge, peak surcharge and peak hours, saved in `tariffs`). The tariff box in the sidebar chooses one of them. | 4 |
| **About** | The problem, how the app works, the data sources and what we simplify. | 1 |

### Files

| File | Content |
|---|---|
| `app.py` | Page setup, logo, menu, sidebar (company, tariff, data source). Calls `BuildDB.update_if_needed()` and the daily ML forecast in a background thread, so the page appears at once and is drawn again when the new prices are in. Without any prices (e.g. on Streamlit Cloud) the sidebar offers a button "Download real prices". |
| `ui_helpers.py` | Helpers shared by the pages: session state, tariff text, price colours, depot hours, charging on arrival, `fleet_plan()` / `start_night()`, so the Home, Tonight, Plan and Depot pages show the same plan, `tonight_overview()` (tonight's numbers for Home and Tonight), `charger_note()` (the note about the chargers on these pages), and `data_badges()` (how far the real prices and the forecast reach, top right of the pages). |
| `design.py` | The design system: the colours, the little CSS a Streamlit theme cannot do (white cards, a narrower sidebar, the menu headings), and the building blocks every page uses: `page_header()`, `section()`, `kpi()` / `kpi_row()` (key figure cards), `card()` and `badge()`. |
| `checks.py` | Input checks for the fleet table, the vehicle types and the tariffs. |
| `ladeplanung.py` | The charging plan: one linear program per vehicle (`scipy.optimize.linprog`) until the prices end (at most the end of day 3), one joint linear program when the vehicles have to share too few chargers, the comparison "charging on arrival", and the depot hours and tours of each vehicle. |
| `depot.py` | The simulated depot: status, charge level, notifications and power of each van at a given time. With fewer chargers than vans, `share_chargers()` lets the vans take turns within each hour, but only between 07:30 and 17:00. |
| `daten.py` | All database access of the app: prices with the tariff (real prices, then the ML forecast from `predictions`), fleet, settings, saved plans. |
| `grafiken.py` | The Altair charts of the Home, Tonight, Plan, Depot, Savings and Forecast pages, in the colours of `design.py`. |
| `modell.py` | Prediction quality for the Forecast page: the results of `02_ml_model.ipynb` and the live check of the table `predictions` against the real prices, compared with the rules "copy of D+1" and "last week". |
| `.streamlit/config.toml` | The theme of the app in light and dark mode: colours, the font Inter, sizes of headings and key figures, corners. |
| `tests/` | `pytest` tests for the checks, the depot, the database, the charging plan, the forecast check and every page. |

### How the pages work together

1. The tariff (sidebar), the fleet (Fleet page), "Vans leave with" (Plan page) and the company profile are kept in `st.session_state` while the app is open, and in `electricity_prices.db` for the next time.
2. The Plan page asks `daten.get_prices()` for every hour from tonight until the end of day 3: real exchange prices for day 0 and day 1, the newest forecast of `ml_model.py` (table `predictions`) for day 2 and day 3. Before about 13:00 only day 0 is published and the newest forecast covers day 1 and day 2, so the plan ends after day 2 (`ui_helpers.plan_end()`): it never plans with prices that nobody knows yet. Without any forecast, the plan covers tonight and tomorrow, the same hour one week earlier stands in for missing hours, and the page says so. `ladeplanung.plan_fleet()` then plans every vehicle. The page never computes a plan itself.
3. "Start tonight" (Tonight, Plan or Depot page) hands tonight's part of the plans to the Depot page (`ui_helpers.start_night()`), which only asks `depot.py` what each van is doing at the simulated time.
4. The Savings page uses the same linear program on the real prices of the past, so it shows what the plan would have saved.

### The charging plan (linear program)

For every vehicle and every hour, `plan_vehicle()` decides how many kWh to take from the grid:

- **Minimise** the sum over all hours of price × kWh (exchange price plus the tariff, peak surcharge included).
- **Before every departure** the next tour (km of that weekday × consumption) plus the reserve must be in the battery, or more if "Vans leave with" asks for it.
- **Never more than 100 %**, also at the end of the plan (this matters when prices are negative).
- **Only in the depot**, at most with the charger's power. A day with 0 km (Sunday in the sample fleet) counts as a whole day in the depot, so Saturday evening to Monday morning is one long window.
- **Day stop** (optional, columns `stop_from` / `stop_until` in the table `vehicles`, added by `daten.py` if missing): the day becomes two tours, and the day's km are split by driving time before and after the stop. The vehicle can charge during the stop (only full hours count), and the battery check on the Fleet page then only needs the longer of the two tours to fit.
- 90 % of the grid energy reaches the battery (charging losses, as in `ML_CONCEPT.md`).

The plan runs until the end of day 3 (before about 13:00 until the end of day 2, where the forecast ends), but only tonight's part is carried out; the next day after 13:00 the app plans again with new prices. The comparison "charging on arrival" charges at full power from the moment a vehicle arrives until its next tour fits. Both charge the same energy, so the difference in cost is the saving the page shows.

**Shared chargers.** First every vehicle is planned on its own (`ML_CONCEPT.md`, step 6). If these plans together would need more chargers at the same time than the company has (Company page), `plan_together()` plans all vehicles in one linear program with one more rule per hour: the sum over the vehicles of kWh ÷ charging power must not be more than the number of chargers. kWh ÷ power is the share of the hour a vehicle is plugged into a charger, so two vans can use one charger one after the other within the same hour. That rule only holds during working hours (07:30 to 17:00, `SWAP_FROM` / `SWAP_UNTIL`), because somebody has to move the plug. At night nobody does: for every vehicle and night a yes/no variable says whether it keeps a charger for the whole night or charges nothing that night, and in every night hour at most as many vehicles as there are chargers have a yes. Because of these yes/no variables it is a mixed integer program, which `linprog` solves with its option `integrality`. If even that is not possible, the page warns and shows the plans of the single vehicles. The plan only says how many kWh each vehicle gets in an hour; the Depot page then puts the minutes in order (`depot.share_chargers()`), so it never shows more vehicles charging than there are chargers. The comparison "charging on arrival" and the Savings page still assume one charger per vehicle.

### Tests

`pytest` runs all tests in an empty temporary folder, with the sample fleet (`daten.START_EMPTY` is switched off in `tests/conftest.py`, except in the tests of the empty start) and made-up prices, so the real `electricity_prices.db` is never changed. Every test runs at the same date and time (Wednesday evening, `TEST_TIME` in `tests/conftest.py`, with the package `time-machine`), so the results do not depend on the day the tests run.

## Team contributions

*Contribution matrix, see video.*

## Use of generative AI

**Tool.** Claude (Anthropic), used through claude.ai. The video's voice-over is our own.

| Part | Files | Done by the team | Generated with Claude |
|---|---|---|---|
| Idea and planning | not in the repo | chose the idea (Swiss electricity prices, then charging for e-van fleets), set the requirements, split the roles and took the decisions | suggested project ideas; drafted a project plan, a pitch deck and a task handbook |
| Data | `BuildDB.py` | concept and choice of data (team); reviewed, tested and adapted by Michael Brauss | code and comments |
| ML model | `01_data_analysis.ipynb`, `02_ml_model.ipynb`, `ml_model.py` | concept and model choice, running, checking and adapting: Pauline Lily Schneider | code and comments |
| App | `app.py`, `pages/`, `ui_helpers.py`, `daten.py`, `ladeplanung.py`, `checks.py`, `depot.py`, `modell.py`, `grafiken.py`, `design.py`, `.streamlit/config.toml` | requirements and feedback in many rounds (team); design brief and mockup (Cosmo, Pauline); every version tested in the running app and reviewed (Cosmo); own explanatory comments (Cosmo) | the code, the docstrings, most comments and the texts shown in the app |
| Tests | `tests/` | reviewed (Cosmo) | the 190 automated tests |
| README | `README.md` | Parts 1 and 2 by the data and ML members of the team; the whole file reviewed by the team | Part 3 (the app) and the sections "How the database works" and "How the model works" |

**How we checked the AI output.** We used every page in the running app after each change and gave feedback until it worked as we wanted; 190 automated tests (`pytest`) and a style check (`flake8`) run on the code; the forecast was compared with the walk-forward test in `02_ml_model.ipynb`.

**In the code.** Every file starts with an AI notice that says who had the idea or set the requirements, what Claude generated, and who tested and reviewed it.
