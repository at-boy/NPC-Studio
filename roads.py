"""World chronology, public location graph, transport and daily commitments."""

import re
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from domain import require, text
from store import uid


def _clock(raw):
    value = text(raw, 5, True)
    require(
        re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value, re.ASCII),
        "Use HH:MM for times",
    )
    return value


def _occurrence(value, stamp, zone):
    """Last daily occurrence, at first fold or shifted forward through a gap."""
    local = stamp.astimezone(zone)
    start = datetime.combine(local.date(), time.fromisoformat(value), zone)
    if start.astimezone(UTC) > stamp:
        start -= timedelta(days=1)
    return start.astimezone(UTC)


def _real():
    return datetime.now(UTC)


def init(w):
    # Old worlds follow wall time until an administrator changes their speed.
    w.setdefault("speed", 1)
    w.setdefault("clock_real", _real().isoformat())
    w.setdefault("clock_world", w["clock_real"])
    w.setdefault("routes", [])
    w.setdefault("journeys", [])
    w.setdefault("departures", {})
    for p in w["locations"]:
        for key in ("parent", "size", "distance", "vehicle"):
            p.setdefault(key, "")


def _at(w, real):
    anchor = datetime.fromisoformat(w["clock_real"])
    return datetime.fromisoformat(w["clock_world"]) + (real - anchor) * w["speed"]


def world_now(w):
    return _at(w, _real())


def _places(w):
    return {p["id"]: p for p in w["locations"]}


def _chain(places, location):
    """The place itself and all its ancestors, excluding world root."""
    seen = set()
    while location:
        require(location in places, "Unknown location")
        require(location not in seen, "A location cannot contain itself")
        seen.add(location)
        yield location
        location = places[location].get("parent", "")


def _aboard(places, location):
    return next(
        (key for key in _chain(places, location) if places[key].get("vehicle")), ""
    )


def _date(value):
    try:
        day = datetime.fromisoformat(value).date()
        require(day.isoformat() == value and 1 < day.year < 9999, "Invalid date")
        return day
    except ValueError:
        require(False, "Invalid date")


def _date_time(value, zone):
    require(
        len(value) == 16 and value[10] == "T", "Use YYYY-MM-DDTHH:MM for departures"
    )
    day = _date(value[:10])
    return datetime.combine(
        day, time.fromisoformat(_clock(value[11:])), zone
    ).astimezone(UTC)


def _routes(rows, places, zone):
    require(isinstance(rows, list), "Expected a list of routes")
    seen = set()
    for raw in rows:
        require(isinstance(raw, dict))
        key = raw.get("id") or uid()
        require(
            isinstance(key, str)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", key)
            and key not in seen,
            "Duplicate or invalid route ID",
        )
        seen.add(key)
        vehicle = text(raw.get("vehicle"), 80, True)
        require(places.get(vehicle, {}).get("vehicle"), "Choose a ship or wagon")
        origin = text(raw.get("origin", ""), 80)
        destination = text(raw.get("destination", ""), 80)
        require(origin != destination, "Choose two different stops")
        for where in (origin, destination):
            require(not _aboard(places, where), "A route stop cannot be on a vehicle")
        hours = raw.get("hours")
        departure = text(raw.get("departure", ""), 16)
        start = _date_time(departure, zone) if departure else _real()
        remaining = datetime.max.replace(tzinfo=UTC) - start
        require(
            type(hours) in (float, int)
            and 0 < hours < 24 * (remaining.days + 1)
            and timedelta() < timedelta(hours=hours) <= remaining,
            "Enter a positive duration within the world calendar",
        )
        players = raw.get("players", False)
        npcs = raw.get("npcs", False)
        require(type(players) == bool and type(npcs) == bool)
        yield dict(
            id=key,
            name=text(raw.get("name"), 120, True),
            vehicle=vehicle,
            origin=origin,
            destination=destination,
            hours=hours,
            departure=departure,
            players=players,
            npcs=npcs,
        )


def _active(w):
    return {j["vehicle"]: j for j in w["journeys"] if not j.get("arrived")}


def configure(d, body, locations):
    """Extend scenery.validate's sanitized copy, publishing only after all checks."""
    w = d["world"]
    previous = _places(w)
    raw = body.get("locations", w["locations"])
    extended = []
    for base, row in zip(locations, raw, strict=True):
        old = previous.get(base["id"], {})
        item = dict(base)
        for k, limit in (
            ("parent", 80),
            ("vehicle", 10),
            ("size", 500),
            ("distance", 500),
        ):
            item[k] = text(row.get(k, old.get(k, "")), limit)
        require(item["vehicle"] in ("", "ship", "wagon"), "Unknown vehicle type")
        extended.append(item)
    places = _places(dict(locations=extended))
    for key in places:
        carriers = sum(bool(places[k]["vehicle"]) for k in _chain(places, key))
        require(carriers <= 1, "Vehicles cannot be nested")
    for group in ("npcs", "users"):
        for p in d[group].values():
            require(
                not p.get("location") or p["location"] in places,
                "Move occupants before removing this location",
                409,
            )
            require(
                all(
                    not entry["location"] or entry["location"] in places
                    for entry in p.get("schedule", [])
                ),
                "Change appointments before removing this location",
                409,
            )

    for vehicle, j in _active(w).items():
        # A detached room could otherwise carry its occupants ashore in mid-voyage.
        locked = set(_chain(previous, vehicle)) | set(
            _chain(previous, j["destination"])
        )
        locked.update(k for k in previous if _aboard(previous, k) == vehicle)
        require(
            all(
                k in places
                and all(places[k][v] == previous[k][v] for v in ("parent", "vehicle"))
                for k in locked
            ),
            "Wait for arrival before changing this journey's locations",
            409,
        )
        require(
            all(k in locked for k in places if _aboard(places, k) == vehicle),
            "Wait for arrival before boarding new locations",
            409,
        )

    zone = ZoneInfo(body.get("timezone", w["timezone"]).strip())
    routes = list(_routes(body.get("routes", w["routes"]), places, zone))
    speed = body.get("speed", w["speed"])
    require(
        type(speed) in (int, float) and 0.1 <= speed <= 1000,
        "World speed must be from 0.1 to 1000",
    )
    if speed != w["speed"]:
        real = _real()
        w.update(
            clock_world=_at(w, real).isoformat(),
            clock_real=real.isoformat(),
            speed=speed,
        )
    locations[:] = extended
    w.update(locations=locations, routes=routes)


