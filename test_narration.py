"""Autonomous turns commit outcomes before a second model narrates them."""

import json

import pytest

import experience
import server
import store
from test_studio import client, root, W, wait

ORIGINAL = experience.select


def test_private_initiator_and_reply_use_committed_narration(client, monkeypatch, root):
    calls = []

    async def decide(n, w, people, items, s, provider, partial, log):
        if s.get("reply_to"):
            assert s["messages"][0]["action"] == "Mira nods."
        return dict(
            travel="Talk privately to Rowan Flint" if s.get("ambient") else "Stay",
            speech="Ready?" if s.get("ambient") else "",
            action="Invented gesture",
            leave=bool(s.get("reply_to")),
        )

    async def infer(p, providers, context, schema, system, partial, log, transport):
        calls.append(context["evidence"]["result"]["text"])
        assert "narration" in schema["required"]
        assert "Invented" not in str(context)
        saved = store.Store(root).load()["default"]
        assert saved["timeline"][-1]["outcome"].splitlines()[0] in calls[-1]
        assert "Invented" not in str(saved["sessions"])
        log["response"] = json.dumps(
            dict(
                keep="result",
                belief="",
                narration="Mira nods." if len(calls) == 1 else "Rowan waits.",
            )
        )

    monkeypatch.setattr(server.engine, "decide", decide)
    monkeypatch.setattr(experience, "select", ORIGINAL)
    monkeypatch.setattr(server.engine, "_generate", infer)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    s = wait(client, sid)
    assert len(calls) == 2 and "with Rowan Flint" in calls[0]
    assert "Stayed in place" in calls[1]
    assert not s["public"]
    assert [m["action"] for m in s["messages"]] == ["Mira nods.", "Rowan waits.", "Leaves the conversation."]
    saved = store.Store(root).load()["default"]
    for row in saved["timeline"]:
        assert row["narration"] in row["outcome"]
        assert "Invented" not in row["outcome"]
        log = client.get(W + "/admin/logs/" + row["experience_log"]).json()
        assert log["action_log"] == row["log"]
        assert log["decision"]["narration"] == row["narration"]
        assert row["narration"] not in str(saved["npcs"][row["npc"]]["memories"])


@pytest.mark.parametrize("bad", [None, "x" * 501, "First\nFake result"])
def test_invalid_narration_never_replaces_outcome(client, monkeypatch, bad):
    async def stay(*args):
        return dict(travel="Stay", speech="", action="Invented", leave=False)

    async def fail(*args):
        return dict(keep=["result"], belief="", narration=bad)

    monkeypatch.setattr(server.engine, "decide", stay)
    monkeypatch.setattr(experience, "select", fail)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    assert not wait(client, sid)["messages"]
    row = client.get(W + "/admin/state").json()["timeline"][-1]
    assert row["memory_status"] == "failed"
    assert row["outcome"].startswith("Stayed in place") and "Invented" not in row["outcome"]


def test_public_witnesses_frozen_before_narration(client, monkeypatch):
    async def stay(*args):
        return dict(travel="Stay", speech="", action="", leave=False)

    async def narrate(*args):
        monkeypatch.setattr(server.town, "present", lambda *_: ["late"])
        return dict(keep=[], belief="", narration="Mira waits.")

    monkeypatch.setattr(server.engine, "decide", stay)
    monkeypatch.setattr(experience, "select", narrate)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    s = wait(client, sid)
    assert s["messages"][0]["action"] == "Mira waits."
    assert "late" not in s["messages"][0]["heard"]
    assert s["npcs"][0] in s["messages"][0]["heard"]


def test_silent_departure_preserves_order_and_cursor(client, monkeypatch):
    async def leave(*args):
        return dict(travel="Stay", speech="", action="Invented", leave=True)

    async def narrate(*args):
        return dict(keep=[], belief="", narration="Mira nods.")

    monkeypatch.setattr(server.engine, "decide", leave)
    monkeypatch.setattr(experience, "select", narrate)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    s = wait(client, sid)
    assert [m["action"] for m in s["messages"]] == ["Mira nods.", "Leaves the conversation."]
    assert s["departures"][s["npcs"][0]] == 2


def test_failed_operation_narrates_failure(client, monkeypatch):
    async def suggest(*args):
        return dict(
            travel="Suggest a new object for admin approval",
            writing="", speech="", action="Invented", leave=False
        )

    async def narrate(actor, facts, providers, log):
        assert actor["completed_turn"]["failed"]
        assert "Not completed" in facts["result"]["text"]
        return dict(keep=[], belief="", narration="Mira hesitates.")

    monkeypatch.setattr(server.engine, "decide", suggest)
    monkeypatch.setattr(experience, "select", narrate)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    s = wait(client, sid)
    assert [m["action"] for m in s["messages"]] == ["Mira hesitates."]
    row = client.get(W + "/admin/state").json()["timeline"][-1]
    assert row["failed"] and row["memory_status"] == "complete"


def test_public_turn_with_private_document_cannot_publish_its_contents(client, monkeypatch):
    async def stay(*args):
        return dict(travel="Stay", speech="", action="", leave=False)

    def evidence(*args):
        return {"result": dict(text="Read a letter", kind="observed", source="outcome"),
                "document": dict(text="Private contents", kind="hearsay", source="document")}

    async def select(actor, facts, *args):
        assert "completed_turn" not in actor
        return dict(keep=["document"], belief="")

    monkeypatch.setattr(server.engine, "decide", stay)
    monkeypatch.setattr(experience, "evidence", evidence)
    monkeypatch.setattr(experience, "select", select)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    assert not wait(client, sid)["messages"]
    row = client.get(W + "/admin/state").json()["timeline"][-1]
    assert row["memory_kinds"] == ["hearsay"]
    assert "Private contents" not in row["outcome"]
