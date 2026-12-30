"""Private, attributable accounts. Only explicit, committed choices change knowledge."""

from collections import defaultdict
from copy import deepcopy
from itertools import combinations

import community
from domain import available_npc, message, person, require, text
from store import now, uid


KINDS = {"learn", "investigate", "confirm", "inform", "report", "introduce"}


def _facts(d):
    return {f["id"]: f for f in d["world"].get("facts", [])}


def _events(d):
    return d["world"].get("lore_events", [])


def _origins(d, actor, sender=None):
    """Propagate only roots actually conveyed, never every source of the fact."""
    origins = defaultdict(set)
    for f in d["world"].get("facts", []):
        if actor in f["sources"]:
            origins[f["id"]].add(actor)
    for e in _events(d):
        if (sender is None and e["kind"] in ("read", "examine")
                and e["actor"] == actor and e.get("fact")):
            origins[e["fact"]].update(e["origins"])
        if (e["kind"] == "share" and e["target"] == actor
                and (sender is None or e["actor"] == sender)):
            origins[e["fact"]].update(e["origins"])
    return origins


def _artifact_event(d, actor, item, kind, fact="", origins=(), target=""):
    event = dict(id=uid(), time=now(), actor=actor, item=item["id"], kind=kind,
                 fact=fact, origins=sorted(origins), target=target, other="", session="")
    if kind in ("document", "publish"):
        event["recorded_text"] = _facts(d)[fact]["text"]
    d["world"].setdefault("lore_events", []).append(event)


def recordable(d, p):
    """Private NPCs must never expose an acquired account via a writing menu."""
    actor = p["id"]
    roots = _origins(d, actor, "" if p.get("private") else None)
    return [(f["id"], f["topic"], roots[f["id"]]) for f in _facts(d).values()
            if roots.get(f["id"]) and not f.get("archived")]


def current_entry(catalog, entry):
    """Treat an outdated copy as historical writing, never as the revised account."""
    f = catalog.get(entry.get("fact"))
    return bool(f and not f.get("archived") and f["text"] == entry.get("text"))


def document(d, p, item, key):
    """Copy the authoritative text and only the writer's actual information roots."""
    f = _facts(d)[key]
    roots = next(origins for k, _, origins in recordable(d, p) if k == key)
    item["entries"].append(dict(author=p["id"], name=p["name"], time=now(),
                                text=f["text"], fact=key, origins=sorted(roots)))
    _artifact_event(d, p["id"], item, "document", key, roots)
    publish(d, p, item)


def publish(d, p, item):
    """Placement or posting is a publication only when other visitors can read it."""
    place = "place:" + p.get("location", "")
    if item["holder"] != place or item["visibility"] != "visible":
        return
    catalog = _facts(d)
    for entry in item["entries"]:
        if current_entry(catalog, entry) and entry["author"] == p["id"]:
            _artifact_event(d, p["id"], item, "publish", entry["fact"], entry["origins"], place)


def discover(d, p, item, kind, result):
    """Only call after revalidating the selected operation against the current scene."""
    import commissions

    actor = p["id"]
    catalog = _facts(d)
    roots = defaultdict(set)
    offers = []
    for link in d["world"].get("discoveries", []):
        if link["item"] == item["id"] and link["kind"] == kind:
            for key in link.get("facts", []):
                roots[key].add("item:" + item["id"])
            offers.extend(link.get("commissions", []))
    if kind == "read":
        for entry in item["entries"]:
            if current_entry(catalog, entry):
                roots[entry["fact"]].update(entry["origins"])
    for key, sources in roots.items():
        fact = catalog.get(key)
        if not fact or fact.get("archived") or not sources:
            continue
        _artifact_event(d, actor, item, kind, key, sources)
        result.setdefault("learned", []).append(dict(topic=fact["topic"], text=fact["text"]))
    if not result.get("learned"):
        _artifact_event(d, actor, item, kind)
    for key in dict.fromkeys(offers):
        quest = commissions.discover(d, actor, key, item["id"], kind)
        if quest:
            result.setdefault("offers", []).append(quest["title"])


def _stances(d, actor):
    return {e["fact"]: e["kind"] for e in _events(d)
            if e["actor"] == actor and e["kind"] in ("believe", "doubt", "undecided")}


def known(d, actor):
    """Do not reveal uncontacted sources, competing accounts or secret truth flags."""
    catalog = _facts(d)
    stances = _stances(d, actor)
    acquired = _origins(d, actor)
    rows = []
    for key, sources in acquired.items():
        f = catalog.get(key)
        if not f:
            continue
        conflicts = [catalog[k]["topic"] for k in acquired if k != key and k in catalog
                     and f.get("conflict") and catalog[k].get("conflict") == f["conflict"]]
        rows.append(dict(id=key, topic=f["topic"], text=f["text"], origins=len(sources),
                         stance=stances.get(key, "undecided"), conflicts=conflicts))
    return rows


