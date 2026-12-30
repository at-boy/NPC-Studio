from datetime import datetime, timedelta, timezone

import pytest
import server, roads, community, store, domain
from test_studio import client, root, W, wait, quiet

places = [
    dict(id="port", name="Harbour"),
    dict(id="inn", name="Inn", parent="port"),
    dict(id="ship", name="Swift", parent="port", vehicle="ship"),
    dict(id="deck", name="Deck", parent="ship", size="large", distance="ten paces"),
    dict(id="pier", name="Far Pier"),
]
route = dict(
    id="trip",
    name="Sea crossing",
    vehicle="ship",
    origin="port",
    destination="pier",
    hours=24,
    players=True,
    npcs=True,
)
A = dict(username="April")
B = dict(username="Ben")
C = dict(username="Celia")


def setup(c):
    c.post(
        W + "/admin/world", json=dict(locations=places, routes=[route])
    ).raise_for_status()
    return [c.post(W + "/users", json=x).json()["id"] for x in (A, B, C)]


def move(c, user, *locations):
    for location in locations:
        c.post(W + "/move", json=dict(user, location=location)).raise_for_status()


def test_locks_and_appointments(client, monkeypatch):
    c = client
    a, b, _ = setup(c)
    move(c, A, "port", "ship", "deck")
    move(c, B, "port")
    p = c.get(W + "/admin/state").json()["npcs"][0]
    c.post(
        W + "/admin/move", json={"id": p["id"], "location": "deck"}
    ).raise_for_status()
    assert c.post(W + "/depart", json=dict(B, route="trip")).status_code == 409
    c.post(W + "/depart", json=dict(A, route="trip")).raise_for_status()
    move(c, A, "ship")
    assert c.post(W + "/move", json=dict(A, location="port")).status_code == 409
    assert c.post(W + "/move", json=dict(B, location="ship")).status_code == 409
    assert (
        c.post(W + "/admin/move", json=dict(id=a, location="port")).status_code == 409
    )
    p = c.get(W + "/admin/state").json()["npcs"][0]
    p["schedule"] = [dict(time="00:00", minutes=1440, mandatory=True, location="inn")]
    c.post(W + "/admin/npcs", json=p).raise_for_status()
    assert c.get(W + "/admin/state").json()["npcs"][0]["location"] == "deck"
    # No automatic wake after a long gap. The next valid model choice
    # allows mandatory travel after the vessel has reached port.
    async def rise(*args):
        return dict(rise=True, hours=0, reason="Attend my appointment")
    monkeypatch.setattr(server.waking, "decide", rise)
    future = datetime.now(timezone.utc) + timedelta(hours=47)
    monkeypatch.setattr(roads, "_real", lambda: future)
    move(c, A, "pier")
    d = server.worlds["default"]
    actor = d["npcs"][p["id"]]
    assert actor["condition"]["state"] == "sleeping"
    c.portal.call(server.wake_once, d, actor)
    assert c.get(W + "/admin/state").json()["npcs"][0]["location"] == "inn"


def test_public_private(client, monkeypatch):
    c = client
    a, b, _ = setup(c)
    move(c, A, "port")
    move(c, B, "port")
    assert c.post(W + "/sessions", json=dict(C, players=[a])).status_code == 409
    npc = c.get(W + "/admin/state").json()["npcs"][0]
    assert (
        c.post(W + "/sessions", json=dict(A, npcs=[npc["id"]], location="")).status_code
        == 409
    )
    private = c.post(W + "/sessions", json=dict(A, players=[b])).json()
    path = W + "/sessions/" + private["id"] + "/messages"
    for user in [A, B]:
        c.post(path, json=dict(user, speech="Private")).raise_for_status()
    assert c.get(path, params=C).status_code == 403
    assert [m["sender"] for m in c.get(path, params=B).json()["messages"]] == [a, b]
    sid = c.post(W + "/sessions", json=dict(A, public=True)).json()["id"]
    path = W + "/sessions/" + sid + "/messages"
    c.post(path, json=dict(B, speech="On the pier")).raise_for_status()
    assert c.get(path, params=C).status_code == 403
    move(c, C, "port")
    assert not c.get(path, params=C).json()["messages"]
    move(c, A, "inn")
    assert c.post(path, json=dict(A, speech="Too far")).status_code == 403
    c.post(path, json=dict(C, speech="Second")).raise_for_status()
    assert [m["speech"] for m in c.get(path, params=A).json()["messages"]] == [
        "On the pier"
    ]
    assert (
        c.get(W + "/sessions/" + private["id"] + "/messages", params=A).json()["status"]
        == "ended"
    )
    assert c.post(W + "/sessions", json=dict(C, public=True)).json()["id"] == sid


