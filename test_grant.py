from test_studio import client,root,W
import server,store


def test_grant_additive_audited_and_idempotent(client,root,monkeypatch):
    u=client.post(W+"/users",json=dict(username="Player")).json()
    path=W+"/admin/grant"
    body=dict(id=u["id"],name="Bottle of Ink",description="Ink",quantity=1,request_id="one")
    client.cookies.clear()
    assert client.post(path,json=body).status_code==401
    monkeypatch.setattr(server,"auth",lambda req:None)
    monkeypatch.setattr(server,"LAB",True)
    monkeypatch.setattr(server,"PLAY",False)
    assert client.post(path,json=body).status_code==403
    monkeypatch.setattr(server,"PLAY",True)
    d=server.worlds["default"]
    d["world"]["experiment"]=dict(status="running",hours=50,duration=168)
    assert client.post(W+"/admin/inventory",json=body).status_code==403
    r=client.post(path,json=body)
    assert r.status_code==200
    assert client.post(path,json=body).json()==r.json()
    assert client.post(path,json=dict(body,quantity=3)).status_code==409
    assert client.post(path,json=dict(body,request_id="dup")).status_code==409
    item=r.json()["object_id"]
    second=dict(id=u["id"],item=item,quantity=2,request_id="two")
    assert client.post(path,json=second).json()["quantity_after"]==3
    assert client.post(path,json=dict(second,request_id="bad",quantity=-1)).status_code==422
    saved=store.Store(root).load()["default"]
    assert saved["users"][u["id"]]["inventory"][item]==3
    assert len([r for r in saved["timeline"] if r.get("grant_id")])==2
