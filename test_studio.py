import time
from copy import deepcopy

import pytest
from fastapi import HTTPException
from player_test_client import GameplayClient as TestClient

import domain
import server
import store

W = "/api/v1/worlds/default"
LOGIN = "/api/v1/admin/login"


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path))
    monkeypatch.delenv("RESET_PASSWORD", raising=False)
    return tmp_path


@pytest.fixture
def client(root, capsys, monkeypatch):
    async def keep_result(*args):
        return dict(keep=["result"], belief="")

    monkeypatch.setattr(server.experience, "select", keep_result)
    with TestClient(server.app) as c:
        secret = capsys.readouterr().out.split()[-1]
        assert c.get(W + "/admin/state").status_code == 401
        assert c.post(LOGIN, json={"password": secret}).status_code == 200
        yield c


def test_login_restart_and_isolation(root, capsys, monkeypatch):
    with TestClient(server.app) as c:
        old = capsys.readouterr().out.split()[-1]
        assert c.post(LOGIN, json={"password": old}).is_success
        other = (
            "/api/v1/worlds/"
            + c.post("/api/v1/worlds", json={"name": "Test"}).json()["id"]
        )
        assert not c.get(other + "/state").json()["npcs"]
        for url in (W, other):
            c.post(url + "/users", json={"username": "../../Me"}).raise_for_status()
        assert (
            c.get(W + "/admin/state").json()["users"]
            != c.get(other + "/admin/state").json()["users"]
        )
        assert c.post(
            "/api/v1/admin/password", json={"password": "long enough secret"}
        ).is_success
        assert c.get(W + "/admin/state").status_code == 401
    with TestClient(server.app) as c:
        assert c.post(LOGIN, json={"password": old}).status_code == 401
        assert c.post(LOGIN, json={"password": "long enough secret"}).is_success
        assert len(c.get(other + "/admin/state").json()["users"]) == 1
    monkeypatch.setenv("RESET_PASSWORD", "1")
    with TestClient(server.app) as c:
        assert c.post(LOGIN, json={"password": "long enough secret"}).status_code == 401
        assert c.post(
            LOGIN, json={"password": capsys.readouterr().out.split()[-1]}
        ).is_success


def wait(c, sid):
    for _ in range(120):
        s = next(
            s for s in c.get(W + "/admin/state").json()["sessions"] if s["id"] == sid
        )
        if not s["busy"]:
            return s
        time.sleep(0.02)
    pytest.fail("round stuck")


async def quiet(n, w, people, items, s, provider, partial, log):
    return dict(speech="", action="", leave=False)


def test_sessions(client, monkeypatch, root):
    c = client
    ids = [n["id"] for n in c.get(W + "/state").json()["npcs"]]
    user = dict(username="Player")
    u = c.post(W + "/users", json=user).json()
    sid = c.post(W + "/sessions", json=dict(user, npcs=ids[:2])).json()["id"]
    assert c.post(W + "/sessions", json=dict(user, npcs=ids[1:])).status_code == 409
    assert not c.get(W + "/state").json()["npcs"][2]["busy"]
    path = W + "/sessions/" + sid + "/messages"
    assert c.get(path + "?username=Someone").status_code == 403

    async def decide(n, w, people, items, s, provider, partial, log):
        assert len(s["messages"]) == 1
        return dict(
            speech="",
            action="Waves",
            leave=n["id"] == ids[0],
            memory="A visitor",
            relationship_id=u["id"],
            relationship="friend",
        )

    monkeypatch.setattr(server.engine, "decide", decide)
    c.post(path, json=dict(user, speech="Hi")).raise_for_status()
    s = wait(c, sid)
    assert s["active"] == ids[1:2] and len(s["messages"]) == 4
    assert len(list(root.glob("worlds/default/users/*/conversations/*/*.json"))) == 2
    npc = c.get(W + "/admin/state").json()["npcs"][0]
    assert npc["memories"][0]["session"] == sid
    assert "memories" not in c.get(W + "/state").json()["npcs"][0]
    monkeypatch.setattr(server.engine, "decide", quiet)
    path = W + "/admin/sessions"
    sid = c.post(path, json=dict(npcs=ids[::2], max_rounds=2)).json()["id"]
    c.post(path + "/" + sid + "/step", json={}).raise_for_status()
    assert wait(c, sid)["round"] == 1
    c.post(path + "/" + sid + "/run", json={}).raise_for_status()
    assert wait(c, sid)["status"] == "ended"


def test_no_partial_commit(client, monkeypatch):
    c = client

    async def broken(*args):
        args[-2]("Incomplete")
        raise ValueError("private")

    monkeypatch.setattr(server.engine, "decide", broken)
    ids = [n["id"] for n in c.get(W + "/state").json()["npcs"]]
    path = W + "/admin/sessions"
    sid = c.post(path, json=dict(npcs=ids)).json()["id"]
    c.post(path + "/" + sid + "/step", json={}).raise_for_status()
    s = wait(c, sid)
    assert s["error"] and not s["messages"] and not s["partial"] and s["round"] == 0


