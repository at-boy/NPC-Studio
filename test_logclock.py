from datetime import datetime
import server, store, roads, activity

def test_clocks(tmp_path):
    w = {"locations":[]}
    roads.init(w)
    w.update(clock_world='2043-02-01T04:00:00+00:00',speed=0,timezone='UTC')
    token = store.trial_time.set(w['clock_world'])
    try:
        log = dict(time=store.now(), world_time=activity.local(w))
        assert log['world_time'].startswith('2043')
        path=tmp_path/'old.json'
        log['final_event']={'created':1700000000}
        store.atomic(path,log)
        before=path.read_bytes()
        result=server.exchange_summary(path,True)
        assert result['real_time_source']=='provider'
        assert datetime.fromisoformat(result['real_time']).timestamp()==1700000000
        assert path.read_bytes()==before
        assert server.exchange_times({},path,True)['real_time_source']=='saved'
        assert server.exchange_times(dict(time=log['time']),path,True)['world_time']==log['time']
        assert server.exchange_times(dict(time=log['time']),path,False)['world_time'] is None
        assert server.exchange_times(dict(real_time='2026-03-05T05:00:00Z',**log),path,True)['real_time_source']=='request'
    finally:
        store.trial_time.reset(token)

def test_legacy_scene_clock(tmp_path):
    import json
    local = "2029-01-03T11:04+01:00"
    content = json.dumps({"world":{"scene":{"local_time":local}}})
    row = dict(time="2026-01-01T04:15:00Z",request={"messages":[dict(content=content)]})
    assert server.exchange_times(row,tmp_path,False)["world_time"] == local
    row["request"]["messages"][0]["content"] = "{}"
    assert server.exchange_times(row,tmp_path,False)["world_time"] is None
