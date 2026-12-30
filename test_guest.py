import asyncio
import time
from player_test_client import GameplayClient as TestClient
import greyhaven, roads, server, store, trial
from test_greyhaven import scenario
from test_studio import W


def test_guest_access_is_opt_in_and_keeps_admin_locked(tmp_path,monkeypatch,capsys):
    d=greyhaven.prepare(scenario())
    w=d["world"]
    start=roads.world_now(w)
    w["experiment"]=dict(start=start.isoformat(),duration=168,status="running",hours=0,step=.5,served=[])
    store.Store(tmp_path).commit(store.documents(d))
    monkeypatch.setenv("STUDIO_DATA",str(tmp_path))
    monkeypatch.setattr(server,"LAB",True)
    monkeypatch.setattr(server,"PLAY",False)

    async def hold(*args):
        await asyncio.Event().wait()

    async def answer(*args):
        return dict(travel="Stay",speech="Private reply",action="",leave=False)

    async def skip(*args):
        return dict(keep=[],belief="")

    monkeypatch.setattr(trial,"run",hold)
    monkeypatch.setattr(server.engine,"decide",answer)
    monkeypatch.setattr(server.experience,"select",skip)
    with TestClient(server.app) as c:
        u={"username":"Private guest"}
        assert c.get("/play").status_code==404
        assert c.post(W+"/users",json=u).status_code==403
        monkeypatch.setattr(server,"PLAY",True)
        assert "Content-Security-Policy" in c.get("/play").headers
        assert c.get(W+"/admin/state").status_code==401
        assert c.post(W+"/admin/world",json={}).status_code==403
        assert c.post(W+"/admin/think",json={}).status_code==403
        c.post("/api/v1/admin/login",json={"password":capsys.readouterr().out.split()[-1]}).raise_for_status()
        c.post(W+"/users",json=u).raise_for_status()
        c.post(W+"/move",json=dict(u,location="library")).raise_for_status()
        key=c.get(W+"/state",params=u).json()["npcs"][0]["id"]
        s=c.post(W+"/sessions",json=dict(u,npcs=[key])).json()
        path=W+"/sessions/"+s["id"]+"/messages"
        c.post(path,json=dict(u,speech="Private message")).raise_for_status()
        for _ in range(100):
            result=c.get(path,params=u).json()
            if not result["busy"]:break
            time.sleep(.02)
        assert [m["speech"] for m in result["messages"]]==["Private message","Private reply"]
        assert all(m["time"]==w["clock_world"] for m in result["messages"])
        watch=c.get("/watch/state").text
        assert all(text not in watch for text in ("Private guest","Private message","Private reply")) and "First player message" in watch
        e=server.worlds["default"]["world"]["experiment"]
        assert e["player_from"]==e["player_message_from"]==0 and key in e["served"]
        e["hours"]=168
        assert c.post(path,json=dict(u,speech="Too late")).status_code==409
