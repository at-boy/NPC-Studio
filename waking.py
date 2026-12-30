"""Private, model-directed wake checks. A trigger grants an opportunity, never a choice."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import activity
import engine
import roads
import sky
import sleep


def appointments(w, p, stamp):
    zone = ZoneInfo(w["timezone"])
    today = stamp.astimezone(zone).date()
    schedule = []
    for entry in p.get("schedule", []):
        dates = [entry["date"]] if entry["date"] else [
            (today + timedelta(days=offset)).isoformat() for offset in (-1, 0, 1)
        ]
        for day in dates:
            start = roads._date_time(day + "T" + entry["time"], zone)
            if start + timedelta(minutes=entry["minutes"]) <= stamp:
                continue
            schedule.append(dict(
                start=start.astimezone(zone).isoformat(timespec="minutes"),
                location=activity.place(w, entry["location"]),
                mandatory=entry["mandatory"],
                minutes_until=round((start - stamp).total_seconds() / 60, 2),
            ))
    return sorted(schedule, key=lambda a: (a["minutes_until"], not a["mandatory"]))


def signals(w, p):
    c = p.get("condition", {})
    if c.get("state") != "sleeping" or not sleep.can_rise(w, p):
        return [], []
    now = roads.world_now(w)
    if c.get("retry_wake") and now < datetime.fromisoformat(c["retry_wake"]):
        return [], []
    triggers = list(sleep.due(w, p))
    meetings = [a for a in appointments(w, p, now)
                if a["minutes_until"] <= 30 and a["start"] not in c.get("checked_meetings", [])]
    if meetings:
        triggers.append("Appointment starting soon or in progress")
    return triggers, [a["start"] for a in meetings]


async def decide(w, p, triggers, providers, log, *, transport=None):
    now = roads.world_now(w)
    c = p["condition"]
    context = dict(
        name=p["name"], personality=p.get("personality", ""), goals=p.get("goals", ""),
        rhythm=sleep.profile(p), sky=sky.phase(w, now), local_time=activity.local(w),
        location=activity.place(w, p["location"]), aboard=sleep.aboard(w, p),
        fatigue=round(c["fatigue"], 2), sleep_hours=round(
            (now - datetime.fromisoformat(c["started"])).total_seconds()/3600, 2),
        intended_wake=c.get("wake_at"), previous_reason=c.get("wake_reason", ""),
        appointments=appointments(w, p, now)[:6], triggers=triggers,
    )
    schema = engine._object(dict(
        rise=dict(type="boolean"), hours=dict(type="number", minimum=0, maximum=240),
        reason=dict(type="string"),
    ))
    system = (
        "You are this sleeping character. You may wake now (rise true, hours 0) or "
        "continue sleeping (rise false, hours until your next check, 0.5 to 240). "
        "Choose independently based on your own preferences, fatigue (0 fully rested, "
        "100 exhausted), personal goals, daylight, appointments and interruptions. "
        "Give a short in-character reason, not hidden reasoning. Do not speak or act. "
        "World rules: " + w.get("rules", "") + "\nCharacter rules: " + p.get("rules", "")
    )
    await engine._generate(p, providers, context, schema, system, lambda _: None, log, transport)
    result = json.loads(log["response"])
    if (not isinstance(result, dict) or set(result) != {"rise", "hours", "reason"}
            or type(result["rise"]) is not bool or type(result["hours"]) not in (int, float)
            or not (result["hours"] == 0 if result["rise"] else 0.5 <= result["hours"] <= 240)
            or not isinstance(result["reason"], str) or not 1 <= len(result["reason"].strip()) <= 300):
        raise ValueError("Invalid wake choice")
    result["reason"].encode()
    return result


def display_condition(w, p):
    """Keep the original plan intact when it falls inside a protected sleep window."""
    c = dict(p.get("condition", {}))
    if c.get("state") != "sleeping" or not c.get("wake_at"):
        return c
    stamp = max(roads.world_now(w), datetime.fromisoformat(c["wake_at"]))
    kind = sleep.profile(p)["kind"]
    if kind in ("nocturnal", "daylight"):
        phase = sky.phase(w, stamp)
        if phase["daylight"] == (kind == "nocturnal"):
            c["next_allowed_check"] = phase["next_sunset" if kind == "nocturnal" else "next_sunrise"]
    return c
