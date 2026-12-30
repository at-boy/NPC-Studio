from copy import deepcopy
from time import time
import pytest
from fastapi import HTTPException
import community, commissions, life, lore, quests, roads, server, store
from test_quests import d
from test_studio import client,root,W,wait


def setup(d, **options):
    w=d["world"]
    roads.init(w)
    w["experiment"]={"hours":0}
    d.setdefault("quests",{})
    for p in d["npcs"].values():
        p["status"]="released"
    b=dict(title="A task",giver="elin",eligible=["mira","rowan"],steps=[dict(kind="visit",target="dock")],
           reward=dict(type="ink",quantity=1,via="system"))
    return commissions.create(d,dict(b,**options))


def test_first_acceptance_closes_other_offers(d):
    c=setup(d,required=True)
    quests.advance(d)
    assert not d["quests"]
    a,b=[commissions.offer(d,"elin",c["id"],k) for k in ("mira","rowan")]
    quests.respond(d,"mira",a["id"],"accept")
    assert b["status"]=="cancelled" and not d["items"]
    with pytest.raises(HTTPException):
        quests.respond(d,"rowan",b["id"],"accept")
    d["npcs"]["mira"]["location"]="dock"
    quests.advance(d)
    quests.advance(d)
    assert len(d["items"])==1 and commissions.status(d,c)=="completed"


def test_recruit_full_team_and_combine_evidence(d):
    c=setup(d,policy="cooperative",limit=2,steps=[dict(kind="visit",target="dock"),
                                                   dict(kind="visit",target="")])
    parent=quests.assign(d,dict(title="Find two",assignee="elin",steps=[dict(kind="recruit",commission=c["id"])]))
    a,b=[commissions.offer(d,"elin",c["id"],k) for k in ("mira","rowan")]
    quests.respond(d,"mira",a["id"],"accept")
    quests.advance(d)
    assert parent["status"]=="active"
    quests.respond(d,"rowan",b["id"],"accept")
    quests.advance(d)
    assert parent["status"]=="completed" and not d["items"]
    d["npcs"]["mira"]["location"]="dock"
    quests.advance(d)
    assert a["status"]==b["status"]=="completed" and len(d["items"])==2
    assert {i["owner"] for i in d["items"].values()}=={"mira","rowan"}


def test_delayed_first_assignment_and_window(d):
    c=setup(d,giver="admin",policy="individual",eligible=["mira"],starts=2)
    future=setup(d,requires=[c["id"]],expires=4)
    d.pop("quests")
    quests.advance(d)
    assert not d["quests"]
    d["world"]["experiment"]["hours"]=2
    quests.advance(d)
    assert len(d["quests"])==1 and commissions.status(d,future)=="blocked"
    d["npcs"]["mira"]["location"]="dock"
    quests.advance(d)
    offer=commissions.offer(d,"elin",future["id"],"rowan")
    d["world"]["experiment"]["hours"]=4
    quests.advance(d)
    assert offer["status"]=="cancelled"


def test_qualified_giver_and_privacy(d):
    d["world"]["facts"]=[dict(id="f",topic="Names",text="Cleo is the witness",sources=["rowan"])]
    c=setup(d,qualification="f")
    with pytest.raises(HTTPException):
        commissions.offer(d,"elin",c["id"],"mira")
    q=commissions.offer(d,"elin",c["id"],"rowan")
    assert q["status"]=="offered"
    q=quests.assign(d,dict(assignee="mira",title="Secret request",steps=[dict(kind="visit",target="dock")]))
    p=dict(d["npcs"]["mira"],private=True,physical={})
    w=dict(options={})
    commissions.add_choices(d,p,w,["mira","elin"],dict(public=False))
    assert "Secret request" not in repr(w)


def test_same_traveler_must_visit_both_cities(d):
    d["world"]["locations"]=[dict(id=k,name=k) for k in ["glass","reed"]]
    c=setup(d,cross_city=True,steps=[dict(kind="visit",target=k) for k in ["glass","reed"]])
    a=commissions.offer(d,"elin",c["id"],"mira")
    quests.respond(d,"mira",a["id"],"accept")
    d["npcs"]["mira"]["location"]="glass"
    d["npcs"]["rowan"]["location"]="reed"
    quests.advance(d)
    assert a["index"]==1 and not commissions.can_delegate(d,a)
    d["npcs"]["mira"]["location"]="reed"
    quests.advance(d)
    assert a["status"]=="completed"


def test_player_subtask_cannot_multiply_payouts(d,monkeypatch):
    setup(d)
    monkeypatch.setitem(community.seen,"trix",time())
    q=quests.assign(d,dict(assignee="trix",title="Dock",steps=[dict(kind="visit",target="dock")],
                           reward=dict(type="ink",quantity=1,via="system")))
    quests.respond(d,"trix",q["id"],"accept")
    sub=commissions.delegate(d,"trix",q["id"],0,"mira")
    assert sub["status"]=="offered" and not sub.get("reward")
    with pytest.raises(HTTPException):
        commissions.delegate(d,"trix",q["id"],0,"rowan")
    quests.respond(d,"mira",sub["id"],"accept")
    assert not commissions.can_delegate(d,sub)
    d["npcs"]["mira"]["location"]="dock"
    quests.advance(d)
    assert q["status"]==sub["status"]=="completed"
    assert [i["owner"] for i in d["items"].values()]==["trix"]


def test_private_offer_then_explicit_share(client,root,monkeypatch):
    admin=W+"/admin/"
    def post(path,**b):
        r=client.post(admin+path,json=b)
        r.raise_for_status()
        return r.json()
    d=server.worlds["default"]
    a,b=[p["id"] for p in list(d["npcs"].values())[:2]]
    d["world"]["facts"]=[dict(id="f",topic="Bronze",text="The sample is magnetic.",sources=[a])]
    task=post("commissions",title="Learn about bronze",giver=a,eligible=[b],
              steps=[dict(kind="learn",fact="f")])
    assert task["id"]
    public=client.get(W+"/state").text
    assert "magnetic" not in public and "Learn about bronze" not in public
    seq=["commission","quest","lore"]
    async def decide(n,w,*args):
        action="Stay"
        target,expected=[(a,"commission"),(b,"quest"),(a,"lore")][3-len(seq)]
        if n["id"]==target:
            action=next(label for label,(op,body) in w["options"].items() if op==expected
                        and (expected!="lore" or body["kind"]=="share")
                        and (expected!="quest" or body[1]=="accept"))
        return dict(travel=action,speech="",action="",leave=False)
    monkeypatch.setattr(server.engine,"decide",decide)
    sid=post("sessions",npcs=[a,b])["id"]
    for status in ("offered","active","completed"):
        post("sessions/"+sid+"/step")
        wait(client,sid)
        seq.pop(0)
        saved=store.Store(root).load()["default"]
        assert next(iter(saved["quests"].values()))["status"]==status
    assert lore.known(saved,b)[0]["origins"]==1
    assert client.get(admin+"state").json()["phase18"]["events"][-1]["kind"]=="share"
