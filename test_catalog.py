"""Private authoring, initial provenance and per-instance discovery bindings."""
import pytest
from fastapi import HTTPException

import catalog
import goods
import lore
import store
from test_studio import client, root, W


ADMIN = W + "/admin/"


def test_knowledge_auth_privacy_and_history(client, root):
    c = client
    state = c.get(ADMIN + "state").json()
    a, b, outsider = [p["id"] for p in state["npcs"][:3]]
    claim = dict(topic="Loss", text="The key was sold", importance="high",
                 conflict="Lost keys", sources=[a], initial=[b])
    path = ADMIN + "knowledge"
    fact = c.post(path, json=claim).json()
    key = fact["id"]
    assert claim["text"] not in c.get(W + "/state").text
    d = store.Store(root).load()["default"]
    assert lore.known(d, a)[0]["text"] == claim["text"]
    assert lore.known(d, b)[0]["origins"] == 1
    assert not lore.known(d, outsider)
    event, = d["world"]["lore_events"]
    assert event["actor"] == "admin" and event["origins"] == [a]
    assert c.post(path, json=dict(id=key, sources=[outsider])).status_code == 422
    c.post(path, json=dict(id=key, text="The key was stolen")).raise_for_status()
    c.post(path, json=dict(id=key, archived=True)).raise_for_status()
    world = c.get(ADMIN + "state").json()["world"]
    assert world["facts"][0]["archived"]
    assert world["catalog_history"][0]["before"]["text"] == claim["text"]
    assert c.post(path, json=dict(id=key, archived=False)).json()["archived"] is False
    c.post(ADMIN + "quests", json=dict(title="Lost", assignee=outsider,
           steps=[dict(kind="learn", fact=key)])).raise_for_status()
    assert c.post(path, json=dict(id=key, archived=True)).status_code == 409
    c.cookies.clear()
    assert c.post(path, json=claim).status_code == 401
    assert c.post(ADMIN + "discoveries", json={}).status_code == 401


def test_per_instance_discovery_and_guard(client):
    c = client
    path = ADMIN + "discoveries"
    t = c.post(ADMIN + "objects", json=dict(name="Ledger", writable=True)).json()["id"]
    item = c.post(ADMIN + "items", json=dict(holder="place:", type=t)).json()["id"]
    key = c.post(ADMIN + "knowledge", json=dict(topic="Map", text="Secret map")).json()["id"]
    link = dict(kind="read", item=item, facts=[key], commissions=[])
    assert c.post(path, json=link).json() == link
    for patch in (dict(writable=False), dict(consumable=True)):
        assert c.post(ADMIN + "objects", json=dict(id=t, **patch)).status_code == 409
    for patch in (dict(item=t), dict(kind="open"), dict(facts=[key, key]),
                  dict(commissions=["missing"]), dict(facts=[{}])):
        assert c.post(path, json={**link, **patch}).status_code == 422
    assert "Secret map" not in c.get(W + "/state").text
    assert c.get(ADMIN + "state").json()["world"]["discoveries"] == [link]
    c.post(path, json=dict(link, facts=[])).raise_for_status()
    assert not c.get(ADMIN + "state").json()["world"]["discoveries"]
    c.post(ADMIN + "knowledge", json=dict(id=key, archived=True)).raise_for_status()
    assert c.post(path, json=link).status_code == 422


def test_initial_and_commission_validation():
    d = store.founding()
    person = next(iter(d["npcs"]))
    for patch in (dict(initial=[person]), dict(sources=["unknown"]), dict(sources=2),
                  dict(importance="urgent"), dict(sources=[person], initial=[person])):
        with pytest.raises(HTTPException):
            catalog.knowledge(d, dict(topic="Sale", text="Secret", **patch))
    assert not d["world"].get("facts")
    kind = goods.definition(dict(name="Footprints", portable=False))
    d["world"]["objects"].append(kind)
    item = goods.create(d, dict(type=kind["id"], holder="place:"))
    task = dict(id="c1", giver=person)
    d["world"]["commissions"] = [task]
    body = dict(kind="examine", item=item["id"], facts=[], commissions=["c1"])
    with pytest.raises(HTTPException):
        catalog.discoveries(d, body)
    task["giver"] = "discovery"
    with pytest.raises(HTTPException):
        catalog.discoveries(d, dict(body, kind="read"))
    assert catalog.discoveries(d, body) == body
    assert d["world"]["discoveries"] == [body]


