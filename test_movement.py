import movement
import roads
import store
import goods
from test_roads import data, clock, update, trip
from test_studio import client, root, W


def test_catchup_passengers_nested_objects_and_commit(data, clock, tmp_path):
    p = data["users"]["me"]
    p.update(name="Reader", inventory={"coins": 4})
    update(data, routes=[trip(departure="2026-01-01T01:10"),
                         trip(id="back", origin="bay", destination="port", departure="2026-01-01T01:40")])
    w = data["world"]
    w["objects"] = [dict(id="bag", name="Bag", container=True), dict(id="book", name="Book")]
    bag = goods.create(data,dict(type="bag", holder="person:me"))
    book = goods.create(data,dict(type="book", holder="item:"+bag["id"]))
    movement.capture(data)
    clock(120)
    assert movement.tick(data)
    movement.capture(data)
    assert len(data["traces"]) == 5*4
    for key in ["person:me","item:"+bag["id"],"item:"+book["id"],"vehicle:boat","stock:me:coins"]:
        events = [e for e in data["traces"] if e["subject"]==key]
        assert [e["cause"] for e in events]==["Departure","Arrival"]*2
        assert events[0]["destination"]["passage"]=="Port → Bay"
        assert events[1]["destination"]["path"][0][0]=="bay"
        assert events[3]["destination"]["path"][0][0]=="port"
    for i in range(260):
        p["location"]="bay" if i%2 else "port"
        movement.capture(data)
    db=store.Store(tmp_path)
    db.commit(store.documents(data))
    restored=db.load()["test"]
    movement.capture(restored)
    assert restored["traces"]==data["traces"]
    assert len(movement.view(restored, len(data["traces"])-1)["events"])==1


def test_object_transfer_in_same_room_and_supply(data):
    data["users"]["me"].update(name="Reader", inventory={"ink":1})
    data["users"]["two"]=dict(id="two",name="Friend",location="room",inventory={})
    data["world"]["objects"]=[dict(name="Paper",id="paper")]
    item=goods.create(data,dict(type="paper",holder="person:me"))
    movement.capture(data)
    item.update(holder="person:two",owner="two")
    data["users"]["me"]["inventory"].clear()
    movement.capture(data)
    assert len(data["traces"])==2
    event=data["traces"][0]
    assert event["origin"]["carriers"][0][1]=="Reader"
    assert event["destination"]["carriers"][0][1]=="Friend"
    movement.capture(data)
    assert len(data["traces"])==2


def test_existing_history_is_evidence_only(data,clock):
    data["users"]["me"].update(name="Reader", inventory={})
    data["timeline"]=[dict(at=roads.world_now(data["world"]).isoformat(),npc="n",location="port",destination="boat")]
    data["timeline"].append(dict(data["timeline"][0],failed=True))
    roads.depart(data["world"],"out",None,"admin")
    movement.capture(data)
    assert len(movement.view(data)["earlier"])==2
    clock(35)
    movement.tick(data)
    assert len(movement.view(data)["earlier"])==2
    assert len(data["traces"])==2


def test_admin_only_api(client,root):
    endpoint=W+"/admin/movements"
    info=client.get(endpoint).json()
    assert info["current"]
    assert client.get(endpoint+"?since=-1").status_code==409
    t=client.post(W+"/admin/objects",json=dict(name="Notebook",writable=True)).json()["id"]
    item=client.post(W+"/admin/items",json=dict(type=t,holder="place:",visibility="hidden")).json()
    assert any(e["subject"]=="item:"+item["id"] for e in client.get(endpoint).json()["events"])
    assert item["id"] not in client.get(W+"/state").text
    client.cookies.clear()
    assert client.get(endpoint).status_code==401
