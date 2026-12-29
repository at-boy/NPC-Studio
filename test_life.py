from copy import deepcopy
import pytest
from fastapi import HTTPException
import community, domain, estate, goods, life, server, sleep, store
from test_studio import client, root, W, wait

A = W + "/admin"
U = dict(username="Kai")


def post(c, path, **body):
    r = c.post(path, json=body)
    r.raise_for_status()
    return r.json()


def test_release_invite_and_sleep(client, monkeypatch, root):
    c = client
    u = post(c, W + "/users", **U)
    p = post(c, A + "/npcs", name="Asha", permanent=["Keep the key."])
    key = p["id"]
    assert p["status"] == "draft"
    assert key not in str(c.get(W + "/state").json())
    assert c.post(W + "/sessions", json=dict(U, npcs=[key])).status_code == 409
    design = dict(
        name="Study",
        description="Green secret",
        parent="",
        items=[dict(name="Cot", comfort=50)],
    )

    async def propose(*args):
        return design

    monkeypatch.setattr(estate, "propose", propose)
    post(c, A + "/propose", id=key, parent="")
    assert "Green secret" not in c.get(W + "/state").text
    home = post(c, A + "/approve", id=key, proposal=design)["home"]
    assert "Green secret" not in c.get(W + "/state", params=U).text
    assert c.post(W + "/move", json=dict(U, location=home)).status_code == 409
    assert c.post(W + "/sessions", json=dict(U, narrator=True, location=home)).is_error

    async def invite(p, w, *args):
        assert "Invite Kai to my home" in w["options"]
        return dict(
            travel="Invite Kai to my home",
            speech="Please visit!",
            action="",
            leave=False,
        )

    monkeypatch.setattr(server.engine, "decide", invite)
    sid = post(c, W + "/sessions", **U, npcs=[key])["id"]
    post(c, W + "/sessions/" + sid + "/messages", **U, speech="Can I visit?")
    assert wait(c, sid)["round"] == 1
    assert post(c, W + "/visit", **U, accept=True)["location"] == home
    assert "Green secret" in c.get(W + "/state", params=U).text
    assert post(c, A + "/condition", id=key, mode="sleep")["comfort"] == 50
    assert c.get(W + "/state", params=U).json()["user"]["location"] == ""
    assert c.post(W + "/wake", json=dict(U, id=key)).status_code == 409
    assert c.post(W + "/visit", json=dict(U, accept=True)).is_error
    assert c.post(A + "/world", json=dict(locations=[])).is_error
    d = store.Store(root).load()["default"]
    assert d["npcs"][key]["permanent"] == ["Keep the key."]
    assert d["npcs"][key]["home"] == home
    assert len(d["items"]) == 1


def init():
    d = store.founding()
    community.initialize(d)
    life.initialize(d)
    return d, list(d["npcs"].values())


def test_important_origins():
    d, (p, b, c) = init()
    k = b["id"]
    pair = [p["id"], k]
    group = pair + [c["id"]]
    p.update(
        private=True, important={k: ["A", "B"]}, important_groups={k: [pair, group]}
    )
    change = dict(important={k: ["Edited B"]})
    with pytest.raises(HTTPException):
        life.admin_fields(d, p, change)
    life.admin_fields(d, p, dict(change, note_sources={k: [1]}))
    assert not sleep.recall(p, pair, False)
    assert sleep.recall(p, group, False) == ["Edited B"]


def test_rest_and_public_participants():
    d, (p, b, c) = init()
    b["status"] = "draft"
    sleep.begin(d["world"], c, "sleep")
    s = dict(room=True, public=True, players=[], location="", npcs=[], departures={})
    community.room_round(d, s, {})
    assert s["active"] == [p["id"]]
    sleep.begin(d["world"], p, "rest")
    kind = goods.definition(dict(name="Tonic", consumable=True, comfort=30))
    d["world"]["objects"].append(kind)
    goods.create(d, dict(type=kind["id"], holder="person:" + p["id"]))
    world = dict(options={}, scene={})
    life.options(d, deepcopy(p), s, s["active"], world)
    assert "Finish resting" in world["options"]
    assert "Use Tonic" not in world["options"]
    assert "Return home and sleep" not in world["options"]


def test_document_and_fixture(client, root):
    c = client
    u = post(c, W + "/users", **U)
    kind = post(c, A + "/objects", name="Ledger", portable=False, writable=True)
    k = kind["id"]
    assert c.post(A + "/inventory", json=dict(id=u["id"], inventory={k: 1})).is_error
    item = post(c, A + "/items", type=k, holder="place:", text="Confidential text")
    assert "Confidential text" not in c.get(W + "/state", params=U).text
    assert (
        post(c, W + "/interact", **U, op="read", id=item["id"])["entries"][0]["text"]
        == "Confidential text"
    )
    assert c.post(A + "/objects", json=dict(id=k, writable=False)).is_error
    assert store.Store(root).load()["default"]["items"][item["id"]] == item


def test_suggestion_and_prompt_budget(client, monkeypatch):
    async def suggest(*args):
        return dict(
            travel="Suggest a new object for admin approval",
            writing="Quill\nA red feather",
            action="",
            speech="",
            leave=False,
        )

    monkeypatch.setattr(server.engine, "decide", suggest)
    s = post(client, A + "/think")
    wait(client, s["id"])
    state = client.get(A + "/state").json()
    p = next(x for x in state["npcs"] if x.get("item_proposal"))
    assert "A red feather" not in client.get(W + "/state").text
    assert (
        post(
            client,
            A + "/approve-item",
            id=p["id"],
            proposal_id=p["item_proposal"]["id"],
        )["name"]
        == "Quill"
    )
    d, (p, b, c) = init()
    kind = goods.definition(dict(name="Diary", writable=True))
    d["world"]["objects"].append(kind)
    for i in range(100):
        goods.create(d, dict(type=kind["id"], holder="place:", title=str(i)))
    world = dict(options={}, scene={})
    life.options(d, p, dict(players=[]), [p["id"]], world)
    assert sum(map(len, world["options"])) < 2000
    assert len(goods.options(d, p)) > 500
