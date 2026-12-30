import quests,server,store
from test_studio import client,root,W


def test_reoffer_existing_legacy_admin_npc_only(client,root):
    d=server.worlds["default"]
    npc=next(iter(d["npcs"].values()))
    actor=npc["id"]
    item=next(iter(npc["inventory"]))
    body=dict(title="Legacy",assignee=actor,steps=[dict(kind="obtain",item=item),
        dict(kind="visit",target="missing")])
    old=quests.create(d,"admin",body)
    first=dict(old["history"][0])
    path=W+"/admin/reoffer"
    player=client.post(W+"/users",json=dict(username="Trix")).json()
    other=quests.create(d,"admin",dict(body,assignee=player["id"]))
    private=quests.create(d,player["id"],dict(body,steps=body["steps"][:1]))
    for q in [other,private]:
        assert client.post(path,json=dict(id=q["id"])).status_code==409
        assert q["status"]=="offered"
    data=dict(id=old["id"])
    assert client.post(W+"/quests/"+old["id"]+"/reoffer",json=dict(username="Trix")).status_code==404
    result=client.post(path,json=data)
    result.raise_for_status()
    assert result.json()["id"]==old["id"] and old["index"]==1
    assert old["history"][0]==first and "Reoffered" in old["history"][1]["text"]
    assert client.post(path,json=data).status_code==409
    saved=store.Store(root).load()["default"]["quests"]
    assert len(saved)==3 and saved[old["id"]]["status"]=="active"
    assert saved[old["id"]]["assigned"] is True
