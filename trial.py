"""Isolated controlled simulation. The scheduler selects speakers, never their actions."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
import activity
import domain
from store import trial_time


def choose(d):
    # Oldest opportunity first, with one actor per place in a concurrent batch.
    selected = {}
    for p in sorted(
        d["npcs"].values(), key=lambda p: (p.get("last_free_turn", ""), p["name"])
    ):
        if domain.available_npc(p) and p["id"] not in domain.occupied(d):
            selected.setdefault(p["location"], p["id"])
    return list(selected.values())[:3]


async def settle(d, api):
    waiting = [
        p
        for p in d["npcs"].values()
        if p.get("reflect_due") and p["condition"]["state"] == "sleeping"
    ]
    for i in range(0, len(waiting), 3):
        await asyncio.gather(*(api.reflect_once(d, p) for p in waiting[i : i + 3]))


async def run(d, api):
    w = d["world"]
    e = w["experiment"]
    if e["status"] == "complete":
        return
    token = trial_time.set(w["clock_world"])
    try:
        if e["status"] == "ready":
            activity.record(d, "Experiment", "Seven-day observation started")
        e["status"] = "running"
        api.save(d)
        while e["hours"] < e["duration"]:
            await settle(d, api)
            if e["hours"] % e["step"] == 0 and e.get("last_batch") != e["hours"]:
                actors = choose(d)
                jobs = []
                e["last_batch"] = e["hours"]
                for key in actors:
                    view = api.think(d, key)
                    jobs.append(api.tasks[view["id"]])
                await asyncio.gather(*jobs)
                api.save(d)
            e["hours"] += 1
            w["clock_world"] = (
                datetime.fromisoformat(e["start"]).astimezone(timezone.utc)
                + timedelta(hours=e["hours"])
            ).isoformat()
            trial_time.set(w["clock_world"])
            api.advance_clock(d)
            api.save(d)
            await asyncio.sleep(0)
        await settle(d, api)
        e["status"] = "complete"
        activity.record(d, "Experiment", "Seven days complete", "World clock stopped")
    except asyncio.CancelledError:
        e["status"] = "paused"
        raise
    except Exception:
        logging.exception("Controlled observation paused")
        e["status"] = "paused"
        activity.record(d, "Error", "Experiment interrupted", failed=True)
    finally:
        trial_time.reset(token)
        api.save(d)
