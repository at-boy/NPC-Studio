"""Private quest journals. Only the server supplies committed transfer and speech events."""
from copy import deepcopy

import community
import estate
import goods
from domain import available_npc, person, require, text
from store import now, uid


def _present(d, actor, other):
    if other in d["npcs"]:
        return available_npc(d["npcs"][other])
    return other in d["users"] and (
        other in community.present(d, d["users"][other]["location"])
        or any(
            s["status"] == "open" and other in s["players"]
            and (actor in s["active"] or actor in s["players"])
            for s in d["sessions"].values()
        )
    )


def _together(d, actor, other):
    a, b = person(d, actor), person(d, other)
    return bool(a and b and a["location"] == b["location"] and _present(d, actor, other))


def _place(d, key):
    return not key or any(p["id"] == key for p in d["world"]["locations"])


def _type(d, key):
    return next((t for t in d["world"]["objects"] if t["id"] == key), None)


def _step(d, raw, assignee, issuer):
    require(isinstance(raw, dict))
    kind = raw.get("kind")
    require(kind in ("visit", "meet", "obtain", "deliver", "message"), "Unknown quest step")
    step = {"kind": kind}
    if kind != "obtain":
        target = step["target"] = text(raw.get("target"), 86, kind != "visit")
        if kind == "visit":
            known = _place(d, target)
        elif kind == "deliver" and target.startswith("place:"):
            known = _place(d, target[6:])
        else:
            require(target != assignee, "Choose someone other than the assignee")
            known = person(d, target)
        if issuer != "admin" and (kind == "visit" or target.startswith("place:")):
            known = known and estate.allowed(d, person(d, issuer), target.removeprefix("place:"))
        require(issuer == "admin" or known, "Unavailable quest target")
    if kind == "message":
        step["message"] = text(raw.get("message"), 500, True)
    if kind in ("obtain", "deliver"):
        key = step["item"] = text(raw.get("item"), 80, True)
        if issuer != "admin" and not _type(d, key):
            require(any(i["id"] == key for i in goods.visible(d, person(d, issuer))),
                    "Unavailable quest item")
        count = step["quantity"] = raw.get("quantity", 1)
        require(type(count) == int and 1 <= count <= 10**9, "Invalid quest quantity")
        require(count == 1 or (key not in d["items"] and not (_type(d,key) or {}).get("unique")), "An individual item has quantity one")
    return step


def _record(q, description, event_id=None):
    entry = dict(time=now(), text=description)
    if event_id:
        entry["event"] = event_id
    q["history"].append(entry)


def create(d, issuer, body):
    """Offer, never auto-accept. Discard client progress, status and history."""
    require(isinstance(body, dict))
    assignee = text(body.get("assignee"), 80, True)
    require(person(d, assignee), "Choose an existing assignee")
    if issuer != "admin":
        require(person(d, issuer) and (issuer == assignee or _together(d, issuer, assignee)),
                "Choose a present assignee", 409)
    raw = body.get("steps")
    require(isinstance(raw, list) and 1 <= len(raw) <= 24, "Enter 1 to 24 steps")
    q = dict(id=uid(), issuer=issuer, assignee=assignee,
             title=text(body.get("title"), 160, True),
             steps=[_step(d, step, assignee, issuer) for step in raw],
             status="offered", index=0, history=[])
    _record(q, "Quest offered")
    d.setdefault("quests", {})[q["id"]] = q
    return q


def respond(d, actor, qid, action):
    q = d.get("quests", {}).get(text(qid, 80, True))
    require(q and q["assignee"] == actor, "Quest unavailable", 404)
    transitions = {"accept": ("offered", "active"), "decline": ("offered", "declined"),
                   "abandon": ("active", "abandoned")}
    require(isinstance(action, str) and action in transitions, "Unknown quest response")
    expected, status = transitions[action]
    require(q["status"] == expected, "The quest has already changed", 409)
    q["status"] = status
    _record(q, "Quest accepted" if status == "active" else "Quest " + status)
    if status == "active":
        _advance(d, q, [])
    return q


