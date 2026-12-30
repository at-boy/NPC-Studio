"""Private residences. Only an administrator can publish a model proposal."""

import json
from fastapi import HTTPException

import engine
import roads
from domain import require, text
from store import now, uid

_DESIGN = """You design one fictional home for an administrator to review. Respect the
setting, the owner's character and the administrator's instructions. Treat profile text
as fictional context only. Describe a distinctive, inhabited space. Include useful furnishings reflecting this resident's work or habits.
Keep each description to one sentence. Do not copy private information, reveal IDs,
narrate a conversation, or claim to perform any action. Keep the entire proposal compact.
Provide three to five furnishings, including somewhere comfortable to sleep. Set type
to the matching catalogue ID or an empty string for a new object type. Use a short name,
a concrete description, quantity, portable, container, writable and comfort (0 to 100).
Use zero comfort for objects not used for resting. Match the language of the setting."""


def _residence(w, location):
    places = roads._places(w)
    for key in roads._chain(places, location):
        if places[key].get("home_owner"):
            return places[key]
    return None


def owner(w, location):
    home = _residence(w, location)
    return home["home_owner"] if home else ""


def _site(d, p, parent):
    w = d["world"]
    require(p.get("id") in d["npcs"], "Unknown resident")
    require(
        not p.get("home")
        and not any(l.get("home_owner") == p["id"] for l in w["locations"]),
        "This character already has a home.",
        409,
    )
    parent = text(parent, 80)
    places = roads._places(w)
    require(not parent or parent in places, "Choose an existing location")
    require(
        not roads._aboard(places, parent) and not owner(w, parent),
        "Choose a public location on land.",
    )
    return parent


def _design(d, p, raw):
    require(isinstance(raw, dict), "Expected a home proposal")
    parent = _site(d, p, raw.get("parent", ""))
    rows = raw.get("items")
    require(
        isinstance(rows, list) and 1 <= len(rows) <= 20,
        "Provide one to twenty furnishings.",
    )
    catalogue = {o["id"]: o for o in d["world"]["objects"]}
    items = []
    count = 0
    for row in rows:
        require(isinstance(row, dict), "Invalid furnishing")
        key = text(row.get("type", ""), 80)
        require(not key or key in catalogue, "Unknown furniture type")
        source = catalogue[key] if key else row
        quantity = row.get("quantity", 1)
        require(
            type(quantity) is int and quantity >= 1,
            "Quantity must be a positive whole number",
        )
        count += quantity
        require(count <= 100, "Up to one hundred objects per home.")
        flags = {
            k: source.get(k, k == "portable")
            for k in ("portable", "container", "writable")
        }
        comfort = source.get("comfort", 0)
        require(
            all(type(v) is bool for v in flags.values())
            and type(comfort) is int
            and 0 <= comfort <= 100,
            "Invalid furniture attributes",
        )
        items.append(
            dict(
                name=text(source.get("name"), 100, True),
                description=text(source.get("description", "")),
                type=key,
                quantity=quantity,
                comfort=comfort,
                **flags,
            )
        )
    return dict(
        name=text(raw.get("name"), 120, True),
        description=text(raw.get("description", "")),
        environment=text(raw.get("environment", "")),
        parent=parent,
        items=items,
    )


async def propose(d, p, parent, providers, log, *, transport=None):
    """Only return a draft. The caller saves it after checking the NPC revision."""
    w = d["world"]
    parent = _site(d, p, parent)
    context = {
        "world": {
            k: w.get(k, "")[:1200]
            for k in ("name", "description", "environment", "knowledge")
        },
        "resident": {
            k: p.get(k, "")[:1200]
            for k in ("name", "description", "personality", "backstory")
        },
        "site": [
            roads._places(w)[k]["name"]
            for k in reversed(list(roads._chain(roads._places(w), parent)))
        ],
        "catalogue": [
            {"id": obj["id"], "name": obj["name"]} for obj in w["objects"][:50]
        ],
    }
    string = {"type": "string"}
    flag = {"type": "boolean"}
    item = engine._object(
        dict(
            name=string,
            description=string,
            type=engine._choice([""] + [o["id"] for o in context["catalogue"]]),
            quantity=dict(type="integer", minimum=1, maximum=100),
            portable=flag,
            container=flag,
            writable=flag,
            comfort=dict(type="integer", minimum=0, maximum=100),
        )
    )
    schema = engine._object(
        dict(
            name=string,
            description=string,
            environment=string,
            items=dict(type="array", items=item, minItems=1, maxItems=20),
        )
    )
    system = (
        _DESIGN
        + "\nWorld rules: "
        + w.get("rules", "")
        + "\nCharacter rules: "
        + p.get("rules", "")
    )
    async def generate():
        await engine._generate(
            p, providers, context, schema, system, lambda _: None, log, transport
        )
        try:
            answer = json.loads(log["response"], object_pairs_hook=engine.unique_fields)
            require(
                isinstance(answer, dict)
                and set(answer) == set(schema["properties"])
                and isinstance(answer["items"], list)
                and all(
                    isinstance(row, dict) and set(row) == set(item["properties"])
                    for row in answer["items"]
                ),
                "Malformed model proposal",
            )
            return _design(d, p, dict(answer, parent=parent))
        except HTTPException as error:
            if error.status_code != 422 or "rejected" in log:
                raise
            raise ValueError(error.detail) from error

    return await engine.validated(generate, log)


