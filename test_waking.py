import asyncio
import json
from datetime import datetime, timedelta

import pytest

import engine
import employment
import life
import roads
import server
import sky
import sleep
import store
import waking
from test_engine import BASE, PROVIDERS, NPC
from test_studio import client, root, W


def test_world_cycle_wrap_and_dst():
    w = dict(timezone="UTC", daylight=sky.validate(dict(sunrise="20:00", sunset="04:00", twilight=30)))
    for clock, phase in [("03:59","day"), ("04:00","dusk"), ("04:30","night"),
                         ("19:30","dawn"), ("20:00","day")]:
        assert sky.phase(w, datetime.fromisoformat("2027-01-03T"+clock+"+00:00"))["phase"] == phase
    w.update(timezone="Europe/Copenhagen", daylight=dict(sunrise="02:30", sunset="18:00", twilight=30))
    for day, expected in [("2027-03-28", "01:00"), ("2027-10-31","00:30")]:
        stamp = datetime.fromisoformat(day+"T00:00+00:00")
        edge = datetime.fromisoformat(sky.phase(w, stamp)["next_sunrise"])
        assert edge.strftime("%H:%M") == expected
        after = sky.phase(w, edge + timedelta(minutes=45))
        assert after["daylight"] and datetime.fromisoformat(after["next_sunrise"]) > edge


def test_admin_clock_scope_and_profile(client, root):
    def edit(path, **body):
        return client.post(W+"/admin/"+path, json=body)
    other=client.post("/api/v1/worlds",json={"name":"Elsewhere"}).json()["id"]
    key = client.get(W+"/admin/state").json()["npcs"][0]["id"]
    config = dict(sunrise="08:30", sunset="16:00", twilight=45)
    edit("daylight",**config).raise_for_status()
    assert edit("daylight",sunrise="06:00",sunset="05:00",twilight=45).is_error
    assert client.get(W+"/state").json()["world"]["sky"]["sunrise"]=="08:30"
    assert client.get(W.replace("default",other)+"/admin/state").json()["world"]["daylight"]==sky.DEFAULT
    profile=dict(kind="cycle",awake_hours=72,sleep_hours=16,preference="Keep watch")
    edit("rhythm",id=key,**profile).raise_for_status()
    assert edit("rhythm",id=key,**dict(profile, sleep_hours=0)).is_error
    saved=store.Store(root).load()["default"]
    assert saved["world"]["daylight"] == config
    assert saved["npcs"][key]["rhythm"] == profile
    assert client.get(W+"/admin/characters").json()["rows"][0]["rhythm"]==profile
    client.cookies.clear()
    assert edit("daylight",**config).status_code==401
    assert edit("rhythm",id=key,**profile).status_code==401


def test_wake_checks_failure_continue_then_rise(client, monkeypatch):
    d=server.worlds["default"]
    p=next(iter(d["npcs"].values()))
    w=d["world"]
    w.update(speed=0,timezone="UTC",clock_world="2030-01-01T10:00:00+00:00")
    p["condition"]={}
    sleep.init(w,p)
    p["condition"]["fatigue"]=50
    p["schedule"]=[dict(time="10:30",date="",minutes=60,mandatory=True,location="")]
    sleep.begin(w,p,"sleep",hours=6,reason="Night watch")
    replies=iter(["{}",'{"rise":true,"hours":1,"reason":"Conflicting"}',
                  '{"hours":480,"reason":"Too long"}','{"hours":1,"reason":"Still tired"}',
                  '{"hours":0,"reason":"My shift"}'])
    async def fake(n, providers, context, schema, system, partial, log, transport):
        assert set(schema["properties"]) == {"hours", "reason"}
        assert context["appointments"] and context["triggers"]
        assert "messages" not in context and "users" not in context
        log["response"]=next(replies)
    monkeypatch.setattr(engine,"_generate",fake)
    def check():
        client.portal.call(server.wake_once,d,p)
    assert "Appointment" in waking.signals(w,p)[0][0]
    check()
    assert p["condition"]["state"]=="sleeping" and not waking.signals(w,p)[0]
    assert list(d["logs"].values())[-1]["status"]=="failed"
    w["clock_world"]="2030-01-01T10:06:00+00:00"
    check()
    assert not waking.signals(w,p)[0]
    assert p["condition"]["wake_reason"]=="Still tired"
    w["clock_world"]="2030-01-01T11:06:00+00:00"
    check()
    assert p["condition"]["state"]=="awake"
    assert [r["rise"] for r in p["sleep_history"][-1]["wake_checks"]]==[False,True]
    assert all(t["log"] in d["logs"] for t in d["timeline"] if t.get("log"))


def test_model_plans_sleep(monkeypatch):
    async def model(n, providers, context, schema, system, partial, log, transport):
        assert context["self"]["physical"]["rhythm"]["kind"]=="evening"
        assert context["fatigue_rules"]["minutes_until_exhaustion"]==720
        if "sleep_hours" in schema["properties"]:
            assert context["world"]["scene"]["work"]["start"] == "09:00"
            assert "world.scene.work" in system
            assert {"choice", "plan", "travel"}.isdisjoint(schema["properties"])
            log["response"]=json.dumps(dict(sleep_hours=3.5,wake_reason="Catch the ferry"))
            return
        choice=dict(BASE,plan="",choice="Sleep")
        del choice["action"]
        log["response"]=json.dumps(choice)
    monkeypatch.setattr(engine,"_generate",model)
    actor=dict(NPC,physical=dict(fatigue=50,rhythm=dict(kind="evening",awake_hours=24,sleep_hours=6)))
    choice=asyncio.run(engine.decide(actor,dict(options={"Sleep":("sleep","")}, scene=dict(work=dict(start="09:00"))),[],[],
                       dict(messages=[],ambient=True),PROVIDERS,lambda _:None,{}))
    assert choice["sleep_hours"]==3.5 and choice["wake_reason"]=="Catch the ferry"


