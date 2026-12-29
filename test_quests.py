"""Quest evidence must come from the engine, never an unsolicited model claim."""
from copy import deepcopy
import json

import pytest
from fastapi import HTTPException

import community
import goods
import quests
from store import new_world


@pytest.fixture()
def d():
    world = new_world("test", "Town")
    world["world"]["objects"] = [
        dict(id="ink", name="Bottle of Ink"),
        dict(id="bag", name="Bag", container=True),
    ]
    world["world"]["locations"] = [dict(id="dock", name="Dock")]
    for actor in ["rowan", "mira", "elin"]:
        world["npcs"][actor] = dict(id=actor, name=actor.title(), location="", inventory={})
    world["users"]["trix"] = dict(id="trix", name="Trix", inventory={}, location="")
    return world


def offer(d, *steps, issuer="admin", assignee="rowan"):
    return quests.create(d, issuer, dict(title="Chart repair", assignee=assignee,
                                        steps=list(steps), status="completed", index=9))


def accept(d, *steps, **opts):
    q = offer(d, *steps, **opts)
    assert q["status"] == "offered" and q["index"] == 0
    quests.respond(d, q["assignee"], q["id"], "accept")
    return d["quests"][q["id"]]


def handoff(d, item="ink", target="mira", **fields):
    event = dict(kind="transfer", actor="rowan", target=target, item=item, quantity=1)
    return quests.advance(d, event | fields)


obtain = dict(kind="obtain", item="ink")
deliver = dict(kind="deliver", item="ink", target="mira")
meet = dict(kind="meet", target="mira")


def test_ink_only_a_committed_transfer_completes_delivery(d):
    rowan, mira = d["npcs"]["rowan"], d["npcs"]["mira"]
    mira["location"] = "dock"
    rowan["inventory"]["ink"] = 1
    q = accept(d, obtain, meet, deliver, issuer="trix")
    assert q["index"] == 1
    rowan["location"] = "dock"
    quests.advance(d)
    assert q["index"] == 2
    quests.advance(d, dict(kind="message", actor="rowan", target="mira", message="I gave you the ink"))
    handoff(d, "bag")
    assert q["status"] == "active"
    rowan["inventory"].clear()
    quests.advance(d)
    assert q["index"] == 0
    rowan["inventory"]["ink"] = 1
    quests.advance(d)
    assert q["index"] == 2
    rowan["inventory"].clear()
    mira["inventory"]["ink"] = 1
    handoff(d)
    assert q["status"] == "completed" and q["index"] == 3
    before = deepcopy(q)
    handoff(d)
    assert q == before


def test_private_visibility_and_owner_decisions(d):
    q = offer(d, deliver, issuer="trix")
    for actor in ["trix", "rowan"]:
        journal = quests.visible(d, actor)
        assert journal[0]["id"] == q["id"] and not journal[0].get("alerts")
        journal[0]["history"].clear()
        assert d["quests"][q["id"]]["history"]
    assert not quests.visible(d, "mira")
    with pytest.raises(HTTPException):
        quests.respond(d, "trix", q["id"], "accept")
    quests.respond(d, "rowan", q["id"], "decline")
    with pytest.raises(HTTPException):
        quests.respond(d, "rowan", q["id"], "accept")
    q = accept(d, deliver)
    quests.respond(d, "rowan", q["id"], "abandon")
    handoff(d)
    assert q["status"] == "abandoned"


def test_meet_and_message_require_recipient_and_exact_speech(d):
    mira = d["npcs"]["mira"]
    mira["condition"] = dict(state="sleeping")
    q = accept(d, meet, dict(kind="message", target="mira", message="Bring ink"))
    event = dict(kind="message", actor="rowan", target="mira", message="Bring ink")
    quests.advance(d, event)
    assert q["index"] == 0
    mira["condition"]["state"] = "awake"
    quests.advance(d)
    for wrong in [dict(actor="trix"), dict(target="elin"), dict(message="Bring ink later")]:
        quests.advance(d, event | wrong)
        assert q["index"] == 1
    quests.advance(d, event)
    assert q["status"] == "completed"


