import movement
import awareness
import dialogue
import employment
import asyncio, sys, activity, trial
import catalog, commissions, lore
import quests, quest_links, routing, accounts, sky, waking
import re
from store import trial_time
from fastapi import Depends
import base64
import fcntl
from functools import lru_cache
import hashlib
import logging
import json
import os
import secrets
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from pathlib import Path
from time import time

import engine, estate, goods, life, sleep, experience
from domain import stock, stack_ids, available_npc
import community as town
import roads
from fastapi import HTTPException
import scenery
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from domain import (
    apply,
    create_session,
    end,
    find_user,
    inventory,
    message,
    occupied,
    person,
    require,
    text,
    trade,
)
from store import Store, character, documents, founding, new_world, now, read, uid

LAB = os.getenv("STUDIO_TRIAL") == "1"
PLAY = os.getenv("STUDIO_TRIAL_PLAY") == "1"
COOKIE = "studio_trial" if LAB else "studio"
WEB = Path(__file__).parent / "web"
BASE = "/api/v1/worlds"
W = BASE + "/{wid}"
A = W + "/admin"
DEFAULT = dict(
    provider="llama.cpp",
    llama_model="live-qwen35",
    ollama_model="hf.co/Qwen/Qwen3-4B-GGUF:Q4_K_M",
)
tasks, streams, automatic, tokens, failures = {}, {}, set(), {}, {}
cache = {}
reviews = {}
wake_checks = set()
background = set()


def linked_exchanges(d, extra):
    """Index auxiliary model calls in the same commit as their parent turn."""
    def collect(parent):
        for field in ("rejected", "sleep_plan"):
            child = parent.pop(field, None)
            if child is None:
                continue
            key = uid()
            child.update({k: parent[k] for k in ("npc","session","time","world_time") if k in parent})
            child.update(id=key, parent_log=parent["id"])
            parent[field + "_log"] = key
            collect(child)
            d["logs"][key] = {k: child[k] for k in ("id","npc","time","session","status","purpose")}
            extra[f"worlds/{d['world']['id']}/model-logs/{key}.json"] = child

    for path, log in list(extra.items()):
        if "/model-logs/" in path:
            collect(log)


def save(d, extra=None):
    key = d["world"]["id"]
    if d.get("quests") or d["world"].get("commissions"):
        quests.advance(d)
    if extra:
        linked_exchanges(d, extra)
    movement.capture(d)
    files = documents(d)
    old = cache.get(key, {})
    db.commit(
        {
            **{k: v for k, v in files.items() if k not in old or old[k] != v},
            **(extra or {}),
        }
    )
    # Trace entries are immutable. Each document pass creates fresh page lists.
    cache[key] = {k: v if "/movements/" in k else deepcopy(v) for k,v in files.items()}
    worlds[key] = d


def password(value, salt):
    return hashlib.pbkdf2_hmac("sha256", value.encode(), salt.encode(), 600000).hex()


def change(value):
    salt = uid()
    db.commit(
        {"config/authentication.json": dict(salt=salt, hash=password(value, salt))}
    )
    tokens.clear()


def auth(req):
    require(
        tokens.get(req.cookies.get(COOKIE), 0) > time(),
        "Sign in as administrator",
        401,
    )


def get(wid):
    require(wid in worlds, "Unknown world", 404)
    d = worlds[wid]
    advance_clock(d)
    return d


def session(d, sid):
    require(sid in d["sessions"], "Unknown session", 404)
    return d["sessions"][sid]


def view(s):
    sid = s["id"]
    return dict(
        s,
        busy=sid in tasks,
        running=sid in automatic,
        partial=dict(streams.get(sid, {})),
    )


def expire_replies(d):
    changed = False
    for s in d["sessions"].values():
        if s.get("deferred_leave") and s["status"]=="open" and s["id"] not in tasks:
            changed |= quest_links.finish_departures(d,s)
    if changed:
        save(d)


async def reply_timer():
    while True:
        await asyncio.sleep(.5)
        for d in worlds.values():
            token = trial_time.set(d["world"]["clock_world"]) if LAB else None
            try:
                expire_replies(d)
            finally:
                if token is not None:
                    trial_time.reset(token)


def expire():
    limit = int(os.getenv("IDLE_MINUTES", "60")) * 60
    for d in worlds.values():
        for s in d["sessions"].values():
            if (
                limit > 0 and not LAB and not s.get("reply_to")
                and s["status"] == "open"
                and s["id"] not in tasks
                and not any(quest_links.waiting(d,s,i) for i in s["active"])
                and time() - datetime.fromisoformat(s["updated"]).timestamp() > limit
            ):
                end(s)
                save(d)


def release(d, key):
    for s in d["sessions"].values():
        if s["status"] != "open" or s.get("narrator"):
            continue
        if key in s["active"] or (key in s["players"] and not s.get("public")):
            job = tasks.get(s["id"])
            if job and job is not asyncio.current_task():
                job.cancel()
            end(s)


def relocate(d, p, location, admin=False):
    old = p.get("location", "")
    require(
        isinstance(location, str) and estate.allowed(d, p, location),
        "A home requires an invitation",
        409,
    )
    require(
        p.get("condition", {}).get("state") != "sleeping",
        "Cannot move a sleeping resident",
        409,
    )
    roads.move(d["world"], p, location, admin)
    if old != p["location"]:
        p["revision"] = uid()
        release(d, p["id"])
        movement.capture(d, "Relocation" if admin else "Move")
        if p["id"] in d["npcs"]:
            activity.record(
                d,
                "Movement",
                "Relocated to " + activity.place(d["world"], location),
                "Placement or mandatory appointment",
                p=p,
                location=old,
                destination=location,
            )


def reconcile(d):
    for key in estate.reconcile(d):
        release(d, key)


def resident(d, b):
    key = text(b.get("id"), 100, True)
    require(key in d["npcs"], "Unknown character")
    return d["npcs"][key]


async def review(d, p, section, b):
    w = d["world"]
    wid = w["id"]
    key = p["id"]
    require(key not in reviews, "Already generating", 409)
    require(key not in occupied(d), "Finish the conversation first", 409)
    if section == "reflect":
        require(
            not available_npc(p) and p["status"] == "released", "Requires sleep", 409
        )
        p["reflect_due"] = False
    else:
        require(p["status"] == "draft" or available_npc(p), "Resident is sleeping", 409)
    reviews[key] = asyncio.current_task()
    log = dict(
        id=uid(), npc=key, session="", time=now(), world_time=activity.local(w), purpose=section, status="cancelled"
    )
    try:
        snapshot = deepcopy(p)
        version = p.get("revision")
        context = dict(
            world=deepcopy(w),
            npcs={k: dict(id=k, name=q["name"]) for k, q in d["npcs"].items()},
            users={k: dict(id=k, name=q["name"]) for k, q in d["users"].items()},
        )
        context["npcs"][key] = snapshot
        if section == "reflect":
            result = await sleep.reflect(context, snapshot, routing.plan(providers, "reflection"), log)
        else:
            result = await estate.propose(
                context, snapshot, b.get("parent", ""), routing.plan(providers, "authoring"), log
            )
        require(
            d["npcs"][key] is p
            and p.get("revision") == version
            and key not in occupied(d),
            "Character changed during generation",
            409,
        )
        if section == "reflect":
            require(not available_npc(p), "Character woke during review", 409)
            for field in (
                "memories",
                "important",
                "important_groups",
                "relationships",
                "relationship_groups",
                "archive",
                "reflection_cursor",
            ):
                if field in snapshot:
                    p[field] = snapshot[field]
        else:
            part = b.get("part")
            if part:
                require(
                    part in ("items", "description") and p.get("proposal"),
                    "Generate a full proposal first",
                )
                old = p["proposal"]
                if part == "items":
                    result = dict(old, items=result["items"])
                else:
                    result["items"] = old["items"]
            p["proposal"] = result
        p["revision"] = uid()
        log.update(status="complete", decision=result)
        return result
    except Exception as error:
        log.update(status="failed", error=str(error))
        if isinstance(error, HTTPException):
            raise
        raise HTTPException(
            502, "Generation failed. See administrator logs."
        ) from error
    finally:
        reviews.pop(key, None)
        d["logs"][log["id"]] = {
            k: log[k] for k in ("id", "npc", "time", "session", "status", "purpose")
        }
        success = log["status"] == "complete"
        if section == "reflect":
            summary = (
                "Reviewed memories"
                if log.get("decision", {}).get("reflect")
                else "Retained memories"
            )
            if not success:
                summary = "Review interrupted"
            activity.record(
                d,
                "Memory review",
                summary,
                log["status"],
                p=p,
                log=log["id"],
                failed=not success,
            )
        else:
            activity.record(
                d,
                "Home",
                "Home proposal",
                log["status"],
                p=p,
                log=log["id"],
                failed=not success,
            )
        save(d, {f"worlds/{wid}/model-logs/{log['id']}.json": log})


async def reflect_once(d, p):
    try:
        await review(d, p, "reflect", {})
    except HTTPException:
        logging.warning("Sleep reflection skipped or failed for %s", p["id"])


def wake_candidates(d):
    for p in d["npcs"].values():
        key = p["id"]
        if (p.get("status") == "released" and key not in reviews
                and key not in d.get("_remembering", ()) and waking.signals(d["world"], p)[0]):
            yield p