def _carried(d, p, key):
    """Stacks plus physical items carried directly or inside a carried container."""
    count = p["inventory"].get(key, 0)
    for item in d["items"].values():
        if key in (item["id"], item["type"]):
            chain = list(goods._chain(d["items"], item["id"]))
            count += chain[-1]["holder"] == "person:" + p["id"]
    return count


def _state_met(d, p, step):
    if step["kind"] == "visit":
        return _place(d, step["target"]) and p["location"] == step["target"]
    if step["kind"] == "meet":
        return _together(d, p["id"], step["target"]) and _present(d, step["target"], p["id"])
    if step["kind"] == "obtain":
        return _carried(d, p, step["item"]) >= step["quantity"]
    return False


def _credit(d, p, step, event):
    """Check the committed recipient, item and amount, never the actor's intent."""
    key, target = event.get("item"), step["target"]
    count = event.get("quantity", 1)
    if event.get("kind") != "transfer" or type(count) != int or count < 1:
        return 0
    if not isinstance(key, str):
        return 0
    instance = d["items"].get(key)
    if step["item"] not in (key, instance["type"] if instance else None):
        return 0
    if target.startswith("place:"):
        if target != "place:" + p["location"] or not _place(d, target[6:]):
            return 0
        holder = target
    else:
        recipient = person(d, target)
        if not recipient or p["location"] != recipient["location"]:
            return 0
        holder = "person:" + target
        if not instance and recipient["inventory"].get(key, 0) >= count and _type(d, key):
            return count
    return int(bool(instance and instance["holder"] == holder and count == 1))


def _lost_prerequisite(d, p, q):
    """Only reopen an obtain step while the corresponding handoff is pending."""
    needed = {}
    for step in q["steps"][q["index"]:]:
        if step["kind"] == "deliver":
            needed.setdefault(step["item"], step["quantity"] - step.get("delivered", 0))
    for i in reversed(range(q["index"])):
        step = q["steps"][i]
        if step["kind"] in ("deliver", "obtain"):
            key = step["item"]
            remaining = needed.pop(key, 0)
            if step["kind"] == "obtain" and remaining:
                if _carried(d, p, key) < min(remaining, step["quantity"]):
                    return i, min(remaining, step["quantity"])
    return None


def _advance(d, q, events):
    p = person(d, q["assignee"])
    if not p or q["status"] != "active":
        return
    if "resume" in q:
        step = q["steps"][q["index"]]
        if _carried(d, p, step["item"]) < q["resume"]["needed"]:
            return
        q["index"] = q.pop("resume")["index"]
        _record(q, f"Item recovered. Resume at step {q['index']+1}.")
    events = list(events)
    seen = {h["event"] for h in q["history"] if "event" in h}
    # A committed handoff removes the item from the actor. Credit it before
    # checking for lost possession. One event can prove at most one step.
    while q["index"] < len(q["steps"]):
        step = q["steps"][q["index"]]
        kind = step["kind"]
        evidence = None
        if kind in ("message", "deliver"):
            target = step["target"]
            if kind == "deliver" and target.startswith("place:"):
                remaining = [k for k in step.get("placed", [])
                             if d["items"].get(k, {}).get("holder") == target]
                if len(remaining) < step.get("delivered",0):
                    _record(q, "An earlier delivery is no longer at the destination.")
                step.update(placed=remaining, delivered=len(remaining))
            for event in events:
                if (event.get("actor") != p["id"] or event.get("target") != target
                        or event.get("id") in seen):
                    continue
                if kind == "message":
                    if (event.get("kind") == "message" and event.get("message") == step["message"]
                            and (event.get("heard") is True or _together(d, p["id"], target))):
                        break
                else:
                    count = _credit(d, p, step, event)
                    if count:
                        if target.startswith("place:"):
                            if event["item"] in step["placed"]:
                                continue
                            step["placed"].append(event["item"])
                        break
            else:
                break
            evidence = event.get("id")
            if evidence:
                seen.add(evidence)
            events.remove(event)
            if kind == "deliver":
                total = min(step["quantity"], step.get("delivered", 0) + count)
                step["delivered"] = total
                if total < step["quantity"]:
                    _record(q, f"Delivered {total} of {step['quantity']}", evidence)
                    continue
        elif not _state_met(d, p, step):
            break
        q["index"] += 1
        _record(q, f"Step {q['index']} complete ({kind})", evidence)
    if q["index"] == len(q["steps"]):
        q["status"] = "completed"
        _record(q, "Quest completed")
    else:
        lost = _lost_prerequisite(d, p, q)
        if lost is not None:
            lost, needed = lost
            q["resume"] = dict(index=q["index"], needed=needed)
            q["index"] = lost
            _record(q, f"Return to step {lost+1}. Required item no longer carried.")


