"""Private quest journals. Only the server supplies committed transfer and speech events."""
from copy import deepcopy

import commissions
import lore
import community
import estate
import goods
from domain import available_npc, person, receipt, require, stack_ids, text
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


ARTIFACT_STEPS = {"read", "locate", "document", "deliver_document", "publish", "examine"}


def _artifact_step(d, raw, assignee, issuer):
    require(issuer == "admin", "Use an authorized document objective", 403)
    kind = raw["kind"]
    key = text(raw.get("item"), 80, True)
    item = d["items"].get(key)
    obj = _type(d, item["type"]) if item else None
    require(obj and not obj.get("consumable"), "Choose a permanent object instance")
    if kind not in ("locate", "examine"):
        require(obj.get("writable"), "Choose a readable object")
    step = dict(kind=kind, item=key)
    if kind in ("document", "publish"):
        key = text(raw.get("fact"), 80, True)
        f = lore._facts(d).get(key)
        require(f and not f.get("archived"), "Choose an active account")
        step.update(fact=key, topic=f["topic"])
    if kind == "publish":
        target = text(raw.get("target"), 80)
        require(_place(d, target) and item["visibility"] == "visible",
                "Choose a visible document and an existing destination")
        require(obj.get("portable", True) or item["holder"] == "place:" + target,
                "This fixture cannot be moved to that destination")
        step["target"] = target
    if kind == "deliver_document":
        target = text(raw.get("target"), 80, True)
        require(person(d, target) and target != assignee, "Choose another existing character")
        require(obj.get("portable", True) and obj.get("tradeable", True),
                "Choose a transferable document")
        step["target"] = target
    return step


def _step(d, raw, assignee, issuer):
    require(isinstance(raw, dict))
    kind = raw.get("kind")
    require(isinstance(kind,str),"Choose an objective")
    if kind in ARTIFACT_STEPS:
        return _artifact_step(d, raw, assignee, issuer)
    if kind in lore.KINDS or kind=="recruit":
        require(issuer=="admin","Use an authorized social objective",403)
        if kind=="recruit":
            key=text(raw.get("commission"),80,True)
            c=commissions.catalogue(d).get(key)
            require(c and c["giver"]==assignee, "Choose a commission distributed by this giver")
            return dict(kind=kind,commission=key,topic=c["title"])
        step=lore.validate_step(d,raw,assignee)
        if step.get("fact"):
            step["topic"]=lore.describe(d,assignee,step)["topic"]
        return step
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


def owned_rewards(d, p):
    """Eligible stacks and individual props. Do not expose contents of containers."""
    kinds = {t["id"]: t for t in d["world"]["objects"]
             if t.get("portable", True) and t.get("tradeable", True)}
    groups = stack_ids(d, p)
    choices = []
    grouped = set()
    for key, t in kinds.items():
        copies = groups.get(key, [])
        grouped.update(copies)
        count = len(copies) + p["inventory"].get(key, 0)
        if count and not t.get("unique"):
            choices.append(dict(id=key, name=t["name"], count=count))
    occupied = {i["holder"][5:] for i in d["items"].values() if i["holder"].startswith("item:")}
    excluded = grouped | occupied
    for i in goods.visible(d, p):
        if (i["holder"] == "person:" + p["id"] and i["owner"] == p["id"]
                and i["type"] in kinds and i["id"] not in excluded):
            choices.append(dict(id=i["id"], name=(i["title"] or kinds[i["type"]]["name"])
                                + " · " + i["id"][:6], count=1))
    return choices


def _pledge(d, q, raw):
    giver = person(d, q["issuer"])
    require(isinstance(raw, dict) and set(raw) <= {"type", "quantity"}
            and q["issuer"] != q["assignee"], "Offer only your own items to another character", 403)
    key = text(raw.get("type"), 80, True)
    count = goods.quantity(raw)
    option = next((o for o in owned_rewards(d, giver) if o["id"] == key), None)
    require(option and option["count"] >= count, "Reward no longer available", 409)
    via = "person:" + giver["id"]
    if key in d["items"]:
        ids = [key]
    else:
        ids = stack_ids(d, giver).get(key, [])[:count]
        units = count - len(ids)
        if units:
            batch = goods.place_many(d, dict(type=key, quantity=units, holder=via))
            ids.extend(batch["ids"])
            giver["inventory"][key] -= units
            if not giver["inventory"][key]:
                del giver["inventory"][key]
    for k in ids:
        d["items"][k].update(reward_for=q["assignee"], reward_quest=q["id"])
    giver["revision"] = uid()
    q["pledge"] = ids
    q["reward"] = dict(type=d["items"][ids[0]]["type"], quantity=count, via=via,
                       source=giver["name"], name=option["name"], personal=True)


