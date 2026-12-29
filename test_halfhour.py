from fastapi.testclient import TestClient
from datetime import datetime
import time, server, greyhaven, roads, store
from test_greyhaven import scenario


def test_private_replies_count_as_idle_turns(tmp_path, monkeypatch):
    d = greyhaven.prepare(scenario())
    w = d["world"]
    start = roads.world_now(w)
    w["experiment"] = dict(start=start.isoformat(), duration=2, status="ready", hours=0, step=.5)
    store.Store(tmp_path).commit(store.documents(d))
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path))
    monkeypatch.setattr(server, "LAB", True)

    async def decide(n, w, people, items, s, *args):
        choice = next((k for k in w["options"] if k.startswith("Talk privately")), "Stay")
        return dict(travel=choice, speech="Hi", action="", leave=bool(s.get("reply_to")))

    async def skip(*args):
        return dict(keep=[], belief="", narration="")

    monkeypatch.setattr(server.experience, "select", skip)
    monkeypatch.setattr(server.engine,"decide",decide)
    with TestClient(server.app) as c:
        for _ in range(300):
            if c.get("/watch/state").json()["experiment"]["status"] != "running":
                break
            time.sleep(.02)
        assert c.get("/watch/state").json()["experiment"]["status"]=="complete"
    rows = store.Store(tmp_path).load()["default"]["timeline"]
    turns = [(r["npc"],(datetime.fromisoformat(r["at"])-start).total_seconds()) for r in rows if r.get("operation")]
    assert any(r.get("operation")=="private" for r in rows)
    assert len(turns)==len(set(turns))==18
    assert {t for _,t in turns}=={1800,3600,5400}
