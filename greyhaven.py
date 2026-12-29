"""In-memory fixture for a disposable copy of the three-resident harbour."""

from datetime import timedelta
from zoneinfo import ZoneInfo

import goods
import life
import roads
import store

LOCATIONS = [
    ("harbour", "Harbour", "The Swift docks at the timber quay below the fish cranes."),
    (
        "lighthouse",
        "Lighthouse",
        "A spiral stair curls above a shuttered keeper's office.",
    ),
    ("inn", "The Old Anchor Inn", "A hearth, a long table and a wall of ships' bells."),
    ("market", "Market", "Canopied stalls sell smoked fish, rope and ink."),
    ("library", "Library", "Old pilot books and survey maps line the reading room."),
    (
        "tea",
        "Nessa's Tea Shop",
        "A public shop with a painted blue counter and a steaming samovar.",
    ),
    (
        "district",
        "Residential District",
        "A quiet lane of salt-stained private houses.",
    ),
    ("island", "Gull Island", "A tidal landing beneath the ruins of a signal tower."),
]
# Names, roles and personal history are scenario inputs. Actions come from the model.
RESIDENTS = [
    (
        "Iona Moss",
        "Captain of The Swift",
        "harbour",
        "Rowan Flint",
        "You know the shoals off Gull Island. Last winter a false light cost you a mast.",
        "Patient with learners, wary of rumours.",
        "Rowan helped salvage my rigging.",
        "Iona's Loft",
        "A canvas hammock overlooks the bay.",
    ),
    (
        "Perrin Bell",
        "Innkeeper at The Old Anchor",
        "inn",
        "Nessa Reed",
        "You inherited the inn and still keep a register of missing sailors.",
        "Quick with a joke, uncomfortable with unanswered questions.",
        "Nessa blends tea for my guests.",
        "Perrin's Cottage",
        "An apron hangs by a warm brick oven.",
    ),
    (
        "Elin Ward",
        "Librarian and harbour historian",
        "library",
        "Mira Vale",
        "You catalogue tide tables. Two charts of Gull Island disagree about its northern reef.",
        "Methodical, happy to revise a theory when shown evidence.",
        "Mira knows the local coastline better than I do.",
        "Elin's Study",
        "Bookshelves frame a narrow alcove bed.",
    ),
]


def _crossings(w):
    zone = ZoneInfo(w["timezone"])
    start = roads.world_now(w)
    rows = []
    for origin, dest, hours in (
        ("harbour", "island", [8, 56, 104, 152]),
        ("island", "harbour", [32, 80, 128, 160]),
    ):
        route = dict(
            id="to-" + dest,
            name="Island ferry",
            vehicle="swift",
            origin=origin,
            destination=dest,
            hours=8,
            npcs=True,
            players=True,
        )
        rows.append(route)
        for offset in hours:
            when = (start + timedelta(hours=offset)).astimezone(zone)
            rows.append(
                dict(
                    route,
                    id=f"ferry-{offset}",
                    departure=when.strftime("%Y-%m-%dT%H:%M"),
                    players=False,
                    npcs=False,
                )
            )
    return list(roads._routes(rows, roads._places(w), zone))


