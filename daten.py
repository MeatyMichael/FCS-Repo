"""
daten.py - everything the pages read from or write to electricity_prices.db.

electricity_prices.db is the SQLite database that BuildDB.py builds: real
day-ahead prices for Switzerland and Germany (Energy-Charts API), weather and
weather forecasts (Open-Meteo API), the ML table and the app tables (tariffs,
vehicle types, vehicles, km per weekday, settings, predictions, charging plans).
Run `python BuildDB.py` once (a few minutes) to download the prices.
Without the prices the app still opens: the tariff tables are then created with
BuildDB.py's sample data, and the prices are made up (the sidebar says so).
A new database starts with an empty fleet; BuildDB.py's sample fleet comes back with
the button "Load the sample fleet" (load_sample_fleet()).

AI notice: Idea and requirements by the team; code and comments generated with Claude (Anthropic); tested in
the running app and reviewed by the team.

What the pages use:
    get_prices(tariff_id, start, end) -> DataFrame ts, eur_mwh, rp_kwh, is_forecast
    get_market_prices(start, end)    -> DataFrame ts, market_rp, is_forecast
    get_tariffs()                    -> DataFrame from the table tariffs
    save_tariffs(tariffs)            -> writes the edited tariffs back (Company page)
    get_vehicle_types()              -> DataFrame from the table vehicle_types
    save_vehicle_types(types)        -> writes the edited types back (Fleet page)
    get_fleet() / save_fleet(fleet, types) -> the vans with their km per weekday
    load_sample_fleet()              -> BuildDB.py's 4 sample vehicles (button "Load the sample fleet")
    save_battery(vehicle_id, percent) -> one van's battery when it arrives (Tonight page)
    get_setting(key, default) / save_setting(key, value)
    save_charging_plan(blocks_of_van)  -> writes the table charging_plan
    published_until(), data_source(), ml_forecast_until()
    get_forecast_history()           -> all stored ML forecasts and the real prices (Forecast page)
    get_temperatures(start, end)     -> °C per hour from the table weather (winter mode)
"""

import os
import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import BuildDB  # the database script: table definitions and sample data

TZ = ZoneInfo("Europe/Zurich")

# A new database starts with an empty fleet (see _start_empty()). The tests set it to False,
# because most of them use BuildDB.py's sample fleet.
START_EMPTY = True

# Same file name, time format and exchange rate as in BuildDB.py
DATABASE = BuildDB.DATABASE
TIME_FORMAT = BuildDB.TIME_FORMAT   # times are stored as UTC text, e.g. "2026-11-23 17:00"
EUR_CHF = BuildDB.EUR_TO_CHF

# One fleet column per weekday (km driven), in the order of the table
# schedule: weekday 0 = Monday ... 6 = Sunday
KM_COLUMNS = ["km_mon", "km_tue", "km_wed", "km_thu", "km_fri", "km_sat", "km_sun"]

# The day stop: a vehicle can come back to the depot during
# the day and leave again, e.g. 12:00-13:00. Both columns empty = no day stop.
STOP_COLUMNS = ["stop_from", "stop_until"]


# ---------------------------------------------------------------------------
# 1. Connection
# ---------------------------------------------------------------------------
def _connect():
    """Open electricity_prices.db and make sure the app tables exist.

    BuildDB.create_app_tables() creates the tables if they are missing
    and fills them with sample data only the very first time. It never
    overwrites what the user has entered.
    """
    connection = sqlite3.connect(DATABASE)
    BuildDB.create_app_tables(connection)
    _add_stop_columns(connection)
    _start_empty(connection)
    connection.commit()
    return connection


