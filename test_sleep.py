"""Deterministic world clock, offline reflection and privacy boundaries."""

import asyncio
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import HTTPException

import engine
import roads
import sleep
import store


@pytest.fixture
def clock(monkeypatch):
    stamp = [datetime(2026, 1, 1, 8, tzinfo=UTC)]
    monkeypatch.setattr(roads, "_real", lambda: stamp[0])

    def advance(hours):
        stamp[0] += timedelta(hours=hours)

    return advance


@pytest.fixture
def data(clock):
    d = store.new_world("test", "Town")
    w = d["world"]
    w["locations"] = [
        dict(id="inn", name="Tavern", parent=""),
        dict(id="vessel", name="Ferry", parent="inn", vehicle="ship"),
        dict(id="cabin", name="Cabin", parent="vessel"),
    ]
    roads.init(w)
    d["npcs"]["ada"] = dict(store.character("Ada", ""), id="ada", location="inn")
    for key in ("ben", "fay"):
        d["users"][key] = dict(id=key, name=key.title(), location="inn")
    return d


PROVIDERS = dict(provider="llama.cpp", llama_model="live-qwen35", ollama_model="test")


def stream(value):
    event = dict(
        choices=[dict(delta=dict(content=json.dumps(value)), finish_reason="stop")]
    )
    return httpx.Response(200, text="data: " + json.dumps(event) + "\n\n")


def test_world_clock_rest_and_early_rise(data, clock):
    w, p = data["world"], data["npcs"]["ada"]
    sleep.init(w, p)
    assert not sleep.advance(w, p)
    clock(0.01)
    assert not sleep.advance(w, p)
    clock(9.99)
    sleep.advance(w, p)
    assert p["condition"]["fatigue"] == pytest.approx(50)
    sleep.begin(w, p, "rest", 100)
    clock(0.5)
    sleep.begin(w, p, "rise")
    assert p["condition"]["fatigue"] == pytest.approx(42.5)
    assert not p["reflect_due"]
    w["speed"] = 2
    assert sleep.advance(w, p)
    assert p["condition"]["fatigue"] == pytest.approx(95)


def test_exhaustion_home_saved_sleep_opportunity_once(data, clock):
    w, p = data["world"], data["npcs"]["ada"]
    p.update(home="inn", location="")
    sleep.init(w, p)
    clock(20)
    assert sleep.advance(w, p)
    assert p["condition"]["state"] == "sleeping" and p["location"] == "inn"
    assert p["sleep_history"][-1]["forced"] and not p["reflect_due"]
    with pytest.raises(HTTPException):
        sleep.wake(w, p)
    clock(3.99)
    sleep.advance(w, p)
    assert not p["reflect_due"]
    p = json.loads(json.dumps(p))
    clock(0.01)
    assert sleep.advance(w, p)
    assert p["reflect_due"]
    p["reflect_due"] = False
    clock(4.01)
    assert sleep.advance(w, p)
    assert p["condition"]["state"] == "awake"
    assert p["condition"]["fatigue"] == pytest.approx(0.05)
    assert not p["reflect_due"]


def test_ship_restrictions(data, clock):
    w, p = data["world"], data["npcs"]["ada"]
    p.update(home="inn", location="vessel", berth="cabin")
    w["journeys"] = [dict(vehicle="vessel")]
    assert sleep.aboard(w, p)
    sleep.begin(w, p, "sleep")
    assert p["location"] == "cabin"
    clock(1)
    with pytest.raises(HTTPException):
        sleep.wake(w, p)
    p["wakeable"] = True
    sleep.wake(w, p)
    assert not p["reflect_due"]
    p["berth"] = "inn"
    sleep.begin(w, p, "sleep")
    assert p["location"] == "cabin"
    clock(4.5)
    sleep.wake(w, p)
    assert p["reflect_due"]
    sleep.begin(w, p, "sleep")
    w["journeys"][0]["arrived"] = True
    clock(0.01)
    assert sleep.advance(w, p)
    assert p["location"] == "inn"
    with pytest.raises(HTTPException):
        sleep.wake(w, p)


