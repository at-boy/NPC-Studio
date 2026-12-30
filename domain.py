"""World transitions run synchronously on one event loop. No model I/O here."""

from fastapi import HTTPException

from store import now, uid


def require(test, detail="Invalid request", code=422):
    if not test:
        raise HTTPException(code, detail)


def text(value, limit=4000, required=False):
    require(
        isinstance(value, str)
        and len(value) <= limit
        and (not required or value.strip()),
        f"Expected text up to {limit} characters",
    )
    try:
        value.encode("utf-8")
    except UnicodeError:
        require(False, "Invalid text encoding")
    return value.strip()


def person(d, key):
    return d["users"].get(key) or d["npcs"].get(key)


def find_user(d, name):
    name = text(name, 60).casefold()
    return next((u for u in d["users"].values() if u["name"].casefold() == name), None)


def available_npc(p):
    return (
        p.get("status", "released") == "released"
        and p.get("condition", {}).get("state") != "sleeping"
    )


def occupied(d):
    return {
        i for s in d["sessions"].values() if s["status"] == "open" for i in s["active"]
    } | d.get("_remembering", set())


def create_session(d, body, admin):
    narrator = body.get("narrator", False)
    require(
        type(narrator) == bool and not (admin and narrator), "Narrator requires a user"
    )
    user = {} if admin else find_user(d, body.get("username"))
    require(admin or user, "Choose a username first")
    players = body.get("players", [])
    require(
        isinstance(players, list)
        and all(isinstance(k, str) and k in d["users"] for k in players)
        and len(set(players)) == len(players)
        and user.get("id") not in players
        and not (players and (admin or narrator)),
        "Select distinct players",
    )
    players = ([user["id"]] if user else []) + players
    public = body.get("public", False)
    require(type(public) == bool and not (public and narrator), "Invalid session type")
    location = text(body.get("location", user.get("location", "")), 80)
    label = next(
        (p["name"] for p in d["world"]["locations"] if p["id"] == location), ""
    )
    require(not location or label, "Unknown location")
    ids = body.get("npcs", [])
    require(
        isinstance(ids, list)
        and all(isinstance(i, str) and i in d["npcs"] for i in ids)
        and len(ids) == len(set(ids))
        and (
            not ids
            if narrator
            else len(ids) + len(players) >= 2 or (public and not admin)
        ),
        "Select distinct characters",
    )
    require(
        all(available_npc(d["npcs"][i]) for i in ids), "Character is unavailable", 409
    )
    require(not occupied(d).intersection(ids), "A character is already busy", 409)
    if not narrator:
        require(
            all(person(d, i).get("location", "") == location for i in [*ids, *players]),
            "Everyone must be in the same place",
            409,
        )
    cap = body.get("max_rounds", 0) if admin else 0
    require(
        type(cap) == int and (not admin or 0 <= cap <= 1000),
        "Use 0 for no limit or 1 to 1000 rounds",
    )
    return dict(
        id=uid(),
        user=user.get("id", ""),
        username=user.get("name", ""),
        public=public,
        players=players,
        npcs=ids,
        narrator=narrator,
        location=location,
        location_name=label,
        active=list(ids),
        status="open",
        round=0,
        max_rounds=cap,
        created=now(),
        updated=now(),
        error="",
        messages=[],
        offers=[],
        departures={},
        topic=text(body.get("topic", "")),
    )


def message(s, p, speech="", action=""):
    s["updated"] = now()
    s["messages"].append(
        dict(
            id=uid(),
            sender=p["id"],
            name=p["name"],
            speech=speech,
            action=action,
            time=s["updated"],
        )
    )


def end(s):
    s.update(status="ended", active=[], updated=now())
    for o in s["offers"]:
        if o["status"] == "pending":
            o["status"] = "expired"


def inventory(d, values):
    ids = {
        o["id"]
        for o in d["world"]["objects"]
        if not o.get("unique") and o.get("portable", True)
    }
    require(
        isinstance(values, dict)
        and all(
            k in ids and type(v) == int and 0 < v <= 10**9 for k, v in values.items()
        ),
        "Invalid inventory or quantity",
    )
    return values


def receipt(d, recipient, other, text):
    # Short-lived, audience-scoped evidence only. The recipient chooses what to retain.
    if recipient["id"] in d["npcs"]:
        event = dict(group=[recipient["id"], other["id"]], text=text, receipt=True)
        recipient["feedback"] = (recipient.get("feedback", []) + [event])[-3:]


def stack_ids(d, p):
    """Only interchangeable, visible, directly held copies can fill a type order."""
    kinds = {o["id"] for o in d["world"]["objects"] if o.get("portable", True)
             and not any(o.get(flag) for flag in ("unique", "container", "writable"))}
    groups = {}
    evidence = {link["item"] for link in d["world"].get("discoveries", [])}
    for item in d.get("items", {}).values():
        if (item["id"] not in evidence and not item.get("reward_for") and item["holder"] == "person:" + p["id"] and item["owner"] == p["id"]
                and item["type"] in kinds and item["visibility"] == "visible"
                and not item["title"] and not item["entries"]):
            groups.setdefault(item["type"], []).append(item["id"])
    return groups


