"""One repeating solar day per local calendar day. All instants are timezone aware."""
import re
from functools import lru_cache
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from domain import require

DEFAULT = dict(sunrise="06:00", sunset="18:00", twilight=60)


def minutes(value):
    require(isinstance(value, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value),
            "Use local time in HH:MM format")
    return int(value[:2])*60 + int(value[3:])


def validate(body):
    sunrise, sunset, twilight = (body.get(k) for k in DEFAULT)
    night = (minutes(sunrise) - minutes(sunset)) % 1440
    require(night and type(twilight) is int and 0 <= twilight <= 180 and twilight*2 < night,
            "Choose different sunrise and sunset times with room for dawn and dusk")
    return dict(sunrise=sunrise, sunset=sunset, twilight=twilight)


@lru_cache(maxsize=512)
def boundary(zone, day, minute):
    # Repeated clock times occur once, on the first fold. A skipped minute
    # takes effect as soon as the local clock jumps past it.
    wall = datetime.combine(day, time(*divmod(minute, 60)))
    for offset in range(1441):
        target = wall + timedelta(minutes=offset)
        instant = target.replace(tzinfo=zone).astimezone(timezone.utc)
        if instant.astimezone(zone).replace(tzinfo=None) == target:
            return instant
    raise ValueError("Invalid calendar day")


def phase(w, stamp):
    config = w.get("daylight", DEFAULT)
    zone = ZoneInfo(w.get("timezone", "UTC"))
    local = stamp.astimezone(zone)
    now = stamp.astimezone(timezone.utc)
    rise, setting = minutes(config["sunrise"]), minutes(config["sunset"])
    edges = sorted((boundary(zone, local.date()+timedelta(days=i), minute), minute, light)
                   for i in (-2, -1, 0, 1, 2)
                   for minute, light in ((rise, True), (setting, False)))
    last, _, light = max(edge for edge in edges if edge[0] <= now)
    sunrise = next(t for t, _, day in edges if day and t > now)
    sunset = next(t for t, _, day in edges if not day and t > now)
    twilight = timedelta(minutes=config["twilight"])
    if light:
        label = "day"
    elif now - last < twilight:
        label = "dusk"
    elif sunrise - now <= twilight:
        label = "dawn"
    else:
        label = "night"
    return dict(config, daylight=light, phase=label, local=local.strftime("%H:%M"),
                next_sunrise=sunrise.isoformat(), next_sunset=sunset.isoformat())
