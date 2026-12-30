"""Role boundaries and Bellwater cast overlay on disposable in-memory worlds."""
from copy import deepcopy

import pytest
from fastapi import HTTPException

import bellwater
import bellwater_archive
import commissions
import goods
import lore
import prepare_dialogue
import prepare_shifts
import quest_links
import quests
from test_bellwater import base
from test_commissions import setup
from test_quests import d


def test_supporting_role_can_issue_but_never_receive(d):
    p=d["npcs"]["elin"]
    p.update(support_only=True)
    c=setup(d,eligible=[])
    q=commissions.offer(d,"elin",c["id"],"rowan")
    assert q["issuer"]=="elin"
    ordinary=dict(title="Supplies",steps=[dict(kind="visit",target="dock")],assignee="elin")
    before=deepcopy(d["quests"])
    for giver in ("admin","mira","trix","elin"):
        with pytest.raises(HTTPException):
            quests.create(d,giver,ordinary)
    with pytest.raises(HTTPException):
        quests.assign(d,dict(ordinary,assignees=["mira","elin"]))
    with pytest.raises(HTTPException):
        setup(d,giver="admin",eligible=["elin"],policy="individual")
    assert d["quests"]==before
    # A supporting resident is still a valid player objective and reward holder.
    quests.create(d,"trix",dict(ordinary,assignee="trix",steps=[dict(kind="meet",target="elin")]))
    opts=quest_links.options(d)
    assert next(x for x in opts["people"] if x["id"]=="elin")["support_only"]
    assert any(x["id"]=="elin" for x in opts["keepers"])


def test_supporting_role_excluded_from_open_commissions_discoveries_and_help(d):
    d["npcs"]["mira"]["support_only"]=True
    c=setup(d,eligible=[],giver="discovery")
    d["world"]["discoveries"]=[dict(kind="read",item="book",commissions=[c["id"]])]
    assert not commissions.discover(d,"mira",c["id"],"book","read")
    c=setup(d,giver="rowan",eligible=[])
    assert not commissions.can_offer(d,c,"mira")
    q=quests.assign(d,dict(title="Dock",steps=[dict(kind="visit",target="dock")],assignee="rowan"))
    assert commissions.can_delegate(d,q)
    with pytest.raises(HTTPException):
        commissions.delegate(d,"rowan",q["id"],0,"mira")
    p=dict(d["npcs"]["rowan"],physical={})
    world=dict(options={})
    quest_links.add_choices(d,p,world,["mira","rowan"],dict(active=["mira","rowan"],players=[]))
    assert not {"delegate","commission","quest_offer"}.intersection(op for op,_ in world["options"].values())


def test_supporting_cast_preserves_assignments_routes_and_witnesses(base):
    w=base["world"]
    for obj in ["Wool bed","Bronze ingot","Reed paper","Clock oil"]:
        w["objects"].append(goods.definition(dict(name=obj)))
    bellwater.enrich(base)
    bellwater_archive.extend(base)
    for resident in base["npcs"].values():
        resident.update(location="glass",description="Colleague")
    prepare_shifts.staff(base)
    before=deepcopy(base)
    prepare_dialogue.populate(base)
    assert "conversation_limit" not in w
    assert base["quests"]==before["quests"]
    for key in ("routes","experiment","discoveries","objects"):
        assert w[key]==before["world"][key]
    support={k for k,p in base["npcs"].items() if p.get("support_only")}
    assert len(support)==5 and len(base["npcs"])==15
    for old,new in zip(before["world"]["facts"],w["facts"],strict=True):
        assert set(old["sources"])<=set(new["sources"])
    changed=set()
    for old,new in zip(before["world"]["commissions"],w["commissions"],strict=True):
        assert dict(new,giver=old["giver"])==old
        if new["giver"]==old["giver"]:
            continue
        key=new["giver"]
        changed.add(key)
        p=base["npcs"][key]
        assert p["status"]=="released" and p["workplaces"] and p["home"] and p["inventory"]
        assert any(i["holder"]=="place:"+p["home"] for i in base["items"].values())
        assert new["steps"][1]["fact"] in {f["id"] for f in lore.known(base,key)}
    assert changed==support
    with pytest.raises(ValueError):
        prepare_dialogue.populate(base)