def test_multiple_missed_nights_bounded(data, clock):
    w, p = data["world"], data["npcs"]["ada"]
    sleep.init(w, p)
    clock(28 * 1000 + 1)
    assert sleep.advance(w, p)
    assert p["reflect_due"] and len(p["sleep_history"]) == 1
    assert p["condition"]["fatigue"] == 5
    assert not sleep.advance(w, p)


def reflect(d, p, result, inspect=lambda _: None):
    def answer(request):
        body = json.loads(request.content)
        schema = body["response_format"]["json_schema"]["schema"]
        assert (
            set(schema["required"]) == set(schema["properties"]) == {"edits", "people"}
        )
        assert not schema["additionalProperties"]
        context = json.loads(body["messages"][1]["content"])
        for output, source in [("edits", "episodes"), ("people", "people")]:
            mapping = schema["properties"][output]
            assert mapping["type"] == "object" and not mapping["additionalProperties"]
            assert not mapping["required"]
            assert set(mapping["properties"]) == set(context[source])
        inspect(context)
        return stream(result)

    return asyncio.run(
        sleep.reflect(d, p, PROVIDERS, {}, transport=httpx.MockTransport(answer))
    )


def test_review_only_one_group_preserves_sources_and_recall(data, clock):
    p = data["npcs"]["ada"]
    w = data["world"]
    sleep.init(w, p)
    p["private"] = True
    p["permanent"] = ["Permanent lesson"]

    def note(name, text):
        return dict(
            text=text, participants=["ada", name], session="s", time=store.now()
        )

    p["memories"] = [
        dict(note("ben", "Map"), kind="observed", source="receipt-1"),
        note("ben", "Long trip"),
        note("fay", "Secret"),
    ]
    p["relationships"] = {"ben": "Merchant", "fay": "Spy"}
    p["relationship_groups"] = {"ben": ["ben", "ada"]}
    sleep.contact(w, p, ["ada", "ben"])
    clock(24 * 182)

    def inspect(context):
        assert context["episodes"] == {
            "0": dict(kind="observed", text="Map"),
            "1": dict(kind="unverified", text="Long trip"),
        }
        assert context["people"]["ben"]["days_absent"] == 182
        assert context["permanent"] == p["permanent"]
        assert "Secret" not in str(context) and "Spy" not in str(context)

    before = deepcopy(p)
    result = reflect(
        data,
        p,
        dict(
            edits={"0": "Trip map", "1": ""},
            people={"ben": dict(notes=["Ben knows maps"], forget_relationship=True)},
        ),
        inspect,
    )
    assert result["reflect"] is True
    assert p["archive"][:2] == before["memories"][:2]
    assert p["memories"] == [
        dict(
            before["memories"][0],
            text="Trip map",
            kind="belief",
            source_kind="observed",
        ),
        before["memories"][2],
    ]
    assert p["relationships"] == {"fay": "Spy"}
    assert p["permanent"] == before["permanent"]
    assert sleep.recall(p, ["ada", "ben"], False) == ["Ben knows maps"]
    assert not sleep.recall(p, ["ada", "ben", "fay"], False)
    assert not sleep.recall(p, ["ada", "ben"], True)
    p["private"] = False
    assert sleep.recall(p, ["ada", "ben", "fay"], True) == ["Ben knows maps"]


def test_update_remove_notes_and_protect_admin_relationship(data):
    p = data["npcs"]["ada"]
    p["relationships"] = {"ben": "Friend"}
    p["important"] = {"ben": ["Old note"]}
    p["important_groups"] = {"ben": [["ada", "ben"]]}
    for notes in (["Revised"], []):
        reflect(
            data,
            p,
            dict(
                edits={},
                people={"ben": dict(notes=notes, forget_relationship=True)},
            ),
        )
        assert p["important"]["ben"] == notes
        assert p["relationships"] == {"ben": "Friend"}


@pytest.mark.parametrize(
    "change",
    [
        dict(person="ben", notes=[str(i) for i in range(6)], forget_relationship=False),
        dict(person="fay", notes=["Wrong person"], forget_relationship=False),
        dict(person="ben", notes=[], forget_relationship=1),
    ],
)
def test_bad_update_atomic(data, change):
    p = data["npcs"]["ada"]
    p["memories"] = [dict(text="Keep", participants=["ada", "ben"])]
    before = deepcopy(p)
    with pytest.raises(ValueError):
        reflect(
            data,
            p,
            dict(
                edits={"0": ""},
                people={change["person"]: {k:v for k,v in change.items() if k != "person"}},
            ),
        )
    assert p == before
    assert reflect(data, p, dict(edits={}, people={}))["reflect"] is False
    assert p["memories"] == before["memories"]


