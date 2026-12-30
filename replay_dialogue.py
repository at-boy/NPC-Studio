"""Read-only replay of answerable questions in the first 16 Bellwater 20 conversations."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import httpx
import engine


def cases(source):
    base = source / "worlds/default"
    timeline = json.loads((base/"timeline.json").read_text())
    groups = {}
    for e in timeline:
        if e.get("operation"):
            groups.setdefault(e["session"], []).append(e)
    chats = [v for v in groups.values() if v[0]["operation"]=="private"][:16]
    for rows in chats:
        for a,b in zip(rows,rows[1:]):
            if not a["summary"].startswith("Ask "):
                continue
            topic = a["summary"].split(" about ",1)[1]
            record = json.loads((base/"model-logs"/(b["log"]+".json")).read_text())
            req = record["request"]
            ctx = json.loads(req["messages"][-1]["content"])
            expected = [s for s in ctx["available_choices"] if s.startswith("Share "+topic+" with ")]
            if len(expected)==1:
                yield b,req,expected[0]


def build(case,variant):
    event,original,expected = case
    request=deepcopy(original)
    request.update(stream=False,temperature=0,seed=21)
    messages=request["messages"]
    ctx=json.loads(messages[-1]["content"])
    spec=request["response_format"]["json_schema"]
    props=spec["schema"]["properties"]
    assert props["choice"]["enum"]==ctx["available_choices"]
    if variant=="reverse":
        ctx["available_choices"].reverse()
        props["choice"]["enum"].reverse()
    elif variant=="dialogue":
        shares=[x for x in ctx["available_choices"] if x.startswith("Share ")]
        spec["schema"],messages[0]["content"]=engine.reply_prompt(ctx,spec["schema"],messages[0]["content"],shares)
        assert sorted(ctx["available_choices"]+shares)==sorted(json.loads(original["messages"][-1]["content"])["available_choices"])
    if variant!="baseline":
        messages[-1]["content"]=engine._json(ctx)
    return request


def run(case,variant,dest,endpoint):
    event,_,expected=case
    req=build(case,variant)
    row=dict(id=event["log"],variant=variant,expected=expected,request=req)
    try:
        r=httpx.post(endpoint+"/v1/chat/completions",json=req,timeout=240,trust_env=False)
        row["response"]=r.json()
        r.raise_for_status()
        raw=row["response"]["choices"][0]["message"]["content"]
        decision=engine._decision(raw,req["response_format"]["json_schema"]["schema"],
                                 json.loads(req["messages"][-1]["content"])["pending"])
        row.update(choice=decision["travel"],share=decision.get("share",""),speech=decision["speech"],
                   match=expected in (decision["travel"],decision.get("share")),leave=decision["leave"])
    except Exception as exc:
        row["error"]=str(exc)[:240]
    with (dest/(event["log"]+".json")).open("x") as f:
        json.dump(row,f,ensure_ascii=False)
    print(variant,row.get("choice",row.get("error")),row.get("share",""),flush=True)
    return row


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("dest",type=Path)
    parser.add_argument("variants",nargs="+",choices=["baseline","reverse","dialogue"])
    parser.add_argument("--endpoint",default="http://127.0.0.1:18080")
    args=parser.parse_args()
    batch=list(cases(args.source))
    if len(batch)!=21:
        raise ValueError("Expected 21 answerable questions")
    for mode in args.variants:
        dest=args.dest/mode
        dest.mkdir(mode=0o700)
        with ThreadPoolExecutor(max_workers=2) as pool:
            rows=list(pool.map(lambda c:run(c,mode,dest,args.endpoint),batch))
        print(mode,"matched",sum(bool(r.get("match")) for r in rows),"errors",sum("error" in r for r in rows))