async def wake_once(d, p):
    w, key = d["world"], p["id"]
    triggers, meetings = waking.signals(w, p)
    if not triggers or key in reviews or key in occupied(d):
        return
    reviews[key] = asyncio.current_task()
    wake_checks.add(key)
    version = p.get("revision")
    c = p["condition"]
    log = dict(id=uid(), npc=key, session="", time=now(), world_time=activity.local(w),
               purpose="wake", status="cancelled", triggers=triggers)
    summary = "Wake check interrupted"
    try:
        choice = await waking.decide(deepcopy(w), deepcopy(p), triggers,
                                     routing.plan(providers, "autonomous"), log)
        require(d["npcs"].get(key) is p and p.get("revision") == version
                and p["condition"] is c and sleep.can_rise(w, p),
                "Sleep changed during wake check", 409)
        sleep.resolve(w, p, **choice)
        c.pop("retry_wake", None)
        c["checked_meetings"] = (c.get("checked_meetings", []) + meetings)[-32:]
        p["revision"] = uid()
        if choice["rise"]:
            summary = "Woke up"
            p.pop("idle_since", None)
            # A sleeper's slot was reserved at the end of the prior trial step.
            served = w.get("experiment", {}).get("served", [])
            if key in served:
                served.remove(key)
        else:
            summary = "Chose to keep sleeping"
        log.update(status="complete", decision=choice)
    except Exception as error:
        log.update(status="failed", error=str(error))
        summary = "Wake check failed"
        if p.get("revision") == version and c["state"] == "sleeping":
            c["retry_wake"] = (roads.world_now(w) + timedelta(minutes=5)).isoformat()
    finally:
        reviews.pop(key, None)
        wake_checks.discard(key)
        d["logs"][log["id"]] = {k: log[k] for k in ("id", "npc", "time", "session", "status", "purpose")}
        activity.record(d, "Sleep", summary, ", ".join(triggers) + "\n" +
                        log.get("decision", {}).get("reason", log["status"]),
                        p=p, location=p["location"], log=log["id"], failed=log["status"]!="complete")
        save(d, {f"worlds/{w['id']}/model-logs/{log['id']}.json": log})
    if c["state"] == "awake":
        advance_clock(d)


def advance_clock(d):
    w = d["world"]
    old = len(w["journeys"])
    underway = {i for i, j in enumerate(w["journeys"]) if not j.get("arrived")}
    changed = movement.tick(d)
    for i, j in enumerate(w["journeys"]):
        if i >= old:
            activity.record(
                d,
                "Travel",
                activity.place(w, j["vehicle"]) + " departed",
                activity.place(w, j["destination"]),
                location=j["origin"],
                destination=j["destination"],
            )
        if j.get("arrived") and (i >= old or i in underway):
            activity.record(
                d,
                "Travel",
                activity.place(w, j["vehicle"]) + " arrived",
                activity.place(w, j["destination"]),
                location=j["destination"],
            )
    for p in d["npcs"].values():
        if p.get("status") == "draft":
            continue
        waiting = any(s["status"]=="open" and p["id"] in s["active"] and quest_links.waiting(d,s,p["id"])
                      for s in d["sessions"].values())
        if p["condition"].get("wake_requested") and not sleep.aboard(w, p):
            p["condition"].pop("wake_requested")
            p["revision"] = uid()
            changed = True
        before = p["location"], available_npc(p)
        previous = p["condition"]["state"]
        if sleep.advance(w, p):
            state = p["condition"]["state"]
            if previous != state:
                summary = (
                    "Fell asleep · " + p["sleep_history"][-1].get("cause", "exhaustion")
                    if state == "sleeping"
                    else ("Woke up" if previous == "sleeping" else "Finished resting")
                )
                activity.record(
                    d,
                    "Rest" if previous == "resting" else "Sleep",
                    summary,
                    f"Fatigue {p['condition']['fatigue']:.0f}%",
                    p=p,
                    location=before[0],
                    destination=p["location"],
                )
            elif before[0] != p["location"]:
                activity.record(
                    d,
                    "Movement",
                    "Returned home after arrival",
                    p=p,
                    location=before[0],
                    destination=p["location"],
                )
            changed = True
            if before[0] != p["location"]:
                movement.capture(d, "Sleep")
            if before != (p["location"], available_npc(p)):
                p["revision"] = uid()
                release(d, p["id"])
        if waiting or not available_npc(p):
            continue
        appt = roads.appointment(w, p)
        if appt and appt["mandatory"] and p["location"] != appt["location"]:
            try:
                relocate(d, p, appt["location"], True)
                changed = True
            except HTTPException as error:
                if error.status_code != 409:
                    raise
    if not changed and w.get("commissions") and not w.get("experiment"):
        before = [(q["id"],q["status"]) for q in d.get("quests",{}).values()]
        commissions.sync(d)
        changed = before != [(q["id"],q["status"]) for q in d["quests"].values()]
    if changed:
        reconcile(d)
        save(d)


def think(d, actor=None):
    w = d["world"]
    busy = occupied(d)
    free = [
        p
        for p in d["npcs"].values()
        if available_npc(p)
        and (p.get("condition", {}).get("state") != "resting")
        and p["id"] not in busy
        and p["id"] not in reviews
        and (not actor or p["id"] == actor)
    ]
    require(free, "No free NPCs", 409)
    p = min(free, key=lambda n: n.get("last_free_turn", ""))
    key = p["id"]
    p.pop("idle_since", None)
    p["last_free_turn"] = now()
    # Reserve one actor without creating a fictitious player.
    s = dict(
        id=uid(),
        user="",
        username="",
        players=[],
        npcs=[key],
        active=[key],
        ambient=True,
        public=True,
        location=p["location"],
        location_name=town.label(w, p["location"]),
        narrator=False,
        status="open",
        round=0,
        max_rounds=1,
        created=now(),
        updated=now(),
        error="",
        messages=[],
        offers=[],
        departures={},
        topic="",
        witnesses=[],
    )
    d["sessions"][s["id"]] = s
    save(d)
    launch(w["id"], s)
    return view(s)


def dispatch_idle(d):
    """Offer one decision after a full idle interval. Never catch up in bursts."""
    w = d["world"]
    stamp = roads.world_now(w)
    unavailable = occupied(d) | set(reviews)
    blocked = set()
    for key, p in d["npcs"].items():
        if (not w["autonomous"] or key in unavailable or not available_npc(p)
                or p["condition"]["state"] != "awake"):
            p.pop("idle_since", None)
            blocked.add(key)
            continue
        since = datetime.fromisoformat(p.setdefault("idle_since", stamp.isoformat()))
        if since > stamp:
            p["idle_since"] = stamp.isoformat()
        if (stamp - since).total_seconds() < 60 * w.get("idle_minutes", 30):
            blocked.add(key)
    running = [d["sessions"][k] for k in tasks.keys() & d["sessions"].keys()]
    rooms = {s["location"] for s in running if s.get("ambient") or s.get("reply_to")}
    blocked.update(k for k, p in d["npcs"].items() if p.get("location") in rooms)
    if w["speed"] <= 0 or not w["autonomous"] or len(running) >= 3:
        return
    for actor in trial.choose(d, blocked)[:3-len(running)]:
        think(d, actor)


async def cleanup():
    while True:
        await asyncio.sleep(1)
        for wid, d in list(worlds.items()):
            try:
                advance_clock(d)
                w = d["world"]
                if not reviews:
                    sleeper = next(
                        (
                            p
                            for p in d["npcs"].values()
                            if p.get("reflect_due")
                            and p["condition"]["state"] == "sleeping"
                        ),
                        None,
                    )
                    operation = reflect_once
                    if not sleeper and (w["speed"] > 0 or any(
                            n["condition"].get("wake_requested") for n in d["npcs"].values() if n.get("condition"))):
                        sleeper = next((p for p in wake_candidates(d) if w["speed"] > 0
                                        or p["condition"].get("wake_requested")), None)
                        operation = wake_once
                    if sleeper:
                        worker = asyncio.create_task(operation(d, sleeper))
                        background.add(worker)
                        worker.add_done_callback(background.discard)
                dispatch_idle(d)
            except Exception:
                logging.exception("World clock failed")
        expire()


