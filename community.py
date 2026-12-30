"""Location visibility, room membership and travel choices for the model."""

from time import time
from datetime import datetime
import roads
import scenery
import employment
from domain import available_npc, person, require, occupied, create_session, end

seen = {}


def initialize(d):
    w = d["world"]
    roads.init(w)
    w.setdefault("autonomous", True)
    w.setdefault("interval", 180)
    for p in [*d["users"].values(), *d["npcs"].values()]:
        p.setdefault("location", "")
    for p in d["npcs"].values():
        p.setdefault("schedule", [])
    for s in d["sessions"].values():
        s.setdefault("players", [s["user"]] if s["user"] else [])
        s.setdefault("public", False)
        if s["status"] == "open" and (s.get("room") or s.get("ambient")):
            end(s)
        if s["status"] == "open" and s.get("reply_to"):
            if (len(s["active"]) != 2 or s["reply_to"] not in s["active"]
                    or any(not available_npc(d["npcs"][k])
                           or d["npcs"][k].get("condition", {}).get("state") == "resting"
                           for k in s["active"])):
                end(s)
            else:
                s["max_rounds"] = 0
        if s["status"] == "open" and not s.get("narrator") and not together(d, s):
            end(s)


def online(d):
    return [p for p in d["users"].values() if time() - seen.get(p["id"], 0) < 45]


def present(d, location):
    return [p["id"] for p in online(d) if p["location"] == location]


def together(d, s):
    return all(
        person(d, i)["location"] == s["location"] for i in [*s["active"], *s["players"]]
    )


def public_room(d, location):
    return next(
        (
            s
            for s in reversed(list(d["sessions"].values()))
            if s.get("room") and s["status"] == "open" and s["location"] == location
        ),
        None,
    )


def enter(d, u, b):
    if b.get("public"):
        require(
            b["public"] is True
            and not any(b.get(k) for k in ("players", "narrator", "npcs")),
            "Choose public chat or a private group",
        )
        require(
            b.get("location", u["location"]) == u["location"],
            "Move to this location first",
        )
        s = public_room(d, u["location"])
        if s:
            return s
        s = create_session(d, b, False)
        s.update(room=True, witnesses=[], players=present(d, u["location"]))
        return s
    s = create_session(d, b, False)
    require(
        set(s["players"]) <= set(present(d, u["location"])),
        "A player is no longer present",
        409,
    )
    return s


def record(d, s, start):
    if not s.get("public"):
        return
    local = present(d, s["location"])
    witnesses = s.setdefault("witnesses", [])
    for i in local:
        if i not in witnesses:
            witnesses.append(i)
    for m in s["messages"][start:]:
        m["heard"] = local + [
            p["id"]
            for p in d["npcs"].values()
            if available_npc(p) and p["location"] == s["location"]
        ]


def allowed(s, u, writing=False):
    if not u:
        return False
    if not s.get("public"):
        return u["id"] in s["players"]
    if writing and not s.get("room"):
        return False
    if s.get("ambient") and s["status"] == "open":
        return False
    if s["status"] == "open" and u["location"] == s["location"]:
        return True
    return not writing and u["id"] in s.get("witnesses", [])


def display(d, s, u, view):
    result = view(s)
    if s.get("public") and u:
        local = u["location"] == s["location"]
        result["messages"] = [
            {k: v for k, v in m.items() if k != "heard"}
            for m in s["messages"]
            if u["id"] in m.get("heard", [])
        ]
        if not local:
            visible = {m["sender"] for m in result["messages"]}
            result.update(
                status="ended",
                partial={},
                active=[],
                busy=False,
                running=False,
                error="",
                departures={},
                round=0,
                npcs=[i for i in result["npcs"] if i in visible],
                updated=result["messages"][-1]["time"]
                if result["messages"]
                else s["created"],
            )
        result["players"] = present(d, s["location"]) if local else []
        result.pop("witnesses", None)
        result.update(user="", username="", topic="")
    result["npc_names"] = [person(d, i)["name"] for i in result["npcs"]]
    result["player_names"] = [person(d, i)["name"] for i in result["players"]]
    return result


def active(w):
    instant = roads.world_now(w)
    return [j for j in w["journeys"] if datetime.fromisoformat(j["end"]) > instant]


def world_view(w, u):
    result = scenery.current(w, roads.world_now(w))
    result.update(
        speed=w["speed"],
        journeys=active(w),
        exits=roads.exits(w, u["location"]) if u else [],
        routes=roads.available(w, u, "player") if u else [],
    )
    return result


def label(w, i):
    return next((p["name"] for p in w["locations"] if p["id"] == i), w["name"])


def enrich(w, scene, location, narrator=False):
    places = {p["id"]: p for p in w["locations"]}
    path = []
    while location and location not in path:
        path.append(location)
        location = places[location].get("parent", "")
    scene["journeys"] = [
        dict(
            vehicle=label(w, j["vehicle"]),
            destination=label(w, j["destination"]),
            hours_remaining=round(
                (datetime.fromisoformat(j["end"]) - roads.world_now(w)).total_seconds()
                / 3600,
                3,
            ),
        )
        for j in active(w)
        if narrator or j["vehicle"] in path
    ]
    if narrator:
        for location, item in zip(w["locations"], scene["locations"]):
            item["inside"] = (
                ("At sea" if location.get("vehicle") == "ship" else "On the road")
                if any(j["vehicle"] == location["id"] for j in active(w))
                else label(w, location.get("parent", ""))
            )
    return scene


def choices(d, p, s, scene):
    w = d["world"]
    options = {"Stay": ("stay", "")}

    def add(title, action, key):
        suffix = 2
        name = title
        while name in options:
            name = f"{title} ({suffix})"
            suffix += 1
        options[name] = (action, key)

    appt = roads.appointment(w, p)
    if appt:
        scene["appointment"] = dict(
            place=label(w, appt["location"]),
            mandatory=appt["mandatory"],
            time=appt["time"],
        )
    locked = employment.context(d, p, scene)
    if not locked and (not appt or not appt["mandatory"]):
        for dest in roads.exits(w, p["location"]):
            add("Move to " + label(w, dest), "move", dest)
    for route in ([] if locked else roads.available(w, p, "npc")):
        add(
            "Depart on " + route["name"] + " for " + label(w, route["destination"]),
            "depart",
            route["id"],
        )
    if s.get("ambient"):
        for q in d["npcs"].values():
            if (
                available_npc(q)
                and q["id"] not in occupied(d)
                and q["location"] == p["location"]
            ):
                add("Talk privately to " + q["name"], "private", q["id"])
    return options if locked or len(options) > 1 else {}


def room_round(d, s, u):
    if s.get("public") and not s.get("room"):
        s["players"] = present(d, s["location"])
    if s.get("room"):
        s["players"] = present(d, s["location"])
        busy = occupied(d)
        s["active"] = [
            p["id"]
            for p in d["npcs"].values()
            if available_npc(p)
            and p["location"] == s["location"]
            and p["id"] not in busy
            and p["id"] not in s["departures"]
        ]
        for key in s["active"]:
            if key not in s["npcs"]:
                s["npcs"].append(key)
    elif not s.get("narrator"):
        require(together(d, s), "Participants are no longer together", 409)
