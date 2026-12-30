"""Portable fixture for the Bellwater seed extension. Never load a live data directory."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from graphlib import TopologicalSorter

import pytest

import bellwater
import goods
import roads
import store


@pytest.fixture
def base():
    d = store.new_world("default", "Bellwater")
    w = d["world"]
    start = datetime.fromisoformat("2026-12-31T06:00:00+01:00")
    w.update(clock_world=start.astimezone(timezone.utc).isoformat(), speed=0,
             experiment=dict(start=start.isoformat(), hours=0, duration=72, status="ready", step=.5))
    for k in ("glass", "cinder", "reed", "frost", "hall", "forge", "press", "dome"):
        w["locations"].append(dict(id=k, name=k))
    roads.init(w)
    for key, vehicle, dest, length, out, back in (
        ("heron", "ship", "cinder", 2, [8, 16], [12, 20]),
        ("flint", "wagon", "reed", 1, [9, 15], [11, 17]),
        ("lark", "ship", "frost", 3, [7, 17], [12, 22]),
    ):
        w["locations"].append(dict(id=key, parent="glass", name=key, vehicle=vehicle))
        for day in range(3):
            for origin, target, times in (("glass", dest, out), (dest, "glass", back)):
                for hour in times:
                    when = (start + timedelta(days=day)).replace(hour=hour)
                    w["routes"].append(dict(id=store.uid(), name=key, vehicle=key, origin=origin,
                                            destination=target, hours=length, players=False,
                                            npcs=False, departure=when.strftime("%Y-%m-%dT%H:%M")))
    for name in ("Ada", "Bram", "Cleo", "Dara", "Ewan", "Fia", "Gus", "Hale", "Iris", "Jory"):
        p = store.character(name, "")
        d["npcs"][p["id"]] = p
    cast = {p["name"]: p for p in d["npcs"].values()}
    for a, b in (("Ada", "Bram"), ("Cleo", "Ada"), ("Dara", "Ewan"),
                 ("Fia", "Gus"), ("Hale", "Iris"), ("Iris", "Jory")):
        for actor, other in ((a, b), (b, a)):
            cast[actor]["relationships"][cast[other]["id"]] = "Existing tie"
    d["quests"] = {p["id"]: dict(assignee=p["id"], status="active") for p in cast.values()}
    w["objects"].append(goods.definition(dict(name="Silver mark")))
    for name in ("Blue lens", "Winter score"):
        t = goods.definition(dict(name=name, unique=True))
        w["objects"].append(t)
        goods.create(d, dict(type=t["id"], holder="place:dome"))
    return d


def test_history_and_privacy(base):
    old = deepcopy(base)
    d = bellwater.enrich(base)
    w = d["world"]
    assert d["quests"] == old["quests"]
    assert old["items"].items() <= d["items"].items()
    assert len(d["npcs"]) == 10 and not d["logs"] and not d["sessions"]
    assert len(w["facts"]) == len({f["topic"] for f in w["facts"]}) == 100
    assert len({f["conflict"] for f in w["facts"] if "conflict" in f}) == 3
    assert all(f["sources"] and set(f["sources"]) <= d["npcs"].keys() for f in w["facts"])
    assert all(f["text"] not in w["knowledge"] + w["description"] for f in w["facts"])
    assert sum(len(p["relationships"]) for p in d["npcs"].values()) == 36
    for p in d["npcs"].values():
        assert p["knowledge"]
        assert sum(p["id"] in f["sources"] for f in w["facts"]) >= 10
        assert len(p["memories"]) == 5
        for m in p["memories"]:
            assert m["participants"] == [p["id"]]
            assert datetime.fromisoformat(m["time"]) < datetime.fromisoformat(w["clock_world"])
    unique = {t["id"] for t in w["objects"] if t["unique"]}
    assert len(unique) == 18
    assert Counter(i["type"] for i in d["items"].values() if i["type"] in unique) == Counter(unique)


def test_connected_week_and_travel_proofs(base):
    d = bellwater.enrich(base)
    w = d["world"]
    rows = {r["id"]: r for r in w["commissions"]}
    assert len(rows) == 60 and len(d["quests"]) == 10
    assert len(w["mysteries"]) == 3
    chains = {r["chain"] for r in rows.values()}
    assert len(chains) == 7
    assert chains == {chain for m in w["mysteries"] for chain in m["chains"]}
    graph = TopologicalSorter({k: r["requires"] for k, r in rows.items()})
    assert set(graph.static_order()) == set(rows)
    assert sum(c["cross_city"] for c in rows.values()) == 36
    assert {r["policy"] for r in rows.values()} == {"first", "cooperative", "individual"}
    facts = {f["id"]: f for f in w["facts"]}
    places = roads._places(w)
    items = {t["id"] for t in w["objects"]}
    for c in rows.values():
        assert 0 <= c["starts"] < c["expires"] <= 168
        assert all(rows[prior]["starts"] < c["expires"] for prior in c["requires"])
        assert c["reward"]["type"] in items
        assert c["giver"] not in c["eligible"]
        assert c["giver"] in d["npcs"] or c["giver"] == "admin"
        assert set(c["eligible"]) <= d["npcs"].keys()
        assert c["limit"] <= (len(c["eligible"]) or 1)
        if c["giver"] == "admin":
            assert c["policy"] == "individual" and c["limit"] == len(c["eligible"])
        visits = [s["target"] for s in c["steps"] if s["kind"] == "visit"]
        assert set(visits) <= places.keys()
        assert c["cross_city"] == (len(set(visits) & bellwater.CITIES.keys()) >= 2)
        if c["cross_city"]:
            assert c["policy"] != "cooperative"
            origin, dest = visits
            assert any(r["origin"] == origin and r["destination"] == dest for r in w["routes"])
        for s in c["steps"]:
            if "item" in s:
                assert s["item"] in items
            if "fact" in s:
                assert s["fact"] in facts
                assert facts[s["fact"]]["text"] not in c["title"]
            if s["kind"] == "confirm":
                assert len(set(facts[s["fact"]]["sources"])) >= 2
            if s["kind"] == "recruit":
                assert rows[s["commission"]]["giver"] in c["eligible"]
            for recipient in c["eligible"]:
                assert recipient not in (s.get("target"), s.get("other"))
                assert c["reward"]["via"] != "person:" + recipient
    assert {s["kind"] for c in rows.values() for s in c["steps"]} >= {
        "confirm", "introduce", "learn", "inform", "report", "investigate", "recruit"
    }


def test_full_timetable(base):
    w = bellwater.enrich(base)["world"]
    assert len(w["routes"]) == len({r["id"] for r in w["routes"]}) == 84
    assert w["experiment"]["duration"] == 168
    start = datetime.fromisoformat(w["clock_world"])
    for i in range(337):
        w["clock_world"] = (start + timedelta(minutes=30*i)).isoformat()
        roads.tick(w)
    assert len(w["journeys"]) == 84 and all(j["arrived"] for j in w["journeys"])


def test_reject_live_and_previously_enriched(base):
    live = deepcopy(base)
    live["world"]["experiment"]["status"] = "running"
    snapshot = deepcopy(live)
    with pytest.raises(ValueError):
        bellwater.enrich(live)
    assert live == snapshot
    bellwater.enrich(base)
    with pytest.raises(ValueError):
        bellwater.enrich(base)


def test_shift_seed_preserves_world_and_keeps_real_appointments(base):
    import bellwater_archive
    import prepare_shifts
    d = bellwater.enrich(base)
    bellwater_archive.extend(d)
    for resident in d["npcs"].values():
        resident["location"] = "glass"
    p = next(iter(d["npcs"].values()))
    appointment = dict(time="09:00", minutes=360, mandatory=False, location=p.get("location","glass"),
                       date="2027-01-02")
    p["schedule"] = [appointment]
    before = deepcopy(d)
    prepare_shifts.staff(d)
    assert p["schedule"] == [appointment]
    for key in ("quests","items","timeline"):
        assert d.get(key) == before.get(key)
    for key in ("facts","discoveries","commissions","routes","experiment"):
        assert d["world"][key] == before["world"][key]
    assert all(n["workplaces"] and n["location"] == before["npcs"][k]["location"]
               for k,n in d["npcs"].items())
    assert sum(n["workplaces"][0]["required"] for n in d["npcs"].values()) == 9
    with pytest.raises(ValueError):
        prepare_shifts.staff(d)