def _start_empty(connection):
    """Take BuildDB.py's sample vans out of a new database, once.

    BuildDB.py fills in its sample fleet the first time. A new user should not see it as if it were
    their own fleet, so the app starts without vans and the pages offer "Load the sample fleet".
    It happens only once (setting "fleet_started"), and only if the vans are still exactly BuildDB.py's
    sample vans, so vans somebody entered are never deleted.
    """
    if not START_EMPTY or connection.execute("SELECT 1 FROM settings WHERE name = 'fleet_started'").fetchone():
        return
    # Delete the vans only if they are still exactly the sample vans (nobody has changed them yet)
    names = sorted(row[0] for row in connection.execute("SELECT name FROM vehicles"))
    if names == sorted(van[0] for van in BuildDB.SAMPLE_FLEET):
        connection.execute("DELETE FROM schedule")
        connection.execute("DELETE FROM vehicles")
    # Remember that this was done, so it never happens again for this database
    connection.execute("INSERT OR REPLACE INTO settings VALUES ('fleet_started', '1')")


def _add_stop_columns(connection):
    """Add the two day stop columns to the table vehicles if they are missing.

    BuildDB.py creates the table without them, and older databases do not have them
    either. ALTER TABLE adds an empty column; NULL means "no day stop".
    """
    have = [row[1] for row in connection.execute("PRAGMA table_info(vehicles)")]   # row[1] = column name
    for column in STOP_COLUMNS:
        if column not in have:
            connection.execute(f"ALTER TABLE vehicles ADD COLUMN {column} TEXT")


def get_setting(key, default):
    """Read one value from the table settings (always text)."""
    connection = _connect()
    row = connection.execute("SELECT value FROM settings WHERE name = ?", (key,)).fetchone()
    connection.close()
    return default if row is None else row[0]


def save_setting(key, value):
    """Store one value in the table settings."""
    connection = _connect()
    connection.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, str(value)))
    connection.commit()
    connection.close()


# ---------------------------------------------------------------------------
# 2. Tariffs, vehicle types and the fleet
# ---------------------------------------------------------------------------
def get_tariffs():
    """All tariffs: name, surcharge on the market price, optional peak tariff."""
    connection = _connect()
    tariffs = pd.read_sql("SELECT * FROM tariffs ORDER BY tariff_id", connection)
    connection.close()
    return tariffs


def _same(a, b):
    """True if two cells hold the same value (two empty cells count as the same)."""
    if pd.isna(a) or pd.isna(b):
        return pd.isna(a) and pd.isna(b)
    return float(a) == float(b)


def save_tariffs(tariffs):
    """Write the edited tariffs back into the table tariffs (Company page).

    Like save_vehicle_types(): a tariff keeps its number (tariff_id), a new row gets a
    new number, and a tariff that is no longer in the table is deleted. A tariff the
    user typed in or changed gets the source "OWN", so the app no longer calls it an
    example. Only call this when check_tariffs() found no problems.
    """
    # The tariffs as they are in the database now, looked up by their number
    stored = get_tariffs().set_index("tariff_id")
    kept = [int(i) for i in tariffs["tariff_id"].dropna()]   # the tariffs that are still there
    connection = _connect()
    cursor = connection.cursor()
    # 1. Delete the tariffs the user removed from the table
    for tariff_id in stored.index:
        if int(tariff_id) not in kept:
            cursor.execute("DELETE FROM tariffs WHERE tariff_id = ?", (int(tariff_id),))
    # 2. Add new tariffs and update the others (these columns are compared to see if a tariff changed)
    numbers = ["surcharge_rp_kwh", "peak_surcharge_rp_kwh", "peak_start", "peak_end"]
    for _, row in tariffs.iterrows():
        peak = not pd.isna(row["peak_surcharge_rp_kwh"])     # check_tariffs(): all three or none
        values = (str(row["name"]).strip(), float(row["surcharge_rp_kwh"]),
                  float(row["peak_surcharge_rp_kwh"]) if peak else None,
                  int(row["peak_start"]) if peak else None,
                  int(row["peak_end"]) if peak else None)
        if pd.isna(row["tariff_id"]):
            cursor.execute("""INSERT INTO tariffs (name, surcharge_rp_kwh, peak_surcharge_rp_kwh, peak_start,
                              peak_end, source) VALUES (?, ?, ?, ?, ?, 'OWN')""", values)
            continue
        old = stored.loc[int(row["tariff_id"])]
        changed = str(old["name"]) != values[0] or not all(_same(old[c], row[c]) for c in numbers)
        source = "OWN" if changed else old["source"]
        cursor.execute("""UPDATE tariffs SET name = ?, surcharge_rp_kwh = ?, peak_surcharge_rp_kwh = ?,
                          peak_start = ?, peak_end = ?, source = ? WHERE tariff_id = ?""",
                       values + (source, int(row["tariff_id"])))
    connection.commit()
    connection.close()


