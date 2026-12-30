"""Only committed, visible physical actions count as evidence."""
import json
from copy import deepcopy

import pytest
from fastapi import HTTPException

import commissions
import goods
import life
import lore
import quest_links
import quests
import store


@pytest.fixture
def scene():
    d = store.new_world("default", "Crossroads")
    d.update(items={}, transactions={})
    for actor in ["Ada", "Bram", "Cleo"]:
        p = store.character(actor, "")
        p.update(id=actor, location="", condition={"state": "awake"}, private=False)
        d["npcs"][actor] = p
    d["world"]["facts"] = [
        dict(id="secret", topic="Casting", text="Bronze was replaced.", sources=[]),
        dict(id="story", topic="History", text="The casting was pure.", sources=["Ada"]),
    ]
    writable = goods.definition(dict(name="Page", writable=True))
    stone = goods.definition(dict(name="Stone", portable=False))
    d["world"]["objects"] = [writable, stone]
    book, copy, rock = [goods.create(d, dict(type=k["id"], holder="place:"))["id"]
                        for k in (writable, writable, stone)]
    d["world"]["discoveries"] = [
        dict(kind="read", item=book, facts=["secret"], commissions=["quest"]),
        dict(kind="examine", item=rock, facts=["secret"], commissions=[]),
    ]
    return d, book, copy, rock


def act(d, actor, op, key, **extra):
    result = life.journal(d, d["npcs"][actor], dict(op=op, id=key, **extra))
    quest_links.commit_transfer(d, next(reversed(d["transactions"])))
    quests.advance(d)
    return result


def test_read_controls_learning_and_offer(scene, monkeypatch):
    d, book, copy, rock = scene
    p = d["npcs"]["Bram"]
    calls = []

    def discover(data, actor, commission, item, kind):
        assert lore.met(data, actor, dict(kind="learn", fact="secret"))
        calls.append((actor, commission, item, kind))
        return {"title": "New expedition"}

    monkeypatch.setattr(commissions, "discover", discover, raising=False)
    d["items"][book]["visibility"] = "hidden"
    with pytest.raises(HTTPException):
        act(d, "Bram", "read", book)
    act(d, "Bram", "search", "")
    act(d, "Bram", "inspect", book)
    act(d, "Bram", "take", book)
    assert not calls and not lore.known(d, "Bram")
    view = json.dumps([goods.visible(d, p), goods.options(d, p)])
    assert all(word not in view for word in ("secret", "Bronze", "Casting", "quest"))
    result = act(d, "Bram", "read", book)
    assert calls == [("Bram", "quest", book, "read")]
    assert result["learned"][0]["text"] == "Bronze was replaced."
    assert result["offers"] == ["New expedition"]
    assert lore.known(d, "Bram")[0]["origins"] == 1
    assert not lore.known(d, "Cleo")


def test_no_forged_evidence_and_no_copy_corroboration(scene, monkeypatch):
    d, book, copy, rock = scene
    monkeypatch.setattr(commissions, "discover", lambda *args: None, raising=False)
    with pytest.raises(HTTPException):
        act(d, "Bram", "document", copy, target="secret")
    act(d, "Bram", "write", copy, text="Bronze was replaced.", fact="secret", origins=["Ada"])
    act(d, "Cleo", "read", copy)
    assert not lore.known(d, "Cleo")
    act(d, "Bram", "read", book)
    act(d, "Bram", "document", copy, target="secret", origins=["Ada"], text="lie")
    entries = act(d, "Cleo", "read", copy)["entries"]
    assert entries[-1]["text"] == "Bronze was replaced."
    assert "origins" not in entries[-1]
    act(d, "Cleo", "read", book)
    assert not lore.met(d, "Cleo", dict(kind="confirm", fact="secret"))
    assert lore._origins(d, "Cleo")["secret"] == {"item:" + book}
    act(d, "Cleo", "examine", rock)
    assert lore.met(d, "Cleo", dict(kind="confirm", fact="secret"))
    assert not lore.met(d, "Bram", dict(kind="confirm", fact="secret"))


def test_document_objectives_and_delivery(scene, monkeypatch):
    d, book, copy, rock = scene
    monkeypatch.setattr(commissions, "discover", lambda *args: None, raising=False)
    steps = [dict(kind="locate", item=book), dict(kind="read", item=book),
             dict(kind="examine", item=rock), dict(kind="document", item=copy, fact="secret"),
             dict(kind="publish", item=copy, fact="secret", target=""),
             dict(kind="deliver_document", item=copy, target="Cleo")]
    d["items"][book]["visibility"] = "hidden"
    q = quests.create(d, "admin", dict(title="Prove", assignee="Bram", steps=steps))
    quests.respond(d, "Bram", q["id"], "accept")
    assert q["index"] == 0
    act(d, "Bram", "search", "")
    assert q["index"] == 1
    act(d, "Ada", "search", "")
    act(d, "Ada", "read", book)
    assert q["index"] == 1
    act(d, "Bram", "read", book)
    act(d, "Bram", "examine", rock)
    assert q["index"] == 3
    act(d, "Bram", "take", copy)
    act(d, "Bram", "document", copy, target="secret")
    assert q["index"] == 4
    act(d, "Bram", "place", copy)
    assert q["index"] == 5
    act(d, "Bram", "take", copy)
    act(d, "Bram", "give", copy, target="Ada")
    assert q["index"] == 5
    act(d, "Ada", "give", copy, target="Bram")
    act(d, "Bram", "give", copy, target="Cleo")
    assert q["status"] == "completed"


