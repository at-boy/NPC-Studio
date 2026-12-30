"""Translate committed exchanges and actor-visible choices to quest engine inputs."""
import json
from time import time as wall_time

import community
import estate
import goods
import commissions
import lore
import quests
from domain import person, require, text, message, end


def options(d, actor=None):
    w = d["world"]
    kinds = {o["id"]: o["name"] for o in w["objects"]}
    people = [*d["npcs"].values(), *d["users"].values()]
    places = w["locations"]
    if actor:
        people = [actor, *goods._recipients(d, actor)]
        places = [loc for loc in places if estate.allowed(d, actor, loc["id"])]
        instances = goods.visible(d, actor)
    else:
        instances = d["items"].values()
    return dict(
        reward_types=quests.owned_rewards(d,actor) if actor else [dict(id=o["id"], name=o["name"]) for o in w["objects"]
                                         if o.get("portable",True) and not o.get("unique")],
        keepers=[] if actor else [dict(id=n["id"],name=n["name"]) for n in d["npcs"].values()
                                  if n.get("status","released")=="released"],
        people=[dict(id=p["id"], name=p["name"], kind="npc" if p["id"] in d["npcs"] else "player",
                     support_only=bool(p.get("support_only"))) for p in people],
        places=[dict(id="", name="Town Square" if w.get("experiment") else w["name"])]
        + [dict(id=l["id"], name=l["name"]) for l in places],
        items=[dict(id=k, name=v) for k,v in kinds.items()] + [
            dict(id=i["id"], name=(i["title"] or kinds[i["type"]])+" · "+i["id"][:6])
            for i in instances],
    )


def journals(d, actor):
    # Preserve names of referenced people without revealing their whereabouts.
    rows = quests.visible(d, actor)
    seen = {v["id"] for v in goods.visible(d,person(d,actor))} if rows else set()
    for q in rows:
        names = {}
        for k in [q["issuer"],q["assignee"],*(s.get("target","") for s in q["steps"])]:
            p = person(d,k)
            if p:
                names[k] = p["name"]
        for s in q["steps"]:
            obj = d["items"].get(s.get("item"))
            if obj:
                names[obj["id"]] = describe(d,s,seen)["item"]
        q["names"] = names
    return rows


def add_object(d, kind, body):
    """Stage both halves so invalid placement cannot leave an empty unique type."""
    if kind["unique"]:
        placement = body.get("placement")
        require(isinstance(placement, dict), "Place the unique item when creating it")
        require(not kind["consumable"], "A unique item cannot be consumed")
        staged = dict(d, world=dict(d["world"], objects=d["world"]["objects"]+[kind]),
                      items=dict(d["items"]))
        goods.create(staged, dict(placement, type=kind["id"]))
        d["items"] = staged["items"]
    d["world"]["objects"].append(kind)


def commit_transfer(d, key):
    if not d.get("quests"):
        return
    tx = d["transactions"][key]
    events = []
    op = tx["operation"]

    def emit(actor, target, item, quantity):
        if quantity > 0:
            events.append(dict(kind="transfer", actor=actor, target=target,
                                   item=item, quantity=quantity, id=f"{key}/{actor}/{item}"))

    if op in ("give", "give_stack"):
        emit(tx["actor"], tx["target"], tx["item"], 1)
    elif op in ("place", "deposit"):
        for item in tx.get("results",[tx["result"]]):
            emit(tx["actor"], d["items"][item]["holder"], item, 1)
    elif op == "accept":
        o = tx["offer"]
        for a,b,g,w in (("sender","target","give","want"),("target","sender","want","give")):
            for item, amount in o[g].items():
                copies = tx.get("moved", {}).get(o[a], {}).get(item, [])
                emit(o[a],o[b],item,amount-o[w].get(item,0)-len(copies))
                for copy in copies:
                    emit(o[a],o[b],copy,1)
    if events:
        quests.advance(d, events)


def audience(d, session):
    if session.get("public"):
        loc = session["location"]
        return set(community.present(d,loc)) | {
            p["id"] for p in d["npcs"].values()
            if p["location"] == loc and quests.available_npc(p)}
    return set(session["active"] + session["players"])


def heard(d, session, start, listeners=None):
    if not d.get("quests"):
        return
    for m in session["messages"][start:]:
        if not m.get("speech") or not person(d, m["sender"]):
            continue
        present = listeners if listeners is not None else audience(d,session)
        if session.get("public"):
            present = present.intersection(m.get("heard", []))
        else:
            present = present.intersection(session["active"] + session["players"])
        for target in present - {m["sender"]}:
            quests.advance(d, dict(kind="message", actor=m["sender"], target=target, heard=True,
                                   message=m["speech"], id=m["id"]+"/"+target))


