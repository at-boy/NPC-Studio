"""Small, factual additions to a projected turn. Never extend or rank the menu."""
from collections import Counter
from datetime import datetime
from itertools import islice
import json


def _related(step, here, menu):
    """Match only projected names and exact choices. A match does not imply success."""
    kind = step["kind"]
    item = step.get("item", "")
    target = step.get("target", "")
    topic = step.get("topic", "")[:100]
    labels = set()
    if kind == "recruit" and step.get("offer"):
        labels.update(s for s in menu if s.startswith("Offer commission · " + step["offer"] + " to "))
    if kind == "introduce" and target and step.get("other"):
        other = step["other"]
        labels.update((f"Introduce {target} and {other}", f"Introduce {other} and {target}"))
    if kind == "obtain":
        labels.update(("Take " + item, "Retrieve " + item))
    if kind in ("deliver", "deliver_document", "publish"):
        if here == target:
            labels.update((f"Place one {item} from inventory", f"Place {item} here"))
        else:
            labels.update((f"Give 1 {item} to {target}", f"Give {item} to {target}"))
    if kind in ("document", "publish") and topic:
        labels.add(f"Document {topic} in {item}")
    if kind in ("visit", "publish", "deliver"):
        labels.add("Move to " + target)
    if kind in ("read", "examine"):
        labels.add(kind.capitalize() + " " + item)
    if kind in ("report", "inform", "meet", "message", "deliver", "deliver_document"):
        labels.add("Talk privately to " + target)
    if kind in ("report", "inform"):
        labels.add(f"Share {topic} with {target}")
    if kind in ("learn", "investigate", "confirm") and topic:
        labels.add("Investigate " + topic)
        labels.update(s for s in menu if s.startswith("Ask ") and s.endswith(" about " + topic))
    return [s for s in menu if s in labels and len(s) <= 120][:2]


def _updates(d, actor, options, turns):
    # Journal and model log use store.now(). Timeline local time can run faster.
    counts = {}
    for op, value in options.values():
        if op != "quest" or value[1] != "abandon":
            continue
        q = d.get("quests", {}).get(value[0])
        if not q or q["assignee"] != actor or q["status"] != "active" or not q.get("history"):
            continue
        key = (q["title"], q["index"])
        if key in counts:  # Ambiguous titles cannot be mapped to projected entries.
            counts[key] = None
            continue
        try:
            last = datetime.fromisoformat(q["history"][-1]["time"])
            counts[key] = sum(datetime.fromisoformat(d["logs"][e["log"]]["time"]) > last for e in turns)
        except (ValueError, KeyError, TypeError):
            counts[key] = None
    return counts


def _recent(p, actions):
    if p.get("private") or not p.get("id"):
        return []
    return list(islice((e for e in reversed(actions)
                        if e.get("npc") == p["id"] and e.get("operation")), 8))


def _build(p, world, places, location, menu, turns, updates):
    scene = world.get("scene", {})
    travelling = {j["vehicle"] for j in scene.get("journeys", [])}

    def name(key):
        if key == "":
            return "Town Square" if world.get("experiment") else world.get("name", "")
        return places.get(key, {}).get("name", "")

    here = name(location)
    path = []
    key = location
    while key in places and name(key) not in travelling and len(path) < 3:
        key = places[key].get("parent")
        if not key or key in path or key == location or key not in places:
            break
        path.append(key)
    out = dict(here=here[:80], inside=[name(k)[:80] for k in path])

    def append(field, value):
        rows = out.setdefault(field, [])
        rows.append(value)
        if len(json.dumps(out, ensure_ascii=False)) > 1150:
            rows.pop()
            if not rows:
                del out[field]

    if turns:
        moves = [(e["location"], e["destination"]) for e in turns
                 if e["operation"] == "move" and not e.get("failed")
                 and "location" in e and "destination" in e and e["location"] != e["destination"]]
        out.update(recent_turns=len(turns), moves=len(moves),
                   reversals=sum(a == b[::-1] for a, b in zip(moves, moves[1:])),
                   failed=sum(bool(e.get("failed")) for e in turns))
        if moves and moves[0][1] == location and name(moves[0][0]):
            out["arrived_from"] = name(moves[0][0])[:80]
        counts = Counter(e.get("item_op") or e["operation"] for e in turns)
        out["repeated_operations"] = {k: v for k, v in counts.items() if v > 1 and len(k) <= 24}

    journal = [q for q in p["physical"].get("quest_journal", []) if q["role"] == "assignee"]
    for q in [q for q in journal if q["status"] == "completed"][-2:]:
        append("resolved", q["title"][:80])
    for q in [q for q in journal if q["status"] == "active" and q.get("next")][:3]:
        step = q["next"]
        row = dict(title=q["title"][:80], kind=step["kind"])
        n = updates.get((q["title"], q["progress"][0]))
        if n:
            row["turns_since_journal_update"] = n
        labels = _related(step, here, menu)
        if labels:
            row["related_choices"] = labels
        append("unfinished", row)

    parent = places.get(location, {}).get("parent", "")
    for label, (op, dest) in menu.items():
        if op == "move" and len(label) <= 100:
            field = "outward" if dest == parent else "inward"
            if len(out.get(field, [])) < 4:
                append(field, label)
    # Escaping control characters can inflate even length-limited names.
    if len(json.dumps(out, ensure_ascii=False)) > 1150:
        out = dict(here=here[:80])
    p["physical"]["awareness"] = out


def add(d, p, world, ids, session):
    """Call after audience filtering and all legal choice restrictions."""
    places = {x["id"]: x for x in world["locations"]}
    turns = _recent(p, d.get("timeline", []))
    menu = world["options"]
    updates = _updates(d, p["id"], menu, turns) if turns else {}
    _build(p, world, places, p["location"], menu, turns, updates)


def replay(context, locations, actions=None):
    """Offline only. Caller supplies historical places and strictly prior events."""
    p, world = context["self"], context["world"]
    places = {x["id"]: x for x in locations}
    by_name = {}
    for key, place in places.items():
        label = place["name"]
        by_name[label] = key if label not in by_name else None
    scene = world.get("scene", {})
    here = (scene.get("location") or {}).get("name")
    location = by_name.get(here) if here else ""
    menu = {}
    for label in context.get("available_choices", []):
        dest = label.removeprefix("Move to ")
        if dest != label and dest == world.get("name") and dest not in by_name:
            menu[label] = ("move", "")
        elif dest != label and dest in by_name and by_name[dest]:
            menu[label] = ("move", by_name[dest])
        else:
            menu[label] = ("other", "")
    # Docking changes the parent. Recover it from the historical exits, never today's port.
    if places.get(location, {}).get("vehicle"):
        docks = [dest for op, dest in menu.values()
                 if op == "move" and dest and places[dest].get("parent") != location]
        places[location] = dict(places[location], parent=docks[0] if len(docks) == 1 else "")
    p.setdefault("physical", {})
    _build(p, world, places, location, menu, _recent(p, actions or []), {})
    return context