@asynccontextmanager
async def lifespan(app):
    global db, worlds, providers, players
    root = Path(os.getenv("STUDIO_DATA", "data"))
    # Check before startup recovery or migrations can write to a mistaken mount.
    if LAB:
        manifests = list(root.glob("worlds/*/world.json"))
        if manifests != [root / "worlds/default/world.json"]:
            raise RuntimeError("Use a prepared observation copy")
        source = read(manifests[0])
        if not source.get("experiment") or source.get("speed") != 0:
            raise RuntimeError("Refusing to run an experiment on regular world data")
    elif any(read(path).get("experiment") for path in root.glob("worlds/*/world.json")):
        raise RuntimeError("An observation copy requires STUDIO_TRIAL=1")
    root.mkdir(exist_ok=True, parents=True)
    lock = (root / ".writer.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    db = Store(root)
    players = accounts.Accounts(db)
    cache.clear()
    town.seen.clear()
    tokens.clear()
    worlds = db.load()
    providers = read(db.root / "config/providers.json", DEFAULT.copy())
    if "routing" in providers:
        providers["routing"] = routing.validate(providers["routing"])
    if (
        not (db.root / "config/authentication.json").exists()
        or os.getenv("RESET_PASSWORD") == "1"
    ):
        value = secrets.token_urlsafe(18)
        change(value)
        print("NPC Studio initial admin password:", value, flush=True)
    if not worlds:
        save(founding())
    for d in worlds.values():
        town.initialize(d)
        life.initialize(d)
        movement.capture(d)
        reconcile(d)
        advance_clock(d)
        save(d)
    db.commit({"config/providers.json": providers})
    expire()
    if LAB:
        assert (
            set(worlds) == {"default"}
            and worlds["default"]["world"]["speed"] == 0
            and "experiment" in worlds["default"]["world"]
        )
        worker = asyncio.create_task(
            trial.run(worlds["default"], sys.modules[__name__])
        )
    else:
        for wid, d in worlds.items():
            for s in d["sessions"].values():
                if s["status"] == "open" and s.get("reply_to") and not s.get("paused"):
                    launch(wid, s, True)
        worker = asyncio.create_task(cleanup())
    reply_worker = asyncio.create_task(reply_timer())
    yield
    jobs = [reply_worker,worker, *tasks.values(), *background]
    for job in jobs:
        job.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)
    lock.close()


app = FastAPI(title="NPC Studio", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB))


@app.middleware("http")
async def boundary(request: Request, call_next):
    if LAB and request.url.path.startswith("/api/"):
        path = request.url.path
        allowed = (
            request.method == "GET"
            and (path == BASE or path.startswith(BASE + "/default/admin/"))
        ) or (
            request.method == "POST"
            and path in ("/api/v1/admin/login", "/api/v1/admin/logout")
        )
        if PLAY:
            suffix = path.removeprefix(BASE+"/default/")
            allowed = allowed or (
                request.method=="GET" and (suffix=="state" or re.fullmatch(r"sessions/[a-f0-9]{24}/messages",suffix))
                or request.method=="POST" and (
                    suffix in {"quests","lore","admin/commissions","admin/knowledge","admin/discoveries","admin/quests","admin/reoffer","admin/resolve","admin/providers","admin/items","admin/grant","admin/accounts","admin/rhythm","admin/workplaces","admin/daylight","account/login","account/register","account/logout","account/change","account/reset","sessions","move","interact","wake","visit","depart"}
                    or re.fullmatch(r"sessions/[a-f0-9]{24}/(messages|trade|cancel|end)",suffix)
                    or re.fullmatch(r"quests/[a-f0-9]{24}/(accept|decline|abandon|claim|handoff|delegate)",suffix)
                )
            )
        if not allowed:
            return JSONResponse({"detail": "Read-only observation world"}, 403)
    if request.url.path.startswith("/api/"):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Origin denied"}, 403)
        if (
            request.method == "POST"
            and request.headers.get("content-type", "").split(";")[0]
            != "application/json"
        ):
            return JSONResponse({"detail": "Use application/json"}, 415)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path in ("/", "/admin", "/watch", "/play"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'"
        )
    return response


@app.get("/play")
async def play():
    require(LAB and PLAY, "Player access unavailable", 404)
    return FileResponse(WEB / "index.html")


async def player_clock():
    if not LAB:
        yield
        return
    w = worlds["default"]["world"]
    e = w["experiment"]
    require(PLAY and e["status"] == "running" and e["hours"] < e["duration"],
            "This trial is not accepting player turns", 409)
    token=trial_time.set(w["clock_world"])
    try:
        yield
    finally:
        trial_time.reset(token)


def player_marker(d, user, key, label):
    if LAB and PLAY:
        e = d["world"]["experiment"]
        if key not in e:
            e[key] = e["hours"]
            activity.record(d, "Experiment", label, user["name"], location=user["location"])


@app.get("/watch")
async def watch():
    require(LAB, "Observation unavailable", 404)
    return FileResponse(WEB / "watch.html")


@app.get("/watch/state")
async def watch_state():
    require(LAB, "Observation unavailable", 404)
    d = worlds["default"]
    return activity.snapshot(d, occupied(d) | set(reviews))


@app.get("/")
async def home():
    if LAB:
        return FileResponse(WEB / "watch.html")
    return FileResponse(WEB / "index.html")


@app.get("/admin")
async def dashboard():
    return FileResponse(WEB / "admin.html")


@app.post("/api/v1/admin/{operation}")
async def credentials(operation: str, b: dict, req: Request, response: Response):
    if operation == "logout":
        tokens.pop(req.cookies.get(COOKIE), None)
        response.delete_cookie(COOKIE)
        return {}
    value = text(b.get("password"), 256, True)
    if operation == "login":
        ip = req.client.host
        failed = failures[ip] = [t for t in failures.get(ip, []) if time() - t < 60]
        require(len(failed) < 8, "Wait a minute before trying again", 429)
        record = read(db.root / "config/authentication.json")
        if not secrets.compare_digest(record["hash"], password(value, record["salt"])):
            failed.append(time())
            require(False, "Incorrect password", 401)
        failures.pop(ip, None)
    elif operation == "password":
        auth(req)
        require(len(value) >= 10, "Use at least ten characters")
        change(value)
        response.delete_cookie(COOKIE)
        return {}
    else:
        require(False, "Unknown operation", 404)
    token = secrets.token_urlsafe(32)
    tokens[token] = time() + 43200
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=43200)
    return {}


@app.get(BASE)
async def listing():
    return [dict(id=k, name=d["world"]["name"]) for k, d in worlds.items()]


@app.post(BASE)
async def create(b: dict, req: Request):
    auth(req)
    key = uid()
    name = text(b.get("name"), 100, True)
    d = new_world(key, name)
    roads.init(d["world"])
    town.initialize(d)
    life.initialize(d)
    save(d)
    return dict(id=key, name=name)


@app.get(W + "/state")
async def state(wid: str, req: Request, username: str = ""):
    if username:
        players.check(worlds_for_login(wid), req, username)
    d = get(wid)
    u = find_user(d, username)
    if u:
        town.seen[u["id"]] = time()
    busy = occupied(d)
    w = d["world"]
    return dict(
        world=life.public_world(d, u, town.world_view(w, u)),
        opening_hours=employment.openings(d, u["location"]) if u else [],
        items=goods.visible(d, u) if u else [],
        actions=goods.options(d, u) if u else {},
        players=[
            dict(id=q["id"], name=q["name"], location=q["location"])
            for q in town.online(d)
            if u and q != u and q["location"] == u["location"]
        ],
        objects=w["objects"],
        user=dict(u,stock=stock(d,u),stack_ids=stack_ids(d,u)) if u else u,
        lore=personal_lore(d,u) if u else {},
        quests=quest_links.journals(d,u["id"]) if u else [],
        quest_options=quest_links.options(d,u) if u else {},
        npcs=[
            dict(
                **{
                    k: p[k]
                    for k in ("id", "name", "description", "inventory", "portrait")
                },
                stock=stock(d,p),
                busy=p["id"] in busy or not available_npc(p),
                sleeping=not available_npc(p),
                resting=p["condition"]["state"] == "resting",
                can_wake=bool(u and life.can_wake(w, p)),
            )
            for p in d["npcs"].values()
            if p["status"] == "released"
            and (
                (not u and not estate.owner(w, p["location"]))
                or (u and p["location"] == u["location"])
            )
        ],
        sessions=[
            town.display(d, s, u, view)
            for s in d["sessions"].values()
            if town.allowed(s, u)
        ],
    )


def exchange_times(record, path, trial_mode):
    # Older trial time came from the simulated clock. Ordinary servers used UTC.
    world = record.get("world_time") or (record.get("time") if trial_mode else None)
    if not world:
        try:
            content = record["request"]["messages"][-1]["content"]
            local = json.loads(content)["world"]["scene"]["local_time"]
            if datetime.fromisoformat(local).tzinfo is not None:
                world = local
        except (KeyError, IndexError, TypeError, ValueError):
            pass
    real = record.get("real_time") or (None if trial_mode else record.get("time"))
    source = "request" if real else None
    if not real:
        event = record.get("final_event") or {}
        try:
            if event.get("created_at"):
                stamp = datetime.fromisoformat(event["created_at"])
                if stamp.tzinfo is None:
                    raise ValueError
            else:
                stamp = datetime.fromtimestamp(event["created"], timezone.utc)
            real, source = stamp.isoformat(), "provider"
        except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError):
            if path.is_file():
                real = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
                source = "saved"
    return dict(world_time=world, real_time=real, real_time_source=source)


@lru_cache(maxsize=16384)
def exchange_summary(path, trial_mode):
    # Exchange files are immutable after commit. Never rewrite historical logs.
    try:
        record = read(path, {})
        return dict(**routing.summary(record), metrics=engine.metrics_for(record), **exchange_times(record, path, trial_mode))
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        logging.warning("Invalid model statistics in %s", path)
        return {}


def log_summary(wid, row):
    path = db.root / f"worlds/{wid}/model-logs/{row['id']}.json"
    return dict(row, **exchange_summary(path, LAB))


