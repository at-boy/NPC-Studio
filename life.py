"""Integration boundaries between characters, physical state and model requests."""

from copy import deepcopy
from fastapi import HTTPException
import estate
import goods
import roads
import sleep
import waking
import sky
from domain import available_npc, person, require, text
from store import uid, now


def initialize(d):
    d["world"]["model_waking"] = True
    d["world"].setdefault("daylight", sky.DEFAULT.copy())
    d.setdefault("items", {})
    for p in d["npcs"].values():
        init_npc(d["world"], p)


def init_npc(w, p):
    if "clock_real" not in w:
        roads.init(w)
    p["rhythm"] = sleep.profile(p)
    p.setdefault("status", "released")
    p.setdefault("home", "")
    p.setdefault("proposal", None)
    p.setdefault("permanent", [])
    p.setdefault("important", {})
    p.setdefault("important_groups", {})
    p.setdefault("wakeable", False)
    p.setdefault("berth", "")
    p.setdefault("archive", [])
    p.setdefault("sleep_history", [])
    p.setdefault("location", "")
    if p["status"] == "released":
        sleep.init(w, p)


def admin_fields(d, p, b):
    init_npc(d["world"], p)
    entries = b.get("permanent", p["permanent"])
    require(isinstance(entries, list), "Permanent memories must be a list")
    p["permanent"] = [text(v, 4000, True) for v in entries]
    p["wakeable"] = b.get("wakeable", p["wakeable"])
    require(type(p["wakeable"]) == bool)
    p["berth"] = text(b.get("berth", p["berth"]), 80)
    require(
        not p["berth"] or any(l["id"] == p["berth"] for l in d["world"]["locations"]),
        "Unknown berth",
    )
    if "important" in b:
        require(isinstance(b["important"], dict))
        updated, groups = {}, {}
        for key, rows in b["important"].items():
            require(
                person(d, key)
                and key != p["id"]
                and isinstance(rows, list)
                and len(rows) <= 5,
                "Use up to five important memories per person",
            )
            if not rows:
                continue
            updated[key] = [text(v, 2000, True) for v in rows]
            old = p["important"].get(key, [])
            origins = p["important_groups"].get(key, [])
            sources = b.get("note_sources", {})
            require(isinstance(sources, dict))
            indices = sources.get(key)
            if indices is None:
                # Plain API edits are safe if provenance is uniform or notes are unchanged.
                if len({tuple(sorted(g)) for g in origins}) > 1:
                    require(
                        updated[key] == old,
                        "Include note_sources to edit notes from different groups",
                        409,
                    )
                indices = [i if i < len(old) else None for i in range(len(rows))]
            require(isinstance(indices, list) and len(indices) == len(rows))
            groups[key] = []
            for index in indices:
                require(
                    index is None or (type(index) == int and 0 <= index < len(old)),
                    "Invalid source note",
                )
                groups[key].append(
                    origins[index]
                    if index is not None and index < len(origins)
                    else [p["id"], key]
                )
        p.update(important=updated, important_groups=groups)


def protect(d, revised):
    """The location editor cannot detach a home, strand belongings or smuggle guests."""
    w = d["world"]
    previous = {l["id"]: l for l in w["locations"]}
    fresh = {l["id"]: l for l in revised}
    for c in w.get("commissions",[]):
        via = (c.get("reward") or {}).get("via", "")
        if via.startswith("place:") and via[6:]:
            require(via[6:] in fresh, "Location reserved for a commission reward",409)
    for q in d.get("quests", {}).values():
        via = (q.get("reward") or {}).get("via", "")
        if q["status"] in ("active", "offered") and via.startswith("place:") and via[6:]:
            require(via[6:] in fresh, "Change the quest reward location first", 409)
    for key, l in previous.items():
        if l.get("home_owner"):
            require(key in fresh, "A released home cannot be removed", 409)
            require(
                fresh[key]["parent"] == l.get("parent", ""),
                "Homes cannot be relocated",
                409,
            )
            fresh[key]["home_owner"] = l["home_owner"]
    candidate = dict(w, locations=revised)
    for key, l in fresh.items():
        if l.get("home_owner"):
            require(
                not estate.owner(candidate, l["parent"])
                and not roads._aboard(fresh, key),
                "Homes cannot be carried by vehicles",
            )
        if key in previous:
            require(
                estate.owner(candidate, key) == estate.owner(w, key),
                "Cannot move locations across private home boundaries",
                409,
            )
        if estate.owner(candidate, key):
            require(not l.get("vehicle"), "A home cannot contain a vehicle")
    for p in d["npcs"].values():
        require(
            not p.get("berth") or p["berth"] in fresh,
            "Reassign sleeping berths before removing this location",
            409,
        )
    for item in d["items"].values():
        holder = item["holder"]
        if holder.startswith("place:") and holder != "place:":
            require(
                holder[6:] in fresh, "Move the items out of this location first", 409
            )