def _release(d, q):
    if not q.get("pledge"):
        return
    for key in q.pop("pledge"):
        item = d["items"][key]
        item.pop("reward_for")
        item.pop("reward_quest")
    person(d, q["issuer"])["revision"] = uid()
    _record(q, "Reserved items returned to giver · " + reward_label(q["reward"]))
    q["reward"]["released"] = True


def reward_spec(d, raw, assignee):
    """Only administrators may promise newly created items."""
    if raw is None:
        return None
    require(isinstance(raw, dict), "Invalid reward")
    key = text(raw.get("type"), 80, True)
    kind = _type(d, key)
    require(kind and kind.get("portable", True) and not kind.get("unique"),
            "Choose a portable, non-unique reward type")
    via = text(raw.get("via"), 160, True)
    if via.startswith("place:"):
        require(_place(d, via[6:]), "Unknown reward location")
        label = community.label(d["world"], via[6:])
        if not via[6:] and d["world"].get("experiment"):
            label = "Town Square"
    elif via.startswith("person:"):
        keeper = d["npcs"].get(via[7:])
        require(keeper and keeper.get("status", "released") == "released"
                and via != "person:" + assignee, "Choose another released NPC to hold the reward")
        label = keeper["name"]
    else:
        require(via == "system", "Choose system, location or NPC delivery")
        label = "System"
    return dict(type=key, quantity=goods.quantity(raw), via=via, name=kind["name"], source=label)


def reward_label(spec):
    return f"{spec['quantity']} × {spec['name']} · {spec['source']}" if spec else "No reward"


def _pay(d, q, spec):
    require(not q.get("payout"), "Reward already issued", 409)
    if not spec:
        return
    recipient = q["assignee"]
    require(person(d, recipient), "Unknown reward recipient", 409)
    if spec.get("personal"):
        require(q.get("pledge"), "The original reward has already been returned", 409)
        q["payout"] = dict(spec, state="reserved", ids=q.pop("pledge"), issued=now())
        _record(q, "Ready for handoff · " + reward_label(spec))
        return
    direct = spec["via"] == "system"
    holder = "person:" + recipient if direct else spec["via"]
    batch = goods.place_many(d, dict(type=spec["type"], quantity=spec["quantity"], holder=holder))
    if not direct:
        for key in batch["ids"]:
            d["items"][key].update(reward_for=recipient, reward_quest=q["id"])
    q["payout"] = dict(spec, state="delivered" if direct else "reserved",
                       ids=batch["ids"], issued=now())
    _record(q, ("Reward delivered · " if direct else "Reward reserved · ") + reward_label(spec))


def administer(d, body):
    """Record an override separately from the evidence for individual steps."""
    q = d.get("quests", {}).get(text(body.get("id"), 80, True))
    require(q, "Quest not found", 404)
    action = body.get("action")
    require(action in ("cancel", "complete", "reward"), "Unknown quest operation")
    require(q["status"] in ("offered", "active", "declined", "abandoned")
            and not q.get("payout"), "Quest already closed", 409)
    require(body.get("expected") == q["status"] and body.get("history_length") == len(q["history"]),
            "Quest changed. Refresh and review it again.", 409)
    if action == "reward":
        require(q["status"] in ("offered", "active") and "reward" in body, "Quest is not open")
        spec = reward_spec(d, body["reward"], q["assignee"])
        _release(d, q)
        _record(q, "Administrator changed reward from " + reward_label(q.get("reward"))
                + " to " + reward_label(spec))
        q["reward"] = spec
        return q
    mode = body.get("payment")
    require(mode in ("original", "none", "replacement"), "Choose a reward option")
    raw = q.get("reward") if mode == "original" else body.get("reward")
    require(mode == "none" or raw is not None, "Choose a reward")
    spec = None
    if mode == "original" and raw.get("personal"):
        spec = raw
    elif mode != "none":
        spec = reward_spec(d, raw, q["assignee"])
    _pay(d, q, spec)
    _release(d, q)
    q["override"] = dict(at=now(), previous=q["status"], payment=mode)
    q["status"] = "completed" if action == "complete" else "cancelled"
    _record(q, "Administrator marked quest " + q["status"] + " · " + reward_label(spec))
    return q


