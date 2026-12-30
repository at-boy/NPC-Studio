"""Integration with the original Bellwater week and a real actor's menu."""
import json
import bellwater
import bellwater_archive
import commissions
import goods
import lore
import quests
from test_bellwater import base


def test_archive(base):
    d = bellwater.enrich(base)
    bellwater_archive.extend(d)
    w = d["world"]
    assert len({c["id"] for c in w["commissions"]}) == 66
    assert len({f["id"] for f in w["facts"]}) == 107
    assert sum(c.get("cross_city", False) for c in w["commissions"]) == 40
    for p in d["npcs"].values():
        p.update(status="released", location="glass")
        assert not lore.met(d, p["id"], dict(kind="confirm", fact="manifest"))
    for q in d["quests"].values():
        q.update(id=q["assignee"], title="Original", index=0, steps=[dict(kind="visit", target="frost")], history=[], issuer="admin")
    w["commissions"] = [commissions.init(d,c,c["id"]) for c in w["commissions"]]
    actor = next(p for p in d["npcs"].values() if p["name"] == "Ada")
    def act(op, title):
        menu = goods.options(d, actor)
        return goods.act(d, actor, next(v for k,v in menu.items() if v["op"]==op and title in k))
    assert not any(q.get("commission")=="crossing" for q in d["quests"].values())
    assert act("read", "Night ferry appeal")["offers"]
    q = next(q for q in d["quests"].values() if q.get("commission")=="crossing")
    assert q["status"]=="offered"
    quests.respond(d, actor["id"], q["id"], "accept")
    assert q["index"]==1
    actor["location"]="hall"
    assert "Folded ferry" not in json.dumps(goods.options(d, actor))
    act("search","this place")
    quests.advance(d)
    assert q["index"]==2
    act("read","Folded ferry")
    quests.advance(d)
    assert q["index"]==3
    assert not lore.met(d,actor["id"],dict(kind="confirm",fact="manifest"))
    assert not any(c["blockers"] for c in commissions.admin(d)["commissions"]
                   if c["giver"]=="discovery" and c["status"]=="available")
