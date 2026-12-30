import json
import store, server, quests, quest_links
from test_studio import client, root, W, wait


def test_rowan_rehearsal(client, monkeypatch, root):
    c=client
    admin=W+"/admin/"
    def state():
        return c.get(admin+"state").json()
    rowan,mira=state()["npcs"][:2]
    r,m=rowan["id"],mira["id"]
    ink=c.post(admin+"objects",json={"name":"Bottle of Ink"}).json()["id"]
    c.post(admin+"inventory",json={"id":r,"inventory":{ink:1}}).raise_for_status()
    q=c.post(admin+"quests",json=dict(title="Return the ink",assignee=r,steps=[
        dict(kind="obtain",item=ink),dict(kind="meet",target=m),
        dict(kind="deliver",item=ink,target=m)])).json()
    assert q["status"]=="active" and q["index"]==2
    seen=[]
    async def choose(n,w,*args):
        seen.append((n["name"],n["physical"].get("quest_journal")))
        options=w["options"]
        choice="Stay"
        if n["id"]==r:
            choice=next((k for k in options if k.startswith("Accept quest")),"Stay")
            if sum(who==rowan["name"] for who,_ in seen)==3:
                choice=next(k for k in options if k.startswith("Give 1 Bottle of Ink"))
        return dict(travel=choice,speech="I gave you the ink.",action="",leave=False)
    monkeypatch.setattr(server.engine,"decide",choose)
    sid=c.post(admin+"sessions",json=dict(npcs=[r,m])).json()["id"]
    for expected in [2,2,3]:
        c.post(admin+"sessions/"+sid+"/step",json={}).raise_for_status()
        wait(c,sid)
        assert state()["quests"][0]["index"]==expected
    assert state()["quests"][0]["status"]=="completed"
    assert all(not journal for who,journal in seen if who==mira["name"])
    assert store.Store(root).load()["default"]["quests"][q["id"]]["status"]=="completed"


def test_player_offer_exact_speech(client):
    c=client
    def user(name):
        return c.post(W+"/users",json=dict(username=name)).json()["id"]
    a,b=user("Arlo"),user("Bess")
    body=dict(username="Arlo",assignee=b,title="Bring word",steps=[
        dict(kind="message",target=a,message="The ferry sailed.")])
    q=c.post(W+"/quests",json=body).json()
    path=W+"/quests/"+q["id"]+"/accept"
    assert c.post(path,json={"username":"Arlo"}).status_code==404
    c.post(path,json={"username":"Bess"}).raise_for_status()
    assert not c.get(W+"/state").json()["quests"]
    def status():
        return c.get(W+"/state",params={"username":"Arlo"}).json()["quests"][0]["status"]
    s=c.post(W+"/sessions",json=dict(username="Bess",players=[a],npcs=[])).json()
    for speech,expected in [("Done","active"),("The ferry sailed.","completed")]:
        c.post(W+"/sessions/"+s["id"]+"/messages",json=dict(username="Bess",speech=speech)).raise_for_status()
        assert status()==expected


def test_unique_and_alerts(client):
    c=client
    admin=W+"/admin/"
    def state():
        return c.get(admin+"state").json()
    item=dict(name="Sapphire",unique=True,placement={"holder":"place:missing"})
    assert c.post(admin+"objects",json=item).status_code==422
    assert all(o["name"]!="Sapphire" for o in state()["objects"])
    item["placement"]["holder"]="place:"
    k=c.post(admin+"objects",json=item).json()["id"]
    assert sum(i["type"]==k for i in state()["items"])==1
    assert c.post(admin+"items",json=dict(type=k,holder="place:")).status_code==409
    assert c.post(admin+"objects",json=dict(id=k,unique=False)).status_code==409
    c.post(admin+"quests",json=dict(title="Seek",assignee=state()["npcs"][0]["id"],
        steps=[dict(kind="visit",target="Gone"),dict(kind="obtain",item="Ghost")])).raise_for_status()
    assert len(state()["quests"][0]["alerts"])==2


def test_one_copy_cannot_count_twice():
    import goods
    import pytest
    from fastapi import HTTPException
    d=store.founding()
    p=next(iter(d["npcs"].values()))
    p["location"]=""
    seal=goods.definition(dict(name="Seal",unique=True))
    quest_links.add_object(d,seal,dict(placement=dict(holder="place:")))
    s=dict(kind="deliver",target="place:",item=seal["id"],quantity=2)
    with pytest.raises(HTTPException):
        quests.create(d,"admin",dict(title="Return both",assignee=p["id"],steps=[s]))
    note=goods.definition(dict(name="Note"))
    d["world"]["objects"].append(note)
    i=goods.create(d,dict(holder="place:",type=note["id"]))
    q=quests.create(d,"admin",dict(title="Return both",assignee=p["id"],steps=[dict(s,item=note["id"])]))
    quests.respond(d,p["id"],q["id"],"accept")
    for event_id in ["first","second"]:
        quests.advance(d,dict(kind="transfer",actor=p["id"],target="place:",item=i["id"],id=event_id))
    assert q["status"]=="active" and q["steps"][0]["delivered"]==1


def test_speech_checks_listeners_before_movement():
    d=store.founding()
    a,b,c=d["npcs"].values()
    for p in (a,b,c):
        p["location"]=""
    c["location"]="dock"
    s=dict(public=True,location="",messages=[])
    for target in [b,c]:
        q=quests.create(d,"admin",dict(title="Word",assignee=a["id"],
             steps=[dict(kind="message",target=target["id"],message="News")]))
        quests.respond(d,a["id"],q["id"],"accept")
    listeners=quest_links.audience(d,s)
    a["location"]="dock"
    s["messages"].append(dict(id="s",sender=a["id"],speech="News",heard=[b["id"],c["id"]]))
    quest_links.heard(d,s,0,listeners)
    assert [q["status"] for q in d["quests"].values()]==["completed","active"]