def prepare(d):
    """Populate once, after the caller isolates storage and fixes the start clock."""
    w = d["world"]
    cast = {p["name"]: p for p in d["npcs"].values()}
    places = roads._places(w)
    expected = {row[3] for row in RESIDENTS}
    if (
        w["id"] != "default"
        or len(d["npcs"]) != 3
        or expected != set(cast)
        or d["sessions"]
        or d["users"]
    ):
        raise ValueError(
            "Expected an isolated Greyhaven fixture with exactly three founders"
        )
    if len(places) != 3 or any(
        places.get(p.get("home"), {}).get("home_owner") != p["id"]
        for p in cast.values()
    ):
        raise ValueError("Expected three approved private homes")
    roads.init(w)
    w.update(autonomous=False, journeys=[], departures={})
    w["description"] = (
        w["description"]
        + " Greyhaven's Town Square is the crossroads for all mainland districts. Gull Island is reachable only by ship from the Harbour."
    ).strip()
    w["knowledge"] += (
        " The Swift runs between Harbour and Gull Island in eight hours. The shop is public. Homes are private."
    )

    def place(key, name, description, parent="", **extra):
        w["locations"].append(
            dict(
                id=key,
                name=name,
                description=description,
                parent=parent,
                environment="",
                size="",
                distance="",
                vehicle="",
                **extra,
            )
        )

    for key, name, desc in LOCATIONS:
        place(key, name, desc)
    place("swift", "The Swift", "A coastal ferry with a varnished wheel.", "harbour")
    place("deck", "Weather Deck", "Spray drifts over the rail.", "swift")
    place("cabin", "Crew Cabin", "A lamp swings over the bunks.", "swift")
    places = roads._places(w)
    places["swift"]["vehicle"] = "ship"
    places["island"]["isolated"] = True
    w["routes"] = _crossings(w)

    def define(name, **flags):
        kind = goods.definition(dict(name=name, **flags))
        w["objects"].append(kind)
        return kind["id"]

    bed = define("Pine bunk", portable=False, tradeable=False, comfort=60)
    journal = define("Pocket journal", writable=True)
    board = define("Noticeboard", portable=False, tradeable=False, writable=True)
    goods.create(d, dict(type=bed, holder="place:cabin"))
    for site, title, note in [
        (
            "",
            "Town notices",
            "The harbour office is collecting accounts of unusual coastal lights.",
        ),
        (
            "library",
            "Survey register",
            "Old charts record a submerged reef north of Gull Island.",
        ),
        (
            "harbour",
            "Quay notices",
            "The Swift serves Gull Island. Passage takes eight hours.",
        ),
        ("inn", "Guest book", "A faded signature reads: W. Vale, lamp tender."),
        ("tea", "Tea list", "Today's special: smoked black tea with orange peel."),
    ]:
        goods.create(
            d, dict(type=board, holder="place:" + site, title=title, text=note)
        )
    chest = goods.create(
        d,
        dict(
            type=define("Sea chest", container=True, portable=False, tradeable=False),
            holder="place:island",
        ),
    )
    goods.create(
        d,
        dict(
            type=journal,
            holder="item:" + chest["id"],
            title="Keeper's notebook",
            text="A second light appeared beyond the reef before dawn.",
        ),
    )
    goods.create(
        d,
        dict(
            type=define("Salt-stained chart", writable=True),
            holder="place:lighthouse",
            visibility="hidden",
            text="North reef: unsafe at low water.",
        ),
    )
    places[cast["Nessa Reed"]["home"]]["name"] = "Nessa's Private Rooms"
    for i, (
        name,
        role,
        where,
        friend,
        story,
        temper,
        relation,
        home,
        desc,
    ) in enumerate(RESIDENTS, 1):
        p = store.character(name, f"/static/portraits/{i}.svg")
        p.update(
            description=role,
            backstory=story,
            personality=temper,
            home=store.uid(),
            relationships={cast[friend]["id"]: relation},
        )
        d["npcs"][p["id"]] = p
        place(p["home"], home, desc, "district", home_owner=p["id"])
        goods.create(d, dict(type=bed, holder="place:" + p["home"], owner=p["id"]))
        partner = cast[friend]
        partner["relationships"][p["id"]] = name + " is the local " + role.lower() + "."
        places[partner["home"]]["parent"] = "district"
        if where == "harbour":
            p.update(wakeable=True, berth="cabin")
        for actor, site in [(p, where), (partner, "tea" if where == "inn" else where)]:
            actor.update(
                status="released",
                location="tea" if where == "inn" else site,
                condition={},
                reflect_due=False,
                sleep_history=[],
                schedule=roads.schedule(
                    w, [dict(location=site, time="08:00", minutes=480)]
                ),
            )
            for transient in (
                "observation",
                "object_cursor",
                "last_free_turn",
                "invitation",
                "guest_of",
            ):
                actor.pop(transient, None)
            goods.create(
                d,
                dict(
                    type=journal,
                    holder="person:" + actor["id"],
                    title=actor["name"] + "'s journal",
                ),
            )
    life.initialize(d)
    return d
