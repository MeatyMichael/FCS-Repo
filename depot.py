"""
depot.py - the simulated depot, light version (role B, Cosmo).

This is our answer to the professor's "simulate the connection": no real
chargers, but a simulated clock and a status per vehicle.

AI notice: Code created with Claude (Anthropic), reviewed and adapted by Cosmo.
Test: `pytest tests/test_depot.py`.
Bonus (role D, only if time): classes Van and Depot with a tick() method.
"""

from datetime import timedelta


def make_plan(name, blocks, battery_kwh, soc_now,
              power_kw, plug_in, departure, eta=1.0):
    """Turn the charging hours of one van until its departure into one plan dictionary.

    Hours in a row form one session: the van charges steadily from the first
    to the last hour of the session (a last hour that is not full ends early,
    e.g. 4 kWh at 11 kW = 22 minutes). Between two sessions it waits for the
    next cheap hour.
    eta: share of the grid energy that reaches the battery (0.9 in ladeplanung.py).

    Returns e.g. {"name": "Van 1", "start": 02:00, "end": 04:22,
                  "sessions": [(02:00, 04:22, 26.0)],
                  "soc_start": 25, "soc_end": 77,
                  "departure": 07:00, "power_kw": 11, "kwh_later": 0}
    """
    tonight = [(ts, kwh) for ts, kwh in blocks if ts < departure and kwh > 0]
    kwh_tonight = sum(kwh for _, kwh in tonight)
    kwh_later = sum(kwh for ts, kwh in blocks if ts >= departure)   # planned for a later night

    # Sessions: [first hour, last hour, kWh of the last hour, kWh in total]
    runs = []
    for ts, kwh in tonight:
        if runs and ts - runs[-1][1] == timedelta(hours=1):   # the next hour in a row
            runs[-1][1], runs[-1][2] = ts, kwh
            runs[-1][3] += kwh
        else:                                                   # a new session starts
            runs.append([ts, ts, kwh, kwh])
    sessions = [(first, last + timedelta(hours=last_kwh / power_kw), total)
                for first, last, last_kwh, total in runs]

    if sessions:
        start, end = sessions[0][0], sessions[-1][1]
    else:  # nothing to charge before it leaves: the van is ready from the start
        start = end = plug_in
    return {
        "name": name,
        "start": start,
        "end": end,
        "sessions": sessions,
        "soc_start": round(soc_now),
        "soc_end": round(soc_now + eta * kwh_tonight / battery_kwh * 100),
        "departure": departure,   # shown on the van's tile ("Leaves Mon 07:00")
        "plug_in": plug_in,       # when it is plugged in (grey bar in grafiken.timeline_chart)
        "power_kw": power_kw,     # for the live power on the Depot page
        "kwh_later": round(kwh_later, 1),   # > 0: the rest comes in a later night, when it is cheaper
    }


def _sessions(plan):
    """The charging sessions of a plan. Older plans have none: then start to end is one session."""
    return plan.get("sessions") or [(plan["start"], plan["end"], 0)]


def soc_at(plan, now):
    """Charge level (%) of the van at time `now`, assuming steady charging in each session."""
    if now <= plan["start"]:
        return plan["soc_start"]
    if now >= plan["end"]:
        return plan["soc_end"]
    # The share of the night's kWh that is already charged at `now`
    sessions = _sessions(plan)
    total = sum(kwh for _, _, kwh in sessions)
    if total == 0:   # an older plan without kWh per session: steady from start to end
        share = (now - plan["start"]) / (plan["end"] - plan["start"])
    else:
        done = 0.0
        for begin, finish, kwh in sessions:
            if now >= finish:                # this session is over
                done += kwh
            elif now > begin:                # this session is running: only a part of it
                done += kwh * (now - begin) / (finish - begin)
        share = done / total
    return plan["soc_start"] + share * (plan["soc_end"] - plan["soc_start"])


def status_at(plans, now):
    """Say what each van is doing at time `now`.

    Args:
        plans: list of dictionaries like
            {"name": "Van 1", "start": datetime, "end": datetime, ...}
        now: the simulated time (a datetime)

    Returns:
        A dictionary name -> status, with status one of
            "scheduled"  if now is before start
            "charging"   if now is inside a charging session
            "paused"     if now is between two sessions (it waits for a cheaper hour)
            "ready"      if now is at or after end

    Example (start 02:00, end 04:00):
        at 01:00 -> {"Van 1": "scheduled"}
        at 03:00 -> {"Van 1": "charging"}
        at 05:00 -> {"Van 1": "ready"}
    """
    result = {}
    for plan in plans:
        # Datetimes can be compared with < just like numbers
        if now < plan["start"]:
            result[plan["name"]] = "scheduled"
        elif now >= plan["end"]:
            result[plan["name"]] = "ready"
        elif any(begin <= now < finish for begin, finish, _ in _sessions(plan)):
            result[plan["name"]] = "charging"
        else:
            result[plan["name"]] = "paused"
    return result


def changes(plans, old_now, new_now):
    """Notification texts for every van whose status changed.

    Example: Van 1 goes from "scheduled" at 01:00 to "charging" at 02:00
        -> ["Van 1 started charging"]
    Each message must contain the van's name. A van whose status did not
    change gets no message.
    """
    before = status_at(plans, old_now)   # e.g. {"Van 1": "scheduled"}
    after = status_at(plans, new_now)    # e.g. {"Van 1": "charging"}
    # The text for each new status
    words = {"charging": "started charging", "ready": "is ready", "scheduled": "is scheduled",
             "paused": "pauses until the price drops"}
    messages = []
    for name in after:
        if after[name] != before.get(name):   # the status changed in this step
            if before.get(name) == "paused" and after[name] == "charging":
                messages.append(f"{name} charges again")
            else:
                messages.append(f"{name} {words[after[name]]}")
    return messages


def events_until(plans, now):
    """The depot's notification list: everything that happened up to `now`.

    Returns a list of (time, text), oldest first, e.g.
        [(02:00, "Van 2 started charging"), (04:19, "Van 2 is ready (80 %)")]
    It is worked out from the plans each time, so "Reset" empties it by itself.
    """
    events = []
    for plan in plans:
        if plan["start"] == plan["end"] and plan.get("kwh_later", 0) > 0:   # waits for a cheaper night
            events.append((plan["start"], f"{plan['name']} charges on a later night, when it is cheaper"))
        elif plan["start"] == plan["end"]:   # nothing to charge at all
            events.append((plan["start"], f"{plan['name']} does not need to charge tonight"))
        else:
            sessions = _sessions(plan)
            for i, (begin, finish, _) in enumerate(sessions):
                events.append((begin, f"{plan['name']} " + ("started charging" if i == 0 else "charges again")))
                if i < len(sessions) - 1:
                    events.append((finish, f"{plan['name']} pauses until the price drops"))
            events.append((plan["end"], f"{plan['name']} is ready ({plan['soc_end']} %)"))
    # Keep only what already happened. sorted() sorts the pairs by their time.
    return sorted(event for event in events if event[0] <= now)


def load_kw(plans, now):
    """Power the depot draws at `now` (kW): the chargers of all vans that are charging."""
    statuses = status_at(plans, now)
    total = 0
    for plan in plans:
        if statuses[plan["name"]] == "charging":
            total += plan.get("power_kw", 0)   # .get: 0 for old plans without the key
    return total