def stock(d, p):
    totals = dict(p["inventory"])
    for kind, copies in stack_ids(d, p).items():
        totals[kind] = totals.get(kind, 0) + len(copies)
    return totals


def trade(d, s, actor, b):
    op = b.get("operation")
    require(op in ("offer", "counter", "accept", "reject"), "Unknown trade")
    old = next((o for o in s["offers"] if o["id"] == b.get("offer_id")), None)
    if op != "offer":
        require(
            old and old["target"] == actor and old["status"] == "pending",
            "Offer unavailable",
            409,
        )
    target = b.get("target") if op == "offer" else old["sender"]
    require(
        target and target != actor and target in [*s["active"], s["user"]],
        "Invalid trade partner",
    )
    a, other = person(d, actor), person(d, target)

    require(
        actor in [*s["active"], s["user"]] and a and other
        and a.get("location", "") == other.get("location", "") == s.get("location", ""),
        "Both trade partners must still be here",
        409,
    )

    moved = {}

    def owns(p, items):
        totals = stock(d,p)
        require(
            all(totals.get(k, 0) >= q for k, q in items.items()),
            "Insufficient inventory",
            409,
        )

    if op in ("offer", "counter"):
        give = inventory(d, b.get("give", {}))
        want = inventory(d, b.get("want", {}))
        require(give or want, "Add an item")
        require(
            not any(
                o["id"] in (give | want) and not o.get("tradeable", True)
                for o in d["world"]["objects"]
            ),
            "Item is not tradeable",
        )
        owns(a, give)
        owns(other, want)
        if op == "counter":
            old["status"] = "countered"
        offer = dict(
            id=uid(),
            sender=actor,
            target=target,
            give=give,
            want=want,
            status="pending",
            time=now(),
        )
        s["offers"].append(offer)
    else:
        offer = old
        if op == "accept":
            inventory(d, old["give"])
            inventory(d, old["want"])
            require(
                not any(
                    o["id"] in (old["give"] | old["want"])
                    and not o.get("tradeable", True)
                    for o in d["world"]["objects"]
                ),
                "Item is not tradeable",
            )
            owns(other, old["give"])
            owns(a, old["want"])
            transfers = []
            for sender, recipient, give, want in (
                (other, a, old["give"], old["want"]),
                (a, other, old["want"], old["give"]),
            ):
                copies = stack_ids(d, sender)
                receiving = stock(d, recipient)
                for kind, count in give.items():
                    net = count - want.get(kind, 0)
                    if net <= 0:
                        continue
                    require(receiving.get(kind, 0) + net <= 10**9, "Inventory limit reached", 409)
                    units = min(net, sender["inventory"].get(kind, 0))
                    ids = copies.get(kind, [])[:net-units]
                    transfers.append((sender, recipient, kind, units, ids))
            for sender, recipient, kind, units, ids in transfers:
                if units:
                    sender["inventory"][kind] -= units
                    if not sender["inventory"][kind]:
                        del sender["inventory"][kind]
                    incoming = recipient["inventory"]
                    incoming[kind] = incoming.get(kind, 0) + units
                if ids:
                    moved.setdefault(sender["id"], {})[kind] = ids
                    for key in ids:
                        d["items"][key].update(holder="person:"+recipient["id"],
                                               owner=recipient["id"], found=[])
            a["revision"], other["revision"] = uid(), uid()
        old["status"] = "accepted" if op == "accept" else "rejected"
    if op == "accept":
        names = {obj["id"]: obj["name"] for obj in d["world"]["objects"]}

        def summary(person, received, given):
            def listing(stock):
                return ", ".join(f"{n} {names[k]}" for k, n in stock.items())
            parts = []
            if received:
                parts.append(f"Received {listing(received)} from {person['name']}.")
            if given:
                parts.append(f"Gave {listing(given)} to {person['name']}.")
            return " ".join(parts)

        action = summary(other, offer["give"], offer["want"])
        receipt(d, other, a, summary(a, offer["want"], offer["give"]))
    else:
        action = dict(
            offer="Offers a trade to ",
            counter="Makes a counteroffer to ",
            reject="Declines the offer from ",
        )[op] + other["name"] + "."
    message(s, a, action=action)
    return dict(
        session=s["id"], actor=actor, operation=op, offer=dict(offer), time=now(), moved=moved
    )


def apply(d, s, key, decision):
    p = person(d, key)
    speech, action = decision["speech"], decision["action"]
    if speech or action:
        message(s, p, speech, action)
    participants = [*s["active"], *s.get("players", [s["user"]] if s["user"] else [])]
    if decision.get("goal"):
        p["goals"] = decision["goal"]
        p["goal_group"] = participants
    rid = decision.get("relationship_id")
    if rid in participants and rid != key and decision.get("relationship"):
        p["relationships"][rid] = decision["relationship"]
        p.setdefault("relationship_groups", {})[rid] = participants
    market = ""
    if decision.get("trade") and not s.get("public") and len(s.get("players", [])) <= 1:
        try:
            d["transactions"][uid()] = trade(d, s, key, decision["trade"])
        except HTTPException as exc:
            message(
                s, dict(id="system", name="Market"), action="No exchange. " + exc.detail
            )
        market = s["messages"][-1]["action"]
    if decision["leave"]:
        message(s, p, action="Leaves the conversation.")
    return market
