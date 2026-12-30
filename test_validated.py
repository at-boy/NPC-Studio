import asyncio
import json

import httpx
import pytest

import engine
import server
import store
from test_engine import BASE, PROVIDERS, NPC
from test_routing_engine import llama_event
from test_studio import client, root


def run_sleep(outputs, log):
    def respond(request):
        body = json.loads(request.content)
        assert "world constraint" in body["messages"][0]["content"]
        assert "personal constraint" in body["messages"][0]["content"]
        if "sleep_hours" in body["response_format"]["json_schema"]["schema"]["properties"]:
            answer = outputs.pop(0)
        else:
            answer = json.dumps(dict(BASE, plan="", choice="Sleep"))
        return httpx.Response(200, text=llama_event(answer, "stop"))

    return asyncio.run(engine.decide(dict(NPC, rules="personal constraint"),
        dict(options={"Sleep": ("sleep", "")}, rules="world constraint"),
        [], [], {}, PROVIDERS, lambda _: None, log, transport=httpx.MockTransport(respond)))


def test_separate_plan_retry_and_saved_logs(client, root):
    d = server.worlds["default"]
    actor = next(iter(d["npcs"]))
    log = dict(id=store.uid(), npc=actor, time=store.now(), session="", world_time=store.now())
    result = run_sleep(['{"sleep_hours":1,"sleep_hours":3,"wake_reason":"conflict"}',
                        '{"sleep_hours":2,"wake_reason":"Meet the ferry"}'], log)
    assert result["sleep_hours"] == 2 and result["wake_reason"] == "Meet the ferry"
    log.update(status="complete", decision=result)
    d["logs"][log["id"]] = {k: log[k] for k in ("id","npc","time","session","status")}
    path = "worlds/default/model-logs/"
    server.save(d, {path + log["id"] + ".json":log})
    saved = store.Store(root).load()["default"]["logs"]
    def read(key):
        return json.loads((root / path / (key+".json")).read_text())
    plan = read(read(log["id"])["sleep_plan_log"])
    bad = read(plan["rejected_log"])
    assert plan["parent_log"] == log["id"] and bad["parent_log"] == plan["id"]
    assert saved[bad["id"]]["status"] == "failed" and saved[plan["id"]]["status"] == "complete"
    assert bad["error"] in plan["request"]["messages"][0]["content"]
    assert "conflict" in bad["response"] and "Meet the ferry" in plan["response"]


def test_repeated_invalid_plan_cannot_supply_default():
    outputs = ['{"sleep_hours":0,"wake_reason":""}'] * 2
    log = {}
    with pytest.raises(ValueError, match="duration"):
        run_sleep(outputs, log)
    assert not outputs and log["sleep_plan"]["status"] == "failed"
    assert "decision" not in log["sleep_plan"]