def describe(d, step, seen, actor=None):
    if step["kind"] in lore.KINDS:
        return lore.describe(d,actor,step)
    if step["kind"]=="recruit":
        return dict(kind="recruit",offer=step["topic"])
    result = dict(step)
    item, target = step.get("item"), step.get("target", "")
    if item:
        obj = d["items"].get(item, {})
        names = {o["id"]:o["name"] for o in d["world"]["objects"]}
        result["item"] = names.get(obj.get("type",item), "unresolved object")
        if obj:
            result["item"] = ((obj.get("title") if item in seen else None) or result["item"]) + " · " + item[:6]
    if step["kind"] in ("document", "publish"):
        result.pop("fact", None)
    if step["kind"] in ("visit", "publish") or target.startswith("place:"):
        result["target"] = community.label(d["world"], target.removeprefix("place:"))
    elif target:
        result["target"] = (person(d, target) or {}).get("name","unresolved recipient")
    return result


def offer(d, p, target, choice):
    try:
        steps = json.loads(choice.get("writing",""))
    except (ValueError, RecursionError):
        require(False,"Quest needs a list of concrete steps")
    reward = None
    if isinstance(steps, dict):
        reward = steps.get("reward")
        steps = steps.get("steps")
        if reward is not None:
            require(isinstance(reward, dict) and set(reward) <= {"type", "quantity"}, "Invalid reward")
            name = text(reward.get("type"), 200, True).casefold()
            matches = [o["id"] for o in quests.owned_rewards(d,p)
                       if name in (o["id"],o["name"].casefold())]
            require(len(matches)==1, "Choose an available personal reward")
            reward["type"] = matches[0]
    require(isinstance(steps,list) and all(isinstance(s,dict) for s in steps))
    opts = options(d,p)
    for s in steps:
        for field, group in (("target","places" if s.get("kind")=="visit" else "people"),
                              ("item","items")):
            if field not in s:
                continue
            name = text(s[field], 200).casefold()
            matches = [o["id"] for o in opts[group] if name in (o["id"],o["name"].casefold())]
            require(len(matches)==1, "Unknown or ambiguous quest reference")
            s[field] = matches[0]
    title = (choice.get("speech") or choice.get("goal") or "Request from "+p["name"])[:90]
    return quests.create(d,p["id"],dict(title=title,assignee=target,steps=steps,reward=reward))


def record_reward_opportunities(d, menu, selected, problem):
    """Count only reward options actually shown on a committed NPC turn."""
    op, target = selected
    gift_type = None
    if op == "item" and not problem:
        if target["op"] == "give_stack":
            gift_type = target["id"]
        elif target["op"] == "give":
            gift_type = d["items"][target["id"]]["type"]
    for action, key in menu.values():
        if action != "reward":
            continue
        q = d["quests"][key]
        payout = q["payout"]
        if payout["state"] != "reserved":
            continue
        stats = payout.setdefault("opportunities", {})
        if op == "reward" and target == key:
            outcome = "failed"
        elif gift_type == payout["type"] and target["target"] == q["assignee"]:
            outcome = "ordinary_gifts"
        else:
            outcome = "skipped"
        stats[outcome] = stats.get(outcome, 0) + 1


def _reward_choices(d, p, ids, session, add):
    """Offer ready actions first. Reveal no remote whereabouts or third-party quest details."""
    actor = p["id"]
    held = []
    for q in d.get("quests", {}).values():
        payout = q.get("payout")
        if not payout or payout["state"] != "reserved":
            continue
        parties = {q["assignee"]}
        if payout["via"].startswith("person:"):
            parties.add(payout["via"][7:])
        if actor not in parties:
            continue
        if p.get("private"):
            alone = session.get("ambient") and audience(d, session) == {actor}
            if not alone and (session.get("public") or set(ids) != parties):
                continue
        held.append((quests.claimable(d, actor, q), q))

    # Rotate ties so a large journal cannot permanently obscure a ready handoff.
    offset = p.get("quest_cursor", 0) % max(1, len(held))
    rows = sorted(held[offset:] + held[:offset], key=lambda pair: not pair[0])
    reservations = []
    for ready, q in rows[:8]:
        payout = q["payout"]
        keeper = payout["via"] == "person:" + actor
        recipient = person(d, q["assignee"])["name"]
        label = f"{payout['quantity']} × {payout['name']}"
        if keeper:
            status = ("You owe this reward. The recipient is here and eligible."
                      if ready else "You owe this reward. Handoff requires meeting the available recipient.")
        elif payout["via"].startswith("place:"):
            status = ("Your reward is ready to collect here."
                      if ready else "Your reward awaits collection at " + payout["source"] + ".")
        else:
            status = "Only " + payout["source"] + " can hand you this reward when you meet."
        entry = dict(reward=label, reserved_for=recipient, custodian=keeper,
                     status=status, action_now=None)
        if ready:
            action = "Hand reward to " + recipient if keeper else "Collect reward"
            entry["action_now"] = add(action + " · " + label, "reward", q["id"])
        # These counts belong to the actor who was offered the choice, never the counterparty.
        if (keeper or payout["via"].startswith("place:")) and payout.get("opportunities"):
            entry["previous_opportunities"] = dict(payout["opportunities"])
        reservations.append(entry)
    return reservations