def character_board(d):
    """Report observable activity without sending transcripts, portraits or model logs."""
    roster = d["npcs"]
    sessions = {key: s for s in d["sessions"].values() if s["status"] == "open"
                for key in s["active"]}
    latest = {}
    for event in reversed(d.get("timeline", [])):
        key = event.get("npc")
        if key in roster and key not in latest:
            latest[key] = {k: event[k] for k in ("at", "summary", "failed") if k in event}
            if len(latest) == len(roster):
                break

    def current(key, n):
        state = n.get("condition", {}).get("state")
        if key in reviews:
            if key in wake_checks:
                return "Deciding whether to wake"
            return "Reflecting during sleep" if state == "sleeping" else "Designing a home"
        if n.get("status") == "draft":
            return "Draft"
        if key in d.get("_remembering", ()):
            return "Updating memories"
        if state in ("sleeping", "resting"):
            return state.capitalize()
        s = sessions.get(key)
        if not s:
            return "Idle"
        if s.get("ambient"):
            return "Deciding what to do" if s["id"] in tasks else "Waiting for a turn"
        peers = [person(d, i)["name"] for i in s["active"] + s["players"]
                 if i != key and person(d, i)]
        if quest_links.waiting(d, s, key):
            return "Waiting for a quest response"
        if s["id"] in tasks:
            verb = "Listening to" if s.get("reply_to", key) != key else "Preparing a reply to"
        else:
            verb = "In conversation with"
        return verb + " " + ", ".join(peers) if peers else "In public chat"

    journal = {key: dict(total=0, active=0) for key in roster}
    for quest in d.get("quests", {}).values():
        for key in {quest.get("assignee"), quest.get("issuer")} & journal.keys():
            journal[key]["total"] += 1
            if key == quest["assignee"] and quest["status"] == "active":
                journal[key]["active"] += 1
    counts = {key: sum(n.get("inventory", {}).values()) for key, n in roster.items()}
    for item in d.get("items", {}):
        root = list(goods._chain(d["items"], item))[-1]["holder"]
        if root.startswith("person:") and root[7:] in counts:
            counts[root[7:]] += 1
    w = d["world"]
    return dict(at=activity.local(w), sky=sky.phase(w, roads.world_now(w)), trial=w.get("experiment", {}).get("status"),
                rows=[dict(id=k, name=n["name"], status=n.get("status"),
                           current=current(k, n), last=latest.get(k), rhythm=sleep.profile(n),
                           work=employment.summary(w, n),
                           location=activity.place(w, n.get("location", "")),
                           condition=waking.display_condition(w, n), inventory=counts[k], quests=journal[k], plan=n.get("plan",""),
                           appointments=len(n.get("schedule", [])),
                           memories=len(n.get("memories", [])),
                           relationships=len(n.get("relationships", {})))
                      for k, n in roster.items()])


@app.get(A + "/movements")
async def movement_history(wid: str, req: Request, since: int = 0):
    auth(req)
    d = worlds_for_login(wid)
    require(0 <= since <= d["movements"]["count"], "Refresh the map", 409)
    return movement.view(d, since)


@app.get(A + "/characters")
async def character_status(wid: str, req: Request):
    auth(req)
    return character_board(worlds_for_login(wid))


@app.get(A + "/state")
async def manage(wid: str, req: Request):
    auth(req)
    d = get(wid)
    busy = occupied(d)
    return dict(
        world=d["world"],
        timeline=d.get("timeline", []),
        character_board=character_board(d),
        rhythm_editable=not LAB or PLAY,
        quest_resolution_enabled=not LAB or PLAY,
        grant_enabled=not LAB or (PLAY and d["world"]["experiment"]["status"]=="running" and d["world"]["experiment"]["hours"] < d["world"]["experiment"]["duration"]),
        trial_mode=LAB,
        phase18=commissions.admin(d),
        quests=quests.admin(d),
        quest_options=quest_links.options(d),
        local_time=scenery.current(d["world"], roads.world_now(d["world"]))[
            "local_time"
        ],
        objects=d["world"]["objects"],
        items=list(d["items"].values()),
        providers=dict(providers, routing=providers.get("routing") or routing.defaults(providers)),
        routing_editable=not LAB or PLAY,
        accounts=players.overview(d),
        accounts_editable=not LAB or PLAY,
        users=list(d["users"].values()),
        npcs=[dict(p, busy=p["id"] in busy, condition=waking.display_condition(d["world"], p)) for p in d["npcs"].values()],
        logs=[log_summary(wid, row) for row in d["logs"].values()],
        sessions=[town.display(d, s, None, view) for s in d["sessions"].values()],
    )


@app.get(A + "/logs/{key}")
async def log(wid: str, key: str, req: Request):
    auth(req)
    require(key in get(wid)["logs"], "Missing log", 404)
    path = db.root / f"worlds/{wid}/model-logs/{key}.json"
    record = read(path)
    return {**record, "metrics": engine.metrics_for(record), **exchange_times(record, path, LAB)}


def worlds_for_login(wid):
    require(wid in worlds, "Unknown world", 404)
    return worlds[wid]


@app.post(W + "/account/{op}")
async def account(wid: str, op: str, b: dict, req: Request, response: Response):
    d = worlds_for_login(wid)
    result = players.handle(d, op, b, req, response)
    if op in ("login", "reset") and not result["reset"]:
        u = d["users"][result["id"]]
        town.seen[u["id"]] = time()
        if LAB and PLAY and d["world"]["experiment"]["status"] == "running":
            async with asynccontextmanager(player_clock)():
                player_marker(d, u, "player_from", "First player entered " + d["world"]["name"])
                save(d)
    return result


async def signed_player(wid: str, req: Request):
    body = await req.json()
    require(isinstance(body, dict))
    players.check(worlds_for_login(wid), req, body.get("username"))


def edit_npc(d, b):
    key = b.get("id")
    if key:
        require(isinstance(key, str) and key in d["npcs"], "Unknown character")
        require(
            not any(
                s["id"] in tasks and key in s["active"] for s in d["sessions"].values()
            ),
            "Wait for this round to finish or cancel it before editing.",
            409,
        )
        p = deepcopy(d["npcs"][key])
        require(
            not b.get("revision") or b["revision"] == p.get("revision"),
            "Character changed. Reload first.",
            409,
        )
    else:
        p = character("", "/static/portraits/1.svg")
        p["status"] = "draft"
        if b.get("sleepless") is True:
            p["rhythm"] = dict(kind="sleepless")
    p["name"] = text(b.get("name"), 100, True)
    for k in (
        "description",
        "personality",
        "backstory",
        "knowledge",
        "rules",
        "goals",
        "foundational",
        "model",
    ):
        p[k] = text(b.get(k, p[k]), 16000)
    p["provider"] = b.get("provider", p["provider"])
    require(p["provider"] in ("", "llama.cpp", "ollama"))
    p["private"] = b.get("private", p["private"])
    require(type(p["private"]) == bool)
    portrait = b.get("portrait") or p["portrait"]
    if portrait not in [f"/static/portraits/{i}.svg" for i in range(1, 4)]:
        require(
            isinstance(portrait, str)
            and len(portrait) < 5000000
            and portrait.startswith(
                (
                    "data:image/png;base64,",
                    "data:image/jpeg;base64,",
                    "data:image/webp;base64,",
                )
            ),
            "Choose a PNG, JPEG or WebP under 3 MB",
        )
        try:
            base64.b64decode(portrait.split(",")[1], validate=True)
        except ValueError:
            require(False, "Invalid portrait")
    p["portrait"] = portrait
    p["inventory"] = inventory(d, b.get("inventory", p["inventory"]))
    relations = b.get("relationships", p["relationships"])
    require(
        isinstance(relations, dict)
        and all(person(d, i) and i != p["id"] for i in relations)
    )
    p["relationship_groups"] = {
        i: group
        for i, group in p.get("relationship_groups", {}).items()
        if i in relations and text(relations[i]) == text(p["relationships"].get(i, ""))
    }
    if key and p["goals"] != text(d["npcs"][key]["goals"], 16000):
        p.pop("goal_group", None)
    p["relationships"] = {i: text(v) for i, v in relations.items()}
    memories = b.get("memories", p["memories"])
    require(isinstance(memories, list))
    updated = []
    for m in memories:
        require(
            isinstance(m, dict)
            and isinstance(m.get("participants"), list)
            and all(isinstance(i, str) and person(d, i) for i in m["participants"])
        )
        updated.append(
            dict(
                text=text(m.get("text"), 8000, True),
                participants=m["participants"],
                session=text(m.get("session", "")),
                time=text(m.get("time", now())),
            )
        )
    old = {
        (m["session"], m["time"], tuple(m["participants"]), m["text"]): m
        for m in p["memories"]
        if "session" in m and "time" in m
    }
    for i, m in enumerate(updated):
        k = (m["session"], m["time"], tuple(m["participants"]), m["text"])
        updated[i] = old.get(k, dict(m, kind="belief", source="admin"))
    p.update(memories=updated, revision=uid())
    p["schedule"] = roads.schedule(d["world"], b.get("schedule", p.get("schedule", [])))
    life.admin_fields(d, p, b)
    require(
        all(estate.allowed(d, p, row["location"]) for row in p["schedule"]),
        "Cannot schedule entry into another home",
    )
    if p["location"] != b.get("location", p["location"]):
        relocate(d, p, b["location"], True)
    d["npcs"][p["id"]] = p
    return p


