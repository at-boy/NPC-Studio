"""Neutral choices, private intentions and first-hand investigation."""
from copy import deepcopy
import json

import pytest

import engine
import goods
import life
import lore
import store
from test_engine import BASE
from test_life import init


def test_replay_preserves_legal_menu_and_validates_intention():
    labels = ["Stay", "Examine plaque", "Walk to quay"]
    old = engine._object({"travel": engine._choice(labels), **engine._schema([], [], [])["properties"]})
    context = dict(available_choices=labels, self=dict(physical={}))
    life.replay_investigation(context)
    _, schema, system = engine.upgrade_prompt(context, old, engine._OLD_CHOICE)
    assert schema == engine._choice_schema(labels, engine._schema([], [], [])["properties"])
    assert system == engine._CHOICE
    assert context["self"]["physical"]["untried_choices"] == ["Examine plaque"]
    assert old["properties"]["travel"]["enum"] == labels
    answer = dict(BASE, choice="Stay", plan="Visit the plaque")
    decision = engine._decision(json.dumps(answer), schema, [])
    assert decision["travel"] == "Stay" and decision["plan"] == answer["plan"]
    for invalid in [dict(plan=42), dict(plan="x" * 241), dict(choice="Sail"), dict(travel="Stay")]:
        with pytest.raises(ValueError):
            engine._decision(json.dumps(dict(answer, **invalid)), schema, [])


def project(d, p, s):
    world = dict(options={}, scene={})
    view = deepcopy(p)
    life.options(d, view, s, s["active"] + s["players"], world)
    return view["physical"], world["options"]


def test_plan_persistence_privacy_and_removal(tmp_path):
    d, (p, b, c) = init()
    p["private"] = True
    s = dict(active=[p["id"], b["id"]], players=[])
    life.commit_plan(p, s, dict(plan="Discuss the letter with B"))
    life.commit_plan(p, s, dict(plan=""))
    disk = store.Store(tmp_path)
    disk.commit(store.documents(d))
    d = disk.load()[d["world"]["id"]]
    p = d["npcs"][p["id"]]
    assert project(d, p, s)[0]["plan"] == "Discuss the letter with B"
    assert "plan" not in project(d, p, dict(s, public=True))[0]
    assert "plan" not in project(d, p, dict(s, active=[p["id"], c["id"]]))[0]
    life.commit_plan(p, s, dict(plan="-"))
    assert "plan" not in p and "plan_group" not in p


def test_only_untried_visible_operations_for_this_character():
    d, (p, b, _) = init()
    p["private"] = False
    s = dict(active=[p["id"]], players=[])
    kind = goods.definition(dict(name="Diary", writable=True))
    d["world"]["objects"].append(kind)
    item = goods.create(d, dict(type=kind["id"], holder="place:"))
    lore.discover(d, b, item, "read", {})
    physical, options = project(d, p, s)
    read = next(label for label in options if label.startswith("Read "))
    assert read in physical["untried_choices"]
    assert set(physical["untried_choices"]) <= options.keys()
    lore.discover(d, p, item, "read", {})
    physical, options = project(d, p, s)
    assert read not in physical.get("untried_choices", [])
    assert read in options  # Re-reading remains the character's decision.
    p["private"] = True
    assert "untried_choices" not in project(d, p, s)[0]
