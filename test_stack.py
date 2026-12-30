from copy import deepcopy
import pytest
from fastapi import HTTPException
import domain, goods, quests, quest_links
from test_quest_trade import port
from test_studio import client, root, W


def test_ten_carried_and_deposit(client,root):
    u=dict(username="Trix")
    who=client.post(W+"/users",json=u).json()["id"]
    def state():
        return client.get(W+"/state",params=u).json()["user"]
    k=client.get(W+"/admin/state").json()["objects"][0]["id"]
    ids=client.post(W+"/admin/items",json=dict(type=k,holder="person:"+who,quantity=10)).json()["ids"]
    assert state()["stock"]=={k:10} and state()["stack_ids"][k]==ids
    def drop(n):
        return client.post(W+"/interact",json=dict(u,op="deposit",id=k,quantity=n))
    assert drop(11).status_code==409 and state()["stock"]=={k:10}
    assert drop(2).json()["ids"]==ids[:2]
    assert state()["stock"]=={k:8}


def test_mixed_trade_and_delivery(port):
    d,r,m,k=port
    s=domain.create_session(d,dict(npcs=[r["id"],m["id"]]),True)
    ids=goods.place_many(d,dict(type=k,holder="person:"+r["id"],quantity=10))["ids"]
    q=quests.assign(d,dict(title="Bring three",assignee=r["id"],steps=[
        dict(kind="obtain",item=k,quantity=3),dict(kind="deliver",item=k,quantity=3,target=m["id"])]))
    offer=domain.trade(d,s,r["id"],dict(operation="offer",target=m["id"],give={k:3}))["offer"]
    assert domain.stock(d,r)[k]==11 and q["index"]==1
    d["transactions"]["t"]=domain.trade(d,s,m["id"],dict(operation="accept",offer_id=offer["id"]))
    quest_links.commit_transfer(d,"t")
    assert q["status"]=="completed"
    assert domain.stock(d,r)[k]==8 and domain.stock(d,m)[k]==3
    assert domain.stack_ids(d,m)[k]==ids[:2]
    assert all(d["items"][key]["owner"]==m["id"] for key in ids[:2])


def test_exclude_special_and_recheck(port):
    d,r,m,k=port
    s=domain.create_session(d,dict(npcs=[r["id"],m["id"]]),True)
    x=goods.create(d,dict(type=k,holder="person:"+r["id"]))
    offer=domain.trade(d,s,m["id"],dict(operation="offer",target=r["id"],want={k:2}))["offer"]
    x["title"]="Keepsake"
    before=deepcopy(d)
    with pytest.raises(HTTPException):
        domain.trade(d,s,r["id"],dict(operation="accept",offer_id=offer["id"]))
    assert before==d


def test_prompt_counts_once(port):
    import server,engine
    d,r,m,k=port
    goods.place_many(d,dict(type=k,holder="person:"+r["id"],quantity=10))
    s=domain.create_session(d,dict(npcs=[r["id"],m["id"]]),True)
    p,w,people,items,session,_=server.inputs(d,s,r["id"])
    me=engine._projection(p,w,people,items,session)[0]["self"]
    assert [i["quantity"] for i in me["inventory_named"] if i["name"]=="Bottle of Ink"]==[11]
    assert me["inventory"][k]==11 and r["inventory"][k]==1
