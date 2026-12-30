import pytest
import server
from test_studio import client, root, W, wait


@pytest.mark.parametrize("reason,turns", [("leave", 5), ("leave", 8), ("rest", 3)])
def test_alternation(client, monkeypatch, reason, turns):
    seen = []
    world = server.worlds["default"]["world"]
    world["conversation_limit"] = 6

    async def speak(n, w, people, items, s, *args):
        seen.append((n["name"], [m["speech"] for m in s["messages"] if m["speech"]]))
        action = "Talk privately to Rowan Flint" if s.get("ambient") else "Stay"
        if reason == "rest" and len(seen) == turns:
            action = "Rest here for a while"
        return dict(travel=action, speech=str(len(seen)), action="",
                    leave=reason=="leave" and len(seen)==turns)

    async def narrate(p,facts,*args):
        assert len([k for k in facts if k.startswith("voice")]) == int(len(seen)>1)
        return dict(keep=[], belief="", narration="Gesture "+str(len(seen)))

    monkeypatch.setattr(server.engine,"decide",speak)
    monkeypatch.setattr(server.experience,"select",narrate)
    sid=client.post(W+"/admin/think",json={}).json()["id"]
    s=wait(client,sid)
    assert s["status"]=="ended" and not s["error"]
    assert s["round"]==turns and s["max_rounds"]==0
    for i,(name,history) in enumerate(seen):
        assert name==("Mira Vale" if i%2==0 else "Rowan Flint")
        assert history==[str(x+1) for x in range(i)]
    assert [m["action"] for m in s["messages"] if m["speech"]]==["Gesture "+str(i+1) for i in range(turns)]
