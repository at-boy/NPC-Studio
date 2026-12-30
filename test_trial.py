import pytest
import time
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
import server, roads, store, greyhaven
from test_greyhaven import scenario
from test_studio import client, root, W, wait


@pytest.mark.parametrize("step", [2, 4])
def test_seven_days(tmp_path, monkeypatch, step):
    d = greyhaven.prepare(scenario())
    w = d["world"]
    start = roads.world_now(w)
    w["experiment"] = dict(
        start=start.isoformat(), duration=168, status="ready", hours=0, step=step
    )
    assert "island" not in roads.exits(w, "") and "" not in roads.exits(w, "island")
    db = store.Store(tmp_path)
    db.commit(store.documents(d))
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path))
    monkeypatch.setattr(server, "LAB", True)

    async def decide(*args):
        return dict(
            travel="Stay",
            speech="PRIVATE MESSAGE",
            action="",
            memory="SECRET MEMORY",
            leave=False,
        )

    async def reflect(d, p, *args):
        p["reflect_due"] = False
        return dict(reflect=False)

    async def skip(*args):
        return dict(keep=[], belief="")

    monkeypatch.setattr(server.experience, "select", skip)
    monkeypatch.setattr(server.engine, "decide", decide)
    async def rise(*args):
        return dict(rise=True, hours=0, reason="Begin my day")

    monkeypatch.setattr(server.waking, "decide", rise)
    monkeypatch.setattr(server.sleep, "reflect", reflect)
    with TestClient(server.app) as c:
        assert c.post(W + "/admin/think", json={}).status_code == 403
        assert c.post(W + "/users", json={"username": "observer"}).status_code == 403
        assert c.get(W + "/admin/state").status_code == 401
        assert c.get(W + "/state").status_code == 403
        for _ in range(1200):
            r = c.get("/watch/state")
            if r.json()["experiment"]["status"] != "running":
                break
            time.sleep(0.05)
        assert r.json()["experiment"]["status"] == "complete"
        assert not any(
            x in r.text for x in ("PRIVATE MESSAGE", "SECRET MEMORY", "log", "session")
        )
        assert len(r.json()["residents"]) == 6
        assert datetime.fromisoformat(r.json()["now"]) == start + timedelta(days=7)
    from study_report import summarize

    report = summarize(tmp_path)
    assert report["finished"] and report["unlinked"] == 0 and not report["failed_logs"]
    assert report["totals"]["stay"] == report["totals"]["decisions"] > 0
    assert report["scheduled"] == report["arrivals"] == 8
    saved = db.load()["default"]
    assert saved["world"]["experiment"]["hours"] == 168
    assert len(saved["world"]["journeys"]) == 8
    assert not any(t.get("failed") for t in saved["timeline"])
    assert all(t["log"] in saved["logs"] for t in saved["timeline"] if t["log"])
    assert any("PRIVATE MESSAGE" in t["outcome"] for t in saved["timeline"])
    assert any(t["kind"] == "Memory review" for t in saved["timeline"])
    assert all(p["sleep_history"] for p in saved["npcs"].values())
    with TestClient(server.app) as c:
        assert c.get("/watch/state").json()["timeline"] == r.json()["timeline"]


def test_timeline_evidence_and_unavailable_action(client, monkeypatch):
    async def decide(*args):
        return dict(
            travel="Suggest a new object for admin approval",
            writing="",
            speech="",
            action="",
            leave=False,
        )

    async def skip(*args):
        return dict(keep=[], belief="")

    monkeypatch.setattr(server.experience, "select", skip)
    monkeypatch.setattr(server.engine, "decide", decide)
    sid = client.post(W + "/admin/think", json={}).json()["id"]
    wait(client, sid)
    row = client.get(W + "/admin/state").json()["timeline"][-1]
    assert row["failed"] and row["session"] == sid and "Not completed" in row["outcome"]
    assert (
        client.get(W + "/admin/logs/" + row["log"]).json()["decision"]["selected"][0]
        == "suggest"
    )
    assert "timeline" not in client.get(W + "/state").json()
    assert client.get("/watch/state").status_code == 404


def test_island_sleep_never_crosses_water():
    import sleep

    d = greyhaven.prepare(scenario())
    p = next(iter(d["npcs"].values()))
    p["location"] = "island"
    sleep.begin(d["world"], p, "sleep")
    assert p["location"] == "island"


def test_reject_live_directory_before_writing(tmp_path, monkeypatch):
    import pytest

    db = store.Store(tmp_path)
    db.commit(store.documents(store.founding()))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    monkeypatch.setattr(server, "LAB", True)
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path))
    with pytest.raises(RuntimeError, match="regular world"):
        with TestClient(server.app):
            pass
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