def test_duplicate_crew_request_and_arrival(client):
    d=server.worlds["default"]
    p=next(iter(d["npcs"].values()))
    w=d["world"]
    w.update(speed=0,clock_world=roads.world_now(w).isoformat())
    w["locations"]=[dict(id="ship",name="Ferry",vehicle="ship",parent="")]
    w["journeys"]=[dict(vehicle="ship",arrived=False)]
    p.update(location="ship",wakeable=True,condition={})
    sleep.begin(w,p,"sleep",hours=3)
    assert life.can_wake(w,p)
    sleep.wake(w,p)
    assert not life.can_wake(w,p)
    w["journeys"].clear()
    client.portal.call(server.advance_clock,d)
    assert not p["condition"].get("wake_requested")


def test_display_preserves_plan_during_daylight():
    w=store.new_world("demo","World")["world"]
    w.update(timezone="UTC",speed=0,clock_world="2030-01-01T04:30:00+00:00")
    roads.init(w)
    p=dict(rhythm=dict(kind="nocturnal"),condition=dict(
        state="sleeping",wake_at="2030-01-01T09:30:00+00:00"))
    shown=waking.display_condition(w,p)
    assert shown["next_allowed_check"]=="2030-01-01T18:00:00+00:00"
    assert "next_allowed_check" not in p["condition"]


def test_solar_boundary_overrides_pending_quest_reservation(client, monkeypatch):
    d=server.worlds["default"]
    p=next(iter(d["npcs"].values()))
    w=d["world"]
    w.update(speed=0,timezone="UTC",clock_world="2030-01-01T05:30:00+00:00")
    p.update(condition={},rhythm=dict(kind="nocturnal"))
    sleep.init(w,p)
    s=server.create_session(d, dict(npcs=list(d["npcs"])[:2]), True)
    d["sessions"][s["id"]]=s
    monkeypatch.setattr(server.quest_links,"waiting",lambda *args:True)
    w["clock_world"]="2030-01-01T06:00:00+00:00"
    client.portal.call(server.advance_clock,d)
    assert p["condition"]["state"]=="sleeping" and s["status"]=="ended"

def test_wake_only_accepts_a_single_valid_duration(monkeypatch):
    w=store.new_world("demo","World")["world"]
    w.update(timezone="UTC",speed=0,clock_world="2030-01-01T04:30:00+00:00")
    roads.init(w)
    p=store.character("Test","")
    p["location"]=""
    sleep.init(w,p)
    sleep.begin(w,p,"sleep",hours=3)
    attempts=[]
    async def fake(n, providers, context, schema, system, partial, log, transport):
        attempts.append(raw)
        log["response"]=raw
    monkeypatch.setattr(engine,"_generate",fake)
    for invalid in [True, -1, 0.1, 241, None, "0"]:
        raw=json.dumps(dict(hours=invalid,reason="Invalid"))
        attempts.clear()
        with pytest.raises(ValueError):
            asyncio.run(waking.decide(w,p,["Sunrise"],PROVIDERS,{}))
        assert attempts==[raw,raw]
    for duration in [0,0.5,240]:
        raw=json.dumps(dict(hours=duration,reason="My choice"))
        result=asyncio.run(waking.decide(w,p,["Sunrise"],PROVIDERS,{}))
        assert result==dict(rise=duration==0,hours=duration,reason="My choice")


def test_required_shift_check_once_across_midnight(client, monkeypatch):
    d = server.worlds["default"]
    p = next(iter(d["npcs"].values()))
    w = d["world"]
    w.update(speed=0, timezone="UTC", clock_world="2030-01-01T22:59:00+00:00",
             locations=[dict(id="forge", name="Forge")])
    p["workplaces"] = employment.validate(w, [dict(location="forge", start="23:30", end="05:00")])
    p.update(condition={}, schedule=[])
    sleep.init(w, p)
    p["condition"]["fatigue"] = 80
    sleep.begin(w, p, "sleep", hours=6, reason="Rest")
    assert not waking.signals(w, p)[0]
    w["clock_world"] = "2030-01-01T23:00:00+00:00"
    shift = p["workplaces"][0]
    shift["required"] = False
    assert not waking.signals(w, p)[0]
    shift["required"] = True
    assert waking.signals(w, p)[1] == ["work:2030-01-01T23:30"]

    async def model(n, providers, context, schema, system, partial, log, transport):
        assert context["work"]["location"] == "Forge"
        assert context["work"]["starts_in_minutes"] == 30
        log["response"] = json.dumps(dict(hours=4, reason="Still exhausted"))

    monkeypatch.setattr(engine, "_generate", model)
    client.portal.call(server.wake_once, d, p)
    assert p["condition"]["state"] == "sleeping"
    w["clock_world"] = "2030-01-02T00:15:00+00:00"
    assert not waking.signals(w, p)[0]
    p["condition"]["checked_meetings"] = []
    assert waking.signals(w, p)[1] == ["work:2030-01-01T23:30"]
