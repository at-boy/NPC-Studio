"""A reservation is information and an opportunity, never an automatic NPC action."""
from copy import deepcopy

import pytest
from fastapi import HTTPException

import domain
import quest_links
import quests
import server
import store
from test_quest_trade import port
from test_studio import client, root, W, wait


def test_giver_sees_previous_choices_and_can_still_wait(client, root, monkeypatch):
    def post(resource, **body):
        response = client.post(W + "/admin/" + resource, json=body)
        response.raise_for_status()
        return response.json()

    state = client.get(W + "/admin/state").json()
    giver, recipient = state["npcs"][:2]
    item = post("objects", name="Amber token")["id"]
    post("inventory", id=giver["id"], inventory={item: 1})
    q = post("quests", title="Visit square", assignee=recipient["id"],
             steps=[dict(kind="visit", target="")],
             reward=dict(type=item, quantity=4, via="person:" + giver["id"]))
    seen = []

    async def choose(n, w, *args):
        move = "Stay"
        if n["id"] == giver["id"]:
            entry = n["physical"]["reserved_rewards"][0]
            seen.append(deepcopy(entry))
            if len(seen) == 1:
                move = next(label for label in w["options"] if label.startswith("Give 1 Amber token"))
            elif len(seen) == 3:
                move = entry["action_now"]
        return dict(travel=move, speech="Here you go.", action="", leave=False)

    monkeypatch.setattr(server.engine, "decide", choose)
    sid = post("sessions", npcs=[giver["id"], recipient["id"]])["id"]
    for expected in ("reserved", "reserved", "delivered"):
        post("sessions/" + sid + "/step")
        wait(client, sid)
        saved = store.Store(root).load()["default"]
        assert saved["quests"][q["id"]]["payout"]["state"] == expected
        assert "opportunities" not in quests.visible(saved, recipient["id"])[0]["payout"]
    assert seen[0]["action_now"].startswith("Hand reward to " + recipient["name"])
    assert "previous_opportunities" not in seen[0]
    assert seen[1]["previous_opportunities"] == dict(ordinary_gifts=1)
    assert seen[2]["previous_opportunities"] == dict(ordinary_gifts=1, skipped=1)
    assert domain.stock(saved, saved["npcs"][recipient["id"]])[item] == 5


def assign(d, who, item, via):
    return quests.assign(d, dict(title="Confidential task", assignee=who["id"],
                                 steps=[dict(kind="visit", target="")],
                                 reward=dict(type=item, quantity=2, via=via)))


def projected(d, actor, other, public=False):
    p = dict(actor, physical={})
    w = dict(options={"Stay": ("stay", "")})
    quest_links.add_choices(d, p, w, [actor["id"], other["id"]], dict(public=public))
    return p["physical"].get("reserved_rewards", []), w["options"]


def test_unavailable_private_handoff_and_stale_action(port):
    d, giver, recipient, item = port
    third = next(n for n in d["npcs"].values() if n not in (giver, recipient))
    giver["private"] = True
    q = assign(d, recipient, item, "person:" + giver["id"])
    assert not projected(d, giver, third)[0]
    assert not projected(d, giver, recipient, public=True)[0]
    assert not projected(d, third, recipient)[0]
    entries, menu = projected(d, giver, recipient)
    assert "Confidential task" not in str(entries)
    move = menu[entries[0]["action_now"]]
    recipient["condition"]["state"] = "sleeping"
    with pytest.raises(HTTPException):
        quests.claim(d, giver["id"], q["id"])
    quest_links.record_reward_opportunities(d, menu, move, "Reward unavailable here")
    unavailable = projected(d, giver, recipient)[0][0]
    assert unavailable["action_now"] is None
    assert unavailable["previous_opportunities"] == dict(failed=1)
    receiver = projected(d, recipient, giver)[0][0]
    assert receiver["action_now"] is None and "previous_opportunities" not in receiver


def test_ready_pickups_first_with_exact_distinct_choices(port):
    d, actor, other, item = port
    d["world"]["locations"].append(dict(id="dock", name="Dock"))
    for _ in range(10):
        assign(d, actor, item, "place:dock")
    ready = [assign(d, actor, item, "place:") for _ in range(2)]
    entries, menu = projected(d, actor, other)
    assert len(entries) == 8
    for entry, q in zip(entries, ready):
        assert entry["action_now"].startswith("Collect reward")
        assert menu[entry["action_now"]] == ("reward", q["id"])
    assert all(not e["action_now"] for e in entries[2:])
    quest_links.record_reward_opportunities(d, menu, ("stay", ""), "")
    assert all(e["previous_opportunities"] == {"skipped": 1}
               for e in projected(d, actor, other)[0][:2])
