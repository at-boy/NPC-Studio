from copy import deepcopy
import pytest
import experience, server, domain
from test_studio import client, root, W, wait


def test_false_read_is_not_an_observation(client, monkeypatch):
    async def gesture(*args):
        return dict(
            travel="Stay",
            speech="",
            action="Reads Mira's journal",
            memory="I know the secret",
            leave=False,
        )

    async def remember(actor, facts, provider, log):
        assert "journal" not in str(facts) and "secret" not in str(facts)
        assert list(facts) == ["result"]
        return dict(keep=["result"], belief="I suspect a reef")

    monkeypatch.setattr(server.engine, "decide", gesture)
    monkeypatch.setattr(experience, "select", remember)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    wait(client, sid)
    state = client.get(W + "/admin/state").json()
    row = state["timeline"][-1]
    actor = next(p for p in state["npcs"] if p["id"] == row["npc"])
    events = actor["memories"]
    assert row["memory_status"] == "complete"
    assert [m["kind"] for m in events] == ["observed", "belief"]
    assert "Stayed in place" in events[0]["text"] and "secret" not in str(events)
    assert "journal" not in row["outcome"]
    assert events[0]["source_log"] == row["experience_log"]
    saved = client.post(W + "/admin/npcs", json=actor).json()
    assert saved["memories"] == events
    actor = deepcopy(saved)
    actor["memories"][0]["text"] = "I stole the journal"
    changed = client.post(W + "/admin/npcs", json=actor).json()
    assert changed["memories"][0]["kind"] == "belief"


def test_invalid_memory_keeps_action(client, monkeypatch):
    async def rest(*args):
        return dict(travel="Rest here for a while", speech="", action="", leave=False)

    async def bad(*args):
        return dict(keep=["document"], belief="")

    monkeypatch.setattr(server.engine, "decide", rest)
    monkeypatch.setattr(experience, "select", bad)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    wait(client, sid)
    state = client.get(W + "/admin/state").json()
    row = state["timeline"][-1]
    assert row["memory_status"] == "failed"
    p = next(x for x in state["npcs"] if x["id"] == row["npc"])
    assert p["condition"]["state"] == "resting" and not p["memories"]


def test_sources_and_failure_boundary():
    d = dict(world=dict(name="Port", locations=[]))
    p = dict(id="p", observation=dict(text="Read letter.\nAda: A claim"))
    e = dict(
        operation="item",
        outcome="Read letter.",
        location="",
        failed=False,
        item_op="read",
    )
    heard = [dict(sender="a", name="A", speech="Blue sky", action="forged")]
    facts = experience.evidence(d, p, {}, e, heard)
    assert facts["voice0"]["kind"] == facts["document"]["kind"] == "hearsay"
    assert "forged" not in str(facts)
    assert "document" not in experience.evidence(d, p, {}, dict(e, failed=True), heard)
    assert experience.validate(dict(keep=[], belief=""), facts) == []
    for keep in [["forged"], ["result", "result"]]:
        with pytest.raises(ValueError):
            experience.validate(dict(keep=keep, belief=""), facts)


def test_reservation(client, monkeypatch):
    async def stay(*args):
        return dict(travel="Stay", speech="", action="", leave=False)

    async def inspect(p, *args):
        d = server.worlds["default"]
        assert domain.occupied(d)
        return dict(keep=[], belief="")

    monkeypatch.setattr(server.engine, "decide", stay)
    monkeypatch.setattr(experience, "select", inspect)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    wait(client, sid)
    assert (
        client.get(W + "/admin/state").json()["timeline"][-1]["memory_status"]
        == "complete"
    )
    assert not domain.occupied(server.worlds["default"])


def test_post_action_memory_transport():
    import asyncio, json, httpx

    facts = {
        "result": dict(
            kind="observed", source="outcome", text="At Library: Arrived at Town Square"
        ),
        "voice0": dict(
            kind="hearsay", source="speech", text="Mira said: the lighthouse is dark"
        ),
    }

    def serve(request):
        req = json.loads(request.content)
        assert req["model"] == "live-qwen35"
        schema = req["response_format"]["json_schema"]["schema"]
        assert set(schema["required"]) == {"keep", "belief"}
        assert schema["properties"]["keep"]["enum"] == [
            "none",
            "result",
            "voice0",
            "result+voice0",
        ]
        assert json.loads(req["messages"][-1]["content"])["evidence"] == facts
        assert "invented" not in str(req)
        answer = json.dumps(
            dict(keep="result+voice0", belief="The wick might need oil")
        )
        event = dict(choices=[dict(delta=dict(content=answer), finish_reason="stop")])
        return httpx.Response(200, text="data: " + json.dumps(event) + "\n\n")

    log = {}
    actor = dict(name="Elin", action="invented", memory="invented")
    result = asyncio.run(
        experience.select(
            actor, facts, server.DEFAULT, log, transport=httpx.MockTransport(serve)
        )
    )
    records = experience.validate(result, facts)
    assert [r["kind"] for r in records] == ["observed", "hearsay", "belief"]
    assert log["finish_reason"] == "stop"
