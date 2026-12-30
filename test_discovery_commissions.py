import pytest
from fastapi import HTTPException
import commissions
import quests
import quest_links
from test_quests import d
from test_commissions import setup


def test_discovery_is_private_optional_and_repeat_safe(d):
    c = setup(d, giver="discovery", eligible=[], starts=1)
    d["world"]["discoveries"] = [dict(kind="read", item="book", facts=[], commissions=[c["id"]])]
    def reveal(actor, kind="read"):
        return commissions.discover(d, actor, c["id"], "book", kind)
    quests.advance(d)
    assert not reveal("mira")
    d["world"]["experiment"]["hours"] = 1
    assert not reveal("mira", "examine")
    assert not d["quests"]
    with pytest.raises(HTTPException):
        commissions.offer(d, "discovery", c["id"], "mira")
    q = reveal("mira")
    assert q["status"] == "offered" and q["discovery"] == "book"
    assert not reveal("mira") and not quests.visible(d, "trix")
    p = dict(d["npcs"]["mira"], physical={})
    w = dict(options={})
    quest_links.add_choices(d, p, w, ["mira"], dict(ambient=True))
    assert ("quest", (q["id"], "accept")) in w["options"].values()
    quests.respond(d, "mira", q["id"], "decline")
    assert not reveal("mira")
    other = reveal("trix")
    quests.respond(d, "trix", other["id"], "accept")
    assert not reveal("rowan")


def test_discovery_checks_eligibility_and_link(d):
    c = setup(d, giver="discovery", eligible=["rowan"], audience="npc")
    assert any("attach" in b.lower() for b in commissions.admin(d)["commissions"][0]["blockers"])
    d["world"]["discoveries"] = [dict(kind="examine", item="stone", facts=[], commissions=[c["id"]])]
    for k in ("trix", "elin"):
        assert not commissions.discover(d, k, c["id"], "stone", "examine")
    assert commissions.discover(d, "rowan", c["id"], "stone", "examine")
