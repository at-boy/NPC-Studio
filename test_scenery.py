from datetime import datetime
import json
import pytest
import scenery, store, server
from test_studio import client, root, W, wait

JETTY = dict(id="jetty", name="Moon Jetty", environment="Blue lanterns")
BELL = dict(id="bell", name="Silver bell", time="23:45", minutes=30, location="jetty")
LORE = dict(
    description="Port",
    environment="Salt air",
    locations=[JETTY],
    events=[
        BELL,
        dict(id="mist", name="Fog", time="00:00", minutes=60, date="2026-12-29"),
    ],
)


def world():
    w = store.founding()["world"]
    w.update(scenery.validate(w, LORE, []))
    return w


def test_local_midnight_and_visibility():
    w = world()

    def names(clock, location="", narrator=False):
        result = scenery.scene(w, location, narrator, datetime.fromisoformat(clock))
        return [r["name"] for r in result["happening_now"]]

    midnight = "2026-12-28T23:00:00+00:00"
    assert names(midnight) == ["Fog"]
    assert (
        names(midnight, "jetty")
        == names(midnight, narrator=True)
        == ["Silver bell", "Fog"]
    )
    assert names("2026-12-28T23:15:00Z", "jetty") == ["Fog"]
    assert names("2026-12-29T23:00:00Z", "jetty") == ["Silver bell"]


@pytest.mark.parametrize(
    "bad",
    [
        dict(timezone="Unknown/X"),
        dict(events=[dict(BELL, minutes=0)]),
        dict(events=[dict(BELL, date="2026-02-29")]),
        dict(events=[dict(BELL, time="25:00")]),
        dict(events=[dict(BELL, location="other")]),
        dict(locations=[JETTY, JETTY]),
    ],
)
def test_bad_world_edit(client, bad):
    url = W + "/admin/world"
    assert client.post(url, json={**LORE, **bad}).status_code == 422
    assert not client.get(W + "/state").json()["world"]["locations"]


def test_legacy_load_and_restore(root):
    db = store.Store(root)
    d = store.founding()
    files = store.documents(d)
    files["worlds/default/world.json"] = {
        "id": "default",
        "name": "Greyhaven",
        "version": 1,
    }
    for key in ("events", "locations"):
        del files["worlds/default/" + key + ".json"]
    db.commit(files)
    d = db.load()["default"]
    assert d["world"]["events"] == []
    d["world"].update(scenery.validate(d["world"], LORE, []))
    db.commit(store.documents(d))
    assert db.load()["default"] == d


def test_narrator_isolated(client, monkeypatch, root):
    c = client
    c.post(W + "/admin/world", json=LORE).raise_for_status()
    u = dict(username="Reader")
    user = c.post(W + "/users", json=u).json()
    roster = c.get(W + "/state").json()["npcs"]
    assert (
        c.post(
            W + "/sessions", json=dict(u, narrator=True, npcs=[roster[0]["id"]])
        ).status_code
        == 422
    )
    s = c.post(W + "/sessions", json=dict(u, narrator=True, location="jetty")).json()
    assert s["narrator"] and s["location_name"] == "Moon Jetty"
    assert (
        c.post(W + "/admin/world", json=dict(locations=[], events=[])).status_code
        == 409
    )

    async def stream(client, url, request, llama, partial, log, started):
        raw = json.dumps(request)
        assert (
            "Blue lanterns" in raw and "misplaced" not in raw and "inventory" not in raw
        )
        log["response"] = json.dumps(dict(speech="Look for the lanterns."))

    monkeypatch.setattr(server.engine, "_stream", stream)
    path = W + "/sessions/" + s["id"]
    c.post(path + "/messages", json=dict(u, speech="Where am I?")).raise_for_status()
    result = wait(c, s["id"])
    assert result["status"] == "open" and result["messages"][-1]["sender"] == "narrator"
    assert c.get(W + "/state").json()["npcs"] == roster
    assert c.post(path + "/trade", json=u).status_code == 422
    assert c.get(path + "/messages?username=Other").status_code == 403
    assert (
        root
        / "worlds/default/users"
        / user["id"]
        / "conversations/narrator"
        / (s["id"] + ".json")
    ).exists()
    assert c.post(path + "/end", json=u).is_success
    assert c.post(W + "/admin/world", json=dict(locations=[], events=[])).is_success
