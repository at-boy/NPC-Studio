from test_studio import client,root,W
import store


def test_independent_assignment_and_reuse(client,root):
    admin=W+"/admin/"
    def state():
        return client.get(admin+"state").json()
    ids=[p["id"] for p in state()["npcs"][:2]]
    u=client.post(W+"/users",json=dict(username="Trix")).json()
    body=dict(title="A commission",assignees=[*ids,u["id"]],steps=[dict(kind="obtain",item="key")])
    for invalid in [[], [*ids,ids[0]], [*ids,"missing"]]:
        assert client.post(admin+"quests",json=dict(body,assignees=invalid)).status_code==422
        assert state()["quests"]==[]
    out=client.post(admin+"quests",json=body).json()
    assert [q["status"] for q in out]==["active","active","offered"]
    assert out[0]["assigned"] and "Assigned" in out[0]["history"][0]["text"]
    assert not out[2].get("assigned")
    assert len({q["id"] for q in out})==3
    assert len({q["batch"] for q in out})==1
    player=client.get(W+"/state?username=Trix").json()
    assert len(player["quests"])==1
    assert client.post(W+"/quests/"+out[2]["id"]+"/decline",json=dict(username="Trix")).is_success
    assert client.post(W+"/quests/"+out[0]["id"]+"/decline",json=dict(username="Trix")).status_code==404
    q=client.post(admin+"quests",json=dict(out[2],assignee=ids[0],title="Again",index=3,status="completed")).json()
    assert q["status"]=="active" and q["index"]==0 and q["id"]!=out[2]["id"]
    assert len(q["history"])==1
    saved=store.Store(root).load()["default"]["quests"]
    assert len(saved)==4 and saved[out[2]["id"]]["status"]=="declined"
