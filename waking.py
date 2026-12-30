"""Private, model-directed wake checks. A trigger grants an opportunity, never a choice."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import activity
import engine
import employment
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
    checks = [a["start"] for a in meetings]
    work = employment.summary(w, p)
    if (work and work["required"] and work["status"] != "break"
            and work["starts_in_minutes"] <= 30):
        # The same local start identifies the shift before and after midnight.
        local = now.astimezone(ZoneInfo(w["timezone"]))
        day = (local + timedelta(minutes=work["starts_in_minutes"])).date()
        if work["status"] != "upcoming" and local.strftime("%H:%M") < work["start"]:
            day -= timedelta(days=1)
        key = f"work:{day}T{work['start']}"
        if key not in c.get("checked_meetings", []):
            triggers.append("Required work shift starting soon or in progress")
            checks.append(key)
    return triggers, checks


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
    work = employment.summary(w, p)
    if work:
        context["work"] = work
    schema = engine._object(dict(
        hours=dict(type="number", minimum=0, maximum=240),
        reason=dict(type="string"),
    ))
    system = (
        "You are this sleeping character. Choose hours 0 to wake now, or "
        "choose 0.5 to 240 hours to continue sleeping until your next check. "
        "Choose independently based on your own preferences, fatigue (0 fully rested, "
        "100 exhausted), personal goals, daylight, appointments, work shifts and interruptions. "
        "Give a short in-character reason, not hidden reasoning. Do not speak or act. "
        "World rules: " + w.get("rules", "") + "\nCharacter rules: " + p.get("rules", "")
    )

    async def generate():
        await engine._generate(p, providers, context, schema, system, lambda _: None, log, transport)
        result = json.loads(log["response"], object_pairs_hook=engine.unique_fields)
        if not isinstance(result, dict) or set(result) != {"hours", "reason"}:
            raise ValueError("Provide only hours and reason for this wake check")
        hours, reason = result["hours"], result["reason"]
        if type(hours) not in (int, float) or not (hours == 0 or 0.5 <= hours <= 240):
            raise ValueError("Choose 0 hours to wake now or 0.5 to 240 hours to continue sleeping")
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 300:
            raise ValueError("Give a nonempty wake check reason up to 300 characters")
        reason.encode()
        return dict(rise=hours == 0, hours=hours, reason=reason.strip())

    return await engine.validated(generate, log)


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