def public_world(d, u, world):
    w = d["world"]

    def visible(i):
        host = estate.owner(w, i)
        return not host or (u and u.get("guest_of") == host)

    world["locations"] = [
        l
        if visible(l["id"])
        else dict(
            id=l["id"],
            name=l["name"],
            parent=l.get("parent", ""),
            description="",
            environment="",
        )
        for l in world["locations"]
        if visible(l["id"]) or l.get("home_owner")
    ]
    world["events"] = [e for e in world["events"] if visible(e["location"])]
    world["exits"] = [i for i in world["exits"] if u and estate.allowed(d, u, i)]
    return world


def can_wake(w, p):
    return (
        p.get("wakeable", False)
        and p.get("condition", {}).get("state") == "sleeping"
        and not p["condition"].get("wake_requested")
        and sleep.aboard(w, p)
    )


def journal(d, p, b):
    result = goods.act(d, p, b)
    # Do not publish the text of private reading or documents in the chat.
    key = uid()
    d["transactions"][key] = dict(
        actor=p["id"],
        time=now(),
        operation=b.get("op"),
        item=b.get("id"),
        target=b.get("target"),
        result=result.get("id"),
    )
    if b.get("op") == "deposit":
        d["transactions"][key].update(results=result["ids"], quantity=result["quantity"])
    p["revision"] = uid()
    return result


def commit_plan(p, s, choice):
    """Save only explicit model updates after a successful turn."""
    text = choice.get("plan", "").strip()
    if text == "-":
        p.pop("plan", None)
        p.pop("plan_group", None)
    elif text:
        p["plan"] = text
        p["plan_group"] = sorted(set(s.get("active", [])) | set(s.get("players", [])))


def _investigation(physical, labels):
    selected = []
    budget = 400
    for label in labels:
        if len(label) + 4 <= budget:
            selected.append(label)
            budget -= len(label) + 4
        if len(selected) == 5:
            break
    if selected:
        physical["untried_choices"] = selected


def investigation_choices(d, p, world):
    """Only annotate visible choices, never reveal contents or linked discoveries."""
    if p.get("private"):
        return
    tried = {(e["kind"], e["item"]) for e in d["world"].get("lore_events", [])
             if e["actor"] == p["id"] and e["kind"] in ("read", "examine")}
    _investigation(p["physical"], (
        label for label, (op, target) in world["options"].items()
        if op == "item" and target["op"] in ("read", "examine")
        and (target["op"], target["id"]) not in tried
    ))


def replay_investigation(context):
    """Project a recorded first encounter, with no previous reads or examinations."""
    _investigation(context["self"]["physical"], (
        label for label in context.get("available_choices", [])
        if label.startswith(("Read ", "Examine "))
    ))
    return context


