import json
import pytest
import server,quest_links
from test_studio import client,root,W,wait


@pytest.mark.parametrize("reply", ["accept","decline","timeout","end"])
def test_npc_waits_for_player(client,monkeypatch,reply):
    c=client
    clock=[100.]
    monkeypatch.setattr(quest_links,"wall_time",lambda:clock[0])
    user={"username":"Trix"}
    c.post(W+"/users",json=user).raise_for_status()
    key=c.get(W+"/state").json()["npcs"][0]["id"]
    sid=c.post(W+"/sessions",json=dict(user,npcs=[key])).json()["id"]
    async def choose(n,w,*args):
        return dict(travel="Offer quest to Trix",speech="Meet me here",action="",leave=True,
                    writing=json.dumps([dict(kind="meet",target=n["name"])]))
    monkeypatch.setattr(server.engine,"decide",choose)
    path=W+"/sessions/"+sid+"/"
    c.post(path+"messages",json=dict(user,speech="Anything to do?")).raise_for_status()
    s=wait(c,sid)
    assert s["status"]=="open" and key in s["active"]
    assert not any(m["action"]=="Leaves the conversation." for m in s["messages"])
    q=c.get(W+"/state",params=user).json()["quests"][0]
    assert q["status"]=="offered"
    d=server.worlds["default"]
    clock[0]+=89.99
    server.expire_replies(d)
    assert wait(c,sid)["status"]=="open"
    assert not any(op in ("move","sleep","depart") for op,_ in server.inputs(d,d["sessions"][sid],key)[1]["options"].values())
    if reply=="timeout":
        clock[0]+=0.02
        server.expire_replies(d)
    elif reply=="end":
        c.post(path+"end",json=user).raise_for_status()
    else:
        c.post(W+"/quests/"+q["id"]+"/"+reply,json=user).raise_for_status()
    assert wait(c,sid)["status"]=="ended"
    if reply in ("timeout","end"):
        assert d["quests"][q["id"]]["status"]=="offered"


def test_timer_never_invents_a_departure(monkeypatch):
    s=dict(id="chat",active=["npc"],players=["player"],status="open")
    q=dict(offer_session="chat",issuer="npc",assignee="player",reply_until=190,status="offered")
    d=dict(quests={"quest":q},sessions={"chat":s})
    monkeypatch.setattr(quest_links,"wall_time",lambda:189.9)
    assert quest_links.waiting(d,s,"npc")
    monkeypatch.setattr(quest_links,"wall_time",lambda:190)
    assert not quest_links.waiting(d,s,"npc")
    server.expire_replies(d)
    assert s["status"]=="open" and s["active"]==["npc"]
