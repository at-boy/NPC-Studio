"""Private answers, attributed relay, committed choices, evidence and persistence."""

import json
from time import time

import pytest
from fastapi import HTTPException

import community
import lore
import store


@pytest.fixture
def d():
    d = store.new_world("default", "Crossroads")
    for actor in ["Ada", "Bram", "Cleo", "Dara"]:
        p = store.character(actor, "")
        p.update(id=actor, location="", condition={"state": "awake"}, private=False)
        d["npcs"][actor] = p
    d["world"]["facts"] = [
        dict(id="secret", topic="Casting", text="Bronze was replaced.", sources=["Ada", "Bram"], conflict="alloy"),
        dict(id="alibi", topic="Metal", text="The casting was pure.", sources=["Dara"], conflict="alloy"),
    ]
    d["quests"] = dict(q=dict(assignee="Cleo", status="active", index=0,
                              steps=[dict(kind="learn", fact="secret")]))
    return d


def pair(a, b):
    return dict(id=store.uid(), active=[a, b], location="", players=[], status="open",
                messages=[], public=False)


def pick(d, actor, session, kind, fact="secret"):
    return next(row["target"] for row in lore.choices(d, actor, session)
                if row["target"]["kind"] == kind and row["target"]["fact"] == fact)


def act(d, a, b, kind="share", fact="secret", session=None):
    s = session or pair(a, b)
    return lore.apply(d, d["npcs"][a], s, pick(d, a, s, kind, fact))


def test_ask_is_not_learning_or_agreement(d):
    s = pair("Cleo", "Ada")
    task = dict(kind="learn", fact="secret")
    view = lore.describe(d, "Cleo", task)
    assert view == dict(kind="learn", topic="Casting", known_origins=0)
    act(d, "Cleo", "Ada", "ask", session=s)
    assert not lore.met(d, "Cleo", task)
    assert "Bronze" not in str(s)
    n = dict(d["npcs"]["Ada"], physical={})
    world = dict(options={})
    lore.add_choices(d, n, world, s["active"], s)
    assert n["physical"]["lore"]["asked_about"] == ["Casting"]
    assert "The casting was pure" not in str(n)
    act(d, "Ada", "Cleo", session=s)
    assert "Bronze" in s["messages"][-1]["action"]
    assert lore.met(d, "Cleo", task)
    assert lore.known(d, "Cleo")[0]["stance"] == "undecided"
    assert lore.met(d, "Ada", dict(task, kind="inform", target="Cleo"))
    assert not lore.met(d, "Cleo", dict(task, kind="report", target="Ada"))
    assert not lore.met(d, "Cleo", dict(task, kind="investigate"))
    act(d, "Cleo", "Ada", "investigate", session=s)
    assert lore.met(d, "Cleo", dict(task, kind="investigate"))


def test_relay_preserves_origins_conflicts_and_belief_across_restart(d, tmp_path):
    step = dict(kind="confirm", fact="secret")
    act(d, "Ada", "Cleo")
    act(d, "Cleo", "Dara")
    act(d, "Dara", "Cleo")
    assert not lore.met(d, "Cleo", step)
    act(d, "Bram", "Dara")
    e = act(d, "Dara", "Cleo")
    assert e["origins"] == ["Ada", "Bram"]
    assert lore.met(d, "Cleo", step)
    assert lore.known(d, "Cleo")[0]["conflicts"] == []
    act(d, "Dara", "Cleo", fact="alibi")
    act(d, "Cleo", "Ada", "believe")
    act(d, "Cleo", "Ada", "doubt", "alibi")
    assert lore.known(d, "Cleo")[0]["conflicts"] == ["Metal"]
    store.Store(tmp_path).commit(store.documents(d))
    loaded = store.Store(tmp_path).load()["default"]
    assert lore.admin(loaded) == lore.admin(d)
    assert lore.admin(d)["beliefs"]["Cleo"] == dict(secret="believe", alibi="doubt")
    assert lore.admin(d)["facts"][0]["sources"] == ["Ada", "Bram"]