def get_vehicle_types():
    """All vehicle types: battery (kWh), consumption (kWh/100 km), charger (kW)."""
    connection = _connect()
    types = pd.read_sql("SELECT * FROM vehicle_types ORDER BY type_id", connection)
    connection.close()
    return types


def get_fleet():
    """One row per van: its data, the name of its type and its km per weekday.

    Columns: vehicle_id, name, type, depot_arrival, depot_departure (as times),
    stop_from, stop_until (the day stop as times, or None), battery_percent,
    min_reserve_percent, km_mon ... km_sun
    """
    connection = _connect()
    vans = pd.read_sql("""SELECT f.vehicle_id, f.name, t.name AS type,
                                 f.depot_arrival, f.depot_departure, f.stop_from, f.stop_until,
                                 f.battery_percent, f.min_reserve_percent
                          FROM vehicles f JOIN vehicle_types t ON t.type_id = f.type_id
                          ORDER BY f.vehicle_id""", connection)
    km = pd.read_sql("SELECT vehicle_id, weekday, km FROM schedule", connection)
    connection.close()

    # The table schedule has one row per van and weekday. pivot() turns it
    # into one row per van with one column per weekday.
    km_wide = km.pivot(index="vehicle_id", columns="weekday", values="km")
    km_wide = km_wide.reindex(columns=range(7), fill_value=0)
    km_wide.columns = KM_COLUMNS
    fleet = vans.merge(km_wide, left_on="vehicle_id", right_index=True, how="left")
    fleet[KM_COLUMNS] = fleet[KM_COLUMNS].fillna(0)

    # "18:00" (text in the database) -> a time, which the table editor needs
    for column in ["depot_arrival", "depot_departure"]:
        fleet[column] = pd.to_datetime(fleet[column], format="%H:%M").dt.time
    for column in STOP_COLUMNS:   # empty = no day stop (None)
        fleet[column] = pd.Series([None if pd.isna(text) or text == "" else
                                   datetime.strptime(text, "%H:%M").time() for text in fleet[column]],
                                  index=fleet.index, dtype=object)
    return fleet


def _time_text(value):
    """time(12, 0) -> "12:00"; an empty cell (None or NaN) -> None, stored as NULL."""
    return None if value is None or pd.isna(value) else value.strftime("%H:%M")


