import asyncio
import base64
import fcntl
import hashlib
import logging
import os
import secrets
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from time import time

import engine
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


def save(d, extra=None):
    key = d["world"]["id"]
    files = documents(d)
    old = cache.get(key, {})
    db.commit({**{k: v for k, v in files.items() if old.get(k) != v}, **(extra or {})})
    cache[key] = deepcopy(files)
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
        tokens.get(req.cookies.get("studio"), 0) > time(),
        "Sign in as administrator",
        401,
    )


def get(wid):
    require(wid in worlds, "Unknown world", 404)
    return worlds[wid]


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


def expire():
    limit = int(os.getenv("IDLE_MINUTES", "60")) * 60
    for d in worlds.values():
        for s in d["sessions"].values():
            if (
                limit > 0
                and s["status"] == "open"
                and s["id"] not in tasks
                and time() - datetime.fromisoformat(s["updated"]).timestamp() > limit
            ):
                end(s)
                save(d)


async def cleanup():
    while True:
        await asyncio.sleep(30)
        expire()


@asynccontextmanager
async def lifespan(app):
    global db, worlds, providers
    root = Path(os.getenv("STUDIO_DATA", "data"))
    root.mkdir(exist_ok=True, parents=True)
    lock = (root / ".writer.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    db = Store(root)
    cache.clear()
    tokens.clear()
    worlds = db.load()
    providers = read(db.root / "config/providers.json", DEFAULT.copy())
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
        save(d)
    db.commit({"config/providers.json": providers})
    expire()
    worker = asyncio.create_task(cleanup())
    yield
    jobs = [worker, *tasks.values()]
    for job in jobs:
        job.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)
    lock.close()


app = FastAPI(title="NPC Studio", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB))


@app.middleware("http")
async def boundary(request: Request, call_next):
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
    if request.url.path in ("/", "/admin"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'"
        )
    return response


@app.get("/")
async def home():
    return FileResponse(WEB / "index.html")


@app.get("/admin")
async def dashboard():
    return FileResponse(WEB / "admin.html")


@app.post("/api/v1/admin/{operation}")
async def credentials(operation: str, b: dict, req: Request, response: Response):
    if operation == "logout":
        tokens.pop(req.cookies.get("studio"), None)
        response.delete_cookie("studio")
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
        response.delete_cookie("studio")
        return {}
    else:
        require(False, "Unknown operation", 404)
    token = secrets.token_urlsafe(32)
    tokens[token] = time() + 43200
    response.set_cookie(
        "studio", token, httponly=True, samesite="strict", max_age=43200
    )
    return {}


@app.get(BASE)
async def listing():
    return [dict(id=k, name=d["world"]["name"]) for k, d in worlds.items()]


@app.post(BASE)
async def create(b: dict, req: Request):
    auth(req)
    key = uid()
    name = text(b.get("name"), 100, True)
    save(new_world(key, name))
    return dict(id=key, name=name)


@app.get(W + "/state")
async def state(wid: str, username: str = ""):
    d = get(wid)
    u = find_user(d, username)
    busy = occupied(d)
    w = d["world"]
    return dict(
        world=scenery.current(w),
        objects=w["objects"],
        user=u,
        npcs=[
            dict(
                **{
                    k: p[k]
                    for k in ("id", "name", "description", "inventory", "portrait")
                },
                busy=p["id"] in busy,
            )
            for p in d["npcs"].values()
        ],
        sessions=[
            view(s) for s in d["sessions"].values() if u and s["user"] == u["id"]
        ],
    )


@app.get(A + "/state")
async def manage(wid: str, req: Request):
    auth(req)
    d = get(wid)
    busy = occupied(d)
    return dict(
        world=d["world"],
        objects=d["world"]["objects"],
        providers=providers,
        users=list(d["users"].values()),
        npcs=[dict(p, busy=p["id"] in busy) for p in d["npcs"].values()],
        logs=list(d["logs"].values()),
        sessions=[view(s) for s in d["sessions"].values()],
    )


@app.get(A + "/logs/{key}")
async def log(wid: str, key: str, req: Request):
    auth(req)
    require(key in get(wid)["logs"], "Missing log", 404)
    return read(db.root / f"worlds/{wid}/model-logs/{key}.json")


@app.post(W + "/users")
async def register(wid: str, b: dict):
    d = get(wid)
    name = text(b.get("username"), 60, True)
    u = find_user(d, name)
    if not u:
        u = dict(id=uid(), name=name, inventory={})
        d["users"][u["id"]] = u
        save(d)
    return u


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
    p.update(memories=updated, revision=uid())
    d["npcs"][p["id"]] = p
    return p


