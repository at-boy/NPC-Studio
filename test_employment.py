import pytest
from fastapi import HTTPException

import community
import employment
import life
import roads
import server
import store
from test_studio import client, root, W


sites = [dict(id="shop", name="Forge"), dict(id="port", name="Port")]
night = dict(location="shop", days=[6], start="21:00", end="05:00",
             break_start="23:30", break_end="00:30", facilities="Dry dock", duties="Private task")


@pytest.fixture
def pair():
    d = store.new_world("world", "Harbour")
    w = d["world"]
    w.update(timezone="UTC", speed=0, clock_world="2027-01-04T00:30:00+00:00",
             locations=[dict(site) for site in sites])
    roads.init(w)
    p = store.character("Mira", "")
    d["npcs"][p["id"]] = p
    p.update(status="released", location="shop", workplaces=employment.validate(w, [night]))
    return d, p


def test_overnight_shift_and_break(pair):
    d, p = pair
    w = d["world"]
    assert employment.locked(w, p)
    w.update(clock_world="2027-01-03T23:30:00+00:00")
    assert not employment.locked(w, p)
    w.update(clock_world="2027-01-04T00:00:00+00:00")
    assert employment.summary(w, p)["status"] == "break"
    assert not employment.openings(d, "shop")[0]["open"]
    w.update(clock_world="2027-01-04T05:00:00+00:00")
    assert employment.summary(w, p)["status"] == "upcoming"
    w.update(clock_world="2027-01-03T20:00:00+00:00", timezone="Europe/Copenhagen")
    assert employment.locked(w, p)


def test_required_only_when_present(pair):
    d, p = pair
    scene = {}
    options = community.choices(d, p, {}, scene)
    assert scene["work"]["duties"] == "Private task"
    assert list(options) == ["Stay"]
    world = dict(options=options, scene=scene)
    life.options(d, p, {"players": []}, [], world)
    assert {"rest", "sleep"} <= {v[0] for v in options.values()}
    p["location"] = ""
    assert not employment.context(d, p, scene)
    assert scene["work"]["status"] == "away during shift"
    assert ("move", "shop") in community.choices(d, p, {}, {}).values()
    assert p["location"] == ""
    p["location"] = "shop"
    for flags in (dict(required=False), dict(travel=True)):
        p["workplaces"] = employment.validate(d["world"], [dict(night, **flags)])
        assert ("move", "") in community.choices(d, p, {}, {}).values()


def test_public_hours_never_expose_duties(pair):
    d, p = pair
    scene = {}
    assert not employment.context(d, {"location": "shop"}, scene)
    assert "work" not in scene
    assert scene["posted_hours"][0]["facilities"] == "Dry dock"
    assert all(value not in str(scene) for value in ("Mira", "Private task", p["id"]))
    assert not employment.openings(d, "port")
    p.update(status="draft")
    assert not employment.openings(d, "shop")


def test_validation(pair):
    d, p = pair
    w = d["world"]
    other = dict(location="port", days=[0], start="05:00", end="08:00")
    assert len(employment.validate(w, [night, other])) == 2
    for changes in (dict(days=[]), dict(days=[7]), dict(days=[True]), dict(days=[1, 1]),
                    dict(start="04:59"), dict(location="nowhere"), dict(travel=1),
                    dict(start="08:00"), dict(required="no"), dict(break_start="05:30"),
                    dict(break_start="06:30", break_end="09:00")):
        with pytest.raises(HTTPException):
            employment.validate(w, [night, dict(other, **changes)])
    w["locations"][0]["home_owner"] = p["id"]
    with pytest.raises(HTTPException):
        employment.validate(w, [night])


def test_transit(pair):
    d, p = pair
    w = d["world"]
    w["locations"][0]["vehicle"] = "ship"
    w["journeys"].append(dict(vehicle="shop"))
    assert not employment.locked(w, p)


def test_admin_shift_roundtrip(client, root, monkeypatch):
    client.post(W + "/admin/world", json=dict(locations=sites)).raise_for_status()
    d = server.worlds["default"]
    key = next(iter(d["npcs"]))
    url = W + "/admin/workplaces"
    body = dict(id=key, workplaces=[night], previous=[])
    client.post(url, json=body).raise_for_status()
    assert client.post(url, json=body).status_code == 409
    assert store.Store(root).load()["default"]["npcs"][key]["workplaces"][0]["days"] == [6]
    assert client.get(W + "/admin/characters").json()["rows"][0]["work"]["location"] == "Forge"
    assert client.post(W + "/admin/world", json=dict(locations=[])).status_code == 422
    monkeypatch.setattr(server, "LAB", True)
    monkeypatch.setattr(server, "PLAY", True)
    d["world"]["experiment"] = dict(status="running", hours=0, duration=168)
    client.post(url, json=dict(id=key, workplaces=[])).raise_for_status()
    assert not d["npcs"][key]["workplaces"]
    d["world"]["experiment"]["status"] = "complete"
    assert client.post(url, json=body).status_code == 409


def test_daily_shift_starts_exactly_at_start(pair):
    d, p = pair
    w = d["world"]
    p["workplaces"] = employment.validate(w, [dict(location="shop", start="00:30", end="03:30")])
    assert employment.locked(w, p)


def test_player_only_sees_anonymous_posted_hours_on_site(client):
    client.post(W + "/admin/world", json=dict(locations=sites)).raise_for_status()
    d = server.worlds["default"]
    p = next(iter(d["npcs"].values()))
    p["status"] = "released"
    client.post(W + "/admin/workplaces", json=dict(id=p["id"], workplaces=[night])).raise_for_status()
    user = dict(username="Fran")
    client.post(W + "/users", json=user).raise_for_status()
    assert not client.get(W + "/state", params=user).json()["opening_hours"]
    client.post(W + "/move", json=dict(user, location="shop")).raise_for_status()
    response = client.get(W + "/state", params=user)
    assert response.json()["opening_hours"][0]["facilities"] == "Dry dock"
    assert "Private task" not in response.text


def test_rest_during_required_work_is_not_a_break(pair):
    d, p = pair
    p["condition"] = dict(state="resting")
    scene = {}
    assert list(community.choices(d, p, {}, scene)) == ["Stay"]
    assert scene["work"]["status"] == "resting during shift"
    assert employment.locked(d["world"], p)
