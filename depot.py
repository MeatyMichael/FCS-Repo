"""
depot.py - the simulated depot, light version.

This is our answer to the professor's "simulate the connection": no real
chargers, but a simulated clock and a status per vehicle.

AI notice: Idea and requirements by the team; code and comments generated with Claude (Anthropic); tested in
the running app, reviewed, commented and adapted by Cosmo.
Test: `pytest tests/test_depot.py`.
"""

import math
from datetime import timedelta


def make_plan(name, blocks, battery_kwh, soc_now,
              power_kw, plug_in, departure, eta=1.0, sessions=None):
    """Turn the charging hours of one van until its departure into one plan dictionary.

    Hours in a row form one session: the van charges steadily from the first
    to the last hour of the session (a last hour that is not full ends early,
    e.g. 4 kWh at 11 kW = 22 minutes). Between two sessions it waits for the
    next cheap hour.
    eta: share of the grid energy that reaches the battery (0.9 in ladeplanung.py).
    sessions: the sessions from share_chargers() when the vans take turns on the chargers
        (None: the rule above).

    Returns e.g. {"name": "Van 1", "start": 02:00, "end": 04:22,
                  "sessions": [(02:00, 04:22, 26.0)],
                  "soc_start": 25, "soc_end": 77,
                  "departure": 07:00, "power_kw": 11, "kwh_later": 0}
    """
    tonight = [(ts, kwh) for ts, kwh in blocks if ts < departure and kwh > 0]  # the charging hours before the departure
    kwh_tonight = sum(kwh for _, kwh in tonight)
    kwh_later = sum(kwh for ts, kwh in blocks if ts >= departure)   # planned for a later night

    if sessions is not None:   # the vans share the chargers: share_chargers() already made the sessions
        sessions = [session for session in sessions if session[0] < departure]
    else:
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


# --- Taking turns on the chargers ---------------------------------------------------------

