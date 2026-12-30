"""Individual props and containers, separate from the fungible inventory ledger."""

import lore
from domain import stack_ids, person, receipt, require, text
from store import now, uid

_FLAGS = dict(
    portable=True,
    tradeable=True,
    container=False,
    writable=False,
    consumable=False,
    unique=False,
)


def _flag(value):
    require(type(value) == bool, "Expected true or false")
    return value


def definition(b):
    require(isinstance(b, dict))
    flags = {k: _flag(b.get(k, default)) for k, default in _FLAGS.items()}
    comfort = b.get("comfort", 0)
    require(
        type(comfort) == int and 0 <= comfort <= 100,
        "Comfort must be between zero and one hundred",
    )
    return dict(
        id=uid(),
        name=text(b.get("name"), 100, True),
        description=text(b.get("description", "")),
        comfort=comfort,
        **flags,
    )


def _types(d):
    return {t["id"]: {**_FLAGS, "comfort": 0, **t} for t in d["world"]["objects"]}


def _chain(items, key):
    """Object first, then each enclosing container. Guard against cycles."""
    seen = set()
    while key:
        require(key in items, "Unknown object")
        require(key not in seen, "An object cannot contain itself")
        seen.add(key)
        item = items[key]
        yield item
        kind, _, target = item["holder"].partition(":")
        key = target if kind == "item" else ""


def _entry(actor, value):
    return dict(
        author=actor["id"],
        name=actor["name"],
        time=now(),
        text=text(value, 16000, True),
    )


def quantity(b):
    n = b.get("quantity", 1)
    require(type(n) is int and 1 <= n <= 1000, "Enter 1 to 1000 whole items per placement")
    return n


def place_many(d, b):
    """Build the whole batch before publishing any physical copies."""
    n = quantity(b)
    staging = dict(d,items=dict(d["items"]))
    created = [create(staging,b) for _ in range(n)]
    d["items"].update((i["id"],i) for i in created)
    return dict(created[0], ids=[i["id"] for i in created], quantity=n)


def create(d, b):
    require(isinstance(b, dict))
    types = _types(d)
    items = d["items"]
    kind = types.get(text(b.get("type"), 80, True))
    require(kind, "Unknown object type")
    if kind["unique"]:
        require(
            not any(x["type"] == kind["id"] for x in items.values()),
            "This unique object already exists",
            409,
        )
        require(
            not any(
                p["inventory"].get(kind["id"])
                for group in ("npcs", "users")
                for p in d[group].values()
            ),
            "Unique objects cannot be stacked",
            409,
        )
    holder = text(b.get("holder"), 160, True)
    scope, sep, key = holder.partition(":")
    require(sep and scope in ("person", "item", "place"), "Invalid object placement")
    owner = text(b.get("owner", ""), 80)
    require(not owner or person(d, owner), "Unknown owner")
    if scope == "place":
        require(
            not key or any(x["id"] == key for x in d["world"]["locations"]),
            "Unknown location",
        )
    elif scope == "person":
        require(
            person(d, key) and kind["portable"], "Only portable objects can be carried"
        )
        require(not owner or owner == key, "The holder must own this object")
        owner = key
    else:
        require(
            key in items and types[items[key]["type"]]["container"],
            "Choose a container",
        )
        require(kind["portable"], "A fixture must be placed at a location")
        require(not items[key].get("reward_for"), "That container is reserved for a quest")
        owners = {item["owner"] for item in _chain(items, key) if item["owner"]}
        require(
            not owners or not owner or owners == {owner},
            "Container belongs to someone else",
        )
        if owners:
            owner = next(iter(owners))
    visibility = text(b.get("visibility", "visible"), 20)
    require(visibility in ("visible", "private", "hidden"), "Unknown visibility")
    require(visibility != "private" or owner, "Choose an owner for private objects")
    value = text(b.get("text", ""), 16000)
    require(not value or kind["writable"], "This object does not hold writing")
    opened = _flag(b.get("open", False))
    require(not opened or kind["container"], "Only containers can be open")
    item = dict(
        id=uid(),
        type=kind["id"],
        holder=holder,
        owner=owner,
        visibility=visibility,
        title=text(b.get("title", ""), 200),
        open=opened,
        entries=[_entry(dict(id="admin", name="Administrator"), value)]
        if value
        else [],
        found=[],
    )
    items[item["id"]] = item
    return item


def _can_see(items, key, p):
    for depth, x in enumerate(_chain(items, key)):
        if x.get("reward_for"):
            return False
        if depth and not x["open"]:
            return False
        if x["owner"] != p["id"]:
            if x["visibility"] == "private":
                return False
            if x["visibility"] == "hidden" and p["id"] not in x.get("found", []):
                return False
    return x["holder"] in ("place:" + p.get("location", ""), "person:" + p["id"])