def grant_item(d, b):
    """Add a portable stack without replacing inventory or changing other types."""
    w=d["world"]
    key=text(b.get("id"),100,True)
    require(key in d["users"],"Choose a player")
    user=d["users"][key]
    rid=text(b.get("request_id"),100,True)
    qty=b.get("quantity")
    require(type(qty) is int and 1 <= qty <= 10**9, "Enter a positive whole quantity")
    item=text(b.get("item",""),100)
    name=text(b.get("name",""),100)
    description=text(b.get("description",""))
    require(bool(item)!=bool(name),"Choose an existing item or name a new type")
    payload=dict(user=key,item=item,name=name,description=description,quantity=qty)
    for row in reversed(d.get("timeline",[])):
        if row.get("grant_id")==rid:
            require(row["grant"]==payload,"This grant has already been used",409)
            return row
    if item:
        obj=next((x for x in w["objects"] if x["id"]==item),None)
        require(obj and obj.get("portable",True) and not obj.get("unique"),
                "Choose a portable, non-unique object")
    else:
        require(not any(x["name"].casefold()==name.casefold() for x in w["objects"]),
                "That type exists. Select it from the list.",409)
        obj=goods.definition(dict(name=name,description=description))
    total=user["inventory"].get(obj["id"],0)+qty
    require(total<=10**9,"Inventory limit exceeded")
    if not item:
        w["objects"].append(obj)
    user["inventory"][obj["id"]]=total
    user["revision"]=uid()
    return activity.record(d,"Admin grant","Gave an item to "+user["name"],
        f"{qty} × {obj['name']} · New quantity {total}",location=user["location"],
        grant_id=rid,grant=payload,object_id=obj["id"],quantity_after=total)


@app.post(A + "/{section}")
async def edit(wid: str, section: str, b: dict, req: Request):
    global providers
    auth(req)
    d = get(wid)
    w = d["world"]
    result = {}
    if section == "workplaces":
        async with asynccontextmanager(player_clock)():
            p = resident(d, b)
            require(p["id"] not in occupied(d) and p["id"] not in reviews,
                    "Wait for the current turn to finish", 409)
            require("previous" not in b or b["previous"] == p.get("workplaces", []),
                    "Shifts changed. Reopen this editor.", 409)
            p["workplaces"] = employment.validate(w, b.get("workplaces"))
            p["revision"] = uid()
            activity.record(d, "Work", "Administrator changed work shifts",
                            str(len(p["workplaces"])) + " shifts", p=p)
            save(d)
            return {}
    if section in ("rhythm", "daylight"):
        if section == "rhythm":
            p = resident(d, b)
            require(p["id"] not in occupied(d) and p["id"] not in reviews,
                    "Wait for the current turn to finish", 409)
            require({"kind","awake_hours","sleep_hours","preference"} <= b.keys(),
                    "Incomplete sleep pattern")
            rhythm = sleep.profile({"rhythm": b})
            if p.get("status") == "released":
                sleep.advance(w, p, exact=True)
                c = p["condition"]
                allowed = sleep.can_rise(w, p)
                previous = sleep.profile(p)
                if (rhythm["kind"] == "cycle" and c["state"] != "sleeping"
                        and (previous["kind"] != "cycle" or previous["awake_hours"] != rhythm["awake_hours"])):
                    c["awake_since"] = roads.world_now(w).isoformat()
                    c["fatigue"] = 0
            p["rhythm"] = rhythm
            if p.get("status") == "released":
                sleep.reconfigure(w, p, allowed)
            p["revision"] = uid()
            activity.record(d, "Sleep", "Administrator changed sleep pattern", rhythm["kind"], p=p)
        else:
            config = sky.validate(b)
            require(not (d["npcs"].keys() & reviews) and not (d["sessions"].keys() & tasks.keys()),
                    "Wait for active model calls before changing daylight", 409)
            affected = [n for n in d["npcs"].values() if n.get("status") == "released"
                        and sleep.profile(n)["kind"] in ("daylight", "nocturnal")]
            for n in affected:
                sleep.advance(w, n, exact=True)
            allowed = [sleep.can_rise(w, n) for n in affected]
            w["daylight"] = config
            for n, prior in zip(affected, allowed):
                sleep.reconfigure(w, n, prior)
            activity.record(d, "World", "Administrator changed daylight",
                            config["sunrise"] + " to " + config["sunset"])
        advance_clock(d)
        save(d)
        return {}
    if section == "accounts":
        return players.administer(d, b, save)
    if section == "resolve":
        token = trial_time.set(w["clock_world"]) if LAB else None
        try:
            result = quests.administer(d, b)
            activity.record(d, "Quest", result["title"], result["history"][-1]["text"],
                            p=d["npcs"].get(result["assignee"]), quest=result["id"])
            expire_replies(d)
            save(d)
            return result
        finally:
            if token is not None:
                trial_time.reset(token)
    if section in ("knowledge", "discoveries"):
        async with asynccontextmanager(player_clock)():
            edit_catalog = catalog.knowledge if section == "knowledge" else catalog.discoveries
            result = edit_catalog(d, b)
            if LAB:
                activity.record(d, "Admin", "Updated " + section,
                                result.get("topic") or result["kind"],
                                catalog_id=result.get("id") or result["item"])
            save(d)
            return result
    if section=="commissions":
        async with asynccontextmanager(player_clock)():
            result=commissions.create(d,b)
            save(d)
            return result
    if section in ("quests","reoffer"):
        async with asynccontextmanager(player_clock)():
            result = quests.assign(d, b) if section=="quests" else quests.reoffer(d,b.get("id"))
            save(d)
            return result
    if section == "grant":
        e=w.get("experiment",{})
        require(not LAB or (PLAY and e["status"]=="running" and e["hours"]<e["duration"]),
                "Trial is closed to grants",409)
        result=grant_item(d,b)
        save(d)
        return result
    if section in ("propose", "reflect"):
        return await review(d, resident(d, b), section, b)
    if section in ("approve", "reject", "condition"):
        p = resident(d, b)
        require(
            p["id"] not in reviews and p["id"] not in occupied(d),
            "Character is busy",
            409,
        )
        if section == "condition":
            require(p["status"] == "released", "Release this resident first")
            require(b.get("mode") in ("rest", "sleep", "rise"), "Invalid rest action")
            previous = p["location"]
            life.apply(d, p, {}, b["mode"], "", {})
            activity.record(
                d,
                "Sleep" if b["mode"] == "sleep" else "Rest",
                "Admin · " + b["mode"],
                p["condition"]["state"],
                p=p,
                location=previous,
                destination=p["location"],
            )
            result = p["condition"]
        elif section == "reject":
            p["proposal"] = None
        else:
            require(
                p["status"] == "draft" or available_npc(p), "Character is sleeping", 409
            )
            home = estate.approve(d, p, b.get("proposal"))
            p.update(status="released")
            life.init_npc(w, p)
            result = dict(home=home)
        p["revision"] = uid()
    elif section in ("approve-item", "reject-item"):
        p = resident(d, b)
        pending = p.get("item_proposal")
        require(
            pending and pending["id"] == b.get("proposal_id"), "Suggestion changed", 409
        )
        if section == "approve-item":
            result = goods.definition({**pending, **b})
            quest_links.add_object(d, result, b)
        p["item_proposal"] = None
        p["revision"] = uid()
    elif section == "items":
        async with asynccontextmanager(player_clock)():
            result = goods.place_many(d,b)
            if LAB:
                kind = next(o for o in w["objects"] if o["id"] == result["type"])
                outer = list(goods._chain(d["items"],result["id"]))[-1]["holder"]
                scope, _, key = outer.partition(":")
                location = key if scope == "place" else person(d,key)["location"]
                activity.record(d,"Admin placement","Placed items",
                    f"{result['quantity']} × {kind['name']} · {result['holder']}",
                    item_ids=result["ids"],location=location)
            save(d)
            return d["items"][result["id"]] if result["quantity"] == 1 else result
    elif section == "move":
        actor = person(d, text(b.get("id"), 100, True))
        require(actor, "No such resident")
        relocate(d, actor, b.get("location"), True)
    elif section == "depart":
        result = roads.depart(w, b.get("route"), None, "admin")
        activity.record(
            d,
            "Travel",
            activity.place(w, result["vehicle"]) + " departed",
            "Admin departure",
            location=result["origin"],
            destination=result["destination"],
        )
    elif section == "think":
        return think(d)
    elif section == "npcs":
        result = edit_npc(d, b)
    elif section == "objects":
        obj = next((x for x in w["objects"] if x["id"] == b.get("id")), None)
        require(not b.get("id") or obj, "Unknown object")
        result = goods.definition({**(obj or {}), **b})
        if obj:
            key = obj["id"]
            owned = [i for i in d["items"].values() if i["type"] == key]
            catalog.guard_type(d, owned, result)
            stacks = any(
                q["inventory"].get(key)
                for q in (*d["users"].values(), *d["npcs"].values())
            )
            require(
                not result["unique"] or (not stacks and len(owned) == 1 and not result["consumable"]),
                "Unique types require one placed, non-consumable item",
                409,
            )
            require(
                result["portable"]
                or (
                    not stacks and all(i["holder"].startswith("place:") for i in owned)
                ),
                "Remove carried instances first",
                409,
            )
            require(
                result["writable"] or not any(i["entries"] for i in owned),
                "Preserve existing documents",
                409,
            )
            require(
                result["container"]
                or not any(
                    i["open"]
                    or any(
                        x["holder"] == "item:" + i["id"] for x in d["items"].values()
                    )
                    for i in owned
                ),
                "Empty and close containers first",
                409,
            )
            require(not obj.get("unique") or result["unique"], "Unique identity is permanent",409)
            result["id"] = key
            if result["unique"] or not result["portable"]:
                promised = any(q["status"] in ("offered", "active")
                               and (q.get("reward") or {}).get("type") == key
                               for q in d.get("quests", {}).values())
                promised = promised or any((c.get("reward") or {}).get("type")==key
                                           for c in w.get("commissions",[]))
                require(not promised and not any(i.get("reward_for") for i in owned),
                        "This item must remain portable and non-unique for quest rewards", 409)
            obj.update(result)
        else:
            quest_links.add_object(d, result, b)
    elif section == "inventory":
        require(isinstance(b.get("id"), str))
        p = person(d, b["id"])
        require(p, "Unknown inventory")
        p["inventory"] = inventory(d, b.get("inventory"))
        p["revision"] = uid()
    elif section == "providers":
        updated = {k: text(b.get(k), 256, True) for k in DEFAULT}
        require(updated["provider"] in ("llama.cpp", "ollama"))
        if "routing" in b:
            updated["routing"] = routing.validate(b["routing"])
        elif "routing" in providers:
            updated["routing"] = providers["routing"]
        db.commit({"config/providers.json": updated})
        providers = updated
        return result
    elif section == "world":
        require(
            not tasks.keys() & d["sessions"].keys(),
            "Wait for active rounds to finish before changing world rules.",
            409,
        )
        revised = scenery.validate(w, b, d["sessions"].values())
        interval = b.get("interval", w["interval"])
        enabled = b.get("autonomous", w["autonomous"])
        minutes = b.get("idle_minutes", w.get("idle_minutes", 30))
        require(type(minutes) == int and 1 <= minutes <= 1440, "Use 1 to 1440 world minutes")
        require(
            type(interval) == int and interval >= 30 and type(enabled) == bool,
            "Use an interval of at least 30 seconds",
        )
        candidate = dict(d, world=deepcopy(w))
        roads.configure(candidate, b, revised["locations"])
        life.protect(d, revised["locations"])
        for npc in d["npcs"].values():
            if npc.get("workplaces"):
                employment.validate(dict(w, locations=revised["locations"]), npc["workplaces"])
        require(
            not any(
                estate.owner(candidate["world"], r["destination"])
                for r in candidate["world"]["routes"]
            ),
            "Vehicles cannot arrive inside a home",
        )
        w.update(candidate["world"])
        w.update(**revised, interval=interval, autonomous=enabled, idle_minutes=minutes)
        advance_clock(d)
        labels = {p["id"]: p["name"] for p in w["locations"]}
        for s in d["sessions"].values():
            if s["status"] == "open" and s.get("location"):
                s["location_name"] = labels[s["location"]]
    elif section == "sessions":
        s = create_session(d, b, True)
        if s["public"]:
            s["witnesses"] = []
        d["sessions"][s["id"]] = s
        result = view(s)
    else:
        require(False, "Unknown operation", 404)
    reconcile(d)
    save(d)
    return result