def claimable(d, actor, q):
    payout = q.get("payout")
    if not payout or payout["state"] != "reserved":
        return False
    via = payout["via"]
    if via.startswith("place:"):
        return (actor == q["assignee"] and person(d, actor)["location"] == via[6:]
                and _present(d, actor, actor))
    return (via == "person:" + actor and _present(d, actor, actor)
            and _together(d, actor, q["assignee"]))


def claim(d, actor, key):
    q = d.get("quests", {}).get(text(key, 80, True))
    require(q and claimable(d, actor, q), "Reward unavailable here", 409)
    payout = q["payout"]
    copies = [d["items"].get(k) for k in payout["ids"]]
    require(all(i and i.get("reward_for") == q["assignee"] and i.get("reward_quest") == key
                and i["holder"] == payout["via"] for i in copies), "Reward reservation changed", 409)
    for item in copies:
        item.update(holder="person:" + q["assignee"], owner=q["assignee"], found=[])
        item.pop("reward_for")
        item.pop("reward_quest")
    recipient = person(d, q["assignee"])
    recipient["revision"] = uid()
    receipt(d, recipient, person(d, actor), "Received quest reward · " + reward_label(payout))
    if payout["via"].startswith("person:"):
        person(d, actor)["revision"] = uid()
    payout.update(state="delivered", delivered=now())
    _record(q, "Reward collected · " + reward_label(payout))
    return q


def can_receive(d, key):
    """Supporting residents may issue quests and take part in objectives, never enroll."""
    return bool(person(d, key)) and not d["npcs"].get(key, {}).get("support_only")


def create(d, issuer, body):
    """Offer, never auto-accept. Discard client progress, status and history."""
    require(isinstance(body, dict))
    assignee = text(body.get("assignee"), 80, True)
    require(can_receive(d, assignee), "Choose an existing character who can receive quests")
    if issuer != "admin":
        require(person(d, issuer) and (issuer == assignee or _together(d, issuer, assignee)),
                "Choose a present assignee", 409)
    raw = body.get("steps")
    require(isinstance(raw, list) and 1 <= len(raw) <= 24, "Enter 1 to 24 steps")
    q = dict(id=uid(), issuer=issuer, assignee=assignee,
             title=text(body.get("title"), 160, True),
             steps=[_step(d, step, assignee, issuer) for step in raw],
             status="offered", index=0, history=[])
    if body.get("reward") is not None:
        if issuer == "admin":
            q["reward"] = reward_spec(d, body["reward"], assignee)
        else:
            _pledge(d, q, body["reward"])
    _record(q, "Quest offered")
    d.setdefault("quests", {})[q["id"]] = q
    return q


def respond(d, actor, qid, action):
    q = d.get("quests", {}).get(text(qid, 80, True))
    if action == "handoff":
        require(q and q["issuer"] == actor and actor in d["users"], "Quest unavailable", 404)
        return claim(d, actor, qid)
    require(q and q["assignee"] == actor, "Quest unavailable", 404)
    if action == "claim":
        return claim(d, actor, qid)
    transitions = {"accept": ("offered", "active"), "decline": ("offered", "declined"),
                   "abandon": ("active", "abandoned")}
    require(isinstance(action, str) and action in transitions, "Unknown quest response")
    expected, status = transitions[action]
    require(q["status"] == expected, "The quest has already changed", 409)
    if status=="active":
        require(can_receive(d, actor), "This character cannot take quests", 409)
        commissions.guard_accept(d,q)
        q["accepted_at"]=now()
    if status in ("declined", "abandoned"):
        _release(d, q)
    q["status"] = status
    _record(q, "Quest accepted" if status == "active" else "Quest " + status)
    if status == "active":
        if q.get("policy")=="cooperative":
            commissions.advance_team(d,commissions.catalogue(d)[q["commission"]],[])
        else:
            _advance(d, q, [])
    if q.get("commission"):
        commissions.sync(d)
    return q


def _carried(d, p, key):
    """Stacks plus physical items carried directly or inside a carried container."""
    count = p["inventory"].get(key, 0)
    for item in d["items"].values():
        if not item.get("reward_for") and key in (item["id"], item["type"]):
            chain = list(goods._chain(d["items"], item["id"]))
            count += chain[-1]["holder"] == "person:" + p["id"]
    return count