def test_private_and_stale(d):
    s = pair("Ada", "Cleo")
    payload = pick(d, "Ada", s, "share")
    ada = d["npcs"]["Ada"]
    for change in (dict(status="ended"), dict(public=True), dict(active=["Ada","Cleo","Bram"])):
        with pytest.raises(HTTPException):
            lore.apply(d, ada, dict(s, **change), payload)
    with pytest.raises(HTTPException):
        lore.apply(d, ada, s, dict(payload, fact="alibi"))
    d["npcs"]["Cleo"]["location"] = "elsewhere"
    with pytest.raises(HTTPException):
        lore.apply(d, ada, s, payload)
    assert not lore.admin(d)["events"]
    d["npcs"]["Cleo"]["location"] = ""
    d["npcs"]["Cleo"]["private"] = True
    lore.apply(d, ada, s, payload)
    projection = dict(d["npcs"]["Cleo"], physical={})
    world = dict(options={})
    lore.add_choices(d, projection, world, ["Cleo","Dara"], pair("Cleo", "Dara"))
    assert "Bronze" not in json.dumps(projection["physical"])
    assert "Share Casting" not in str(world)


def test_public_introductions_require_both_listeners(d):
    s = dict(pair("Ada", "Bram"), public=True, active=["Ada"], ambient=True)
    step = lore.validate_step(d, dict(kind="introduce", target="Cleo", other="Bram"), "Ada")
    payload = pick(d, "Ada", s, "introduce", "")
    d["npcs"]["Bram"]["condition"]["state"] = "sleeping"
    with pytest.raises(HTTPException):
        lore.apply(d, d["npcs"]["Ada"], s, payload)
    assert not lore.met(d, "Ada", step)
    d["npcs"]["Bram"]["condition"]["state"] = "awake"
    lore.apply(d, d["npcs"]["Ada"], s, payload)
    assert lore.met(d, "Ada", step)
    assert not lore.met(d, "Dara", step)
    with pytest.raises(HTTPException):
        lore.validate_step(d, dict(step, other="Ada"), "Ada")


def test_player_can_ask_in_private_and_receive_without_other_sources(d, monkeypatch):
    monkeypatch.setitem(community.seen, "Pat", time())
    d["users"]["Pat"] = dict(id="Pat", name="Pat", location="")
    d["quests"]["q"]["assignee"] = "Pat"
    s = dict(pair("Ada", "Pat"), active=["Ada"], players=["Pat"])
    lore.apply(d, d["users"]["Pat"], s, pick(d, "Pat", s, "ask"))
    act(d, "Ada", "Pat", session=s)
    assert lore.known(d, "Pat")[0]["origins"] == 1
    assert "Bram" not in str(lore.known(d, "Pat"))
    assert not lore.met(d, "Pat", dict(kind="confirm", fact="secret"))


def test_bounded_and_revalidated_after_cursor_advances(d):
    d["world"]["facts"].extend(dict(id=str(i), topic=str(i), text="XX"*300,
                                     sources=["Ada"]) for i in range(100))
    s = pair("Ada", "Bram")
    p = dict(d["npcs"]["Ada"], physical={})
    w = dict(options={})
    lore.add_choices(d,p,w,s["active"],s)
    assert len(p["physical"]["lore"]["accounts"]) <= 5 and len(w["options"]) <= 16
    first = pick(d, "Ada", s, "share")
    lore.apply(d, d["npcs"]["Ada"], s, first)
    assert lore.met(d, "Bram", dict(kind="confirm", fact="secret"))
    with pytest.raises(HTTPException):
        lore.apply(d, d["npcs"]["Ada"], s, first)
    d["npcs"]["Ada"]["quest_cursor"] = 1
    assert any("Share 4" in o["label"] for o in lore.choices(d, "Ada", s))