def test_recovery(root, monkeypatch):
    data = store.Store(root)
    real = store.atomic

    def fail(path, value):
        if path.name == "two.json":
            raise OSError("interrupted")
        real(path, value)

    monkeypatch.setattr(store, "atomic", fail)
    with pytest.raises(OSError):
        data.commit({"one.json": 1, "two.json": 2})
    monkeypatch.setattr(store, "atomic", real)
    store.Store(root)
    assert store.read(root / "one.json") == 1 and store.read(root / "two.json") == 2


def test_private_memory():
    d = store.founding()
    ids = list(d["npcs"])
    s = domain.create_session(d, dict(npcs=ids[:2]), True)
    p = d["npcs"][ids[0]]
    p.update(private=True, memories=[dict(text="secret", participants=ids)])
    assert not server.inputs(d, s, ids[0])[0]["memories"]
    p.update(private=False)
    assert server.inputs(d, s, ids[0])[0]["memories"]


def test_barter_and_stale_offer():
    d = store.founding()
    ids = list(d["npcs"])
    s = domain.create_session(d, dict(npcs=ids[:2]), True)
    a, b = ids[:2]
    coin, chart = [o["id"] for o in d["world"]["objects"][:2]]

    def offer():
        return domain.trade(
            d, s, a, dict(operation="offer", target=b, give={chart: 1}, want={coin: 2})
        )["offer"]

    first = offer()
    counter = domain.trade(
        d,
        s,
        b,
        dict(
            operation="counter", offer_id=first["id"], give={coin: 1}, want={chart: 1}
        ),
    )["offer"]
    domain.trade(d, s, a, dict(operation="accept", offer_id=counter["id"]))
    assert d["npcs"][a]["inventory"] == {chart: 1, coin: 8}
    stale = offer()
    d["npcs"][a]["inventory"].pop(chart)
    snapshot = deepcopy(d)
    with pytest.raises(HTTPException):
        domain.trade(d, s, b, dict(operation="accept", offer_id=stale["id"]))
    assert snapshot == d


def test_idempotent_gift(client, monkeypatch):
    c = client
    state = c.get(W + "/state").json()
    p = state["npcs"][0]
    item = state["objects"][0]["id"]
    user = dict(username="Visitor")
    u = c.post(W + "/users", json=user).json()
    sid = c.post(W + "/sessions", json=dict(user, npcs=[p["id"]])).json()["id"]

    async def gift(*args):
        return dict(
            speech="For you",
            action="",
            leave=False,
            trade=dict(operation="offer", give={item: 1}, target=u["id"]),
        )

    monkeypatch.setattr(server.engine, "decide", gift)
    path = W + "/sessions/" + sid
    c.post(path + "/messages", json=dict(user, speech="Hello")).raise_for_status()
    o = wait(c, sid)["offers"][0]
    for _ in range(2):
        c.post(
            path + "/trade",
            json=dict(user, operation="accept", offer_id=o["id"], request_id="../../x"),
        ).raise_for_status()
    assert c.get(W + "/state?username=Visitor").json()["user"]["inventory"] == {item: 1}


def test_private_opinion_and_goals_stay_with_group():
    d = store.founding()
    ids = list(d["npcs"])
    s = domain.create_session(d, dict(npcs=ids[:2]), True)
    p = d["npcs"][ids[0]]
    domain.apply(
        d,
        s,
        ids[0],
        dict(
            speech="",
            action="",
            leave=False,
            relationship_id=ids[1],
            relationship="Secret trust",
            goal="Guard the pearl",
        ),
    )
    p["private"] = True
    assert server.inputs(d, s, ids[0])[0]["relationships"][ids[1]] == "Secret trust"
    s["active"].append(ids[2])
    projected = server.inputs(d, s, ids[0])[0]
    assert not projected["goals"] and ids[1] not in projected["relationships"]


def test_edit_during_round(client, monkeypatch):
    import asyncio

    async def slow(*args):
        await asyncio.sleep(10)

    monkeypatch.setattr(server.engine, "decide", slow)
    c = client
    p = c.get(W + "/admin/state").json()["npcs"][0]
    user = dict(username="Player")
    c.post(W + "/users", json=user)
    sid = c.post(W + "/sessions", json=dict(user, npcs=[p["id"]])).json()["id"]
    path = W + "/sessions/" + sid
    c.post(path + "/messages", json=dict(user, speech="Hi")).raise_for_status()
    assert c.post(W + "/admin/npcs", json=p).status_code == 409
    c.post(path + "/cancel", json=user).raise_for_status()
    assert wait(c, sid)["round"] == 0
    assert c.post(W + "/admin/npcs", json=p).is_success


def test_unrelated_edit_preserves_group_restriction():
    d = store.founding()
    ids = list(d["npcs"])
    s = domain.create_session(d, dict(npcs=ids[:2]), True)
    p = d["npcs"][ids[0]]
    domain.apply(
        d,
        s,
        ids[0],
        dict(
            speech="",
            action="",
            leave=False,
            relationship_id=ids[1],
            relationship="Secret trust  ",
            goal="Guard the pearl ",
        ),
    )
    server.edit_npc(
        d,
        dict(
            id=p["id"],
            name=p["name"],
            private=True,
            goals="Guard the pearl",
            relationships={ids[1]: "Secret trust"},
        ),
    )
    s["active"].append(ids[2])
    projected = server.inputs(d, s, ids[0])[0]
    assert not projected["goals"] and ids[1] not in projected["relationships"]