def save_fleet(fleet, types):
    """Write the edited fleet back into the tables vehicles and schedule.

    The simplest safe way: delete all vans and their km, then insert the
    table again. Vans keep their number (vehicle_id), new vans get a new one.
    Only call this when check_fleet() found no problems.
    """
    # The vans table shows the type's name; the database stores its number (type_id)
    type_id_of = dict(zip(types["name"], types["type_id"]))
    connection = _connect()
    cursor = connection.cursor()
    cursor.execute("DELETE FROM schedule")
    cursor.execute("DELETE FROM vehicles")
    for _, van in fleet.iterrows():
        van_id = None if pd.isna(van["vehicle_id"]) else int(van["vehicle_id"])
        cursor.execute("""INSERT INTO vehicles (vehicle_id, name, type_id, depot_arrival,
                          depot_departure, battery_percent, min_reserve_percent, stop_from, stop_until)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (van_id, van["name"], int(type_id_of[van["type"]]),
                        van["depot_arrival"].strftime("%H:%M"), van["depot_departure"].strftime("%H:%M"),
                        float(van["battery_percent"]), float(van["min_reserve_percent"]),
                        _time_text(van.get("stop_from")), _time_text(van.get("stop_until"))))
        van_id = cursor.lastrowid  # the number SQLite gave the van (new or kept)
        for day, column in enumerate(KM_COLUMNS):
            cursor.execute("INSERT INTO schedule VALUES (?, ?, ?)", (van_id, day, float(van[column])))
    connection.commit()
    connection.close()


def load_sample_fleet():
    """Replace the fleet with BuildDB.py's 4 sample vehicles (button "Load the sample fleet").

    A sample vehicle type that was deleted or renamed in the meantime is added again.
    """
    connection = _connect()
    type_id_of = {name: type_id for type_id, name in connection.execute("SELECT type_id, name FROM vehicle_types")}
    connection.execute("DELETE FROM schedule")
    connection.execute("DELETE FROM vehicles")
    for name, type_number, arrival, departure, battery, reserve, km_per_day in BuildDB.SAMPLE_FLEET:
        sample_type = BuildDB.SAMPLE_VEHICLE_TYPES[type_number - 1]   # (name, battery, consumption, power)
        if sample_type[0] not in type_id_of:
            cursor = connection.execute("""INSERT INTO vehicle_types (name, battery_kwh, consumption_kwh_100km,
                                           charging_power_kw) VALUES (?, ?, ?, ?)""", sample_type)
            type_id_of[sample_type[0]] = cursor.lastrowid
        cursor = connection.execute("""INSERT INTO vehicles (name, type_id, depot_arrival, depot_departure,
                                       battery_percent, min_reserve_percent) VALUES (?, ?, ?, ?, ?, ?)""",
                                    (name, type_id_of[sample_type[0]], arrival, departure, battery, reserve))
        # One row per weekday: enumerate gives (0, km Monday), (1, km Tuesday), ...
        connection.executemany("INSERT INTO schedule VALUES (?, ?, ?)",
                               [(cursor.lastrowid, day, km) for day, km in enumerate(km_per_day)])
    connection.commit()
    connection.close()


def save_battery(vehicle_id, percent):
    """Save how full one van's battery is when it arrives (the Tonight page)."""
    connection = _connect()
    connection.execute("UPDATE vehicles SET battery_percent = ? WHERE vehicle_id = ?",
                       (float(percent), int(vehicle_id)))
    connection.commit()
    connection.close()


def save_vehicle_types(types):
    """Write the edited vehicle types back into the table vehicle_types.

    A type keeps its number (type_id), so its vans keep it too, even after a new name.
    A new row (no type_id yet) gets a new number. A type that is no longer in the
    table is deleted. Only call this when check_vehicle_types() found no problems:
    it makes sure that no van still uses a deleted type.
    """
    kept = [int(i) for i in types["type_id"].dropna()]   # the types that are still there
    connection = _connect()
    cursor = connection.cursor()
    # 1. Delete the types the user removed from the table
    for (type_id,) in cursor.execute("SELECT type_id FROM vehicle_types").fetchall():
        if type_id not in kept:
            cursor.execute("DELETE FROM vehicle_types WHERE type_id = ?", (type_id,))
    # 2. Insert new types (no type_id yet) and update the existing ones
    for _, row in types.iterrows():
        values = (str(row["name"]).strip(), float(row["battery_kwh"]), float(row["consumption_kwh_100km"]),
                  float(row["charging_power_kw"]))
        if pd.isna(row["type_id"]):
            cursor.execute("""INSERT INTO vehicle_types (name, battery_kwh, consumption_kwh_100km,
                              charging_power_kw) VALUES (?, ?, ?, ?)""", values)
        else:
            cursor.execute("""UPDATE vehicle_types SET name = ?, battery_kwh = ?, consumption_kwh_100km = ?,
                              charging_power_kw = ? WHERE type_id = ?""", values + (int(row["type_id"]),))
    connection.commit()
    connection.close()


# ---------------------------------------------------------------------------
# 3. Prices
# ---------------------------------------------------------------------------
def database_ready():
    """True if electricity_prices.db already holds the prices from BuildDB.py."""
    # Check the file first: sqlite3.connect() would create an empty one.
    if not os.path.exists(DATABASE):
        return False
    try:
        connection = sqlite3.connect(DATABASE)
        count = connection.execute("SELECT COUNT(*) FROM prices_ch").fetchone()[0]
        connection.close()
    except sqlite3.Error:
        return False  # the file exists, but BuildDB.py has not run yet
    return count > 0


def _last_known_hour():
    """The last hour with a published price, in Swiss time."""
    connection = sqlite3.connect(DATABASE)
    last = connection.execute("SELECT MAX(time_utc) FROM prices_ch").fetchone()[0]
    connection.close()
    return pd.Timestamp(last, tz="UTC").tz_convert(TZ)


def _prices_from_database(hours):
    """Exchange price in Rp./kWh for each hour, and whether it is a forecast.

    Published hours come from the table prices_ch. For the hours after
    that, the ML forecast from the table predictions is used. While the ML
    model has written nothing yet, the price of the same hour one week
    earlier stands in, as BuildDB.py suggests.
    """
    # The database stores UTC text, so we look the hours up the same way
    keys = hours.tz_convert("UTC").strftime(TIME_FORMAT)
    # The same hours one week earlier, used as a stand-in when no forecast exists
    keys_week_before = (hours - pd.Timedelta(days=7)).tz_convert("UTC").strftime(TIME_FORMAT)

    connection = _connect()  # also makes sure the table predictions exists
    known = pd.read_sql("SELECT time_utc, price_rp_kwh FROM prices_ch "
                        "WHERE time_utc >= ? AND time_utc <= ?", connection,
                        params=(min(keys_week_before), max(keys)))
    # ORDER BY created_at: if an hour was forecast twice, the newest comes last
    forecasts = pd.read_sql("SELECT time_utc, predicted_rp_kwh FROM predictions "
                            "WHERE time_utc >= ? AND time_utc <= ? ORDER BY created_at",
                            connection, params=(min(keys), max(keys)))
    connection.close()

    # Dictionaries: hour text -> price (a later value overwrites an earlier one)
    known_price = dict(zip(known["time_utc"], known["price_rp_kwh"]))
    forecast_price = dict(zip(forecasts["time_utc"], forecasts["predicted_rp_kwh"]))

    prices, is_forecast = [], []
    for key, key_week_before in zip(keys, keys_week_before):
        if key in known_price:                   # published by the exchange
            prices.append(known_price[key])
            is_forecast.append(False)
        elif key in forecast_price:              # our ML forecast
            prices.append(forecast_price[key])
            is_forecast.append(True)
        else:                                    # placeholder: same hour last week
            prices.append(known_price.get(key_week_before, np.nan))
            is_forecast.append(True)
    return prices, is_forecast


# A typical winter day in EUR/MWh, one value per hour (index 0 = 00:00).
# Only used while BuildDB.py has not downloaded the real prices yet.
_WINTER_SHAPE = [96, 88, 80, 76, 78, 90, 118, 140, 134, 118, 104, 96,
                 90, 88, 94, 104, 122, 145, 158, 150, 133, 120, 110, 102]


def _fake_eur_mwh(ts):
    """Make up a believable price for one hour (same input = same output)."""
    rng = np.random.default_rng(ts.date().toordinal())  # one seed per day
    day_factor = 0.85 + 0.3 * rng.random()
    if ts.weekday() >= 5:  # weekends are cheaper
        day_factor *= 0.85
    noise = rng.normal(0, 6, size=24)[ts.hour]
    return round(_WINTER_SHAPE[ts.hour] * day_factor + noise, 1)


def published_until(now=None):
    """Return the first hour whose day-ahead price is NOT published yet."""
    if database_ready():
        return _last_known_hour() + timedelta(hours=1)
    # Without the database: tomorrow's prices appear around 13:00 today
    now = now or datetime.now(TZ)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    days = 2 if now.hour >= 13 else 1
    return midnight + timedelta(days=days)


def get_market_prices(start, end):
    """Exchange price (Rp./kWh) for every hour from `start` to `end` (excluded).

    Returns a DataFrame with ts (Swiss time), market_rp and is_forecast.
    """
    hours = pd.date_range(pd.Timestamp(start).floor("h"), pd.Timestamp(end),
                          freq="h", inclusive="left")
    df = pd.DataFrame({"ts": hours})
    if database_ready():
        df["market_rp"], df["is_forecast"] = _prices_from_database(hours)
    else:
        # EUR/MWh / 10 = euro cents per kWh; x EUR/CHF = Rappen per kWh
        df["market_rp"] = [_fake_eur_mwh(t) / 10 * EUR_CHF for t in df["ts"]]
        df["is_forecast"] = df["ts"] >= pd.Timestamp(published_until())
    # If the database is very old, some hours have no price at all:
    # fill them with the price of the hour before
    df["market_rp"] = df["market_rp"].ffill().bfill()
    return df


def get_prices(tariff_id, start, end):
    """What the company pays per hour: market price + the tariff's surcharge.

    Args:
        tariff_id: a tariff_id from the table tariffs.
        start, end: datetimes in Swiss time (`end` is not included).

    Returns:
        DataFrame with columns ts, eur_mwh, rp_kwh, is_forecast.
    """
    df = get_market_prices(start, end)
    tariffs = get_tariffs()
    tariff = tariffs[tariffs["tariff_id"] == tariff_id].iloc[0]

    # Normal surcharge, or the peak surcharge from peak_start to peak_end (exclusive)
    surcharge = pd.Series(tariff["surcharge_rp_kwh"], index=df.index)
    if not pd.isna(tariff["peak_surcharge_rp_kwh"]):
        hour = df["ts"].dt.hour
        is_peak = (hour >= tariff["peak_start"]) & (hour < tariff["peak_end"])
        surcharge[is_peak] = tariff["peak_surcharge_rp_kwh"]

    df["rp_kwh"] = (df["market_rp"] + surcharge).round(2)
    df["eur_mwh"] = (df["market_rp"] / EUR_CHF * 10).round(1)
    return df[["ts", "eur_mwh", "rp_kwh", "is_forecast"]]


def get_temperatures(start, end):
    """Swiss average temperature (°C) per hour, from the table weather (winter mode).

    BuildDB.load_weather() stores measured values for the past and the weather
    forecast for today and the next 3 days, averaged over 5 Swiss cities.

    Args:
        start, end: datetimes in Swiss time (`end` is not included).

    Returns:
        Series of °C with the hour (Swiss time) as index. Empty if BuildDB.py has
        not loaded the weather yet: winter mode then changes nothing.
    """
    connection = sqlite3.connect(DATABASE)
    try:
        rows = pd.read_sql("SELECT time_utc, temperature FROM weather WHERE time_utc >= ? AND time_utc < ?",
                           connection, params=(start.astimezone(ZoneInfo("UTC")).strftime(TIME_FORMAT),
                                               end.astimezone(ZoneInfo("UTC")).strftime(TIME_FORMAT)))
    except (sqlite3.Error, pd.errors.DatabaseError):   # no table weather yet
        rows = pd.DataFrame(columns=["time_utc", "temperature"])
    connection.close()
    hours = pd.to_datetime(rows["time_utc"], utc=True).dt.tz_convert(TZ)
    return pd.Series(rows["temperature"].astype(float).to_numpy(), index=pd.DatetimeIndex(hours))


def ml_forecast_until():
    """The last hour that the ML forecast (table predictions, ml_model.py) covers, or None."""
    connection = _connect()   # also makes sure the table predictions exists
    last = connection.execute("SELECT MAX(time_utc) FROM predictions").fetchone()[0]
    connection.close()
    return None if last is None else pd.Timestamp(last, tz="UTC").tz_convert(TZ)


def get_forecast_history():
    """Every forecast that ml_model.py has stored, and the real prices to compare them with.

    Returns two things:
        forecasts: DataFrame with created_at (when the forecast was made, UTC text),
                   ts (the hour it is for, Swiss time) and predicted (Rp./kWh)
        actual: the real exchange price in Rp./kWh for every published hour from
                8 days before the first forecast hour on (the rule "same hour last
                week" needs them), as a Series with the hour (Swiss time) as index
    Both are empty while BuildDB.py has not downloaded the prices or
    ml_model.py has not run yet.
    """
    forecasts = pd.DataFrame(columns=["created_at", "ts", "predicted"])
    actual = pd.Series(dtype=float)
    if not database_ready():
        return forecasts, actual

    connection = _connect()   # also makes sure the table predictions exists
    stored = pd.read_sql("SELECT created_at, time_utc, predicted_rp_kwh FROM predictions", connection)
    if not stored.empty:
        # The times are text like "2026-11-23 17:00", so they can be compared like words
        first = pd.Timestamp(stored["time_utc"].min()) - pd.Timedelta(days=8)
        known = pd.read_sql("SELECT time_utc, price_rp_kwh FROM prices_ch WHERE time_utc >= ?",
                            connection, params=(first.strftime(TIME_FORMAT),))
    connection.close()
    if stored.empty:
        return forecasts, actual

    forecasts = pd.DataFrame({
        "created_at": stored["created_at"],
        "ts": pd.to_datetime(stored["time_utc"], utc=True).dt.tz_convert(TZ),
        "predicted": stored["predicted_rp_kwh"],
    })
    # The real prices as a Series with the hour (Swiss time) as index, as modell.check_forecasts() expects
    hours = pd.to_datetime(known["time_utc"], utc=True).dt.tz_convert(TZ)
    actual = pd.Series(known["price_rp_kwh"].to_numpy(), index=pd.DatetimeIndex(hours))
    return forecasts, actual


def data_source():
    """One sentence for the sidebar: where the prices on screen come from."""
    if not database_ready():
        return ("No prices in electricity_prices.db yet, so they are made up. "
                "Download them with the button below, or run `python BuildDB.py` (a few minutes).")
    # Real prices exist: say until when, and warn if they are more than a day old
    last = _last_known_hour()
    text = f"Real prices until {last:%a %d %b %H:00}."
    if last < datetime.now(TZ) - timedelta(days=1):
        text += " The database is out of date: run `python BuildDB.py`."
    return text


def save_charging_plan(blocks_of_van):
    """Store a charging plan in the table charging_plan: one row per van and hour.

    blocks_of_van: dictionary vehicle_id -> list of (ts, kwh) from the planner.
    Old plans stay in the table (created_at tells them apart).
    """
    # All rows of one plan share the time it was saved (part of the table's key)
    created = datetime.now(TZ).astimezone(ZoneInfo("UTC")).strftime(TIME_FORMAT)
    rows = []
    for van_id, blocks in blocks_of_van.items():
        for ts, kwh in blocks:
            rows.append((created, int(van_id), ts.tz_convert("UTC").strftime(TIME_FORMAT), kwh))
    connection = _connect()
    # One row per van and charging hour: (saved at, vehicle_id, hour in UTC, kWh)
    connection.executemany("INSERT OR REPLACE INTO charging_plan VALUES (?, ?, ?, ?)", rows)
    connection.commit()
    connection.close()