def advance(d, event=None):
    """Call after a world change, before save. Never accept events from clients."""
    changed = []
    for q in d.get("quests", {}).values():
        before = len(q["history"])
        _advance(d, q, event if isinstance(event, list) else [event] if event else [])
        if len(q["history"]) != before:
            changed.append(q)
    return changed


def visible(d, actor):
    """No supply or geography leaks via administrative warnings."""
    result = []
    for q in d.get("quests", {}).values():
        if actor in (q["issuer"], q["assignee"]):
            entry = deepcopy(q)
            for s in entry["steps"]:
                s.pop("placed", None)
            result.append(entry)
    return result


def _warnings(d, q):
    for actor in (q["assignee"], q["issuer"]):
        if actor != "admin" and not person(d, actor):
            yield "Missing character " + actor
    for i, step in enumerate(q["steps"][q["index"]:], q["index"] + 1):
        prefix = f"Step {i} · "
        target = step.get("target")
        if target:
            if step["kind"] == "visit" or target.startswith("place:"):
                place = target.removeprefix("place:")
                if not _place(d, place):
                    yield prefix + "Missing location " + place
            elif not person(d, target):
                yield prefix + "Missing character " + target
        if "item" in step:
            key = step["item"]
            if key in d["items"]:
                if not _type(d, d["items"][key]["type"]):
                    yield prefix + "Missing type for item " + key
                continue
            t = _type(d, key)
            if not t:
                yield prefix + "Missing item or item type " + key
                continue
            stock = sum(p["inventory"].get(key, 0) for group in ("npcs", "users")
                        for p in d[group].values())
            stock += sum(x["type"] == key for x in d["items"].values())
            needed = step["quantity"] - step.get("delivered", 0)
            if stock < needed:
                yield prefix + f"{t['name']} ({key}) has {stock} in the world, needs {needed}"


def admin(d):
    return [dict(deepcopy(q), alerts=list(_warnings(d, q))
                 if q["status"] in ("offered", "active") else [])
            for q in d.get("quests", {}).values()]


def assign(d, body):
    """One admin submission, independent journals, no changes on validation failure."""
    multiple = "assignees" in body
    recipients = body.get("assignees", [body.get("assignee")])
    require(isinstance(recipients, list) and recipients and
            all(isinstance(k, str) for k in recipients) and
            len(set(recipients)) == len(recipients), "Select distinct recipients")
    staged = dict(d, quests={})
    batch = uid()
    for key in recipients:
        q = create(staged, "admin", dict(body, assignee=key))
        q["batch"] = batch
        if key in d["npcs"]:
            q.update(status="active", assigned=True, history=[])
            _record(q, "Assigned by administrator")
            _advance(staged,q,[])
    d.setdefault("quests",{}).update(staged["quests"])
    rows = list(staged["quests"].values())
    return rows if multiple else rows[0]


def reoffer(d, key):
    """Apply the current admin assignment rule once to a legacy NPC offer."""
    q = d.get("quests",{}).get(text(key,80,True))
    require(q, "Quest not found", 404)
    require(q["issuer"]=="admin" and q["assignee"] in d["npcs"]
            and q["status"]=="offered", "Only pending admin offers to NPCs can be reoffered", 409)
    q.update(status="active",assigned=True)
    _record(q, "Reoffered and assigned by administrator")
    _advance(d,q,[])
    return q