def admin(d):
    people = sorted([*d["npcs"], *d["users"]])
    holders = defaultdict(list)
    beliefs = {}
    for actor in people:
        stances = _stances(d, actor)
        beliefs[actor] = {}
        for key in _origins(d, actor):
            holders[key].append(actor)
            beliefs[actor][key] = stances.get(key, "undecided")
    facts = [dict(deepcopy(f), conflict=f.get("conflict", ""), holders=holders[f["id"]])
             for f in d["world"].get("facts", [])]
    return dict(facts=facts, events=deepcopy(_events(d)), beliefs=beliefs)


def validate_step(d, raw, assignee):
    require(isinstance(raw, dict) and isinstance(raw.get("kind"), str) and raw["kind"] in KINDS,
            "Unknown knowledge objective")
    kind = raw["kind"]
    step = dict(kind=kind)
    if kind != "introduce":
        key = text(raw.get("fact"), 80, True)
        fact = _facts(d).get(key)
        require(fact and not fact.get("archived"), "Unknown or archived account")
        step["fact"] = key
    if kind in ("introduce", "inform", "report"):
        target = text(raw.get("target"), 80, True)
        require(target != assignee and person(d, target), "Choose another existing character")
        step["target"] = target
    if kind == "introduce":
        other = text(raw.get("other"), 80, True)
        require(person(d, other) and other not in (target, assignee), "Choose two distinct contacts")
        step["other"] = other
    return step


def met(d, actor, step):
    kind = step["kind"]
    key = step.get("fact")
    if kind == "introduce":
        return any(e["actor"] == actor and e["kind"] == "introduce"
                   and {e["target"], e["other"]} == {step["target"], step["other"]}
                   for e in _events(d))
    if key not in _facts(d):
        return False
    if kind in ("learn", "confirm"):
        return len(_origins(d, actor).get(key, ())) >= (2 if kind == "confirm" else 1)
    if kind in ("inform", "report", "investigate"):
        action = "investigate" if kind == "investigate" else "share"
        return any(e["actor"] == actor and e["kind"] == action and e["fact"] == key
                   and e["target"] == step.get("target", "") for e in _events(d))
    return False


def describe(d, actor, step):
    """Quest previews identify the question, never the answer or its holders."""
    result = dict(kind=step["kind"])
    for field in ("target", "other"):
        if step.get(field):
            result[field] = (person(d, step[field]) or {}).get("name", "unknown contact")
    if step.get("fact"):
        key = step["fact"]
        result["topic"] = _facts(d).get(key, {}).get("topic", "unknown topic")
        result["known_origins"] = len(_origins(d, actor).get(key, ()))
        if step["kind"] == "confirm":
            result["required_origins"] = 2
    return result


def _present(d, s):
    here = s["location"]
    local = set(community.present(d, here))
    local.update(k for k, p in d["npcs"].items()
                 if p.get("location") == here and available_npc(p))
    if not s.get("public"):
        local.intersection_update(s["players"] + s["active"])
    return local


def _focus(d, actor):
    return [q["steps"][q["index"]] for q in d.get("quests", {}).values()
            if q["status"] == "active" and q["assignee"] == actor
            and q["index"] < len(q["steps"]) and q["steps"][q["index"]]["kind"] in KINDS | {"document", "publish"}]


def _rotate(rows, index):
    start = index % max(1, len(rows))
    return rows[start:] + rows[:start]


