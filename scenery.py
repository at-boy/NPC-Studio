"""Public scenery is evaluated from the clock, never from private character records."""

import re
import sky
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from domain import require, text
from store import uid


def validate(w, body, sessions):
    zone = text(body.get("timezone", w["timezone"]), 100, True)
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        require(False, "Unknown time zone. Use a name such as Europe/Copenhagen.")

    def rows(field):
        values = body.get(field, w[field])
        require(isinstance(values, list), "Expected a list")
        seen = set()
        for value in values:
            require(isinstance(value, dict))
            key = value.get("id") or uid()
            require(
                isinstance(key, str)
                and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", key)
                and key not in seen,
                "Invalid or duplicate entry ID",
            )
            seen.add(key)
            yield (
                value,
                dict(
                    id=key,
                    name=text(value.get("name"), 120, True),
                    description=text(value.get("description", ""), 4000),
                ),
            )

    locations = [
        dict(item, environment=text(raw.get("environment", ""), 4000))
        for raw, item in rows("locations")
    ]
    ids = {p["id"] for p in locations}
    require(
        all(
            not s.get("location") or s["location"] in ids
            for s in sessions
            if s["status"] == "open"
        ),
        "End open conversations at this location before removing it.",
        409,
    )
    events = []
    for raw, item in rows("events"):
        where = text(raw.get("location", ""), 80)
        require(not where or where in ids, "Choose an existing location for this event")
        day = text(raw.get("date", ""), 10)
        clock = text(raw.get("time", ""), 5)
        duration = raw.get("minutes", 60)
        require(
            type(duration) == int and 1 <= duration <= 10080,
            "Duration must be between one minute and one week",
        )
        try:
            if day:
                parsed = date.fromisoformat(day)
                require(
                    day == parsed.isoformat() and 1 < parsed.year < 9999, "Invalid date"
                )
            require(
                time.fromisoformat(clock).strftime("%H:%M") == clock,
                "Use HH:MM for event time",
            )
        except ValueError:
            require(False, "Invalid calendar date or time")
        events.append(
            dict(item, location=where, date=day, time=clock, minutes=duration)
        )
    return dict(
        name=text(body.get("name", w["name"]), 100, True),
        description=text(body.get("description", w["description"]), 8000),
        environment=text(body.get("environment", w["environment"]), 4000),
        rules=text(body.get("rules", w["rules"]), 16000),
        knowledge=text(body.get("knowledge", w["knowledge"]), 16000),
        timezone=zone,
        locations=locations,
        events=events,
    )


def current(w, instant=None):
    zone = ZoneInfo(w["timezone"])
    utc = (instant or datetime.now(timezone.utc)).astimezone(timezone.utc)
    local = utc.astimezone(zone)
    active = []
    for e in w["events"]:
        day = date.fromisoformat(e["date"]) if e["date"] else local.date()
        start = datetime.combine(day, time.fromisoformat(e["time"]), zone)
        if not e["date"] and start.astimezone(timezone.utc) > utc:
            start -= timedelta(days=1)
        # Repeated local times start once, at the first occurrence. Durations
        # count elapsed minutes, even across a daylight saving transition.
        elapsed = utc - start.astimezone(timezone.utc)
        if timedelta(0) <= elapsed < timedelta(minutes=e["minutes"]):
            active.append(e)
    return dict(
        id=w["id"],
        name=w["name"],
        description=w["description"],
        environment=w["environment"],
        timezone=w["timezone"],
        locations=w["locations"],
        events=active,
        sky=sky.phase(w, utc),
        local_time=local.isoformat(timespec="minutes"),
    )


def scene(w, location, narrator=False, instant=None):
    public = current(w, instant)
    places = {p["id"]: p for p in public["locations"]}

    def describe(item):
        return {
            k: item[k]
            for k in (
                "name",
                "description",
                "environment",
                "size",
                "distance",
                "vehicle",
            )
            if item.get(k)
        }

    underway = {j["vehicle"] for j in w.get("journeys", []) if not j.get("arrived")}
    ancestors = []
    cursor = location
    while cursor and cursor in places and cursor not in ancestors:
        ancestors.append(cursor)
        if cursor in underway:
            break
        cursor = places[cursor].get("parent", "")
    result = dict(
        surroundings=[describe(places[i]) for i in reversed(ancestors[1:])],
        description=w["description"],
        environment=w["environment"],
        local_time=public["local_time"],
        sky=public["sky"],
        timezone=w["timezone"],
        location=describe(places[location]) if location else None,
        happening_now=[
            dict(
                name=e["name"],
                description=e["description"],
                location=places[e["location"]]["name"]
                if e["location"]
                else "World-wide",
            )
            for e in public["events"]
            if narrator or not e["location"] or e["location"] in ancestors
        ],
    )
    if narrator:
        result["locations"] = [describe(p) for p in places.values()]
    return result