def add_choices(d, p, world, ids, session):
    actor = p["id"]
    menu = world["options"]
    physical = p["physical"]
    journal = []

    def add(label, op, value):
        while label in menu:
            label += " ·"
        menu[label] = (op, value)
        return label

    reservations = _reward_choices(d, p, ids, session, add)
    if reservations:
        physical["reserved_rewards"] = reservations
    commissions.add_choices(d,p,world,ids,session)
    lore.add_choices(d,p,world,ids,session)
    records = quests.visible(d,actor)
    visible = goods.visible(d,p) if records else []
    seen = {v["id"] for v in visible}
    pending = [q for q in records if q["status"] in ("offered","active")]
    recent = [q for q in records if q["status"] not in ("offered","active")][-2:]
    offset = p.get("quest_cursor",0) % max(1,len(pending))
    budget = 3100
    for q in pending[offset:] + pending[:offset] + recent:
        if p.get("private"):
            together = {q["issuer"],q["assignee"]} - {"admin", "discovery"}
            alone = session.get("ambient") and audience(d,session)=={actor}
            if not alone and (session.get("public") or set(ids) != together):
                continue
        own = q["assignee"] == actor
        entry = dict(title=q["title"], status=q["status"], role="assignee" if own else "issuer",
                     progress=[q["index"],len(q["steps"])])
        if q["issuer"] == "discovery":
            entry["issuer"] = "Discovered opportunity"
        if q.get("reward") or q.get("payout"):
            entry["reward"] = quests.reward_label(q.get("payout") or q["reward"])
            entry["payment"] = q.get("payout", {}).get("state", "unpaid")
        if q["status"] in ("offered","active"):
            if q["status"]=="active":
                entry["next"] = describe(d,q["steps"][q["index"]],seen,actor)
            else:
                requirements = entry["requirements"] = []
                for step in q["steps"]:
                    detail = describe(d,step,seen,actor)
                    if own and step["kind"] in ("obtain","visit","meet"):
                        if step["kind"] == "obtain":
                            key = step["item"]
                            count = p["inventory"].get(key,0) + sum(
                                list(goods._chain(d["items"],x["id"]))[-1]["holder"]=="person:"+actor
                                for x in visible if key in (x["id"],x["type"]))
                            detail["visible_carried"] = count
                            if count >= step["quantity"]:
                                detail["met_now"] = True
                        else:
                            detail["met_now"] = quests._state_met(d,p,step)
                    if len(json.dumps(requirements+[detail],ensure_ascii=False)) > 1500:
                        entry["remaining_kinds"] = [s["kind"] for s in q["steps"][len(requirements):]]
                        break
                    requirements.append(detail)
            size = len(json.dumps(entry,ensure_ascii=False))
            if size > budget:
                continue
            budget -= size
            if own:
                for action in (("accept","decline") if q["status"]=="offered" else ("abandon",)):
                    add(action.capitalize()+" quest · "+q["title"],"quest",(q["id"],action))
        journal.append(entry)
    if journal:
        physical["quest_journal"] = journal
    if not session.get("public"):
        targets = [i for i in ids if i != actor and quests.can_receive(d,i) and not any(
            q["issuer"]==actor and q["assignee"]==i for q in pending)]
        if targets:
            for i in targets:
                add("Offer quest to "+person(d,i)["name"],"quest_offer",i)
            physical["quest_choices"] = {
                k:[(dict(name=x["name"], available=x["count"]) if k=="reward_types" else x["name"])
                   for x in v if len(x["name"])<=60][:18] for k,v in options(d,p).items() if v}


def waiting(d, session, actor):
    """Offer deadlines use the host clock even when the world clock is stopped."""
    return any(q.get("offer_session")==session["id"] and q["issuer"]==actor
               and q["status"]=="offered" and q["assignee"] in session["players"]+session["active"]
               and q["reply_until"]>wall_time() for q in d.get("quests",{}).values())


def finish_departures(d, session):
    """Only carry out departures actually chosen by a model."""
    changed = False
    for actor in list(session.get("deferred_leave", [])):
        if waiting(d,session,actor):
            continue
        session["deferred_leave"].remove(actor)
        changed = True
        if session["status"]!="open" or actor not in session["active"]:
            continue
        message(session,d["npcs"][actor],action="Leaves the conversation.")
        session["active"].remove(actor)
        session["departures"][actor]=len(session["messages"])
        for trade in session["offers"]:
            if actor in (trade["sender"],trade["target"]) and trade["status"]=="pending":
                trade["status"]="expired"
        if len(session["active"])+len(session["players"])<2:
            end(session)
    return changed
