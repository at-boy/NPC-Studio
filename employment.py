"""Recurring local work shifts. Never dispatch or move an actor."""

from zoneinfo import ZoneInfo

import roads
from domain import require, text

DAY = 1440
WEEK = DAY * 7
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _minute(t):
    return int(t[:2]) * 60 + int(t[3:])


def _offset(row, key):
    return (_minute(row[key]) - _minute(row["start"])) % DAY


def validate(w, rows):
    require(isinstance(rows, list) and len(rows) <= 32, "Expected up to 32 shifts")
    places = roads._places(w)
    result, spans = [], []
    for src in rows:
        require(isinstance(src, dict), "Invalid shift")
        location = text(src.get("location"), 120, True)
        require(location in places and not any(places[k].get("home_owner")
                for k in roads._chain(places, location)), "Choose a public workplace")
        days = src.get("days", list(range(7)))
        require(isinstance(days, list) and 1 <= len(days) <= 7
                and all(type(day) is int and 0 <= day <= 6 for day in days)
                and len(set(days)) == len(days), "Select distinct work days")
        row = dict(location=location, days=sorted(days),
                   start=roads._clock(src.get("start")), end=roads._clock(src.get("end")),
                   required=src.get("required", True), travel=src.get("travel", False),
                   duties=text(src.get("duties", ""), 400),
                   facilities=text(src.get("facilities", ""), 200))
        require(all(type(row[k]) is bool for k in ("travel", "required")), "Invalid shift flags")
        length = _offset(row, "end")
        require(length, "Start and end must differ")
        for key in ("break_start", "break_end"):
            value = src.get(key, "")
            row[key] = roads._clock(value) if value != "" else ""
        if row["break_start"] or row["break_end"]:
            require(row["break_start"] and row["break_end"]
                    and 0 < _offset(row, "break_start") < _offset(row, "break_end") < length,
                    "Break must start and finish inside this shift")
        for day in days:
            start = day * DAY + _minute(row["start"])
            spans.append((start, start + length))
        result.append(row)
    if spans:
        spans.sort()
        spans.append((spans[0][0] + WEEK, 0))
        require(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), "Work shifts overlap")
    return result


def _now(w):
    stamp = roads.world_now(w).astimezone(ZoneInfo(w["timezone"]))
    return stamp.weekday() * DAY + stamp.hour * 60 + stamp.minute


def _window(row, now):
    """Signed minutes until this or next shift, including overnight week wrap."""
    starts = [(day * DAY + _minute(row["start"]) - now) % WEEK for day in row["days"]]
    elapsed = min((-start) % WEEK for start in starts)
    if elapsed >= _offset(row, "end"):
        return min(starts), "upcoming"
    if row.get("break_start") and _offset(row, "break_start") <= elapsed < _offset(row, "break_end"):
        return -elapsed, "break"
    return -elapsed, "active"


def _hours(row):
    return dict(days=[DAYS[d] for d in row["days"]], start=row["start"], end=row["end"],
                break_start=row.get("break_start", ""), break_end=row.get("break_end", ""),
                facilities=row.get("facilities", ""))


def summary(w, p):
    if not p.get("workplaces"):
        return None
    now = _now(w)
    delta, state, row = min((*_window(r, now), r) for r in p["workplaces"])
    places = roads._places(w)
    site = row["location"]
    present = state == "active" and p.get("location") == site
    if state == "active":
        state = "on duty" if p.get("location") == site else "away during shift"
        condition = p.get("condition", {}).get("state")
        if condition in ("sleeping", "resting"):
            state = condition + " during shift"
    locked = (present and row["required"] and not row["travel"]
              and roads._aboard(places, site) not in roads._active(w))
    chain = []
    for key in roads._chain(places, site):
        chain.append(key)
        if key in roads._active(w):
            break
    return dict(**_hours(row), location=" › ".join(reversed([places[k]["name"]
                for k in chain])), status=state,
                starts_in_minutes=max(0, delta), required=row["required"], travel=row["travel"],
                duties=row["duties"], must_stay=locked)


def locked(w, p):
    return bool((summary(w, p) or {}).get("must_stay"))


def openings(d, location):
    """Only public posted hours here, not staff identities, duties or attendance."""
    result = []
    for p in d["npcs"].values():
        if p.get("status") != "released":
            continue
        for row in p.get("workplaces", []):
            if row["location"] == location:
                hours = dict(**_hours(row), open=_window(row, _now(d["world"]))[1] == "active")
                if hours not in result:
                    result.append(hours)
    return result


def context(d, p, scene):
    scene.pop("posted_hours", None)
    scene.pop("work", None)
    posted = openings(d, p["location"])
    if posted:
        # Bound local notices in crowded spaces without hiding the actor's own shift.
        scene["posted_hours"] = sorted(posted, key=lambda row: not row["open"])[:4]
    work = summary(d["world"], p)
    if work:
        scene["work"] = work
    return bool(work and work["must_stay"])