def authorize(d, sid, username):
    s = session(d, sid)
    u = find_user(d, username)
    require(town.allowed(s, u), "This session belongs to someone else", 403)
    return s


def player(d, b):
    u = find_user(d, b.get("username"))
    require(u, "Choose a username first")
    player_marker(d, u, "player_from", "First player entered " + d["world"]["name"])
    town.seen[u["id"]] = time()
    return u


def personal_lore(d,u):
    private = next((s for s in reversed(list(d["sessions"].values()))
                    if s["status"]=="open" and not s.get("public") and not s.get("narrator")
                    and u["id"] in s["players"] and s["location"]==u["location"]),None)
    return dict(known=lore.known(d,u["id"]), session=private["id"] if private else "",
                choices=lore.choices(d,u["id"],private) if private and private["id"] not in tasks else [])


@app.post(W + "/lore", dependencies=[Depends(signed_player),Depends(player_clock)])
async def exchange_knowledge(wid: str,b:dict):
    d=get(wid)
    u=player(d,b)
    sid=text(b.get("session"),80,True)
    s=authorize(d,sid,u["name"])
    require(sid not in tasks and not s.get("public") and s["status"]=="open"
            and u["id"] in s["players"] and town.together(d,s),"Reopen a private conversation",409)
    event=lore.apply(d,u,s,b.get("target"))
    save(d)
    if s["active"] and event["kind"] in ("ask","share","introduce"):
        launch(wid,s)
    return {"ok":True}


@app.post(W + "/quests", dependencies=[Depends(signed_player), Depends(player_clock)])
async def propose_quest(wid: str, b: dict):
    d = get(wid)
    u = player(d, b)
    result = quests.create(d, u["id"], b)
    save(d)
    return next(q for q in quests.visible(d, u["id"]) if q["id"] == result["id"])


@app.post(W + "/quests/{qid}/{action}", dependencies=[Depends(signed_player), Depends(player_clock)])
async def quest_response(wid: str, qid: str, action: str, b: dict):
    d = get(wid)
    u = player(d,b)
    if action=="delegate":
        commissions.delegate(d,u["id"],qid,b.get("index"),b.get("target"))
    else:
        quests.respond(d, u["id"], qid, action)
    expire_replies(d)
    save(d)
    return next(q for q in quests.visible(d,u["id"]) if q["id"] == qid)


@app.post(W + "/visit", dependencies=[Depends(signed_player), Depends(player_clock)])
async def visit(wid: str, b: dict):
    d = get(wid)
    u = player(d, b)
    require(type(b.get("accept")) == bool)
    if b["accept"]:
        host = (u.get("invitation") or {}).get("host")
        require(
            not any(
                s["id"] in tasks and host in s["active"] for s in d["sessions"].values()
            ),
            "Wait for this round to finish",
            409,
        )
        before = u["location"]
        estate.accept(d, u)
        activity.record(
            d,
            "Visit",
            "Invitation accepted",
            u["name"] + " entered the home",
            p=d["npcs"][host],
            location=before,
            destination=u["location"],
        )
        release(d, host)
        release(d, u["id"])
    else:
        u["invitation"] = None
    reconcile(d)
    save(d)
    return u


@app.post(W + "/wake", dependencies=[Depends(signed_player), Depends(player_clock)])
async def wake(wid: str, b: dict):
    d = get(wid)
    u = player(d, b)
    p = resident(d, b)
    require(
        p["location"] == u["location"] and life.can_wake(d["world"], p),
        "Cannot wake that character",
        409,
    )
    sleep.wake(d["world"], p)
    activity.record(d, "Sleep", "Crew wake requested", "Requested by " + u["name"], p=p)
    p["revision"] = uid()
    save(d)
    return dict(awake=False, requested=True)


@app.post(W + "/interact", dependencies=[Depends(signed_player), Depends(player_clock)])
async def interact_object(wid: str, b: dict):
    d = get(wid)
    result = life.journal(d, player(d, b), b)
    movement.capture(d, b["op"].capitalize())
    quest_links.commit_transfer(d,next(reversed(d["transactions"])))
    save(d)
    return result


@app.post(W + "/move", dependencies=[Depends(signed_player), Depends(player_clock)])
async def move(wid: str, b: dict):
    d = get(wid)
    u = player(d, b)
    relocate(d, u, b.get("location"))
    reconcile(d)
    save(d)
    return u


@app.post(W + "/depart", dependencies=[Depends(signed_player), Depends(player_clock)])
async def depart(wid: str, b: dict):
    d = get(wid)
    result = roads.depart(d["world"], b.get("route"), player(d, b), "player")
    activity.record(
        d,
        "Travel",
        activity.place(d["world"], result["vehicle"]) + " departed",
        "Player departure",
        location=result["origin"],
        destination=result["destination"],
    )
    save(d)
    return result


@app.post(W + "/sessions", dependencies=[Depends(signed_player), Depends(player_clock)])
async def start(wid: str, b: dict):
    expire()
    d = get(wid)
    u = player(d, b)
    s = town.enter(d, u, b)
    require(
        not s.get("narrator") or not estate.owner(d["world"], s["location"]),
        "Ask the narrator about a public location",
    )
    d["sessions"][s["id"]] = s
    save(d)
    return town.display(d, s, u, view)


@app.get(W + "/sessions/{sid}/messages")
async def history(wid: str, sid: str, username: str, req: Request):
    players.check(worlds_for_login(wid), req, username)
    d = get(wid)
    return town.display(d, authorize(d, sid, username), find_user(d, username), view)


