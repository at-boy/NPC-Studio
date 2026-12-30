"""Paired, read-only Bellwater prompt comparison. Does not import the simulator server."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import time
import httpx
import engine


def cases(source):
    base = source / "worlds/default"
    timeline = json.loads((base / "timeline.json").read_text())
    places = json.loads((base / "locations.json").read_text())
    seen = set()
    for i, e in enumerate(timeline):
        if e["at"][:16] not in ("2026-12-31T10:00", "2026-12-31T10:30") or not e.get("operation"):
            continue
        actor = e["npc"]
        key = (actor, e["at"][:16])
        if key in seen:
            continue
        seen.add(key)
        record = json.loads((base / "model-logs" / (e["log"]+".json")).read_text())
        assert record["status"] == "complete" and record["workload"] == "autonomous"
        actions = [event for event in timeline[:i] if event.get("npc")==actor]
        yield e, record["request"], actions, places


def build(case, variant, seed):
    e, original, actions, places = case
    request = deepcopy(original)
    request.update(stream=False, seed=seed, temperature=0)
    context = json.loads(request["messages"][-1]["content"])
    schema = request["response_format"]["json_schema"]
    if variant != "baseline":
        import awareness, life
        if variant == "full":
            awareness.replay(context, places, actions)
            life.replay_investigation(context)
        messages = request["messages"]
        context, schema["schema"], messages[0]["content"] = engine.upgrade_prompt(
            context, schema["schema"], messages[0]["content"])
        messages[-1]["content"] = engine._json(context)
    assert context["available_choices"] == json.loads(original["messages"][-1]["content"])["available_choices"]
    return request


def run(case, endpoint, variant, dest, seed):
    e = case[0]
    request = build(case, variant, seed)
    context = json.loads(request["messages"][-1]["content"])
    schema = request["response_format"]["json_schema"]["schema"]
    row = dict(id=e["log"], actor=context["self"]["name"], at=e["at"], original=e["summary"],
               variant=variant, endpoint=endpoint, request=request)
    started = time.monotonic()
    try:
        response = httpx.post(endpoint+"/v1/chat/completions", json=request, timeout=180, trust_env=False)
        response.raise_for_status()
        row["response"] = response.json()
        raw = row["response"]["choices"][0]["message"]["content"]
        decision = engine._decision(raw, schema, context["pending"])
        row["choice"] = decision["travel"]
    except Exception as exc:
        row["error"] = str(exc)[:300]
    row["elapsed"] = round(time.monotonic()-started, 2)
    with (dest / (e["log"]+".json")).open("x") as f:
        json.dump(row, f, ensure_ascii=False)
    print(row["actor"], row["at"][11:16], row.get("choice",row.get("error")), flush=True)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("variant",choices=["baseline","neutral","full"])
    parser.add_argument("--port",type=int,default=18082)
    args = parser.parse_args()
    batch = list(cases(args.source))
    if len(batch)!=20:
        raise ValueError("Expected 20 matched recorded situations")
    args.output.mkdir(mode=0o700)
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(lambda c:run(c, "http://127.0.0.1:"+str(args.port),args.variant,args.output,20),batch))
    print("valid",sum("choice" in r for r in rows),"moves",sum(r.get("choice","").startswith("Move to ") for r in rows))