@pytest.mark.parametrize(
    "duration, expected", [(5, "inn"), (8, "cabin"), (12, "cabin")]
)
def test_offline_wake_before_landing(data, clock, duration, expected):
    w, p = data["world"], data["npcs"]["ada"]
    p.update(home="inn", location="vessel", berth="cabin")
    at = roads.world_now(w)
    w["journeys"] = [
        dict(
            vehicle="vessel",
            start=at.isoformat(),
            end=(at + timedelta(hours=duration)).isoformat(),
            destination="",
        )
    ]
    sleep.begin(w, p, "sleep")
    w, p = json.loads(json.dumps([w, p]))
    clock(13)
    roads.tick(w)
    sleep.advance(w, p)
    assert p["condition"]["state"] == "awake"
    assert p["location"] == expected


@pytest.mark.parametrize(
    "old_reply",
    [
        dict(
            reflect=False,
            edits=[],
            people=[dict(person="ben", notes=[], forget_relationship=True)],
        ),
        dict(
            reflect=False,
            edits=[dict(reference="0", replacement="")],
            people=[dict(person="ben", notes=["Claim"], forget_relationship=False)],
        ),
        dict(reflect=True, edits=[], people=[]),
    ],
)
def test_old_reflection_boolean_is_rejected_atomically(data, old_reply):
    p = data["npcs"]["ada"]
    p.update(
        memories=[dict(text="Keep", kind="observed", participants=["ada", "ben"])],
        relationships={"ben": "Friend"},
        relationship_groups={"ben": ["ada", "ben"]},
    )
    before = deepcopy(p)
    with pytest.raises(ValueError):
        reflect(data, p, old_reply)
    assert p == before


def test_identical_edit_preserves_provenance_and_rewrites_stay_uncertain(data):
    p = data["npcs"]["ada"]
    original = dict(
        text="Ben said the boat sank",
        kind="hearsay",
        participants=["ada", "ben"],
        source="msg-1",
    )
    p["memories"] = [original.copy()]

    def rewrite(value):
        return reflect(
            data, p, dict(edits={"0":value}, people={})
        )

    rewrite(original["text"])
    assert p["memories"] == [original] and p["archive"] == []
    rewrite("The boat sank")
    first = dict(original, text="The boat sank", kind="belief", source_kind="hearsay")
    assert p["memories"] == [first]
    rewrite("The vessel sank")
    assert p["memories"] == [dict(first, text="The vessel sank")]
    assert p["archive"] == [original, first]

@pytest.mark.parametrize("invalid", [
    '{"edits":{"0":"","0":"New text"},"people":{}}',
    '{"edits":{"0":""},"people":{"ben":{"notes":[],"forget_relationship":false},"ben":{}}}',
    '{"edits":{"1":"Wrong group"},"people":{}}',
    '{"edits":{"0":"   "},"people":{}}',
    '{"edits":{"0":""},"people":{"":{}}}',
    '{"edits":{"0":""},"people":{},"edits":{}}',
])
def test_reflection_retries_ambiguous_edits_before_mutating(data, invalid, monkeypatch):
    p = data["npcs"]["ada"]
    p["memories"] = [
        dict(text="Keep me", participants=["ada","ben"]),
        dict(text="Private", participants=["ada","fay"]),
    ]
    before = deepcopy(p)
    replies = iter([invalid, '{"edits":{"0":"New text"},"people":{}}'])
    async def generate(actor, providers, context, schema, system, partial, log, transport):
        assert actor == before
        log["response"] = next(replies)
    monkeypatch.setattr(engine, "_generate", generate)
    result = asyncio.run(sleep.reflect(data, p, PROVIDERS, {}))
    assert next(replies, None) is None
    assert result["edits"] == [dict(reference="0", replacement="New text")]
    assert p["memories"][0]["text"] == "New text"
    assert p["memories"][1] == before["memories"][1]
    assert p["archive"] == before["memories"][:1]
    assert p["reflection_cursor"] == 1