def _state_met(d, p, step):
    if step["kind"] in lore.KINDS:
        return lore.met(d,p["id"],step)
    if step["kind"] == "locate":
        return any(x["id"] == step["item"] for x in goods.visible(d, p))
    if step["kind"] in ("read", "examine", "document", "publish"):
        fact = lore._facts(d).get(step["fact"]) if "fact" in step else None
        return any(e["kind"] == step["kind"] and e["actor"] == p["id"]
                   and e.get("item") == step["item"]
                   and ("fact" not in step or (fact and e["fact"] == step["fact"]
                                                and e.get("recorded_text") == fact["text"]))
                   and ("target" not in step or e["target"] == "place:" + step["target"])
                   for e in lore._events(d))
    if step["kind"]=="recruit":
        c=commissions.catalogue(d).get(step["commission"])
        return bool(c and c["giver"]==p["id"] and sum("accepted_at" in q
                    for q in commissions.accepted(commissions.records(d,c))) >= c["limit"])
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
    if step["kind"] == "deliver_document":
        if not instance or key != step["item"]:
            return 0
        if not instance["entries"] and not any(
                link["kind"] == "read" and link["item"] == key
                and (link.get("facts") or link.get("commissions"))
                for link in d["world"].get("discoveries", [])):
            return 0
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


def _advance(d, q, events, contributor=None):
    p = person(d, contributor or q["assignee"])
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
        if kind in ("message", "deliver", "deliver_document"):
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
        detail = " · " + p["name"] if contributor else ""
        _record(q, f"Step {q['index']} complete ({kind})" + detail, evidence)
    if contributor:
        return
    if q["index"] == len(q["steps"]):
        _pay(d, q, q.get("reward"))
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
    events = event if isinstance(event, list) else [event] if event else []
    rows = list(d.get("quests", {}).values())
    before = {q["id"]:len(q["history"]) for q in rows}
    for q in rows:
        if q.get("policy") != "cooperative":
            _advance(d,q,events)
    for c in d["world"].get("commissions",[]):
        if c["policy"]=="cooperative":
            commissions.advance_team(d,c,events)
    commissions.sync(d)
    return [q for q in rows if len(q["history"]) != before[q["id"]]]


def visible(d, actor):
    """No supply or geography leaks via administrative warnings."""
    result = []
    for q in d.get("quests", {}).values():
        if actor in (q["issuer"], q["assignee"]):
            entry = deepcopy(q)
            entry.pop("pledge", None)
            entry["can_delegate"]=actor==q["assignee"] and commissions.can_delegate(d,q)
            if entry.get("payout"):
                entry["can_handoff"] = actor == q["issuer"] and claimable(d, actor, q)
                entry["payout"].pop("ids", None)
                entry["payout"].pop("opportunities", None)
                entry["can_claim"] = actor == q["assignee"] and claimable(d, actor, q)
            for s in entry["steps"]:
                s.pop("placed", None)
            result.append(entry)
    return result


def _warnings(d, q):
    for actor in (q["assignee"], q["issuer"]):
        if actor not in ("admin", "discovery") and not person(d, actor):
            yield "Missing character " + actor
    for i, step in enumerate(q["steps"][q["index"]:], q["index"] + 1):
        prefix = f"Step {i} · "
        target = step.get("target")
        if target:
            if step["kind"] in ("visit", "publish") or target.startswith("place:"):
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
            stock += sum(x["type"] == key and not x.get("reward_for") for x in d["items"].values())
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
    staged = dict(d, quests={}, items=dict(d.get("items", {})))
    batch = uid()
    for key in recipients:
        q = create(staged, "admin", dict(body, assignee=key))
        q["batch"] = batch
        if key in d["npcs"]:
            q.update(status="active", assigned=True, history=[])
            _record(q, "Assigned by administrator")
            _advance(staged,q,[])
    d.setdefault("items",{}).update(staged["items"])
    d.setdefault("quests",{}).update(staged["quests"])
    rows = list(staged["quests"].values())
    return rows if multiple else rows[0]


def reoffer(d, key):
    """Apply the current admin assignment rule once to a legacy NPC offer."""
    q = d.get("quests",{}).get(text(key,80,True))
    require(q, "Quest not found", 404)
    require(not q.get("commission") and q["issuer"]=="admin" and q["assignee"] in d["npcs"]
            and can_receive(d,q["assignee"]) and q["status"]=="offered", "Only pending admin offers to NPCs can be reoffered", 409)
    q.update(status="active",assigned=True)
    _record(q, "Reoffered and assigned by administrator")
    _advance(d,q,[])
    return q