def visible(d, p):
    """Public item metadata only. Contents are projected independently."""
    if not p:
        return []
    types = _types(d)
    items = d["items"]
    return [
        dict(
            types[x["type"]],
            **{
                k: x[k]
                for k in (
                    "id",
                    "type",
                    "holder",
                    "owner",
                    "visibility",
                    "open",
                    "title",
                )
            },
        )
        for key, x in items.items()
        if _can_see(items, key, p)
    ]


def _recipients(d, p):
    import community

    candidates = [
        q
        for q in d["npcs"].values()
        if q.get("status", "released") == "released"
        and q.get("condition", {}).get("state", "awake") == "awake"
    ]
    candidates.extend(community.online(d))
    return [
        q
        for q in candidates
        if q["id"] != p["id"] and q.get("location", "") == p.get("location", "")
    ]


def _title(x):
    return x.get("title") or x["name"]


def options(d, p):
    """Only these operations are legal, including for direct API calls."""
    if not p:
        return {}
    menu = {}
    types = _types(d)
    items = d["items"]
    rows = visible(d, p)
    carrying = "person:" + p["id"]
    owners = ("", p["id"])
    recipients = _recipients(d, p)
    # A container can never smuggle another person's property across a boundary.
    occupied = set()
    protected = set()
    for x in items.values():
        if x["holder"].startswith("item:"):
            occupied.add(x["holder"][5:])
            if x["owner"] not in owners:
                protected.update(c["id"] for c in _chain(items, x["id"]))
    controlled = {
        x["id"]
        for x in rows
        if all(c["owner"] in owners for c in _chain(items, x["id"]))
    }
    containers = {
        x["id"]: x
        for x in rows
        if x["container"] and x["open"] and x["id"] in controlled
    }

    def add(label, op, key, target=None):
        name = label
        index = 2
        while name in menu:
            name = f"{label} ({index})"
            index += 1
        menu[name] = dict(op=op, id=key)
        if target is not None:
            menu[name]["target"] = target

    add("Search this place", "search", "")
    if p["id"] in d["users"]:
        for key in stack_ids(d, p):
            if key not in p["inventory"]:
                add("Place one " + types[key]["name"] + " from inventory", "deposit", key)
    for key, quantity in p["inventory"].items():
        t = types[key]
        if quantity and t["portable"] and not t["unique"]:
            add("Place one " + t["name"] + " from inventory", "deposit", key)
            if t["tradeable"]:
                for q in recipients:
                    if q["inventory"].get(key, 0) < 10**9:
                        add(f"Give 1 {t['name']} to {q['name']}", "give_stack", key, q["id"])

    accounts = lore.recordable(d, p) if any(x["writable"] for x in rows) else []
    catalog = lore._facts(d) if accounts else {}
    linked = {link["item"] for link in d["world"].get("discoveries", [])}
    for collection in (d.get("quests", {}).values(), d["world"].get("commissions", [])):
        linked.update(step.get("item") for record in collection for step in record["steps"])
    for x in rows:
        key = x["id"]
        title = _title(x)
        if any(s.get("item") == key for q in d.get("quests",{}).values()
               if p["id"] in (q["issuer"],q["assignee"]) and q["status"] in ("offered","active")
               for s in q["steps"]):
            title += " · " + key[:6]
        raw = items[key]
        held = x["holder"] == carrying
        mine = key in controlled
        empty = key not in occupied
        add("Inspect " + title, "inspect", key)
        if not x["consumable"]:
            add("Examine " + title, "examine", key)
        if x["container"]:
            if x["open"]:
                add("Search inside " + title, "search", key)
            if mine:
                op = "close" if x["open"] else "open"
                add(op.capitalize() + " " + title, op, key)
        if x["writable"]:
            add("Read " + title, "read", key)
            if mine:
                written = {e.get("fact"): set(e.get("origins", [])) for e in raw["entries"]
                           if e["author"] == p["id"] and lore.current_entry(catalog, e)}
                for fact, topic, roots in accounts:
                    if roots - written.get(fact, set()):
                        add("Document " + topic[:100] + " in " + title, "document", key, fact)
                op = "append" if raw["entries"] else "write"
                add(("Append to " if op == "append" else "Write in ") + title, op, key)
        if not x["consumable"] or (mine and held and empty and not x["unique"]):
            add("Use " + title, "use", key)
        if not mine or not x["portable"] or key in protected:
            continue
        if held:
            add("Place " + title + " here", "place", key)
            for target, box in containers.items():
                if not any(c["id"] == key for c in _chain(items, target)):
                    add(f"Store {title} in {_title(box)}", "store", key, target)
            if x["tradeable"] and empty:
                for q in recipients:
                    add(f"Give {title} to {q['name']}", "give", key, q["id"])
        elif x["holder"].startswith("item:"):
            add("Retrieve " + title, "retrieve", key)
        else:
            add("Take " + title, "take", key)
        # Conversion must never discard documents, customized properties or contents.
        if (
            empty
            and not x["unique"]
            and key not in linked
            and not raw["entries"]
            and not x["title"]
            and x["visibility"] == "visible"
            and p["inventory"].get(x["type"], 0) < 10**9
        ):
            add("Add " + title + " to inventory", "withdraw", key)
    return menu


