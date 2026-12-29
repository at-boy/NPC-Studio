import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

import roads
import scenery
from store import new_world


def update(d, **kwargs):
    w = d["world"]
    fields = scenery.validate(w, kwargs, [])
    roads.configure(d, kwargs, fields["locations"])
    w.update(fields)


@pytest.fixture()
def clock(monkeypatch):
    stamps = [datetime(2026, 1, 1, 0, tzinfo=UTC)]
    monkeypatch.setattr(roads, "_real", lambda: stamps[0])

    def advance(minutes):
        stamps[0] += timedelta(minutes=minutes)

    return advance


def trip(**kwargs):
    return dict(
        dict(
            id="out",
            name="Ferry",
            vehicle="boat",
            origin="port",
            destination="bay",
            hours=0.5,
            players=True,
        ),
        **kwargs,
    )


@pytest.fixture()
def data(clock):
    d = new_world("test", "Test")
    roads.init(d["world"])
    d["users"]["me"] = dict(id="me", location="room")
    update(
        d,
        locations=[
            dict(name="Port", id="port"),
            dict(name="Bay", id="bay"),
            dict(name="Ship", id="boat", parent="port", vehicle="ship"),
            dict(name="Cabin", id="room", parent="boat"),
            dict(name="Wagon", id="cart", vehicle="wagon"),
        ],
        routes=[trip()],
    )
    return d


def test_speed_and_reload(data, clock):
    w = data["world"]
    start = roads.world_now(w)
    clock(10)
    update(data, speed=6)
    clock(20)
    update(data, speed=0.5)
    w = json.loads(json.dumps(w))
    clock(4)
    roads.init(w)
    assert roads.world_now(w) == start + timedelta(minutes=132)
    assert w["locations"][2]["vehicle"] == "ship"


def test_boat(data, clock):
    w = data["world"]
    p = data["users"]["me"]
    assert roads.exits(w, "") == ["port", "bay", "cart"]
    assert roads.exits(w, "port") == ["", "boat"]
    with pytest.raises(HTTPException):
        roads.move(w, p, "port")
    assert not roads.available(w, p, "npc")
    assert not roads.available(w, dict(location="port"), "player")
    assert roads.available(w, p, "player") == w["routes"]
    roads.depart(w, "out", p, "player")
    assert not roads.available(w, None, "admin")
    assert roads.exits(w, "boat") == ["room"]
    assert "boat" not in roads.exits(w, "port")
    roads.move(w, p, "boat")
    for source, target in [("boat", "port"), ("room", "bay"), ("bay", "room")]:
        with pytest.raises(HTTPException):
            roads.move(w, dict(location=source), target, admin=True)
    for i, changes in [
        (0, dict(parent="bay")),
        (1, dict(vehicle="wagon")),
        (2, dict(parent="bay")),
        (3, dict(parent="port")),
    ]:
        locations = deepcopy(w["locations"])
        locations[i].update(changes)
        with pytest.raises(HTTPException):
            update(data, locations=locations)
    clock(29)
    assert not roads.tick(w)
    clock(1)
    assert roads.tick(w)
    roads.move(w, p, "bay")
    assert p["location"] == "bay"
    assert w["journeys"][0]["arrived"]
    assert not roads.tick(w)


def test_one_off_offline(data, clock):
    w = data["world"]
    routes = [
        trip(id="back", origin="bay", destination="port", departure="2026-01-01T01:40"),
        trip(departure="2026-01-01T01:10"),
        trip(id="miss", departure="2026-01-01T01:11"),
    ]
    update(data, routes=routes)
    clock(120)
    assert roads.tick(w)
    assert not roads.tick(w)
    assert [j["route"] for j in w["journeys"]] == ["out", "back"]
    assert not roads.available(w, None, "admin")
    assert roads.exits(w, "boat") == ["port", "room"]


def test_dispatch_wagon_early(data, clock):
    w = data["world"]
    update(
        data,
        routes=[
            trip(
                vehicle="cart",
                origin="",
                players=False,
                npcs=True,
                departure="2026-01-02T07:00",
            )
        ],
    )
    p = dict(id="driver", location="cart")
    with pytest.raises(HTTPException):
        roads.depart(w, "out", p, "player")
    roads.depart(w, "out", p, "npc")
    clock(3000)
    assert roads.tick(w)
    assert len(w["journeys"]) == 1
    assert roads.exits(w, "cart") == ["bay"]


def test_appointments(data, clock):
    w = data["world"]
    p = dict(
        schedule=roads.schedule(
            w,
            [
                dict(location="bay", time="00:59", minutes=10),
                dict(
                    location="port",
                    time="23:55",
                    date="2025-12-31",
                    minutes=70,
                    mandatory=True,
                ),
                dict(location="room", time="23:30", minutes=120),
            ],
        )
    )
    assert roads.appointment(w, p)["mandatory"]
    clock(5)
    assert roads.appointment(w, p)["location"] == "bay"
    clock(5)
    assert roads.appointment(w, p)["location"] == "room"
    clock(20)
    assert roads.appointment(w, p) is None
    clock(1410)
    assert not roads.appointment(w, p)["mandatory"]


@pytest.mark.parametrize(
    "changes",
    [
        dict(speed=True),
        dict(speed=1001),
        dict(speed=0),
        dict(routes=[trip(hours=-1)]),
        dict(routes=[trip(hours=float("nan"))]),
        dict(routes=[trip(departure="2026-02-29T08:30")]),
        dict(routes=[trip(venue="x", destination="room")]),
        dict(routes=[trip(origin="missing")]),
        dict(routes=[trip(vehicle="port")]),
        dict(routes=[trip(), trip()]),
        dict(routes=[trip(players=1)]),
    ],
)
def test_bad_routes_no_mutation(data, changes):
    old = deepcopy(data)
    with pytest.raises(HTTPException):
        update(data, **changes)
    assert data == old


def test_cycle_and_removal(data):
    for changes in (dict(parent="room"), dict(parent="missing"), dict(vehicle="horse")):
        locations = deepcopy(data["world"]["locations"])
        locations[0].update(changes)
        with pytest.raises(HTTPException):
            update(data, locations=locations)
    with pytest.raises(HTTPException):
        update(data, locations=[], routes=[])