def options(d, p, s, ids, world):
    w = d["world"]
    actions = world["options"]
    actions.update({"Stay": ("stay", "")})

    def add(label, op, value=""):
        name = label
        count = 2
        while name in actions:
            name = f"{label} ({count})"
            count += 1
        actions[name] = (op, value)

    for label, (op, key) in list(actions.items()):
        if op == "move" and not estate.allowed(d, p, key):
            del actions[label]
    state = p.get("condition", {}).get("state", "awake")
    fatigue = p.get("condition", {}).get("fatigue", 0)
    p["physical"] = dict(
        state=state,
        fatigue=round(fatigue, 2),
        rhythm=sleep.profile(p),
        appointments=waking.appointments(w, p, roads.world_now(w))[:4],
        home="assigned" if p.get("home") else "private quarters",
        aboard=sleep.aboard(w, p),
    )
    if p.get("plan") and (
        not p.get("private")
        or (not s.get("public") and set(p.get("plan_group", [])) == set(ids))
    ):
        p["physical"]["plan"] = p["plan"]
    if p["physical"]["rhythm"]["kind"] == "sleepless":
        p["physical"]["requires_sleep"] = False
    elif state == "resting":
        add("Finish resting", "rise")
    else:
        add("Rest here for a while", "rest")
        add(
            "Sleep aboard"
            if p["physical"]["aboard"]
            else (
                "Sleep here"
                if p.get("home") and sleep.bed_location(w, p) != p["home"]
                else "Return home and sleep"
            ),
            "sleep",
        )
    if not sleep.can_sleep(w, p):
        for label, (op, _) in list(actions.items()):
            if op == "sleep":
                del actions[label]
    if not p.get("item_proposal"):
        add("Suggest a new object for admin approval", "suggest")
    for i in s["players"]:
        u = d["users"][i]
        if estate.invitable(d, p, u):
            add("Invite " + u["name"] + " to my home", "invite", i)
        if u.get("guest_of") == p["id"]:
            add("End the visit of " + u["name"], "dismiss", i)
    for other in d["npcs"].values():
        if other.get("location") == p["location"] and can_wake(w, other):
            add("Ask to wake " + other["name"], "wake", other["id"])
    p["recollections"] = sleep.recall(p, ids, bool(s.get("public")))
    observed = p.pop("observation", None)
    if observed and (
        not p.get("private")
        or (not s.get("public") and set(observed["group"]) == set(ids))
    ):
        p["last_observation"] = observed["text"]
    if s.get("public") and p.get("private"):
        p.pop("last_observation", None)
    # Keep model prompts bounded even when a room contains hundreds of props.
    # Rotate through the full list on successive turns. Players get the full menu.
    visible = goods.visible(d, p)
    menu = list(goods.options(d, p).items())
    start = p.get("object_cursor", 0) % max(1, len(menu))
    budget = 1600
    shown = set()
    for label, body in menu[start:] + menu[:start]:
        if state == "resting" and body["op"] == "use":
            continue
        if budget < len(label) + 6 or len(shown) >= 12:
            break
        budget -= len(label) + 6
        shown.add(body["id"])
        add(label, "item", body)
    # Keep direct gifts visible alongside the rotating selection in crowded places.
    # Preserve the normal cursor so these shortcuts never displace another option.
    gifts = [
        (label, body) for label, body in menu
        if body["op"] == "give_stack" and label not in actions
    ]
    gifts.sort(key=lambda pair: pair[1]["target"] not in ids)
    gift_budget = 640
    for label, body in gifts[:12]:
        if len(label) + 6 <= gift_budget:
            add(label, "item", dict(body, extra_gift=True))
            gift_budget -= len(label) + 6
    # Closed containers and undiscovered objects stay outside the prompt.
    # Include held copies even when their actions are outside this turn's menu.
    by_id = {v["id"]:v for v in visible}
    nearby = world["scene"]["nearby_objects"] = []
    carried = p["visible_gear"] = []
    grouped = {key for group in goods.stack_ids(d,p).values() for key in group}
    for v in visible:
        if v["id"] in grouped:
            continue
        chain = list(goods._chain(d["items"],v["id"]))
        if chain[-1]["holder"] == "person:" + p["id"]:
            record = dict(name=(v["title"] or v["name"])[:100], quantity=1, copy=v["id"][:6])
            if len(chain)>1:
                bag = by_id.get(chain[1]["id"])
                record["inside"] = (bag["title"] or bag["name"])[:60] if bag else "container"
            carried.append(record)
        elif v["id"] in shown:
            nearby.append(dict(name=v["name"], title=v["title"], copy=v["id"][:6],
                               description=v["description"][:120], open=v["open"]))
    labels = {k[:6] for k in shown}
    carried.sort(key=lambda row:row["copy"] not in labels)
    investigation_choices(d, p, world)


def apply(d, p, s, op, target, choice):
    w = d["world"]
    if op in ("sleep", "rest", "rise"):
        comfort = 0
        if op == "sleep":
            loc = sleep.bed_location(w, p)
            if loc:
                definitions = {o["id"]: o for o in w["objects"]}
                comfort = max(
                    [0]
                    + [
                        definitions[v["type"]].get("comfort", 0)
                        for v in d["items"].values()
                        if v["holder"] == "place:" + loc
                        and v.get("owner") in ("", p["id"])
                    ]
                )
        sleep.begin(w, p, op, comfort, hours=choice.get("sleep_hours") if op == "sleep" else None,
                    reason=choice.get("wake_reason", "") if op == "sleep" else "")
        if op == "sleep":
            choice["leave"] = True
    elif op == "suggest":
        name, _, description = text(choice.get("writing"), 3000, True).partition("\n")
        p["item_proposal"] = dict(
            id=uid(),
            time=now(),
            name=text(name, 100, True),
            description=description.strip(),
        )
    elif op == "invite":
        estate.invite(d, p, d["users"][target])
    elif op == "dismiss":
        d["users"][target]["guest_of"] = ""
    elif op == "wake":
        q = d["npcs"][target]
        require(
            p["location"] == q["location"] and can_wake(w, q),
            "Cannot wake that character",
            409,
        )
        sleep.wake(w, q)
        q["revision"] = uid()
    elif op == "item":
        body = dict(target)
        if body["op"] in ("write", "append"):
            body["text"] = choice.get("writing", "")
        result = journal(d, p, body)
        if (result.get("comfort") and p["condition"]["state"] == "awake"
                and sleep.profile(p)["kind"] != "sleepless"):
            sleep.begin(w, p, "rest", result["comfort"])
        content = "\n".join([
            result.get("message", ""),
            *("Quest offered: " + title for title in result.get("offers", [])),
            *(f"{f['topic']}: {f['text']}" for f in result.get("learned", [])),
            *(f"{e['name']}: {e['text']}" for e in result.get("entries", [])),
        ])
        p["observation"] = dict(
            text=content[:3500], group=[*s["players"], *s["active"]]
        )
    if op != "stay":
        choice["trade"] = None