def test_trial_boundaries(client, monkeypatch):
    import server
    path = ADMIN + "knowledge"
    body = dict(topic="Loss", text="The key was sold")
    monkeypatch.setattr(server, "LAB", True)
    monkeypatch.setattr(server, "PLAY", False)
    assert client.post(path, json=body).status_code == 403
    monkeypatch.setattr(server, "PLAY", True)
    w = server.worlds["default"]["world"]
    w["clock_world"] = "2026-12-30T06:00:00+00:00"
    w["experiment"] = dict(status="running", hours=50, duration=168)
    client.post(path, json=body).raise_for_status()
    assert client.post(ADMIN + "discoveries", json={}).status_code == 422
    w["experiment"]["hours"] = 168
    assert client.post(path, json=body).status_code == 409


def test_promised_handoff_and_publication_keep_usable_type():
    d = store.founding()
    t = goods.definition(dict(name="Page", writable=True))
    d["world"]["objects"].append(t)
    page = goods.create(d, dict(type=t["id"], holder="place:"))
    step = dict(kind="deliver_document", item=page["id"])
    d["quests"] = {"q": dict(status="active", steps=[step])}
    with pytest.raises(HTTPException):
        catalog.guard_type(d, [page], dict(t, tradeable=False))
    step.update(kind="publish", target="dock")
    with pytest.raises(HTTPException):
        catalog.guard_type(d, [page], dict(t, portable=False))


def test_archived_link_retained_but_inactive(client):
    c = client
    t = c.post(ADMIN+"objects", json=dict(name="Tablet", writable=True)).json()["id"]
    item = c.post(ADMIN+"items", json=dict(holder="place:", type=t)).json()["id"]
    key = c.post(ADMIN+"knowledge", json=dict(topic="Code", text="Dawn")).json()["id"]
    binding = dict(kind="read", item=item, facts=[key], commissions=[])
    c.post(ADMIN+"discoveries", json=binding).raise_for_status()
    c.post(ADMIN+"knowledge", json=dict(id=key, archived=True)).raise_for_status()
    c.post(ADMIN+"discoveries", json=binding).raise_for_status()
    assert c.post(ADMIN+"discoveries", json=dict(binding, kind="examine")).status_code == 422


def test_reader_api_author_to_reader_to_another_reader(client, root):
    def post(path, **body):
        response = client.post(W+"/"+path, json=body)
        response.raise_for_status()
        return response.json()

    def state(name):
        return client.get(W+"/state", params=dict(username=name)).json()

    post("users", username="Alex")
    post("users", username="Blair")
    t = post("admin/objects", name="Scroll", writable=True)["id"]
    book, copy = post("admin/items", holder="place:", type=t, quantity=2)["ids"]
    key = post("admin/knowledge", topic="Rescue", text="Seek the lamplighter.")["id"]
    c = post("admin/commissions", title="Follow the light", giver="discovery", audience="player",
             qualification=key, steps=[dict(kind="document", item=copy, fact=key)])
    post("admin/discoveries", kind="read", item=book, facts=[key], commissions=[c["id"]])
    assert "lamplighter" not in str(state("Alex"))
    assert not state("Alex")["quests"]
    result = post("interact", username="Alex", op="read", id=book)
    assert result["offers"] == ["Follow the light"]
    q, = state("Alex")["quests"]
    assert q["status"] == "offered" and not state("Blair")["quests"]
    post("quests/"+q["id"]+"/accept", username="Alex")
    post("interact", username="Alex", op="document", id=copy, target=key)
    assert state("Alex")["quests"][0]["status"] == "completed"
    assert "lamplighter" not in str(state("Blair"))
    response = post("interact", username="Blair", op="read", id=copy)
    assert "offers" not in response and "lamplighter" in response["learned"][0]["text"]
    assert not state("Blair")["quests"]
    d = store.Store(root).load()["default"]
    actor = state("Blair")["user"]["id"]
    assert lore._origins(d, actor)[key] == {"item:"+book}
