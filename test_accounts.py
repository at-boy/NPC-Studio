from fastapi.testclient import TestClient
import accounts, server
from test_studio import W, LOGIN, root


def test_access_and_recovery(root, capsys):
    with TestClient(server.app) as c:
        secret = capsys.readouterr().out.split()[-1]
        credentials = dict(username="Trix", password="a private secret")
        def op(action, body=credentials):
            return c.post(W+"/account/"+action, json=body)
        def admin(action):
            return c.post(W+"/admin/accounts",json=dict(action=action,id=key))
        def state():
            return c.get(W+"/state?username=Trix")
        assert c.post(W+"/users",json=credentials).status_code==404
        assert op("register").json()=={"pending":True}
        assert op("register",dict(credentials,username="TRIX")).status_code==409
        assert op("login").status_code==401
        assert state().status_code==401
        assert c.post(W+"/move",json=dict(username="Trix",location="")).status_code==401
        assert c.get(W+"/sessions/unknown/messages?username=Trix").status_code==401
        key="unknown"
        assert admin("approve").status_code==401
        c.post(LOGIN,json=dict(password=secret)).raise_for_status()
        view=c.get(W+"/admin/state").json()
        assert not view["users"]
        key=view["accounts"]["pending"][0]["id"]
        admin("approve").raise_for_status()
        assert op("login").json()["id"]==key
        assert state().json()["user"]["id"]==key
        assert c.get(W+"/state?username=Someone").status_code==403
        assert c.post(W+"/move",json=dict(username="Someone",location="")).status_code==403
        world=c.post("/api/v1/worlds",json={"name":"Elsewhere"}).json()["id"]
        assert c.get(W.replace("default",world)+"/state?username=Trix").status_code==401
        old=c.cookies[accounts.COOKIE]
        assert op("change",dict(credentials,current_password="invalid")).status_code==403
        new=dict(credentials,password="another private secret")
        op("change",dict(new,current_password=credentials["password"])).raise_for_status()
        assert old not in server.players.sessions
        op("logout",{}).raise_for_status()
        assert state().status_code==401
        assert op("login").status_code==401
        assert op("login",new).is_success
        temp=admin("reset").json()["temporary_password"]
        assert state().status_code==401
        assert op("login",new).status_code==401
        one=dict(credentials,password=temp)
        assert op("login",one).json()["reset"]
        assert state().status_code==401
        assert op("login",one).status_code==401
        assert op("reset",one).status_code==422
        assert op("reset",dict(credentials,password="short")).status_code==422
        assert op("reset").is_success
        assert state().json()["user"]["id"]==key
        assert op("reset").status_code==401
        for f in root.rglob("*.json"):
            assert temp not in f.read_text() and credentials["password"] not in f.read_text()
        assert "salt" not in c.get(W+"/admin/state").json()["accounts"]
    with TestClient(server.app) as c:
        assert op("login").is_success
        assert op("login",one).status_code==401


def test_existing_names_reserved_and_expiry(root,capsys,monkeypatch):
    with TestClient(server.app) as c:
        c.post(LOGIN,json=dict(password=capsys.readouterr().out.split()[-1])).raise_for_status()
        d=server.worlds["default"]
        d["users"]["original"]=dict(id="original",name="Trix",location="",inventory={})
        server.save(d)
        body=dict(username="trix",password="test existing name")
        assert c.post(W+"/account/register",json=body).status_code==409
        temp=c.post(W+"/admin/accounts",json=dict(action="reset",id="original")).json()["temporary_password"]
        future=accounts.time()+1801
        monkeypatch.setattr(accounts,"time",lambda:future)
        assert c.post(W+"/account/login",json=dict(body,password=temp)).status_code==401