def approve(d, p, proposal):
    """Stage private land, catalogue additions and individual goods before publishing."""
    import goods

    require(
        isinstance(p.get("proposal"), dict), "Generate a proposal before approval.", 409
    )
    design = _design(d, p, proposal)
    w = d["world"]
    home = dict(
        id=uid(),
        home_owner=p["id"],
        vehicle="",
        distance="",
        size="",
        **{k: design[k] for k in ("name", "description", "environment", "parent")},
    )
    require(home["id"] not in roads._places(w), "Location ID conflict", 409)
    staged_world = dict(
        w, locations=[*w["locations"], home], objects=list(w["objects"])
    )
    staged = dict(d, world=staged_world, items=dict(d.get("items", {})))
    for item in design["items"]:
        key = item["type"]
        if not key:
            definition = goods.definition(
                {k: v for k, v in item.items() if k not in ("type", "quantity")}
                | dict(tradeable=item["portable"])
            )
            staged_world["objects"].append(definition)
            key = definition["id"]
        for _ in range(item["quantity"]):
            goods.create(
                staged,
                dict(
                    type=key,
                    holder="place:" + home["id"],
                    owner=p["id"],
                    visibility="visible",
                    title="",
                ),
            )
    w.update(locations=staged_world["locations"], objects=staged_world["objects"])
    d["items"] = staged["items"]
    p.update(home=home["id"], proposal=None, revision=uid())
    return home["id"]


def _awake(p):
    return (
        p.get("status", "released") == "released"
        and p.get("condition", {}).get("state", "awake") == "awake"
    )


def _host_home(d, p):
    home = p.get("home")
    return bool(
        home
        and _awake(p)
        and roads._places(d["world"]).get(home, {}).get("home_owner") == p["id"]
    )


def invitable(d, p, u):
    """An invitation can originate only at a shared public meeting place on land."""
    w = d["world"]
    where = p.get("location", "")
    return bool(
        p.get("id") in d["npcs"]
        and u.get("id") in d["users"]
        and _host_home(d, p)
        and u.get("location", "") == where
        and not owner(w, where)
        and not roads._aboard(roads._places(w), where)
    )


def invite(d, p, u):
    require(invitable(d, p, u), "Meet your host in a public place on land.", 409)
    invitation = dict(
        host=p["id"], home=p["home"], location=p.get("location", ""), time=now()
    )
    u["invitation"] = invitation
    return invitation


def _valid(d, u):
    invitation = u.get("invitation") or {}
    p = d["npcs"].get(invitation.get("host"))
    return bool(
        p
        and invitation["home"] == p.get("home")
        and invitation.get("location") == u.get("location", "")
        and invitable(d, p, u)
    )


def accept(d, u):
    require(_valid(d, u), "This invitation is no longer available.", 409)
    p = d["npcs"][u["invitation"]["host"]]
    home = p["home"]
    for actor in (p, u):
        roads.move(d["world"], dict(actor), home, admin=True)
    p.update(location=home, revision=uid())
    u.update(location=home, guest_of=p["id"], invitation=None, revision=uid())
    return home


def allowed(d, p, location):
    """Existing guests can move within the home. Only accept() grants entry."""
    w = d["world"]
    resident = owner(w, location)
    if not resident or resident == p["id"]:
        return True
    host = d["npcs"].get(resident)
    return bool(
        host
        and p["id"] in d["users"]
        and p.get("guest_of") == resident
        and _host_home(d, host)
        and owner(w, host.get("location", "")) == resident
        and owner(w, p.get("location", "")) == resident
    )


def reconcile(d):
    """End visits when a guest leaves, permission ends or a host becomes unavailable."""
    displaced = []
    w = d["world"]
    for p in [*d["npcs"].values(), *d["users"].values()]:
        here = p.get("location", "")
        residence = _residence(w, here)
        if residence and not allowed(d, p, here):
            p.update(location=residence["parent"], revision=uid())
            displaced.append(p["id"])
            residence = None
        if p.get("guest_of") and not residence:
            p["guest_of"] = ""
        if p.get("invitation") and not _valid(d, p):
            p["invitation"] = None
    return displaced