def test_revalidation_privacy_and_archive(scene):
    d, book, copy, rock = scene
    d["world"]["facts"][0]["archived"] = True
    d["world"]["discoveries"][0]["commissions"] = []
    act(d, "Bram", "read", book)
    assert not lore.known(d, "Bram")
    act(d, "Ada", "document", copy, target="story")
    act(d, "Bram", "read", copy)
    p = d["npcs"]["Bram"]
    assert any(v["op"] == "document" for v in goods.options(d, p).values())
    p["private"] = True
    assert "History" not in str(goods.options(d, p))
    for step in (dict(kind="read", item=rock), dict(kind="document", item=copy, fact="secret"),
                 dict(kind="deliver_document", item=book, target="Bram"),
                 dict(kind="publish", item=copy, target="missing", fact="story")):
        before = deepcopy(d)
        with pytest.raises(HTTPException):
            quests._step(d, step, "Bram", "admin")
        assert before == d


def test_npc_choice_revalidates_location_and_uses_private_result(scene):
    d, book, copy, rock = scene
    p = d["npcs"]["Bram"]
    life.initialize(d)
    s = dict(players=[], active=["Bram"], public=False, ambient=True)
    view = dict(options={}, scene={})
    life.options(d, deepcopy(p), s, ["Bram"], view)
    assert "Bronze" not in str(view) and "Casting" not in str(view)
    selection = next((op, body) for op, body in view["options"].values()
                     if op == "item" and body["op"] == "examine" and body["id"] == rock)
    d["items"][rock]["holder"] = "place:elsewhere"
    with pytest.raises(HTTPException):
        life.apply(d, p, s, *selection, {})
    assert not lore.known(d, "Bram")
    d["items"][rock]["holder"] = "place:"
    life.apply(d, p, s, *selection, {})
    assert "Bronze was replaced" in p["observation"]["text"]
    assert not lore.known(d, "Cleo")


def test_secret_instance_survives_conversion_and_npc_journal(scene):
    d, book, copy, rock = scene
    d["items"][book]["title"] = "Secret name"
    q = quests.create(d, "admin", dict(title="Learn", assignee="Ada", steps=[
        dict(kind="document", item=copy, fact="secret"), dict(kind="read", item=book)]))
    d["items"][book]["visibility"] = "hidden"
    entry = quest_links.journals(d, "Ada")
    assert "Secret name" not in str(entry) and "Bronze" not in str(entry)
    assert "secret" not in str(quest_links.describe(d, q["steps"][0], set(), "Ada"))
    for item in (book, copy):
        assert not any(row["op"] == "withdraw" and row["id"] == item
                       for row in goods.options(d, d["npcs"]["Ada"]).values())


def test_archive_keeps_history_and_prevents_reissue(scene):
    d, book, copy, rock = scene
    d["world"]["facts"][1]["archived"] = True
    assert lore.known(d, "Ada")[0]["id"] == "story"
    with pytest.raises(HTTPException):
        lore.validate_step(d, dict(kind="learn", fact="story"), "Bram")
    s = dict(id="talk", active=["Ada", "Bram"], players=[], location="", status="open")
    assert not any(row["target"]["fact"] == "story" for row in lore.choices(d, "Ada", s))


def test_stale_copy_cannot_publish_or_teach_revised_claim(scene):
    d, book, copy, rock = scene
    act(d, "Ada", "take", copy)
    act(d, "Ada", "document", copy, target="story")
    d["world"]["facts"][1]["text"] = "The casting was diluted."
    act(d, "Ada", "place", copy)
    old = act(d, "Bram", "read", copy)
    assert old["entries"][0]["text"] == "The casting was pure."
    assert not lore.known(d, "Bram")
    assert not any(e["kind"] == "publish" for e in lore._events(d))
    act(d, "Ada", "document", copy, target="story")
    assert act(d, "Bram", "read", copy)["learned"][0]["text"] == "The casting was diluted."
    assert any(e["kind"] == "publish" for e in lore._events(d))


def test_new_assignment_requires_current_text_evidence(scene):
    d, book, copy, rock = scene
    p = d["npcs"]["Ada"]
    act(d, "Ada", "document", copy, target="story")
    steps = [dict(kind="document", item=copy, fact="story"),
             dict(kind="publish", item=copy, fact="story", target="")]
    assert all(quests._state_met(d, p, step) for step in steps)
    d["world"]["facts"][1]["text"] = "The casting was diluted."
    assert not any(quests._state_met(d, p, step) for step in steps)
    q = quests.create(d, "admin", dict(title="Correct it", assignee="Ada", steps=steps))
    quests.respond(d, "Ada", q["id"], "accept")
    assert q["index"] == 0
    act(d, "Ada", "document", copy, target="story")
    assert q["status"] == "completed"