def test_visit_and_exact_item_in_a_bag(d):
    bag = goods.create(d, dict(type="bag", holder="person:rowan"))
    item = goods.create(d, dict(type="ink", holder="item:"+bag["id"]))
    q = accept(d, dict(kind="visit", target=""), dict(kind="obtain", item=item["id"]),
               dict(kind="deliver", target="place:dock", item=item["id"]))
    assert q["index"] == 2
    d["npcs"]["rowan"]["location"] = "dock"
    other = goods.create(d, dict(type="ink", holder="place:dock"))
    handoff(d, other["id"], "place:dock")
    assert q["status"] == "active"
    item["holder"] = "place:dock"
    handoff(d, item["id"], "place:dock")
    assert q["status"] == "completed"


def test_admin_alerts_are_live_and_private(d):
    offer(d, dict(kind="visit", target="island"), dict(kind="obtain", item="lost"),
          deliver, dict(kind="meet", target="ghost"))
    warnings = " ".join(quests.admin(d)[0]["alerts"])
    for ref in ["island", "lost", "ink", "ghost"]:
        assert ref in warnings
    d["npcs"]["elin"]["inventory"]["ink"] = 1
    assert "ink" not in " ".join(quests.admin(d)[0]["alerts"])
    secret = goods.create(d, dict(type="ink", holder="place:", visibility="hidden"))
    for ref in ["lost", secret["id"]]:
        with pytest.raises(HTTPException):
            offer(d, dict(kind="obtain", item=ref), issuer="trix")
    assert len(d["quests"]) == 1


def test_multiple_units_only_count_distinct_committed_deliveries(d):
    q = accept(d, dict(deliver, quantity=2))
    d["npcs"]["mira"]["inventory"]["ink"] = 1
    handoff(d, id="first")
    handoff(d, id="first")
    assert q["status"] == "active"
    d["npcs"]["mira"]["inventory"]["ink"] = 2
    handoff(d, id="second")
    assert q["status"] == "completed"


def test_absent_player_cannot_meet_and_session_member_can(d, monkeypatch):
    monkeypatch.setattr(community, "seen", {})
    q = accept(d, dict(kind="meet", target="trix"))
    assert q["status"] == "active"
    d["sessions"]["s"] = dict(status="open", active=["rowan"], players=["trix"], location="")
    quests.advance(d)
    assert q["status"] == "completed"
    offer(d, obtain, issuer="rowan", assignee="trix")


@pytest.mark.parametrize("bad", [
    {}, {"kind":"message","target":"mira"}, dict(deliver, quantity=0),
    dict(obtain, quantity=True), {"kind":"complete"}, {"kind":"visit"},
    {"kind":"meet","target":"rowan"}, {"kind":"deliver","target":"mira"},
])
def test_bad_steps_leave_world_untouched(d, bad):
    before = json.dumps(d)
    with pytest.raises(HTTPException):
        offer(d, obtain, bad)
    assert json.dumps(d) == before


def test_multi_item_single_transfer_checks_all_lines_before_regression(d):
    rowan = d["npcs"]["rowan"]
    rowan["inventory"]["ink"] = 1
    q = accept(d, obtain, deliver)
    rowan["inventory"].clear()
    d["npcs"]["mira"]["inventory"].update(bag=1, ink=1)
    events = [dict(kind="transfer", item=k, actor="rowan", target="mira", quantity=1, id=k)
              for k in ("bag", "ink")]
    quests.advance(d, events)
    assert q["status"] == "completed"


def test_reacquire_only_undelivered_amount_and_preserve_message_step(d):
    rowan = d["npcs"]["rowan"]
    rowan["inventory"]["ink"] = 2
    q = accept(d, dict(obtain, quantity=2), dict(kind="message", target="mira",
               message="Here you go"), dict(deliver, quantity=2))
    quests.advance(d, dict(kind="message", actor="rowan", target="mira", message="Here you go"))
    rowan["inventory"]["ink"] -= 1
    d["npcs"]["mira"]["inventory"]["ink"] = 1
    handoff(d)
    rowan["inventory"].clear()
    quests.advance(d)
    assert q["index"] == 0
    rowan["inventory"]["ink"] = 1
    quests.advance(d)
    assert q["index"] == 2
    rowan["inventory"].clear()
    d["npcs"]["mira"]["inventory"]["ink"] = 2
    handoff(d)
    assert q["status"] == "completed"
