"""Private, administrator-authored claims and bindings to physical item instances."""

from copy import deepcopy

import commissions
import goods
from domain import person, require, text
from store import now, uid


def _ids(values, valid, label):
    require(isinstance(values, list) and all(isinstance(k, str) and valid(k) for k in values)
            and len(set(values)) == len(values), "Choose distinct " + label)
    return list(values)


def _live_work(d):
    for quest in d.get("quests", {}).values():
        if quest["status"] in ("offered", "active"):
            yield quest
    for template in d["world"].get("commissions", []):
        if commissions.status(d, template) not in ("expired", "completed"):
            yield template


def _remember(w, before):
    # Keep snapshots separate from the current claim projected into character context.
    w.setdefault("catalog_history", []).append(dict(time=now(), before=deepcopy(before)))


def knowledge(d, b):
    """Sources know the claim first-hand. Initial listeners inherit those same roots."""
    w = d["world"]
    previous = None
    if "id" in b:
        key = text(b["id"], 80, True)
        previous = next((f for f in w.get("facts", []) if f["id"] == key), None)
        require(previous, "Unknown claim", 404)
        require(not {"sources", "initial"} & b.keys(),
                "Sources and initial listeners are fixed. Create another account instead.")
        fact = dict(previous)
    else:
        def residents(field):
            return _ids(b.get(field, []), lambda k: person(d, k), "characters in this world")

        sources, listeners = residents("sources"), residents("initial")
        require(not listeners or sources, "Select a source for the initial listeners")
        require(set(sources).isdisjoint(listeners), "Original sources already know this claim")
        fact = dict(id=uid(), sources=sources, initial=listeners)

    def field(name, default=""):
        return b.get(name, fact.get(name, default))

    archived = field("archived", False)
    importance = field("importance", "normal")
    require(type(archived) is bool and importance in ("low", "normal", "high"),
            "Invalid archive flag or importance")
    fact.update(topic=text(field("topic"), 160, True), text=text(field("text"), 1000, True),
                conflict=text(field("conflict"), 120), importance=importance, archived=archived)
    if previous:
        if archived and not previous.get("archived"):
            for work in _live_work(d):
                require(work.get("qualification") != key and
                        not any(s.get("fact") == key for s in work["steps"]),
                        "Still needed by " + work["title"], 409)
        if fact != previous:
            _remember(w, previous)
            previous.update(fact)
    else:
        w.setdefault("facts", []).append(fact)
        for listener in listeners:
            event = dict(id=uid(), kind="share", actor="admin", target=listener, other="",
                         time=now(), session="", fact=fact["id"], origins=list(sources))
            w.setdefault("lore_events", []).append(event)
    return fact


def discoveries(d, b):
    """Replace one action's bindings. An empty selection detaches that action."""
    w = d["world"]
    item = text(b.get("item"), 80, True)
    kind = b.get("kind")
    require(item in d["items"] and kind in ("read", "examine"), "Choose a placed object and action")
    obj = goods._types(d)[d["items"][item]["type"]]
    require(not obj["consumable"], "Choose a non-consumable object")
    require(kind != "read" or obj["writable"], "Reading requires a writable object")
    available = {f["id"] for f in w.get("facts", []) if not f.get("archived")}
    offers = {c["id"] for c in w.get("commissions", []) if c["giver"] == "discovery"}
    links = w.get("discoveries", [])
    old = next((r for r in links if r["item"] == item and r["kind"] == kind), None)
    if old:
        # Keep archived references inert until restored. Never add new archived links.
        available.update(old["facts"])
    facts = _ids(b.get("facts"), available.__contains__, "active claims")
    tasks = _ids(b.get("commissions"), offers.__contains__, "discovery commissions")
    link = dict(item=item, kind=kind, facts=facts, commissions=tasks)
    if old == link:
        return link
    if old:
        _remember(w, old)
        links.remove(old)
    if facts or tasks:
        w.setdefault("discoveries", []).append(link)
    return link


def guard_type(d, owned, updated):
    """Keep placed clues and the exact objects promised by live objectives usable."""
    keys = {item["id"] for item in owned}
    actions = {r["kind"] for r in d["world"].get("discoveries", []) if r["item"] in keys}
    actions.update(s["kind"] for work in _live_work(d) for s in work["steps"]
                   if s.get("item") in keys)
    require(not actions or not updated["consumable"], "Preserve quest and discovery objects", 409)
    require(updated["writable"] or not actions & {"read", "document", "publish", "deliver_document"},
            "This object must remain writable", 409)
    require("deliver_document" not in actions or (updated["portable"] and updated["tradeable"]),
            "This document must remain transferable for delivery", 409)
    if not updated["portable"] and "publish" in actions:
        for work in _live_work(d):
            for step in work["steps"]:
                if step["kind"] == "publish" and step["item"] in keys:
                    require(d["items"][step["item"]]["holder"] == "place:" + step["target"],
                            "The publication must be movable to its destination", 409)