@app.post(A + "/{section}")
async def edit(wid: str, section: str, b: dict, req: Request):
    global providers
    auth(req)
    d = get(wid)
    w = d["world"]
    result = {}
    if section == "npcs":
        result = edit_npc(d, b)
    elif section == "objects":
        obj = next((x for x in w["objects"] if x["id"] == b.get("id")), None)
        require(not b.get("id") or obj, "Unknown object")
        fields = dict(
            name=text(b.get("name"), 100, True),
            description=text(b.get("description", "")),
        )
        if not obj:
            obj = dict(id=uid())
            w["objects"].append(obj)
        obj.update(fields)
        result = obj
    elif section == "inventory":
        require(isinstance(b.get("id"), str))
        p = person(d, b["id"])
        require(p, "Unknown inventory")
        p["inventory"] = inventory(d, b.get("inventory"))
        p["revision"] = uid()
    elif section == "providers":
        updated = {k: text(b.get(k), 256, True) for k in DEFAULT}
        require(updated["provider"] in ("llama.cpp", "ollama"))
        db.commit({"config/providers.json": updated})
        providers = updated
    elif section == "world":
        require(
            not tasks.keys() & d["sessions"].keys(),
            "Wait for active rounds to finish before changing world rules.",
            409,
        )
        w.update(scenery.validate(w, b, d["sessions"].values()))
        labels = {p["id"]: p["name"] for p in w["locations"]}
        for s in d["sessions"].values():
            if s["status"] == "open" and s.get("location"):
                s["location_name"] = labels[s["location"]]
    elif section == "sessions":
        s = create_session(d, b, True)
        d["sessions"][s["id"]] = s
        result = view(s)
    else:
        require(False, "Unknown operation", 404)
    save(d)
    return result


def authorize(d, sid, username):
    s = session(d, sid)
    u = find_user(d, username)
    require(u and s["user"] == u["id"], "This session belongs to someone else", 403)
    return s


@app.post(W + "/sessions")
async def start(wid: str, b: dict):
    expire()
    d = get(wid)
    s = create_session(d, b, False)
    d["sessions"][s["id"]] = s
    save(d)
    return view(s)


@app.get(W + "/sessions/{sid}/messages")
async def history(wid: str, sid: str, username: str):
    return view(authorize(get(wid), sid, username))


def inputs(d, s, key, instant=None):
    p = deepcopy(d["npcs"][key])
    ids = [i for i in [*s["active"], s["user"]] if i]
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
                or i not in [*old["npcs"], old["user"]]
            ):
                continue
            stamps = [
                old["messages"][old["departures"][who] - 1]["time"]
                for who in (key, i)
                if who in old["departures"]
            ]
            met = max(met, min(stamps, default=old["updated"]))
        people.append(
            dict(
                id=i,
                name=other["name"],
                description=other.get("description", ""),
                inventory=other["inventory"],
                last_met=met,
            )
        )
    world = dict(
        d["world"],
        scene=scenery.scene(d["world"], s.get("location", ""), instant=instant),
    )
    return p, world, people, d["world"]["objects"], s, providers


async def generate(wid, sid):
    try:
        while True:
            d = get(wid)
            s = session(d, sid)
            instant = datetime.now(timezone.utc)
            narrator = s.get("narrator", False)
            ids = ["narrator"] if narrator else list(s["active"])
            streams[sid] = {}
            logs = {}

            async def one(i):
                log = logs[i] = dict(id=uid(), npc=i, session=sid, time=now())
                try:

                    def partial(value):
                        streams[sid][i] = value

                    if narrator:
                        w = d["world"]
                        choice = await engine.narrate(
                            w,
                            scenery.scene(w, s.get("location", ""), True, instant),
                            s["messages"],
                            providers,
                            partial,
                            log,
                        )
                    else:
                        choice = await engine.decide(
                            *deepcopy(inputs(d, s, i, instant)), partial, log
                        )
                    log.update(status="complete", decision=choice)
                    return choice
                except asyncio.CancelledError:
                    log["status"] = "cancelled"
                    raise
                except Exception as error:
                    log.update(status="failed", error=str(error))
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
                s["error"] = (
                    "Generation failed. No replies committed. See administrator model logs."
                )
                save(d)
                return
            for key, choice in zip(ids, choices):
                if narrator:
                    message(
                        s, dict(id="narrator", name="World narrator"), choice["speech"]
                    )
                    continue
                apply(d, s, key, choice)
                d["npcs"][key]["revision"] = uid()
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
            s["round"] += 1
            s["updated"] = now()
            streams[sid] = {}
            if (not narrator and len(s["active"]) < (1 if s["user"] else 2)) or (
                s["max_rounds"] and s["round"] >= s["max_rounds"]
            ):
                end(s)
            save(d)
            if sid not in automatic or s["status"] == "ended":
                return
            await asyncio.sleep(0.5)
            if sid not in automatic:
                return
    except Exception:
        logging.exception("Generation failed")
        s["error"] = "Round interrupted. Check server logs."
        save(d)
    finally:
        streams.pop(sid, None)
        tasks.pop(sid, None)
        automatic.discard(sid)


def launch(wid, s, run=False):
    sid = s["id"]
    s["error"] = ""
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
    if op != "pause" and sid in tasks:
        tasks[sid].cancel()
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


@app.post(W + "/sessions/{sid}/{op}")
async def interact(wid: str, sid: str, op: str, b: dict):
    d = get(wid)
    s = authorize(d, sid, b.get("username"))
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
        message(s, d["users"][s["user"]], speech, action)
    elif op == "trade":
        result = trade(d, s, s["user"], b)
        result["request_id"] = rid
        d["transactions"][uid()] = result
    else:
        require(False, "Unknown operation", 404)
    save(d)
    if op == "messages" or b["operation"] in ("offer", "counter"):
        launch(wid, s)
    return result