def _view(d, actor, session):
    """Render the same permitted choices for selection and commit."""
    p = person(d, actor)
    if not p or session.get("narrator") or session.get("status") != "open":
        return [], {}
    members = set(session["players"] + session["active"])
    present = _present(d, session)
    if actor not in members or actor not in present:
        return [], {}
    pair = not session.get("public") and len(members) == 2 and members == present
    partner = next(iter(members - {actor})) if pair else None
    private = p.get("private")
    alone = session.get("ambient") and present == {actor}
    catalog = {k: f for k, f in _facts(d).items() if not f.get("archived")}
    cursor = p.get("quest_cursor", 0)
    menu = []
    full = actor in d["users"]

    def add(label, kind, fact="", target="", other=""):
        payload = dict(kind=kind, fact=fact, target=target, other=other)
        menu.append(dict(label=label, target=payload))

    # Ambient speakers can introduce two actual local listeners without a prebuilt group.
    steps = _focus(d, actor)
    if not catalog and not steps:
        return [], {}
    pairs = [tuple(sorted((step["target"], step["other"]))) for step in steps
             if step["kind"] == "introduce" and {step["target"], step["other"]} <= present]
    if len(present) <= 10:
        pairs.extend(combinations(sorted(present - {actor}), 2))
    for a, b in list(dict.fromkeys(pairs))[:None if full else 3]:
        if met(d, actor, dict(kind="introduce", target=a, other=b)):
            continue
        add(f"Introduce {person(d, a)['name']} and {person(d, b)['name']}",
            "introduce", target=a, other=b)

    if not catalog:
        return menu, {}
    # Do not expose a privacy-restricted character's learned accounts to a new audience.
    own = {r["id"]: r for r in known(d, actor) if r["id"] in catalog}
    if private and not alone:
        permitted = _origins(d, actor, partner or "")
        own = {k: dict(v, conflicts=[], stance="undecided", origins=len(permitted[k]))
               for k, v in own.items() if k in permitted}
        steps = []
    wanted = [s["fact"] for s in steps if s.get("fact") in catalog]
    requests, answered = [], set()
    if partner:
        for event in reversed(_events(d)):
            if event.get("session") != session["id"]:
                continue
            if event["kind"] == "share" and event["actor"] == actor and event["target"] == partner:
                answered.add(event["fact"])
            if (event["kind"] == "ask" and event["actor"] == partner
                    and event["target"] == actor and event["fact"] not in answered):
                requests.append(event["fact"])
    requested = list(dict.fromkeys(requests))[:None if full else 3]
    priorities = requested + wanted + _rotate(list(own), cursor)
    selected = [k for k in dict.fromkeys(priorities) if k in own][:None if full else 5]
    projection = {}
    if wanted:
        projection["questions"] = [catalog[k]["topic"][:100] for k in dict.fromkeys(wanted) if k not in own][:3]
    if selected:
        projection["accounts"] = [
            dict(topic=own[k]["topic"][:100], text=own[k]["text"][:300], stance=own[k]["stance"],
                 origins=own[k]["origins"], conflicts=[t[:100] for t in own[k]["conflicts"][:2]])
            for k in selected]
    if partner:
        name = person(d, partner)["name"]
        if requested:
            projection["asked_about"] = [catalog[k]["topic"][:100] for k in requested if k in catalog]
        for k in list(dict.fromkeys(wanted + selected))[:None if full else 5]:
            add(f"Ask {name} about {catalog[k]['topic'][:100]}", "ask", k, partner)
        offered = _origins(d, actor, partner if private else None)
        sent = defaultdict(set)
        for event in _events(d):
            if event["actor"] == actor and event["kind"] == "share" and event["target"] == partner:
                sent[event["fact"]].update(event["origins"])
        for k in selected:
            if not (offered[k] - sent[k]):
                continue
            add(f"Share {own[k]['topic'][:100]} with {name}", "share", k, partner)
    for k in selected[:None if full else 2]:
        topic = own[k]["topic"][:100]
        add("Investigate " + topic, "investigate", k)
        for stance in ("believe", "doubt", "undecided"):
            if own[k]["stance"] != stance:
                add(f"Consider {topic}: {stance}", stance, k)
    return menu, projection


def choices(d, actor, session):
    return _view(d, actor, session)[0]


def add_choices(d, p, world, ids, session):
    if not d["world"].get("facts") and not _focus(d, p["id"]):
        return
    menu, projection = _view(d, p["id"], session)
    if projection:
        p["physical"]["lore"] = projection
    for option in menu:
        label = option["label"]
        while label in world["options"]:
            label += " ·"
        world["options"][label] = ("lore", option["target"])


def disclose(d, p, session, menu, label, followup=None):
    """Revalidate a model-selected disclosure before any movement or departure."""
    op, target = menu.get(label, ("", None))
    require(session.get("reply_to") == p["id"] and not session.get("public")
            and not session.get("players") and op == "lore" and target["kind"] == "share",
            "Unavailable disclosure", 409)
    # Sharing can remove an answered question from the bounded menu.
    # Check both choices against the same snapshot before writing either event.
    legal = [o["target"] for o in choices(d, p["id"], session)]
    require(target in legal and (followup is None or
            (followup in legal and followup["kind"] != "share")), "Unavailable exchange", 409)
    event = _record_choice(d, p, session, target)
    if followup is not None:
        _record_choice(d, p, session, followup)
    return event


def apply(d, p, session, target):
    actor = p["id"]
    require(any(target == o["target"] for o in choices(d, actor, session)),
            "This knowledge action is unavailable", 409)
    return _record_choice(d, p, session, target)


def _record_choice(d, p, session, target):
    actor = p["id"]
    kind, key, listener = target["kind"], target["fact"], target["target"]
    fact = _facts(d).get(key)
    sender = listener if p.get("private") and kind == "share" else None
    origins = sorted(_origins(d, actor, sender).get(key, ()))
    event = dict(target, time=now(), actor=actor, id=uid(), session=session["id"], origins=origins)
    if kind == "share":
        message(session, p, action=f"Shares with {person(d, listener)['name']} · {fact['topic']} — {fact['text']}")
    elif kind == "ask":
        message(session, p, action=f"Asks {person(d, listener)['name']} about {fact['topic']}.")
    elif kind == "introduce":
        message(session, p, action=f"Introduces {person(d, listener)['name']} and {person(d, target['other'])['name']}.")
    d["world"].setdefault("lore_events", []).append(event)
    return event
