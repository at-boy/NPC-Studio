from time import time

import pytest
from fastapi import HTTPException

import community
import domain
import goods
import quests
import server
import sleep
import store
from test_circadian_sleep import pair, step
from test_quests import d
from test_studio import client, root, W, wait


def job(via="system", who="rowan", where="dock"):
    return dict(title="Visit", assignee=who, steps=[dict(kind="visit", target=where)],
                reward=dict(type="ink", quantity=2, via=via))


def decision(q, action, payment="none", **extra):
    return dict(id=q["id"], action=action, expected=q["status"],
                history_length=len(q["history"]), payment=payment, **extra)


def test_reward_atomic_and_only_once(d):
    with pytest.raises(HTTPException):
        quests.assign(d, dict(job(where=""), assignees=["elin","missing"]))
    assert not d["items"] and not d.get("quests")
    with pytest.raises(HTTPException):
        quests.create(d, "trix", job())
    d["world"]["objects"][1]["unique"] = True
    for bad in [dict(type="bag"),dict(quantity=0),dict(via="place:missing"),dict(via="person:rowan")]:
        body = job()
        body["reward"].update(bad)
        with pytest.raises(HTTPException):
            quests.assign(d,body)
    q = quests.assign(d,job())
    assert not d["items"]
    d["npcs"]["rowan"]["location"]="dock"
    quests.advance(d)
    quests.advance(d)
    assert q["status"]=="completed" and q["payout"]["state"]=="delivered"
    assert len(d["items"])==2 and all(i["owner"]=="rowan" for i in d["items"].values())


@pytest.mark.parametrize("action",["complete","cancel"])
@pytest.mark.parametrize("payment",["none","original","replacement"])
def test_admin_close(d,action,payment):
    q = quests.assign(d,job())
    stale = decision(q,action,payment)
    quests.administer(d,decision(q,"reward",reward=job()["reward"]))
    with pytest.raises(HTTPException):
        quests.administer(d,stale)
    request = decision(q,action,payment,reward=dict(type="bag",quantity=1,via="system"))
    quests.administer(d,request)
    assert q["index"]==0 and q["override"]["previous"]=="active"
    assert q["status"]==("completed" if action=="complete" else "cancelled")
    with pytest.raises(HTTPException):
        quests.administer(d,request)
    assert [i["type"] for i in d["items"].values()]==dict(none=[],original=["ink"]*2,replacement=["bag"])[payment]


def test_pickup_is_personal_and_local(d,monkeypatch):
    monkeypatch.setitem(community.seen,"trix",time())
    q=quests.assign(d,job("place:dock","trix",""))
    assert not d["items"]
    quests.respond(d,"trix",q["id"],"accept")
    d["npcs"]["elin"]["location"]="dock"
    for actor in ["trix","elin"]:
        with pytest.raises(HTTPException):
            quests.claim(d,actor,q["id"])
    d["users"]["trix"]["location"]="dock"
    view=quests.visible(d,"trix")[0]
    assert view["can_claim"] and "ids" not in view["payout"]
    quests.respond(d,"trix",q["id"],"claim")
    assert len(domain.stack_ids(d,d["users"]["trix"])["ink"])==2
    with pytest.raises(HTTPException):
        quests.respond(d,"trix",q["id"],"claim")


def test_no_sleep(pair):
    w,p=pair
    sleep.begin(w,p,"sleep",hours=6)
    p["rhythm"]=dict(kind="sleepless")
    sleep.reconfigure(w,p,False)
    step(pair,120)
    assert p["condition"]["state"]=="awake" and p["condition"]["fatigue"]==0
    assert p["sleep_history"][-1]["ended_by"] and not sleep.can_sleep(w,p)
    for mode in ("rest","sleep"):
        with pytest.raises(HTTPException):
            sleep.begin(w,p,mode)


