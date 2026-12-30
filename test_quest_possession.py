import engine, goods, quests, server
from test_quest_trade import port
import domain


def test_carried_seal_and_unaccepted_offer(port):
    d,p,other,_=port
    s=domain.create_session(d,dict(npcs=[p["id"],other["id"]]),True)
    seal=goods.definition(dict(name="Harbour seal",unique=True))
    d["world"]["objects"].append(seal)
    item=goods.create(d,dict(type=seal["id"],holder="place:"))
    key=item["id"]
    q=quests.create(d,"admin",dict(title="Bring the seal",assignee=p["id"],
        steps=[dict(kind="obtain",item=key),dict(kind="deliver",item=key,target=other["id"])]))
    def prompt():
        n,w,people,items,session,_=server.inputs(d,s,p["id"])
        c=engine._projection(n,w,people,items,session)[0]
        return c["self"],c["world"]["scene"],c["self"]["physical"]["quest_journal"][0]
    me,scene,entry=prompt()
    assert any(o["name"]=="Harbour seal" for o in scene["nearby_objects"])
    assert entry["requirements"][0]["visible_carried"] == 0
    goods.act(d,p,dict(op="take",id=key))
    me,scene,entry=prompt()
    assert any(o["name"]=="Harbour seal" and o["copy"]==key[:6] for o in me["inventory_named"])
    assert not any(o["name"]=="Harbour seal" for o in scene["nearby_objects"])
    assert entry["requirements"][0]["met_now"] and "next" not in entry
    assert q["status"]=="offered" and q["index"]==0
    quests.respond(d,p["id"],q["id"],"accept")
    assert prompt()[2]["next"]["kind"]=="deliver"
    goods.act(d,p,dict(op="place",id=key))
    quests.advance(d)
    assert not any(o["name"]=="Harbour seal" for o in prompt()[0]["inventory_named"])
    assert prompt()[2]["next"]["kind"]=="obtain"


def test_closed_contents_not_disclosed(port):
    d,p,other,_=port
    s=domain.create_session(d,dict(npcs=[p["id"],other["id"]]),True)
    bag=goods.definition(dict(name="Bag",container=True))
    note=goods.definition(dict(name="Note"))
    d["world"]["objects"] += [bag,note]
    case=goods.create(d,dict(type=bag["id"],holder="person:"+p["id"]))
    copy=goods.create(d,dict(type=note["id"],holder="item:"+case["id"],title="Hidden note"))
    quests.create(d,"admin",dict(title="Find the note",assignee=p["id"],
        steps=[dict(kind="obtain",item=copy["id"])]))
    n=server.inputs(d,s,p["id"])[0]
    step=n["physical"]["quest_journal"][0]["requirements"][0]
    assert "Hidden note" not in str(step) and "met_now" not in step
    def carried():
        n,w,people,items,session,_=server.inputs(d,s,p["id"])
        return engine._projection(n,w,people,items,session)[0]["self"]["inventory_named"]
    assert not any(o["name"]=="Hidden note" for o in carried())
    case["open"]=True
    assert any(o["name"]=="Hidden note" and o.get("inside")=="Bag" for o in carried())
