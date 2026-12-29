"""Private home proposals and movement, on disposable in-memory worlds."""

import asyncio
import json
from copy import deepcopy

import httpx
import pytest
from fastapi import HTTPException

import estate
import roads
import store


@pytest.fixture
def world():
    data = store.founding()
    data["world"]["locations"] = [
        dict(id="port", name="Port", description="Cold harbour", environment="Windy")
    ]
    roads.init(data["world"])
    for p in data["npcs"].values():
        p.update(location="port", schedule=[])
    data["users"]["alex"] = dict(id="alex", name="Alex", location="port", inventory={})
    return data


def mock_model(proposal):
    def send(request):
        body = json.loads(request.content)
        assert body["stream"]
        assert "hidden conversation" not in str(body["messages"])
        content = json.dumps(proposal)
        if request.url.path == "/api/chat":
            return httpx.Response(
                200,
                text=json.dumps(dict(message=dict(content=content), done=True)) + "\n",
            )
        assert request.url.path == "/v1/chat/completions"
        event = {"choices": [{"delta": {"content": content}, "finish_reason": "stop"}]}
        return httpx.Response(200, text="data: " + json.dumps(event) + "\n\n")

    return httpx.MockTransport(send)


@pytest.fixture
def design(world):
    return dict(
        name="The chart loft",
        description="A loft in an old warehouse.",
        environment="Warm, smelling of ink.",
        parent="port",
        items=[
            dict(
                name="Bunk",
                description="Handmade bunk",
                type="",
                quantity=1,
                portable=False,
                container=False,
                writable=False,
                comfort=70,
            ),
            dict(
                name="Tea",
                description="Tea",
                type=world["world"]["objects"][-1]["id"],
                quantity=2,
                portable=True,
                container=False,
                writable=False,
                comfort=0,
            ),
        ],
    )


@pytest.mark.parametrize("provider", ["llama.cpp", "ollama"])
def test_generate_for_review_only(world, design, provider):
    p = next(iter(world["npcs"].values()))
    p.update(status="draft", memories=[dict(text="hidden conversation")], proposal=None)
    before = deepcopy(world)
    log = {}
    settings = dict(provider=provider, llama_model="live-qwen35", ollama_model="other")
    out = asyncio.run(
        estate.propose(
            world,
            p,
            "port",
            settings,
            log,
            transport=mock_model({k: v for k, v in design.items() if k != "parent"}),
        )
    )
    assert out["parent"] == "port"
    assert out["items"][0]["comfort"] == 70
    assert (
        out["items"][1]["description"] == world["world"]["objects"][-1]["description"]
    )
    assert log["provider"] == provider and world == before


def test_reject_injected_parent(world, design):
    p = next(iter(world["npcs"].values()))
    settings = dict(provider="llama.cpp", llama_model="test")
    with pytest.raises(HTTPException):
        asyncio.run(
            estate.propose(world, p, "port", settings, {}, transport=mock_model(design))
        )


def test_late_failure_preserves_draft(world, design, monkeypatch):
    import goods

    p = next(iter(world["npcs"].values()))
    p["proposal"] = design
    world["items"] = {}
    before = deepcopy(world)
    original = goods.create

    def fail(d, b):
        if d["items"]:
            raise ValueError("late failure")
        return original(d, b)

    monkeypatch.setattr(goods, "create", fail)
    with pytest.raises(ValueError):
        estate.approve(world, p, design)
    assert world == before


def test_approval_edits_and_replay(world, design):
    p = next(iter(world["npcs"].values()))
    p.update(status="draft", proposal=design)
    for wrong in [
        dict(parent="missing"),
        dict(items=[]),
        dict(items=[dict(name="Chair", quantity=True)]),
    ]:
        before = deepcopy(world)
        with pytest.raises(HTTPException):
            estate.approve(world, p, dict(design, **wrong))
        assert world == before
    home = estate.approve(world, p, dict(design, name="Blue loft"))
    assert p["status"] == "draft" and p["proposal"] is None
    assert p["home"] == home and estate.owner(world["world"], home) == p["id"]
    assert world["world"]["locations"][-1]["name"] == "Blue loft"
    assert len(world["world"]["objects"]) == 5
    assert len(world["items"]) == 3
    assert all(
        o["owner"] == p["id"] and o["holder"] == "place:" + home
        for o in world["items"].values()
    )
    with pytest.raises(HTTPException):
        estate.approve(world, p, design)


@pytest.fixture
def family(world):
    p, q, _ = world["npcs"].values()
    u = world["users"]["alex"]
    p.update(home="loft", status="released")
    world["world"]["locations"].extend(
        [
            dict(id="loft", parent="port", home_owner=p["id"], vehicle=""),
            dict(id="study", parent="loft", vehicle=""),
            dict(id="ship", parent="port", vehicle="ship"),
        ]
    )
    return world, p, q, u


@pytest.mark.parametrize("reason", ["sleep", "leave", "dismiss", "exit"])
def test_access_and_departure(family, reason):
    d, p, q, u = family
    assert estate.allowed(d, p, "loft") and not estate.allowed(d, q, "study")
    estate.invite(d, p, u)
    assert not estate.allowed(d, u, "loft")
    estate.accept(d, u)
    assert p["location"] == u["location"] == "loft"
    assert estate.allowed(d, u, "study")
    u["location"] = "study"
    assert not estate.reconcile(d)
    if reason == "sleep":
        p["condition"] = dict(state="sleeping")
    elif reason == "leave":
        p["location"] = "port"
    elif reason == "dismiss":
        u["guest_of"] = ""
    else:
        u["location"] = "port"
    assert not estate.allowed(d, u, "loft")
    assert estate.reconcile(d) == ([] if reason == "exit" else ["alex"])
    assert u["location"] == "port" and not u["guest_of"]
    with pytest.raises(HTTPException):
        estate.accept(d, u)


def test_invite_expires_and_cannot_escape_ship(family):
    d, p, _q, u = family
    estate.invite(d, p, u)
    p["location"] = ""
    estate.reconcile(d)
    assert not u["invitation"]
    p["location"] = "port"
    estate.invite(d, p, u)
    p["location"] = u["location"] = "ship"
    assert not estate.invitable(d, p, u)
    with pytest.raises(HTTPException):
        estate.accept(d, u)
    with pytest.raises(HTTPException):
        estate.invite(d, p, u)
    assert p["location"] == u["location"] == "ship"
