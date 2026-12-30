"""Projected spatial and quest evidence stays bounded and never changes the menu."""
from copy import deepcopy
import json

import awareness


def case():
    w = dict(name="Coast", locations=[
        dict(id="c", name="City"), dict(id="b", name="Forge", parent="c"),
        dict(id="f", name="Ferry", parent="c", vehicle="ship"),
        dict(id="r", name="Cabin", parent="f"),
        dict(id="secret", name="Unlisted vault", parent="b"),
    ], scene=dict(location=dict(name="Forge")), options={
        "Move to City": ("move", "c"), "Stay": ("stay", ""),
        "Place one Bronze ingot from inventory": ("item", dict(op="deposit",id="ingot")),
        "Take Winter score": ("item", dict(op="take",id="score")),
        "Read Tool chit": ("item", dict(op="read",id="chit")),
        "Abandon quest · Supply": ("quest", ("q","abandon"))
    })
    journal = [dict(title="Supply", role="assignee", status="active", progress=[1,2],
                    next=dict(kind="deliver", item="Bronze ingot", target="Forge")),
               dict(title="Fetch", role="assignee", status="active", progress=[0,2],
                    next=dict(kind="obtain", item="Winter score")),
               dict(title="Inspect", role="assignee", status="completed"),
               dict(title="Offered", role="assignee", status="offered"),
               dict(title="Someone else", role="issuer", status="active")]
    p = dict(id="a", location="b", physical=dict(quest_journal=journal))
    t = [dict(npc="a", operation="move", location="b" if i%2 else "c",
              destination="c" if i%2 else "b", at=f"2026-01-01T0{i}:00:00+00:00") for i in range(5)]
    t.append(dict(npc="z", operation="move", location="secret",destination="b"))
    for i,row in enumerate(t):
        row["log"]=str(i)
    d = dict(timeline=t, logs={r["log"]:dict(time=r.get("at")) for r in t}, quests={"q":dict(title="Supply",assignee="a",status="active",index=1,
                        history=[dict(time="2026-01-01T01:00:00+00:00")])})
    return d,p,w


def add(d,p,w):
    raw=deepcopy((d,p,w))
    awareness.add(d,p,w,["a"],dict(ambient=True))
    result=p["physical"].pop("awareness")
    assert raw==(d,p,w)
    return result


def test_reversal_and_current_quest_choices():
    d,p,w=case()
    result=add(d,p,w)
    assert result["here"]=="Forge" and result["inside"]==["City"]
    assert result["arrived_from"]=="City" and result["outward"]==["Move to City"]
    assert result["reversals"]==4
    assert result["resolved"]==["Inspect"]
    steps=result["unfinished"]
    assert len(steps)==2 and steps[0]["turns_since_journal_update"]==3
    assert steps[0]["related_choices"]==["Place one Bronze ingot from inventory"]
    assert steps[1]["related_choices"]==["Take Winter score"]
    assert "Unlisted vault" not in str(result)
    p["location"]="c"
    w["options"].pop("Take Winter score")
    assert all(not x.get("related_choices") for x in add(d,p,w)["unfinished"])


def test_no_cross_audience_history_or_in_transit_parent():
    d,p,w=case()
    p.update(private=True,location="r")
    p["physical"].clear()
    w.update(options={"Move to Ferry":("move","f")},scene=dict(journeys=[dict(vehicle="Ferry")]))
    result=add(d,p,w)
    assert result["inside"]==["Ferry"] and result["here"]=="Cabin"
    assert "City" not in str(result) and "reversals" not in result and "Supply" not in str(result)


def test_bound_and_failure():
    d,p,w=case()
    d["timeline"].append(dict(npc="a", operation="move",location="b",destination="secret",failed=True))
    p["physical"]["quest_journal"]*=30
    for q in p["physical"]["quest_journal"]:
        q["title"]="A"*160
    for n in range(100):
        w["options"]["Move to "+str(n)*120]=("move","c")
    result=add(d,p,w)
    assert "Unlisted vault" not in str(result)
    assert len(json.dumps(result,ensure_ascii=False))<1300


def test_replay_never_imports_remote_secrets():
    d,p,w=case()
    ctx=dict(self=p,world=dict(name=w["name"],scene=w["scene"]),available_choices=list(w["options"]))
    awareness.replay(ctx,w["locations"],d["timeline"])
    a=ctx["self"]["physical"]["awareness"]
    assert a["reversals"]==4 and "Unlisted vault" not in str(a)
    assert a["unfinished"][0]["related_choices"]==["Place one Bronze ingot from inventory"]


def test_world_time_does_not_inflate_progress_counts():
    d,p,w=case()
    for e in d["timeline"]:
        e["at"]="2030-01-01T00:00:00+00:00"
    assert add(d,p,w)["unfinished"][0]["turns_since_journal_update"]==3
    d.clear()
    assert "turns_since_journal_update" not in add(d,p,w)["unfinished"][0]


def test_document_and_knowledge_match_only_visible_choices():
    d,p,w=case()
    first,second=p["physical"]["quest_journal"][:2]
    first["next"]=dict(kind="read",item="Tool chit")
    second["next"]=dict(kind="learn",topic="Gate")
    w["options"]["Ask Bea about Gate"]=("lore",{"fact":"SECRET"})
    w["options"]["Ask Bea about Gates"]=("lore",{"fact":"SECRET"})
    result=add(d,p,w)
    assert result["unfinished"][0]["related_choices"]==["Read Tool chit"]
    assert result["unfinished"][1]["related_choices"]==["Ask Bea about Gate"]
    assert "SECRET" not in str(result)


def test_replay_docked_ship_uses_recorded_port_not_later_location():
    places = [dict(id="ship",name="Ferry",vehicle="ship",parent="new"),
              dict(id="old",name="Quay"),dict(id="new",name="Town")]
    ctx = dict(self={},world=dict(scene=dict(location=dict(name="Ferry"))),
               available_choices=["Move to Quay"])
    awareness.replay(ctx,places)
    facts = ctx["self"]["physical"]["awareness"]
    assert facts["inside"] == ["Quay"] and facts["outward"] == ["Move to Quay"]
    assert places[0]["parent"] == "new"
