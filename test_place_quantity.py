import store
import pytest
from test_studio import client,root,W


def test_admin_place_many_and_unique(client,root):
    state=lambda:client.get(W+"/admin/state").json()
    coin=state()["objects"][0]["id"]
    def place(**changes):
        return client.post(W+"/admin/items",json=dict(dict(holder="place:",type=coin,quantity=3),**changes))
    for value in (0,-1,True,"2",2.5,1001):
        assert place(quantity=value).status_code==422
    assert not place(holder="place:gone").is_success
    assert state()["items"]==[]
    out=place()
    assert out.is_success and len(set(out.json()["ids"]))==3
    assert len(store.Store(root).load()["default"]["items"])==3
    k=client.post(W+"/admin/objects",json=dict(name="Seal",unique=True,placement={"holder":"place:"})).json()["id"]
    assert not place(type=k,quantity=2).is_success
    assert len(state()["items"])==4


def test_deposit_in_one_transaction(client,root):
    c=client
    a=W+"/admin/"
    k=c.get(a+"state").json()["objects"][0]["id"]
    u={"username":"Trix"}
    key=c.post(W+"/users",json=u).json()["id"]
    c.post(a+"inventory",json=dict(id=key,inventory={k:4})).raise_for_status()
    q=c.post(a+"quests",json=dict(assignee=key,title="Leave coins",steps=[
        dict(kind="obtain",item=k,quantity=3),dict(kind="deliver",item=k,target="place:",quantity=3)])).json()
    c.post(W+"/quests/"+q["id"]+"/accept",json=u).raise_for_status()
    def deposit(n):
        return c.post(W+"/interact",json=dict(u,op="deposit",id=k,quantity=n))
    for invalid in [True,0,1.5,5]:
        assert not deposit(invalid).is_success
    assert not c.get(a+"state").json()["items"]
    r=deposit(3)
    assert r.is_success and len(r.json()["ids"])==3
    d=store.Store(root).load()["default"]
    assert d["users"][key]["inventory"][k]==1
    assert all(i["owner"]==key and i["holder"]=="place:" for i in d["items"].values())
    assert len(d["items"])==3 and len(d["transactions"])==1
    assert d["quests"][q["id"]]["status"]=="completed"


def test_trial_placement_inside_container(client,root,monkeypatch):
    import server
    path=W+"/admin/items"
    box=client.post(W+"/admin/objects",json=dict(name="Box",container=True)).json()["id"]
    d=server.worlds["default"]
    d["world"]["locations"].append(dict(id="dock",name="Dock"))
    coin=d["world"]["objects"][0]["id"]
    body=dict(type=box,holder="place:dock")
    monkeypatch.setattr(server,"LAB",True)
    monkeypatch.setattr(server,"PLAY",False)
    assert client.post(path,json=body).status_code==403
    monkeypatch.setattr(server,"PLAY",True)
    d["world"]["experiment"]=dict(status="running",hours=31,duration=72)
    holder=client.post(path,json=body).json()["id"]
    out=client.post(path,json=dict(type=coin,quantity=2,holder="item:"+holder)).json()
    record=store.Store(root).load()["default"]["timeline"][-1]
    assert record["location"]=="dock" and record["item_ids"]==out["ids"]
