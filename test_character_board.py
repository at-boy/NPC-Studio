from copy import deepcopy

import server
from test_studio import client, root, W


def test_board_reports_activity_without_transcripts(client, monkeypatch):
    path = W + "/admin/characters"
    board = client.get(path).json()
    assert [r["id"] for r in board["rows"]] == list(server.worlds["default"]["npcs"])
    assert "sessions" not in board and "logs" not in board
    d = deepcopy(server.worlds["default"])
    a, b = list(d["npcs"])[:2]
    npc = d["npcs"][a]
    npc["status"] = "released"
    npc["inventory"] = {"silver": 3}
    d["items"] = {"box": dict(holder="person:"+a), "letter": dict(holder="item:box")}
    d["timeline"] = [dict(npc=a, summary="Move to harbour", at="2027-01-02T10:00:00", failed=True)]
    s = dict(id="sample", status="open", active=[a], players=[], ambient=True)
    d["sessions"] = {"sample": s}

    def row():
        return next(r for r in server.character_board(d)["rows"] if r["id"] == a)

    monkeypatch.setitem(server.tasks, "sample", True)
    assert row()["current"] == "Deciding what to do"
    assert row()["last"]["failed"]
    assert row()["inventory"] == 5
    s.update(ambient=False, active=[a, b], reply_to=b)
    assert row()["current"] == "Listening to " + d["npcs"][b]["name"]
    s["reply_to"] = a
    assert row()["current"].startswith("Preparing a reply")
    d["_remembering"] = {a}
    assert row()["current"] == "Updating memories"
    d["_remembering"].clear()
    s["status"] = "ended"
    npc["condition"]["state"] = "sleeping"
    assert row()["current"] == "Sleeping"
    npc["condition"]["state"] = "awake"
    assert row()["current"] == "Idle"
    monkeypatch.delitem(server.tasks, "sample")
    client.cookies.clear()
    assert client.get(path).status_code == 401


def test_live_quest_totals_distinguish_own_work_and_issued_offers(client):
    d = server.worlds["default"]
    a,b = list(d["npcs"])[:2]
    d["quests"] = {"x":dict(assignee=a, issuer=a, status="active"),
                   "y":dict(assignee=b, issuer=a, status="offered"),
                   "z":dict(assignee=a, issuer="admin", status="completed")}
    def counts():
        return {r["id"]:r["quests"] for r in client.get(W+"/admin/characters").json()["rows"]}
    assert counts()[a] == dict(total=3,active=1)
    assert counts()[b] == dict(total=1,active=0)
    d["quests"]["y"]["status"]="active"
    assert counts()[b]["active"]==1 and counts()[a]["active"]==1