def test_admin_and_model_handoff(client,root,monkeypatch):
    admin=W+"/admin/"
    def post(path,**body):
        response=client.post(admin+path,json=body)
        response.raise_for_status()
        return response.json()
    def state():
        return client.get(admin+"state").json()
    a,b=[n["id"] for n in state()["npcs"][:2]]
    post("npcs",name="Watcher",sleepless=True)
    assert next(n for n in state()["npcs"] if n["name"]=="Watcher")["rhythm"]["kind"]=="sleepless"
    item=post("objects",name="Reward token")["id"]
    q=post("quests",title="Parcel",assignee=b,steps=[dict(kind="obtain",item=item)],
           reward=dict(type=item,quantity=2,via="person:"+a))
    closed=post("resolve",**decision(q,"complete","original"))
    assert closed["payout"]["state"]=="reserved"
    world=server.get("default")
    assert not domain.stack_ids(world,world["npcs"][a]).get(item)
    assert not any(i["type"]==item for i in goods.visible(world,world["npcs"][a]))
    turns=[]
    async def choose(n,w,*args):
        move="Stay"
        if n["id"]==a:
            hand=next(k for k in w["options"] if k.startswith("Hand reward"))
            if turns:
                move=hand
            turns.append(move)
        return dict(travel=move,speech="Here you go.",action="",leave=False)
    monkeypatch.setattr(server.engine,"decide",choose)
    sid=post("sessions",npcs=[a,b])["id"]
    for expected in ["reserved","delivered"]:
        post("sessions/"+sid+"/step")
        wait(client,sid)
        saved=store.Store(root).load()["default"]
        assert saved["quests"][q["id"]]["payout"]["state"]==expected
    assert all(saved["items"][key]["owner"]==b for key in closed["payout"]["ids"])


def test_player_reward_api(client):
    def post(path,**body):
        response=client.post(W+path,json=body)
        response.raise_for_status()
        return response.json()
    a,b=[post("/users",username=n)["id"] for n in ("Ada","Bryn")]
    coin=post("/admin/objects",name="Silver")["id"]
    post("/admin/inventory",id=a,inventory={coin:4})
    post("/admin/items",type=coin,quantity=2,holder="person:"+a)
    body=dict(username="Ada",title="Test",assignee=b,steps=[dict(kind="visit",target="")],
              reward=dict(type=coin,quantity=5))
    q=post("/quests",**body)
    assert "pledge" not in q and q["reward"]["source"]=="Ada"
    assert client.post(W+"/quests",json=body).status_code==409
    path="/quests/"+q["id"]
    assert client.post(W+path+"/handoff",json={"username":"Ada"}).status_code==409
    post(path+"/accept",username="Bryn")
    def view(name):
        return client.get(W+"/state",params=dict(username=name)).json()
    assert view("Ada")["quests"][0]["can_handoff"]
    assert client.post(W+path+"/handoff",json={"username":"Bryn"}).status_code==404
    post(path+"/handoff",username="Ada")
    assert client.post(W+path+"/handoff",json={"username":"Ada"}).status_code==409
    assert [view(n)["user"]["stock"][coin] for n in ("Ada","Bryn")]==[1,5]


@pytest.mark.parametrize("reason",["decline","abandon","cancel","replace","original"])
def test_npc_pledge_unique_letter(d,reason):
    import json
    import quest_links
    d["world"]["objects"].append(dict(id="letter",name="Letter",unique=True,writable=True))
    item=goods.create(d,dict(type="letter",holder="person:rowan",text="A secret"))
    giver=d["npcs"]["rowan"]
    option=quests.owned_rewards(d,giver)[0]
    choice=dict(writing=json.dumps(dict(steps=[dict(kind="visit",target="Dock")],
                                      reward=dict(type=option["name"],quantity=1))))
    q=quest_links.offer(d,giver,"mira",choice)
    assert q["reward"]["personal"] and not quests.owned_rewards(d,giver)
    with pytest.raises(HTTPException):
        goods.act(d,giver,dict(op="give",id=item["id"],target="elin"))
    if reason=="decline":
        quests.respond(d,"mira",q["id"],"decline")
    elif reason=="abandon":
        quests.respond(d,"mira",q["id"],"accept")
        quests.respond(d,"mira",q["id"],"abandon")
    elif reason=="replace":
        quests.administer(d,decision(q,"complete","replacement",reward=job()["reward"]))
    elif reason=="original":
        quests.administer(d,decision(q,"complete","original"))
        giver["location"]="dock"
        with pytest.raises(HTTPException):
            quests.claim(d,"rowan",q["id"])
        giver["location"]=""
        quests.claim(d,"rowan",q["id"])
    else:
        quests.administer(d,decision(q,"cancel"))
    assert not item.get("reward_for") and item["owner"]==("mira" if reason=="original" else "rowan")
    assert item["entries"][0]["text"]=="A secret"
    assert sum(i["type"]=="letter" for i in d["items"].values())==1