def inputs(d, s, key, instant=None, plan=None):
    p = deepcopy(d["npcs"][key])
    p.setdefault("location", "")
    ids = [*s["active"], *s["players"]]
    if s.get("ambient"):
        s = dict(s, local_listeners=[d["users"][i]["name"] for i in town.present(d, p["location"])])
        excluded = trial.spent(d) | {i for i, q in d["npcs"].items()
                                     if q.get("condition", {}).get("state") == "resting"}
        ids.extend(
            i
            for i, q in d["npcs"].items()
            if available_npc(q) and i not in excluded
            and q["location"] == p["location"]
            and i not in occupied(d)
        )
    if p["private"] and s.get("public"):
        # A public audience can change while a request is running.
        p["memories"] = []
        p["relationships"] = {
            i: v
            for i, v in p["relationships"].items()
            if i not in p.get("relationship_groups", {})
        }
        if p.get("goal_group"):
            p["goals"] = ""
    if p["private"]:
        p["memories"] = [m for m in p["memories"] if set(m["participants"]) == set(ids)]
        if set(p.get("goal_group", ids)) != set(ids):
            p["goals"] = ""
        p["relationships"] = {
            i: v
            for i, v in p["relationships"].items()
            if set(p.get("relationship_groups", {}).get(i, ids)) == set(ids)
        }
    p["relationship_names"] = {i: person(d, i)["name"] for i in p["relationships"]}
    people = []
    for i in ids:
        other = person(d, i)
        met = ""
        for old in d["sessions"].values():
            if (
                i == key
                or old["id"] == s["id"]
                or key not in old["npcs"]
                or i not in [*old["npcs"], *old["players"]]
            ):
                continue
            stamps = [
                old["messages"][old["departures"][who] - 1]["time"]
                for who in (key, i)
                if 0 < old["departures"].get(who, 0) <= len(old["messages"])
            ]
            met = max(met, min(stamps, default=old["updated"]))
        people.append(
            dict(
                id=i,
                name=other["name"],
                description=other.get("description", ""),
                inventory=stock(d,other),
                last_met=met,
            )
        )
    if "clock_real" not in d["world"]:
        roads.init(d["world"])
    world = dict(
        d["world"],
        scene=scenery.scene(d["world"], s.get("location", ""), instant=instant),
    )
    town.enrich(world, world["scene"], p["location"])
    world["options"] = town.choices(d, p, s, world["scene"])
    if s.get("ambient"):
        world["options"] = {k: v for k, v in world["options"].items()
                            if v[0] != "private" or v[1] in ids}
    life.options(d, p, s, ids, world)
    quest_links.add_choices(d, p, world, ids, s)
    # Only the model projection combines supply counts with grouped carried copies.
    p["inventory"] = stock(d,p)
    if quest_links.waiting(d,s,key):
        p["physical"]["awaiting_quest_reply"] = "Departures wait for an answer or 90 real seconds from the offer."
        world["options"] = {label:pair for label,pair in world["options"].items()
                            if pair[0] not in ("move","sleep","depart","rest","dismiss")}
    # Recent physical feedback is short-lived context, independent of durable memories.
    if not p.get("private") or not s.get("public"):
        p["physical"]["recent_results"] = [
            r["text"]
            for r in p.get("feedback", [])
            if not p.get("private") or set(ids) == set(r["group"])
        ]

    if s.get("public"):
        heard = [m for m in s["messages"] if key in m.get("heard", [])]
        if s.get("ambient"):
            heard = sorted(
                (
                    m
                    for other in d["sessions"].values()
                    if other.get("public") and other["location"] == s["location"]
                    for m in other["messages"]
                    if key in m.get("heard", [])
                ),
                key=lambda m: m["time"],
            )[-12:]
        s = dict(s, messages=heard)
    if s.get("reply_to"):
        s = dict(s, dialogue_history=dialogue.history(d, s, key))
    awareness.add(d, p, world, ids, s)
    return p, world, people, d["world"]["objects"], s, plan if plan is not None else providers


async def generate(wid, sid):
    try:
        while True:
            d = get(wid)
            s = session(d, sid)
            if s["status"] != "open":
                return
            instant = roads.world_now(d["world"])
            # A settings edit applies to the next round, including its linked memories.
            config = providers
            workload = routing.conversation(s)
            decision_plan = routing.plan(config, workload)
            memory_plan = routing.plan(config, "chat_memory" if workload == "chat" else "memory")
            narrator = s.get("narrator", False)
            ids = ["narrator"] if narrator else list(s["active"])
            if s.get("reply_to"):
                ids = [s["reply_to"]]
            streams[sid] = {}
            logs = {}
            inputs_menu = {}
            heard_by = {}
            pending_memory = []

            async def one(i):
                log = logs[i] = dict(id=uid(), npc=i, session=sid, time=now(), world_time=activity.local(d["world"]))
                try:

                    def partial(value):
                        streams[sid][i] = value

                    if narrator:
                        w = dict(d["world"])
                        w.update(
                            life.public_world(
                                d,
                                None,
                                dict(
                                    locations=w["locations"],
                                    events=w["events"],
                                    exits=[],
                                ),
                            )
                        )
                        choice = await engine.narrate(
                            w,
                            town.enrich(
                                w,
                                scenery.scene(w, s.get("location", ""), True, instant),
                                s.get("location", ""),
                                True,
                            ),
                            s["messages"],
                            decision_plan,
                            partial,
                            log,
                        )
                    else:
                        if (s.get("reply_to") or s.get("user")) and d["world"].get("experiment", {}).get("step")==0.5:
                            served = d["world"]["experiment"].setdefault("served", [])
                            if i not in served:
                                served.append(i)
                        d["npcs"][i].pop("idle_since", None)
                        args = deepcopy(inputs(d, s, i, instant, decision_plan))
                        inputs_menu[i] = args[1]["options"]
                        heard_by[i] = args[4]["messages"][-24:]
                        if s.get("reply_to"):
                            heard_by[i] = s["messages"][s.get("heard_until", {}).get(i, 0):][-24:]

                        choice = await engine.decide(*args, partial, log)
                        choice["selected"] = args[1]["options"].get(
                            choice.get("travel"), ("stay", "")
                        )
                    log.update(status="complete", decision=choice)
                    return choice
                except asyncio.CancelledError:
                    log["status"] = "cancelled"
                    raise
                except Exception as error:
                    log.update(status="failed", error=str(error))
                    if not narrator and isinstance(error,engine.InvalidTrade):
                        actor = d["npcs"][i]
                        actor["feedback"] = (actor.get("feedback", []) + [
                            dict(group=[*s["players"],*s["active"]],
                                 text="No exchange. "+str(error)+". Select an available gift or supply complete terms.")
                        ])[-3:]
                    return None

            try:
                choices = await asyncio.gather(*(one(i) for i in ids))
            finally:
                extra = {}
                for log in logs.values():
                    lid = log["id"]
                    d["logs"][lid] = {
                        k: log[k] for k in ("id", "npc", "time", "session", "status")
                    }
                    extra[f"worlds/{wid}/model-logs/{lid}.json"] = log
                save(d, extra)
            if not all(choices):
                for i, l in logs.items():
                    activity.record(
                        d,
                        "Error",
                        "Round not committed",
                        l["status"],
                        p=d["npcs"].get(i),
                        location=s["location"],
                        session=sid,
                        log=l["id"],
                        failed=True,
                    )
                if s.get("room"):
                    s["active"] = []
                if LAB and s.get("reply_to"):
                    # An unavailable model did not decide to leave. Keep the
                    # same speaker for the next trial instant, without a loop.
                    s.setdefault("dialogue_turns", {})[ids[0]] = d["world"]["clock_world"]
                elif s.get("ambient") or s.get("reply_to"):
                    end(s)
                s["error"] = (
                    "Generation failed. No replies committed. See administrator model logs."
                )
                save(d)
                return
            if s["status"] != "open":
                return
            movement.tick(d)
            before = len(s["messages"])
            listeners = quest_links.audience(d,s)
            plan_session = dict(active=list(s["active"]), players=list(s["players"]))
            for key, choice in zip(ids, choices):
                if narrator:
                    message(
                        s, dict(id="narrator", name="World narrator"), choice["speech"]
                    )
                    if LAB:
                        activity.record(d, "Narrator", "World narrator replied",
                                        location=s["location"],session=sid,log=logs[key]["id"])
                    continue
                op, target = choice["selected"]
                problem = ""
                p = d["npcs"][key]
                p["object_cursor"] = p.get("object_cursor", 0) + sum(
                    op == "item" and not body.get("extra_gift") for op, body in inputs_menu[key].values()
                )
                start = p["location"]
                p.pop("observation", None)
                sleep.contact(d["world"], p, [*s["players"], *s["active"]])
                if choice.get("share"):
                    try:
                        lore.disclose(d, p, s, inputs_menu[key], choice["share"],
                                      target if op == "lore" else None)
                        choice["disclosed"] = choice["share"]
                    except HTTPException as error:
                        choice["share_error"] = str(error.detail)
                try:
                    if op == "lore" and not choice.get("disclosed"):
                        lore.apply(d,p,s,target)
                    elif op in ("commission","delegate"):
                        require(not s.get("public") and target[-1] in s["players"]+s["active"],
                                "Offer work in a private conversation",409)
                        fn=commissions.offer if op=="commission" else commissions.delegate
                        q=fn(d,key,*target)
                        q.update(offer_session=sid,reply_until=quest_links.wall_time()+90)
                    elif op == "reward":
                        quests.claim(d, key, target)
                    elif op == "quest":
                        quests.respond(d,key,*target)
                    elif op == "quest_offer":
                        q = quest_links.offer(d,p,target,choice)
                        q.update(offer_session=sid,reply_until=quest_links.wall_time()+90)
                    life.apply(d, p, s, op, target, choice)
                    if op == "item":
                        quest_links.commit_transfer(d,next(reversed(d["transactions"])))
                except HTTPException as error:
                    problem = str(error.detail)
                    choice["trade"] = None
                    p["observation"] = dict(
                        text=str(error.detail), group=[*s["players"], *s["active"]]
                    )
                if d.get("quests") or d["world"].get("facts"):
                    p["quest_cursor"] = p.get("quest_cursor",0) + 1
                quest_links.record_reward_opportunities(d, inputs_menu[key], choice["selected"], problem)
                if op == "private":
                    s["public"] = False
                    s.pop("witnesses", None)
                    if (
                        target in occupied(d)
                        or target in trial.spent(d)
                        or d["npcs"][target]["condition"]["state"] != "awake"
                        or not available_npc(d["npcs"][target])
                        or d["npcs"][target]["location"] != p["location"]
                    ):
                        s["error"] = "Private conversation partner no longer available"
                        activity.result(
                            d,
                            p,
                            s,
                            dict(
                                selected=choice["selected"], travel=choice.get("travel")
                            ),
                            start,
                            logs[key]["id"],
                            s["error"],
                        )
                        continue
                    sleep.contact(d["world"], p, [target])
                    s["active"].append(target)
                    s["npcs"].append(target)
                    automatic.add(sid)
                    s.update(ambient=False, reply_to=target, max_rounds=0)
                if op in ("depart", "move"):
                    try:
                        require(not employment.locked(d["world"], p), "Required work shift", 409)
                        if op == "depart":
                            roads.depart(d["world"], target, p, "npc")
                        else:
                            appt = roads.appointment(d["world"], p)
                            require(
                                not appt or not appt["mandatory"],
                                "Mandatory appointment",
                            )
                            require(estate.allowed(d, p, target), "Private home")
                            roads.move(d["world"], p, target)
                            choice["leave"] = True
                    except HTTPException as error:
                        problem = str(error.detail)
                        message(
                            s, dict(id="system", name="Travel"), action=error.detail
                        )
                # Free turns and their private replies narrate only after execution.
                if s.get("ambient") or s.get("reply_to"):
                    choice["action"] = ""
                choice.pop("memory", None)
                if choice["leave"] and quest_links.waiting(d,s,key):
                    pending = s.setdefault("deferred_leave",[])
                    if key not in pending:
                        pending.append(key)
                    choice["leave"] = False
                market = apply(d, s, key, choice)
                if market:
                    if not market.startswith("No exchange."):
                        quest_links.commit_transfer(d,next(reversed(d["transactions"])))
                    choice["market"] = market
                    if market.startswith("No exchange."):
                        problem = market
                if d.get("quests"):
                    quests.advance(d)
                if not problem:
                    life.commit_plan(p, plan_session, choice)
                movement.capture(d, "Trade" if market else target["op"].capitalize() if op == "item" else op.capitalize())
                row = activity.result(d, p, s, choice, start, logs[key]["id"], problem)
                facts = experience.evidence(d, p, s, row, heard_by[key])
                audience = list(dict.fromkeys([*s["active"], *s["players"]]))
                p["feedback"] = (
                    p.get("feedback", [])
                    + [
                        dict(
                            group=audience,
                            text=f"{row['at']} · {facts['result']['text']} · fatigue {p['condition']['fatigue']:.0f}",
                        )
                    ]
                )[-3:]
                draft = (
                    activity.narration_draft(d, s, p, before)
                    if (s.get("ambient") or s.get("reply_to")) and op not in ("quest","quest_offer","reward","commission","delegate","lore") and "document" not in facts
                    else None
                )
                pending_memory.append((p, row, facts, audience, draft))
                d["npcs"][key]["revision"] = uid()
            town.record(d, s, before)
            quest_links.heard(d,s,before,listeners)
            for key, choice in zip(ids, choices):
                if not narrator and choice["leave"]:
                    s["active"].remove(key)
                    s["departures"][key] = len(s["messages"])
                    for o in s["offers"]:
                        if (
                            key in (o["sender"], o["target"])
                            and o["status"] == "pending"
                        ):
                            o["status"] = "expired"
            quest_links.finish_departures(d,s)
            if s.get("reply_to"):
                s.setdefault("heard_until", {})[ids[0]] = before
                # Save the *next* speaker in the same commit as the action.
                # A restart during memory generation must not replay this turn.
                if len(s["active"]) == 2:
                    s["reply_to"] = next(k for k in s["active"] if k != ids[0])
                    if LAB:
                        s.setdefault("dialogue_turns", {})[ids[0]] = d["world"]["clock_world"]
            s["round"] += 1
            s["updated"] = now()
            streams[sid] = {}
            if (
                not narrator
                and not s.get("room")
                and len(s["active"]) + len(s["players"]) < 2
            ) or (s["max_rounds"] and s["round"] >= s["max_rounds"]):
                end(s)
            if s.get("room"):
                s["active"] = []
            reconcile(d)
            save(d)
            # Durable action first. The model may decline to retain any of the results.
            reserved = {actor["id"] for actor, *_ in pending_memory}
            d.setdefault("_remembering", set()).update(reserved)
            try:
                await asyncio.gather(
                    *(
                        experience.commit(
                            d,
                            actor,
                            sid,
                            row,
                            facts,
                            group,
                            actor["revision"],
                            memory_plan,
                            save,
                            draft=draft,
                        )
                        for actor, row, facts, group, draft in pending_memory
                    )
                )
            finally:
                d["_remembering"].difference_update(reserved)
            if s.get("reply_to") and s["status"] == "open":
                # Both speakers remain reserved until the exchange closes.
                if (len(s["active"]) != 2 or not town.together(d, s)
                        or any(d["npcs"][k]["condition"]["state"] != "awake"
                               for k in s["active"])):
                    end(s)
                    save(d)
                    return
                if sid not in automatic or (LAB and not trial.reply_due(d, s)):
                    return
                continue
            if sid not in automatic or s["status"] == "ended":
                return
            await asyncio.sleep(0.5)
            if sid not in automatic:
                return
    except Exception:
        logging.exception("Generation failed")
        if s.get("room"):
            s["active"] = []
        if s.get("ambient") or s.get("reply_to"):
            end(s)
        s["error"] = "Round interrupted. Check server logs."
        activity.record(
            d,
            "Error",
            "Round interrupted",
            s["error"],
            location=s["location"],
            session=sid,
            failed=True,
        )
        save(d)
    finally:
        streams.pop(sid, None)
        tasks.pop(sid, None)
        automatic.discard(sid)


