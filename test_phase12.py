import asyncio
from datetime import datetime, timezone, timedelta
import json

import engine
import server
from test_engine import BASE, NPC, PEOPLE, PROVIDERS


def test_free_turn_intent_has_no_gesture_and_estimates_exhaustion(monkeypatch):
    async def generate(actor, providers, context, schema, system, partial, log, transport):
        assert "action" not in schema["properties"]
        assert context["fatigue_rules"]["minutes_until_exhaustion"] == 30
        assert context["fatigue_rules"]["fatigue_in_30_minutes"] == 100
        assert context["free_turns"]["fatigue_after_plain_rest_at_earliest_next_batch"] == 90
        assert context["fatigue_rules"]["after_one_hour_rest"] == 87.5
        choice = dict(BASE, plan="", choice="Stay", speech="")
        del choice["action"]
        log["response"] = json.dumps(choice)

    monkeypatch.setattr(engine, "_generate", generate)
    for mode in (dict(ambient=True), dict(reply_to="ada")):
        result = asyncio.run(engine.decide(
            dict(NPC, physical=dict(fatigue=97.5)), dict(autonomous=True,options={"Stay":("stay","")}),
            PEOPLE, [], dict(mode), PROVIDERS, lambda _: None, {}
        ))
        assert result["action"] == result["speech"] == ""


def test_live_idle_timer_tracks_each_resident_in_world_time(monkeypatch):
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(server.roads, "world_now", lambda w: now)
    actors = []
    monkeypatch.setattr(server, "think", lambda d, key: actors.append(key))
    people = {i:dict(id=i, name=i, location=i, condition=dict(state="awake")) for i in "abcd"}
    d = dict(world=dict(autonomous=True, speed=1), npcs=people, sessions={})
    people["b"]["condition"]["state"] = "resting"
    people["d"]["condition"]["state"] = "sleeping"
    server.dispatch_idle(d)
    now += timedelta(minutes=29)
    d["sessions"]["s"] = dict(status="open",active=["c"])
    server.dispatch_idle(d)
    assert not actors
    d["sessions"].clear()
    now += timedelta(minutes=1)
    server.dispatch_idle(d)
    assert actors == ["a"]
    people["a"]["condition"]["state"] = "sleeping"
    now += timedelta(minutes=30)
    server.dispatch_idle(d)
    assert actors == ["a","c"]
    d["world"]["speed"]=0
    server.dispatch_idle(d)
    assert actors == ["a","c"]