def act(d, p, b):
    """Revalidate possession, visibility and proximity at commit, not just at prompt time."""
    require(isinstance(b, dict))
    op = b.get("op")
    key = b.get("id", "")
    target = b.get("target")
    labels = options(d, p)
    label = next(
        (
            name
            for name, row in labels.items()
            if (row["op"], row["id"], row.get("target")) == (op, key, target)
        ),
        None,
    )
    require(label, "That interaction is unavailable", 409)
    place = "place:" + p.get("location", "")
    actor = p["id"]
    items = d["items"]
    types = _types(d)
    if op == "give_stack":
        other = person(d, target)
        p["inventory"][key] -= 1
        if not p["inventory"][key]:
            del p["inventory"][key]
        other["inventory"][key] = other["inventory"].get(key, 0) + 1
        p["revision"], other["revision"] = uid(), uid()
        title = types[key]["name"]
        receipt(d, other, p, f"Received 1 {title} from {p['name']}.")
        return dict(id=key, message=f"Gave 1 {title} to {other['name']}.")
    if op == "deposit":
        n = quantity(b)
        units = min(n, p["inventory"].get(key, 0))
        ids = stack_ids(d,p).get(key, [])[:n-units]
        require(len(ids) + units == n, "Insufficient inventory", 409)
        if units:
            batch = place_many(d, dict(type=key, holder=place, owner=actor, quantity=units))
            p["inventory"][key] -= units
            if not p["inventory"][key]:
                del p["inventory"][key]
        for copy in ids:
            items[copy].update(holder=place, found=[])
        if units:
            ids.extend(batch["ids"])
        p["revision"] = uid()
        count = f"{n} × " if n > 1 else ""
        return dict(id=ids[0],ids=ids,quantity=n,
                    message=f"Placed {count}{types[key]['name']} here.")
    if op == "search":
        holder = "item:" + key if key else place
        found = []
        for item in items.values():
            if (
                item["holder"] == holder
                and item["visibility"] == "hidden"
                and item["owner"] != actor
                and actor not in item.get("found", [])
            ):
                item.setdefault("found", []).append(actor)
                found.append(item["title"] or types[item["type"]]["name"])
        return dict(
            id=key,
            message="Found " + ", ".join(found) + "."
            if found
            else "Nothing new found.",
        )

    item = items[key]
    kind = types[item["type"]]
    title = item["title"] or kind["name"]
    result = dict(id=key)
    if op == "inspect":
        result["message"] = title + (
            " — " + kind["description"] if kind["description"] else ""
        )
    elif op in ("read", "examine"):
        lore.discover(d, p, item, op, result)
        if op == "read":
            result["entries"] = [{k: entry[k] for k in ("author", "name", "text", "time")}
                                 for entry in item["entries"]]
            result["message"] = (f"Read {title}." if item["entries"] or result.get("learned")
                                 or result.get("offers") else f"{title} is blank.")
        else:
            result["message"] = f"Examined {title}. " + kind.get("description", "")
    elif op == "document":
        lore.document(d, p, item, target)
        result["message"] = f"Recorded account in {title}."
    elif op in ("write", "append"):
        item["entries"].append(_entry(p, b.get("text")))
        result["message"] = f"Wrote in {title}."
    elif op in ("open", "close"):
        item["open"] = op == "open"
        result["message"] = f"{'Opened' if item['open'] else 'Closed'} {title}."
    elif op == "use":
        result["comfort"] = kind["comfort"]
        if kind["consumable"]:
            del items[key]
            result["message"] = f"Consumed {title}."
        else:
            result["message"] = f"Used {title}."
    elif op == "withdraw":
        stock = p["inventory"]
        stock[item["type"]] = stock.get(item["type"], 0) + 1
        p["revision"] = uid()
        del items[key]
        result["message"] = f"Added {title} to inventory."
    else:
        if op in ("take", "retrieve"):
            item.update(holder="person:" + actor, owner=actor)
            result["message"] = f"Picked up {title}."
        elif op == "place":
            item["holder"] = place
            lore.publish(d, p, item)
            result["message"] = f"Placed {title} here."
        elif op == "store":
            item["holder"] = "item:" + target
            result["message"] = f"Stored {title}."
        elif op == "give":
            item.update(holder="person:" + target, owner=target)
            receipt(d, person(d, target), p, f"Received {title} from {p['name']}.")
            result["message"] = f"Gave {title} to {person(d, target)['name']}."
        else:
            require(False, "Unknown operation")
        item["found"] = []
    return result
