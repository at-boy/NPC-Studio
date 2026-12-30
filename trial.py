"""Isolated controlled simulation. The scheduler selects speakers, never their actions."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
import activity
import domain
from store import trial_time


def spent(d):
    e = d["world"].get("experiment", {})
    if e.get("step") != 0.5:
        return set()
    return set(e.get("served", [])) | {
        k for k, p in d["npcs"].items()
        if p["condition"]["state"] != "awake"
    }


def choose(d, excluded=()):
    # Oldest opportunity first, with one actor per place in a concurrent batch.
    selected = {}
    busy = domain.occupied(d) | set(excluded)
    for p in sorted(
        d["npcs"].values(), key=lambda p: (p.get("last_free_turn", ""), p["name"])
    ):
        if domain.available_npc(p) and p["id"] not in busy:
            selected.setdefault(p["location"], p["id"])
    return list(selected.values())[:3]


def reply_due(d, s):
    """Dialogue has no end turn. Each speaker gets one opportunity per trial instant."""
    return (s["status"] == "open" and s.get("reply_to") in s["active"]
            and s.get("dialogue_turns", {}).get(s["reply_to"]) != d["world"]["clock_world"])


async def resume_dialogues(d, api):
    # Active speakers remain occupied while the world clock advances. Each
    # exchange returns control once both speakers have had a chance to act.
    pending = [s for s in d["sessions"].values() if reply_due(d, s)]
    for i in range(0, len(pending), 3):
        jobs = []
        for s in pending[i:i+3]:
            if reply_due(d, s) and s["id"] not in api.tasks:
                api.launch(d["world"]["id"], s, True)
                jobs.append(api.tasks[s["id"]])
        await asyncio.gather(*jobs)


async def settle(d, api):
    waiting = [
        p
        for p in d["npcs"].values()
        if p.get("reflect_due") and p["condition"]["state"] == "sleeping"
    ]
    for i in range(0, len(waiting), 3):
        await asyncio.gather(*(api.reflect_once(d, p) for p in waiting[i : i + 3]))
    checks = list(api.wake_candidates(d))
    for i in range(0, len(checks), 3):
        await asyncio.gather(*(api.wake_once(d, p) for p in checks[i : i + 3]))


async def player_window(d, api):
    if not getattr(api, "PLAY", False):
        return
    if api.town.online(d):
        # Give players a chance to start a conversation between busy batches.
        await asyncio.sleep(10)
    # New turns, including a second offer, may arrive while waiting for a reply.
    while True:
        pending = [job for sid, job in api.tasks.items()
                   if sid in d["sessions"] and not job.done()]
        if pending:
            await asyncio.wait(pending)
        elif any(s.get("user") and s["status"]=="open" and any(
                api.quest_links.waiting(d,s,i) for i in s["active"]) for s in d["sessions"].values()):
            await asyncio.sleep(.5)
        else:
            break
    for s in d["sessions"].values():
        if (s.get("user") and not s.get("room") and s["status"]=="open"
                and not any(api.time()-api.town.seen.get(k,0) < 120 for k in s["players"])):
            domain.end(s)


async def run(d, api):
    w = d["world"]
    e = w["experiment"]
    if e["status"] == "complete":
        return
    token = trial_time.set(w["clock_world"])
    try:
        if e["status"] == "ready":
            activity.record(d, "Experiment", f"{e['duration']}-hour observation started")
        e["status"] = "running"
        api.save(d)
        while e["hours"] < e["duration"]:
            await settle(d, api)
            await resume_dialogues(d, api)
            half = e["step"] == 0.5
            if half and e["hours"]:
                while actors := choose(d, spent(d)):
                    e.setdefault("served", []).extend(actors)
                    jobs = []
                    for key in actors:
                        view = api.think(d, key)
                        jobs.append(api.tasks[view["id"]])
                    await asyncio.gather(*jobs)
                    api.save(d)
            elif not half and e["hours"] % e["step"] == 0 and e.get("last_batch") != e["hours"]:
                actors = choose(d)
                jobs = []
                e["last_batch"] = e["hours"]
                for key in actors:
                    view = api.think(d, key)
                    jobs.append(api.tasks[view["id"]])
                await asyncio.gather(*jobs)
                api.save(d)
            await player_window(d, api)
            if half:
                e["served"] = [k for k,p in d["npcs"].items() if p["condition"]["state"] != "awake"]
            e["hours"] += 0.5 if half else 1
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
        activity.record(d, "Experiment", f"{e['duration']} hours complete", "World clock stopped")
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