def schedule(w, rows):
    require(isinstance(rows, list), "Expected a list of appointments")
    places = _places(w)
    result = []
    for row in rows:
        require(isinstance(row, dict))
        location = text(row.get("location", ""), 80)
        require(not location or location in places, "Unknown appointment location")
        day = text(row.get("date", ""), 10)
        if day:
            _date(day)
        mandatory = row.get("mandatory", False)
        minutes = row.get("minutes", 60)
        require(
            type(mandatory) == bool and type(minutes) == int and 1 <= minutes <= 10080,
            "Appointments must last one minute to one week",
        )
        result.append(
            dict(
                location=location,
                date=day,
                time=_clock(row.get("time")),
                minutes=minutes,
                mandatory=mandatory,
            )
        )
    return result


def appointment(w, p):
    """Mandatory first, then most recently started. Flexible entries are just advice."""
    zone = ZoneInfo(w["timezone"])
    stamp = world_now(w)
    active = []
    for entry in p.get("schedule", []):
        start = (
            _date_time(entry["date"] + "T" + entry["time"], zone)
            if entry["date"]
            else _occurrence(entry["time"], stamp, zone)
        )
        if timedelta() <= stamp - start < timedelta(minutes=entry["minutes"]):
            active.append((entry["mandatory"], start, entry))
    return max(active, key=lambda row: row[:2])[2] if active else None


def exits(w, location):
    places = _places(w)
    active = _active(w)
    result = []
    if location and location not in active and not places[location].get("isolated"):
        result.append(places[location]["parent"])
    result.extend(
        k
        for k, p in places.items()
        if p["parent"] == location and k not in active and not p.get("isolated")
    )
    return result


def move(w, p, location, admin=False):
    target = text(location, 80)
    places = _places(w)
    require(not target or target in places, "Unknown destination")
    before = p.get("location", "")
    active = _active(w)

    def aboard(key):
        ship = _aboard(places, key)
        return ship if ship in active else ""

    require(
        aboard(before) == aboard(target),
        "Wait for arrival before boarding or leaving",
        409,
    )
    require(admin or target in exits(w, before), "Choose an adjacent location")
    p["location"] = target


def available(w, p, role):
    places = _places(w)
    active = _active(w)
    aboard = _aboard(places, p.get("location", "")) if p else ""
    allowed = {"player": "players", "npc": "npcs"}.get(role)
    return [
        r
        for r in w["routes"]
        if r["vehicle"] not in active
        and places[r["vehicle"]]["parent"] == r["origin"]
        and (not r["departure"] or w["departures"].get(r["id"]) != r["departure"])
        and (role == "admin" or (allowed and r[allowed] and aboard == r["vehicle"]))
    ]


def _begin(w, r, actor, start):
    duration = timedelta(hours=r["hours"])
    require(
        duration <= datetime.max.replace(tzinfo=UTC) - start, "Journey exceeds calendar"
    )
    if r["departure"]:
        w["departures"][r["id"]] = r["departure"]
    w["journeys"].append(
        dict(
            vehicle=r["vehicle"],
            origin=r["origin"],
            destination=r["destination"],
            route=r["id"],
            actor=actor,
            start=start.isoformat(),
            end=(start + duration).isoformat(),
        )
    )


def depart(w, route_id, p, role):
    route = next((r for r in available(w, p, role) if r["id"] == route_id), None)
    require(route, "This route is unavailable", 409)
    _begin(w, route, "admin" if role == "admin" else p["id"], world_now(w))
    return w["journeys"][-1]


def tick(w, observe=None):
    """Catch up arrivals and one-shot departures in chronological order after downtime."""
    stamp = world_now(w)
    zone = ZoneInfo(w["timezone"])
    places = _places(w)
    active = _active(w)
    changed = False

    def arrive(until):
        nonlocal changed
        for key, trip in sorted(active.items(), key=lambda pair: pair[1]["end"]):
            if datetime.fromisoformat(trip["end"]) <= until:
                places[key]["parent"] = trip["destination"]
                trip["arrived"] = True
                del active[key]
                if observe:
                    observe("Arrival", datetime.fromisoformat(trip["end"]))
                changed = True

    due = []
    for route in w["routes"]:
        when = route["departure"]
        if when and w["departures"].get(route["id"]) != when:
            start = _date_time(when, zone)
            if start <= stamp:
                due.append((start, route))
    for start, r in sorted(due, key=lambda x: x[0]):
        arrive(start)
        key = r["vehicle"]
        if key not in active and places[key]["parent"] == r["origin"]:
            _begin(w, r, "schedule", start)
            active[key] = w["journeys"][-1]
            if observe:
                observe("Departure", start)
        else:
            # Missing a departure cannot dispatch the vehicle unexpectedly later.
            w["departures"][r["id"]] = r["departure"]
        changed = True
    arrive(stamp)
    return changed
