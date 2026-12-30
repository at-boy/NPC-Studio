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


def test_unbounded_chat_yields_and_resumes_after_restart(tmp_path, monkeypatch):
    """Both participants can stay, while their neighbors and the trial clock make progress."""
    d = greyhaven.prepare(scenario())
    w = d["world"]
    start = roads.world_now(w)
    w["conversation_limit"] = 4  # Obsolete configuration in a preserved seed.
    w["experiment"] = dict(start=start.isoformat(), duration=2, status="ready", hours=0, step=.5)
    db = store.Store(tmp_path)
    db.commit(store.documents(d))
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path))
    monkeypatch.setattr(server, "LAB", True)

    async def decide(n, w, people, items, s, *args):
        talk = next((k for k in w["options"] if k.startswith("Talk privately")), "Stay")
        return dict(travel=talk if s.get("ambient") else "Stay",
                    speech="Turn "+str(s["round"]+1), action="", leave=False)

    async def skip(*args):
        return dict(keep=[], belief="", narration="")

    monkeypatch.setattr(server.experience, "select", skip)
    monkeypatch.setattr(server.engine,"decide",decide)

    def simulate():
        with TestClient(server.app) as c:
            for _ in range(300):
                if c.get("/watch/state").json()["experiment"]["status"] != "running":
                    break
                time.sleep(.02)
            assert c.get("/watch/state").json()["experiment"]["status"] == "complete"
        return db.load()["default"]

    saved = simulate()
    s = next(s for s in saved["sessions"].values() if s.get("reply_to"))
    assert s["status"] == "open" and s["round"] == 6 and not s["max_rounds"]
    assert s["reply_to"] == s["active"][0]
    assert set(s["active"]) <= server.occupied(saved)
    saved["world"]["experiment"].update(duration=3, status="paused")
    db.commit(store.documents(saved))
    final = simulate()
    resumed = final["sessions"][s["id"]]
    assert resumed["round"] == 10 and resumed["status"] == "open"
    rows = [r for r in final["timeline"] if r.get("operation")]
    assert len({(r["npc"], r["at"]) for r in rows}) == len(rows) == 30
    assert [r["npc"] for r in rows if r["session"] == s["id"]] == s["active"] * 5


def test_trial_transient_failure_waits_for_next_opportunity(tmp_path, monkeypatch):
    d = greyhaven.prepare(scenario())
    w = d["world"]
    start = roads.world_now(w)
    w["experiment"] = dict(start=start.isoformat(), duration=2, status="ready", hours=0, step=.5)
    db = store.Store(tmp_path)
    db.commit(store.documents(d))
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path))
    monkeypatch.setattr(server, "LAB", True)
    failed = {}

    async def decide(n, w, people, items, s, *args):
        if s.get("reply_to") and not failed:
            failed.update(id=s["id"], next=n["id"])
            raise TimeoutError("Lost model response")
        talk = next((k for k in w["options"] if k.startswith("Talk privately")), "Stay")
        return dict(travel=talk if s.get("ambient") else "Stay",
                    speech="Hello", action="", leave=bool(s.get("reply_to")))

    async def skip(*args):
        return dict(keep=[], belief="", narration="")

    monkeypatch.setattr(server.experience, "select", skip)
    monkeypatch.setattr(server.engine,"decide",decide)
    with TestClient(server.app) as c:
        for _ in range(300):
            if c.get("/watch/state").json()["experiment"]["status"] != "running":
                break
            time.sleep(.02)
        assert c.get("/watch/state").json()["experiment"]["status"] == "complete"
    final = db.load()["default"]
    rows = [r for r in final["timeline"] if r.get("session") == failed["id"] and r.get("log")]
    assert len(rows) == 3
    assert rows[1]["failed"] and not rows[2]["failed"]
    assert rows[1]["npc"] == rows[2]["npc"] == failed["next"]
    assert rows[1]["at"] != rows[2]["at"]
    assert final["sessions"][failed["id"]]["round"] == 2
