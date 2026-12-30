from copy import deepcopy
import json

import pytest
import routing, server
from test_studio import client, root, wait, W

A = W + "/admin/"


def configured(client, mode="split"):
    config = client.get(A+"state").json()["providers"]
    config["routing"].update(mode=mode, fallback=True)
    config["routing"]["secondary"].update(model="other")
    client.post(A+"providers",json=config).raise_for_status()
    return config


def test_routes_and_legacy(client, root, monkeypatch):
    legacy = client.get(A+"state").json()["providers"]
    assert legacy["routing"]["mode"]=="legacy"
    assert routing.plan(legacy,"chat") is legacy
    config = configured(client)
    assert json.loads((root/"config/providers.json").read_text()) == config
    for workload,role in routing.ROUTES.items():
        first,second = routing.plan(config,workload)["targets"]
        assert first["backend"]==role and first["model"]==config["routing"][role]["model"]
        assert second["backend"]!=role
    config["routing"]["mode"]="single"
    for workload in routing.ROUTES:
        targets=routing.plan(config,workload)["targets"]
        assert len(targets)==1 and targets[0]["backend"]=="primary"
    assert "providers" not in client.get(W+"/state").json()
    monkeypatch.setattr(server,"LAB",True)
    monkeypatch.setattr(server,"PLAY",False)
    assert client.post(A+"providers",json=config).status_code==403
    monkeypatch.setattr(server,"PLAY",True)
    client.post(A+"providers",json=config).raise_for_status()
    client.cookies.clear()
    assert client.post(A+"providers",json=config).status_code==401


def test_validation_atomic(client,root):
    config=configured(client)
    bad=[]
    for uri in ("file:///etc", "http://user:pass@host", "http://[", "https://example.org/a",
                "http://localhost:65536","http://host#abc","http://one?x","http://two\\foo"):
        route=deepcopy(config["routing"])
        route["primary"]["endpoint"]=uri
        bad.append(route)
    for patch in ({"mode":"x"},{"routes":{}},{"fallback":"true"},{"secondary":None}):
        bad.append(dict(config["routing"],**patch))
    for value in bad:
        assert client.post(A+"providers",json=dict(config,routing=value)).status_code==422
    assert client.get(A+"state").json()["providers"]==config
    assert json.loads((root/"config/providers.json").read_text())==config


def test_conversation_types():
    for session in (dict(ambient=True,players=["witness"]),dict(reply_to="n"),dict(players=[])):
        assert routing.conversation(session)=="autonomous"
    for session in (dict(room=True),dict(user="u"),dict(players=["u","v"])):
        assert routing.conversation(session)=="chat"
    assert routing.conversation(dict(user="u",narrator=True))=="narrator"


def test_session_and_memory_use_same_routing_snapshot(client,root,monkeypatch):
    config=configured(client)
    seen=[]
    async def decide(n,w,people,items,s,provider,partial,log):
        seen.append(provider["targets"][0])
        server.providers=deepcopy(config)
        server.providers["routing"]["mode"]="single"
        return dict(speech="Hello",action="",leave=False)
    async def select(actor,facts,provider,log):
        seen.append(provider["targets"][0])
        return dict(keep=[],belief="")
    monkeypatch.setattr(server.engine,"decide",decide)
    monkeypatch.setattr(server.experience,"select",select)
    user=dict(username="Player")
    client.post(W+"/users",json=user).raise_for_status()
    npc=client.get(W+"/state").json()["npcs"][0]["id"]
    sid=client.post(W+"/sessions",json=dict(user,npcs=[npc])).json()["id"]
    def ask():
        client.post(W+"/sessions/"+sid+"/messages",json=dict(user,speech="Hi")).raise_for_status()
        wait(client,sid)
    ask()
    ask()
    assert [(r["workload"],r["backend"]) for r in seen]==[
        ("chat","secondary"),("chat_memory","secondary"),("chat","primary"),("chat_memory","primary")]


def test_admin_summary_excludes_request_details():
    log=dict(backend="secondary",model="model",workload="chat",attempts=[
        dict(status="failed",request="private",response="raw",metrics={"elapsed_ms":1})])
    row=routing.summary(log)
    assert row["attempts"]==[dict(status="failed",metrics={"elapsed_ms":1})]
    assert routing.summary({})=={}