def launch(wid, s, run=False):
    sid = s["id"]
    s["error"] = ""
    if s.get("reply_to") and not LAB:
        s["paused"] = not run
    if run:
        automatic.add(sid)
    tasks[sid] = asyncio.create_task(generate(wid, sid))

    def cleanup_cancelled(job):
        if tasks.get(sid) is job:
            tasks.pop(sid, None)
            automatic.discard(sid)

    tasks[sid].add_done_callback(cleanup_cancelled)


def stop(d, s, op):
    sid = s["id"]
    automatic.discard(sid)
    if s.get("reply_to") and op == "pause":
        s["paused"] = True
    if op != "pause" and sid in tasks:
        tasks[sid].cancel()
        if s.get("room"):
            s["active"] = []
        if s.get("ambient") or s.get("reply_to"):
            end(s)
    if op == "end":
        end(s)
    save(d)
    return {}


@app.post(A + "/sessions/{sid}/{op}")
async def control(wid: str, sid: str, op: str, req: Request):
    auth(req)
    d = get(wid)
    s = session(d, sid)
    require(s["status"] == "open", "Session ended", 409)
    if op in ("pause", "cancel", "end"):
        return stop(d, s, op)
    require(not s["user"] and op in ("step", "run"), "Only NPC sessions can be stepped")
    require(sid not in tasks, "Already running", 409)
    launch(wid, s, op == "run")
    return {}


@app.post(W + "/sessions/{sid}/{op}", dependencies=[Depends(signed_player), Depends(player_clock)])
async def interact(wid: str, sid: str, op: str, b: dict):
    d = get(wid)
    s = authorize(d, sid, b.get("username"))
    u = player(d, b)
    require(town.allowed(s, u, True), "Not present", 403)
    if s.get("public"):
        require(
            op == "messages" and s.get("room"), "Use the public chat to speak here", 403
        )
    elif op == "trade":
        require(len(s["players"]) == 1, "Trade privately with NPCs")
    if op == "trade":
        require(not s.get("narrator"), "The narrator cannot trade")
        rid = text(b.get("request_id"), 160, True)
        for record in d["transactions"].values():
            if record.get("request_id") == rid and record["session"] == sid:
                return record
    require(s["status"] == "open", "Session ended", 409)
    if op in ("cancel", "end"):
        return stop(d, s, op)
    require(sid not in tasks, "Wait for the current round", 409)
    result = {}
    if op == "messages":
        speech, action = text(b.get("speech", "")), text(b.get("action", ""))
        require(speech or action, "Say or do something")
        town.room_round(d, s, u)
        player_marker(d, u, "player_message_from", "First player message")
        message(s, u, speech, action)
        town.record(d, s, len(s["messages"]) - 1)
        quest_links.heard(d,s,len(s["messages"])-1)
    elif op == "trade":
        result = trade(d, s, s["user"], b)
        result["request_id"] = rid
        d["transactions"][uid()] = result
        quest_links.commit_transfer(d,next(reversed(d["transactions"])))
    else:
        require(False, "Unknown operation", 404)
    save(d)
    if (s["active"] or s.get("narrator")) and (
        op == "messages" or b["operation"] in ("offer", "counter")
    ):
        launch(wid, s)
    return result