def test_free_turn_private_reply(client, monkeypatch):
    c = client
    calls = []

    async def talk(n, w, people, items, s, provider, partial, log):
        calls.append((n["name"], s["public"], [m["speech"] for m in s["messages"]]))
        return dict(
            speech="Ready?",
            action="",
            leave=bool(s.get("reply_to")),
            travel="Talk privately to Rowan Flint" if s.get("ambient") else "Stay",
        )

    monkeypatch.setattr(server.engine, "decide", talk)
    sid = c.post(W + "/admin/think", json={}).json()["id"]
    assert wait(c, sid)["round"] == 2
    assert calls == [("Mira Vale", True, []), ("Rowan Flint", False, ["Ready?"])]
    c.post(W + "/users", json=A)
    assert not c.get(W + "/state", params=A).json()["sessions"]


def test_public_restrictions(client, monkeypatch):
    c = client
    setup(c)
    npcs = c.get(W + "/admin/state").json()["npcs"]
    ids = [n["id"] for n in npcs[:2]]
    p = npcs[0]
    p.update(
        private=True,
        memories=[dict(text="SECRET", time="now", session="before", participants=ids)],
    )
    c.post(W + "/admin/npcs", json=p).raise_for_status()
    sid = c.post(
        W + "/admin/sessions", json=dict(npcs=ids, public=True, max_rounds=1)
    ).json()["id"]
    assert (
        c.post(
            W + "/sessions/" + sid + "/messages", json=dict(A, speech="Skip")
        ).status_code
        == 403
    )

    async def reply(n, w, people, items, s, provider, partial, log):
        assert not n["memories"]
        return dict(speech="Hello", action="", leave=False)

    monkeypatch.setattr(server.engine, "decide", reply)
    c.post(W + "/admin/sessions/" + sid + "/step", json={}).raise_for_status()
    assert wait(c, sid)["round"] == 1
    assert (
        len(c.get(W + "/sessions/" + sid + "/messages", params=B).json()["messages"])
        == 2
    )


def test_flexible_npc_can_travel(client, monkeypatch):
    c = client
    setup(c)
    p = c.get(W + "/admin/state").json()["npcs"][0]
    p.update(
        location="ship",
        schedule=[dict(time="00:00", minutes=1440, mandatory=False, location="pier")],
    )
    c.post(W + "/admin/npcs", json=p).raise_for_status()

    async def sailor(n, w, *args):
        assert w["scene"]["appointment"]["place"] == "Far Pier"
        return dict(
            speech="",
            action="",
            leave=False,
            travel=next(k for k in w["options"] if k.startswith("Depart")),
        )

    monkeypatch.setattr(server.engine, "decide", sailor)
    sid = c.post(W + "/admin/think", json={}).json()["id"]
    assert wait(c, sid)["round"] == 1
    assert c.get(W + "/admin/state").json()["world"]["journeys"][0]["actor"] == p["id"]


def test_underway_loses_port_events(client, monkeypatch):
    c = client
    setup(c)
    c.post(
        W + "/admin/world",
        json={
            "events": [
                dict(name="Port bell", location="port", time="00:00", minutes=1440)
            ]
        },
    ).raise_for_status()
    w = server.worlds["default"]["world"]
    assert server.scenery.scene(w, "deck")["happening_now"]
    c.post(W + "/admin/depart", json={"route": "trip"}).raise_for_status()
    assert not server.scenery.scene(w, "deck")["happening_now"]
    assert len(server.scenery.scene(w, "deck")["surroundings"]) == 1