def share_chargers(blocks_of, power_of, chargers, swap_hours=None):
    """The charging sessions of every van when they take turns on too few chargers.

    The plan (ladeplanung.plan_together) only says how many kWh each van gets in each
    hour, and that together they never need more than `chargers` charger-hours in one
    hour. This function puts the minutes of every hour in order, so that at no moment
    more vans charge than there are chargers:
      - a van that charges the whole hour keeps one charger for the hour;
      - the others take turns on the free chargers, one after the other. A van that
        charged in the hour before goes first, a van that charges in the next hour goes
        last, so their sessions go on without a break.

    At night nobody moves the plugs (ladeplanung.SWAP_FROM / SWAP_UNTIL): the plan gives
    every van that charges at night its own charger, so in an hour that is not in
    swap_hours each van simply charges from the start of the hour.

    blocks_of: van name -> [(hour, kWh), ...]   (from the plan)
    power_of: van name -> charging power in kW
    swap_hours: the hours in which vans may take turns (None = every hour)
    Returns van name -> [(begin, end, kWh), ...], the sessions for make_plan().

    Example (1 charger, 11 kW): Van 1 and Van 2 both get 5.5 kWh at 02:00
        -> Van 1 charges 02:00-02:30, Van 2 02:30-03:00.
    """
    one_hour = timedelta(hours=1)
    kwh_of = {name: dict(blocks) for name, blocks in blocks_of.items()}   # name -> {hour: kWh}
    pieces = {name: [] for name in blocks_of}
    for hour in sorted({hour for blocks in blocks_of.values() for hour, _ in blocks}):
        # The share of this hour each van needs a charger for (11 kWh at 11 kW = 1 = the whole hour)
        share = {name: kwh_of[name][hour] / power_of[name] for name in blocks_of if kwh_of[name].get(hour, 0) > 0}
        if swap_hours is not None and hour not in swap_hours:
            # Night: every van has its own charger and starts at the full hour
            for name in share:
                pieces[name].append((hour, hour + min(share[name], 1.0) * one_hour, kwh_of[name][hour]))
            continue
        # Day: a van that needs the whole hour keeps one charger for the full hour
        whole = [name for name in share if share[name] >= 0.999]
        for name in whole:
            pieces[name].append((hour, hour + one_hour, kwh_of[name][hour]))
        # The other vans share the chargers that are left, one after the other
        rest = [name for name in share if name not in whole]
        free = max(chargers - len(whole), 0)
        total = sum(share[name] for name in rest)
        if total == 0:
            continue
        stretch = min(1.0, free / total)   # rounding in the plan can ask for a few seconds too much

        # The free chargers one after the other on a line: 0 to 1 = the first, 1 to 2 = the second, ...
        # Vans that go on charging in the next hour stand at the end of the line, the others at the start.
        later = [name for name in rest if hour + one_hour in kwh_of[name]]
        first = [name for name in rest if name not in later and hour - one_hour in kwh_of[name]]
        # Give every van a start position on the line of free charger time (1.0 = one charger for one hour)
        start = {}
        position = 0.0
        for name in first + [n for n in rest if n not in later and n not in first]:
            start[name] = position
            position += share[name] * stretch
        position = float(free)
        for name in reversed(later):
            position -= share[name] * stretch
            start[name] = position

        # Back from the line to minutes: a piece that crosses from one charger to the next is
        # split. It is never longer than an hour, so its two parts never overlap in time.
        for name in rest:
            # How long this van charges in this hour, as a share of the hour
            length = share[name] * stretch
            if length <= 0:
                continue
            begin, end = start[name], start[name] + length
            # Which charger it starts on; if the session runs past the end of that
            # charger's hour, the rest continues on the next charger from minute 0
            charger = min(math.floor(begin), free - 1)
            parts = [(begin - charger, min(end - charger, 1.0))]
            if end - charger > 1.0 + 1e-9:
                parts.append((0.0, end - charger - 1.0))
            for a, b in parts:
                pieces[name].append((hour + timedelta(hours=a), hour + timedelta(hours=b),
                                     kwh_of[name][hour] * (b - a) / length))

    # Pieces that touch become one session
    sessions = {}
    for name, parts in pieces.items():
        sessions[name] = []
        for begin, end, kwh in sorted(parts):
            # This piece starts when the last one ends: join them into one session
            if sessions[name] and begin - sessions[name][-1][1] <= timedelta(seconds=1):
                old_begin, _, old_kwh = sessions[name][-1]
                sessions[name][-1] = (old_begin, end, old_kwh + kwh)
            else:
                sessions[name].append((begin, end, kwh))
    return sessions  # van name -> list of (begin, end, kWh)


def _sessions(plan):
    """The charging sessions of a plan. Older plans have none: then start to end is one session."""
    return plan.get("sessions") or [(plan["start"], plan["end"], 0)]


def waits_for_charger(plan, now):
    """True if a van that pauses at `now` waits for a free charger, not for a cheaper hour.

    The price only changes on the full hour, so a session
    that starts in the middle of an hour starts when another van leaves the charger
    (share_chargers()).
    """
    later = [begin for begin, _, _ in _sessions(plan) if begin > now]
    return bool(later) and (later[0].minute, later[0].second) != (0, 0)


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
        # Before the first session / after the last one / inside a session / between two sessions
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
    plan_of = {plan["name"]: plan for plan in plans}
    # The text for each new status
    words = {"charging": "started charging", "ready": "is ready", "scheduled": "is scheduled",
             "paused": "pauses until the price drops"}
    messages = []
    for name in after:
        if after[name] != before.get(name):   # the status changed in this step
            # Pick the message: back to charging, waiting for a charger, or the normal status text
            if before.get(name) == "paused" and after[name] == "charging":
                messages.append(f"{name} charges again")
            elif after[name] == "paused" and waits_for_charger(plan_of[name], new_now):
                messages.append(f"{name} waits for a free charger")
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
                    if waits_for_charger(plan, finish):   # another van uses the charger
                        events.append((finish, f"{plan['name']} waits for a free charger"))
                    else:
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
