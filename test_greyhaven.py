from collections import Counter
from copy import deepcopy
from datetime import timedelta

import pytest

import estate
import goods
import greyhaven
import roads
import store


def scenario():
    d = store.founding()
    w = d["world"]
    w.update(clock_world="2026-12-29T07:00:00+00:00", speed=0)
    roads.init(w)
    for p in d["npcs"].values():
        p.update(
            proposal={}, condition=dict(state="sleeping"), last_free_turn="yesterday"
        )
        estate.approve(d, p, dict(name="Home", items=[dict(name="Chair")]))
    return d


def test_private_homes_and_public_meetings():
    source = scenario()
    d = greyhaven.prepare(deepcopy(source))
    assert len(source["npcs"]) == 3
    assert source["items"].items() <= d["items"].items()
    w = d["world"]
    assert Counter(p["location"] for p in d["npcs"].values()) == dict(
        tea=2, harbour=2, library=2
    )
    assert w["speed"] == 0 and not w["autonomous"]
    for k, p in d["npcs"].items():
        assert estate.owner(w, p["home"]) == k
        assert not estate.owner(w, p["location"])
        assert p["status"] == "released" and p["condition"]["state"] == "awake"
        assert not p["condition"]["fatigue"] and "last_free_turn" not in p
        assert not any(a["mandatory"] for a in p["schedule"])
        assert any(o["writable"] and o["owner"] == k for o in goods.visible(d, p))
    with pytest.raises(ValueError):
        greyhaven.prepare(d)


def test_timetable_and_voluntary_sailing():
    w = greyhaven.prepare(scenario())["world"]
    start = roads.world_now(w)
    assert roads._places(w)["island"]["isolated"]
    aboard = dict(location="deck")
    for role in ("npc", "player"):
        assert [x["id"] for x in roads.available(w, aboard, role)] == ["to-island"]
    for hour in range(0, 169, 4):
        w["clock_world"] = (start + timedelta(hours=hour)).isoformat()
        roads.tick(w)
        if hour == 8:
            assert "harbour" not in roads.exits(w, "swift")
        if hour == 16:
            assert [x["id"] for x in roads.available(w, aboard, "npc")] == [
                "to-harbour"
            ]
    assert len(w["journeys"]) == 8 and all(j["arrived"] for j in w["journeys"])
    assert roads._places(w)["swift"]["parent"] == "harbour"
