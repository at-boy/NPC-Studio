"""Administrator-authored work, distributed through actual offers and conversations."""
from copy import deepcopy
from datetime import datetime
import lore
import quests
import roads
from domain import person, require, text
from store import uid


def hours(d):
    w = d["world"]
    if w.get("experiment"):
        return w["experiment"]["hours"]
    if "commission_epoch" not in w:
        return 0
    return (roads.world_now(w) - datetime.fromisoformat(w["commission_epoch"])).total_seconds() / 3600


def catalogue(d):
    return {c["id"]: c for c in d["world"].get("commissions", [])}


def records(d, c):
    return [q for q in d.get("quests", {}).values() if q.get("commission") == c["id"]]


def init(d, raw, key):
    """Validate all templates before publishing. Seed references can point forward."""
    require(isinstance(raw, dict), "Invalid commission")
    giver = text(raw.get("giver"), 80, True)
    require(giver in ("admin", "discovery") or d["npcs"].get(giver, {}).get("status") == "released",
            "Choose a released NPC, discovery or the administrator")
    policy = raw.get("policy", "first")
    require(policy in ("first", "individual", "cooperative"), "Invalid distribution")
    candidates = raw.get("eligible", [])
    require(isinstance(candidates, list) and all(isinstance(k, str) and quests.can_receive(d,k) and k != giver
            for k in candidates) and len(set(candidates)) == len(candidates), "Invalid recipient list")
    audience = raw.get("audience", "any")
    require(audience in ("any", "npc", "player"), "Invalid audience")
    limit = raw.get("limit", 1)
    require(type(limit) is int and 1 <= limit <= 100 and (policy != "first" or limit == 1)
            and (policy != "cooperative" or limit >= 2), "Invalid recipient limit")
    if giver == "admin":
        require(policy == "individual" and len(candidates) == limit,
                "Direct assignments require one slot per selected recipient")
    starts, expires = raw.get("starts", 0), raw.get("expires", 168)
    require(all(type(x) in (float,int) and 0 <= x <= 10**8 for x in (starts, expires))
            and starts < expires, "Choose a valid window of world hours")
    requires = raw.get("requires", [])
    require(isinstance(requires, list) and all(isinstance(x,str) and x != key and x in catalogue(d)
            for x in requires), "Choose existing prerequisites")
    required = raw.get("required", False)
    require(type(required) is bool, "Invalid distribution obligation")
    qualification = text(raw.get("qualification") or "", 80)
    require(not qualification or any(f["id"] == qualification and not f.get("archived") for f in d["world"].get("facts", [])),
            "Unknown qualifying information")
    steps = raw.get("steps")
    require(isinstance(steps,list) and 1 <= len(steps) <= 24,"Enter 1 to 24 steps")
    require(all(isinstance(s,dict) and isinstance(s.get("kind"),str)
                and isinstance(s.get("target",""),str) and isinstance(s.get("commission",""),str)
                for s in steps), "Invalid objective")
    reward = quests.reward_spec(d, raw.get("reward"), "")
    c = dict(id=key, title=text(raw.get("title"),160,True), chain=text(raw.get("chain",""),120),
             giver=giver, eligible=candidates, audience=audience, policy=policy, limit=limit,
             starts=starts, expires=expires, requires=requires, required=required,
             qualification=qualification, reward=reward, steps=steps)
    # Reject assignments that would require self-delivery or an unavailable reward.
    if raw.get("cross_city"):
        cities={"glass","reed","cinder","frost"}
        require(len({s.get("target") for s in steps if isinstance(s,dict) and s.get("kind")=="visit"
                     and s.get("target") in cities})>=2 and policy!="cooperative","Invalid journey")
        c["cross_city"]=True
    valid = [k for k in (candidates or [*d["npcs"], *d["users"]]) if eligible(d,c,k,False)]
    if not valid and not candidates and audience != "npc":
        valid = ["future-player"]
    require(len(valid) >= (limit if candidates or audience=="npc" else 1),
            "Check eligibility, recipient count and delivery targets")
    c["steps"] = [quests._step(d,s,valid[0],"admin") for s in steps]
    return c


def create(d, raw):
    c = init(d,raw,uid())
    w = d["world"]
    w.setdefault("commission_epoch", roads.world_now(w).isoformat())
    w.setdefault("commissions", []).append(c)
    return c


def eligible(d, c, key, check_fact=True):
    if (key == c["giver"] or (c["eligible"] and key not in c["eligible"])
            or not quests.can_receive(d,key) or d["npcs"].get(key,{}).get("status","released") != "released"):
        return False
    if c.get("audience","any") not in ("any","npc" if key in d["npcs"] else "player"):
        return False
    if c.get("qualification") and check_fact and not lore.met(d,key,dict(kind="learn",fact=c["qualification"])):
        return False
    if (c.get("reward") or {}).get("via") == "person:" + key:
        return False
    return all(isinstance(s,dict) and key not in (s.get("target"),s.get("other"))
               and (s.get("kind")!="recruit" or catalogue(d).get(s.get("commission"),{}).get("giver")==key)
               for s in c["steps"])


def accepted(rows):
    return [q for q in rows if q["status"] in ("active","completed")]


def satisfied(d,c):
    count = sum(q["status"]=="completed" for q in records(d,c))
    return count >= c["limit"]


def status(d,c):
    rows = records(d,c)
    enrolled = accepted(rows)
    if sum(q["status"]=="completed" for q in enrolled) >= c["limit"]:
        return "completed"
    if len(enrolled) >= c["limit"]:
        return "active"
    if hours(d) >= c["expires"]:
        return "expired"
    if hours(d) < c["starts"]:
        return "scheduled"
    book = catalogue(d)
    if any(not satisfied(d,book[k]) for k in c["requires"]):
        return "blocked"
    return "available"


def can_offer(d,c,key):
    return (status(d,c)=="available" and eligible(d,c,key)
            and not any(q["assignee"]==key for q in records(d,c)))


def offer(d, actor, key, target):
    c = catalogue(d).get(key)
    require(c and actor != "discovery" and actor == c["giver"] and can_offer(d,c,target), "Commission unavailable",409)
    require(actor=="admin" or quests._together(d,actor,target),"Meet the recipient first",409)
    return _issue(d, c, target)


def discover(d, actor, key, item, kind):
    """Offer only at the point of a committed encounter. No automatic enrollment."""
    c = catalogue(d).get(key)
    if not c or c["giver"] != "discovery" or not can_offer(d, c, actor):
        return None
    if not any(row["item"] == item and row["kind"] == kind and key in row["commissions"]
               for row in d["world"].get("discoveries", [])):
        return None
    q = _issue(d, c, actor)
    q["discovery"] = item
    quests._record(q, "Discovered by " + ("reading" if kind == "read" else "examination"), item)
    return q


def _issue(d, c, target):
    actor, key = c["giver"], c["id"]
    q = quests.create(d,"admin", dict(c,assignee=target))
    q.update(commission=key,issuer=actor,policy=c["policy"],chain=c["chain"],cross_city=c.get("cross_city",False))
    quests._record(q,"Commission offered · "+c["title"])
    if actor=="admin" and target in d["npcs"]:
        q.update(assigned=True,status="active")
        quests._record(q,"Assigned by administrator")
        quests._advance(d,q,[])
    return q


def guard_accept(d,q):
    if q.get("commission"):
        c=catalogue(d)[q["commission"]]
        require(status(d,c)=="available" and eligible(d,c,q["assignee"]),
                "Commission no longer accepting recipients",409)
    if q.get("parent"):
        require(current_parent(d,q),"Parent step changed",409)


def cancel(q, reason):
    q["status"]="cancelled"
    quests._record(q,reason)


def can_delegate(d,q):
    if q["status"]!="active" or q.get("parent") or q.get("policy")=="cooperative":
        return False
    step=q["steps"][q["index"]]
    if step["kind"]=="visit" and q.get("cross_city"):
        return False
    return (step["kind"] in ("visit","deliver","message","introduce","inform","report")
            and not step.get("delivered") and not any(
            t.get("parent")==q["id"] and t.get("parent_index")==q["index"]
            and t["status"] in ("offered","active","completed") for t in d["quests"].values()))


def delegate(d, actor, key, index, target):
    q=d["quests"].get(key)
    require(q and q["assignee"]==actor and type(index) is int and index==q["index"]
            and can_delegate(d,q),"Step unavailable for delegation",409)
    target=text(target,80,True)
    require(target!=actor and quests._together(d,actor,target),"Meet a different helper first",409)
    step=q["steps"][index]
    require(target not in (step.get("target"), step.get("other")), "Choose another helper")
    # The helper receives only this task. No authority to create or copy the parent's reward.
    child=quests.create(d,"admin",dict(title="Help "+person(d,actor)["name"]+" · "+step["kind"],
                                      steps=[step],assignee=target))
    child.update(parent=key,parent_index=index,issuer=actor)
    quests._record(q,"Offered step to "+person(d,target)["name"],child["id"])
    return child


def current_parent(d,child):
    parent=d["quests"][child["parent"]]
    return (parent["status"]=="active" and parent["index"]==child["parent_index"]
            and not parent["steps"][parent["index"]].get("delivered"))


def sync(d):
    """Close stale offers and issue due administrator work. Never issue an NPC offer here."""
    for q in list(d.setdefault("quests",{}).values()):
        if not q.get("parent"):
            continue
        if not current_parent(d,q):
            if q["status"] in ("active","offered"):
                cancel(q,"Original step no longer available")
        elif q["status"]=="completed":
            parent=d["quests"][q["parent"]]
            parent["index"]+=1
            quests._record(parent,"Helper completed step "+str(parent["index"]),q["id"])
            quests._advance(d,parent,[])
    for c in d["world"].get("commissions",[]):
        current=status(d,c)
        if current in ("completed","expired","active"):
            for q in records(d,c):
                if q["status"]=="offered" or (current=="expired" and c["policy"]=="cooperative"
                                                 and q["status"]=="active"):
                    cancel(q,"Recruitment closed · "+current)
        elif current=="available" and c["giver"]=="admin":
            for key in c["eligible"]:
                load=sum(q["assignee"]==key and q["status"] in ("active","offered")
                         for q in d["quests"].values())
                if load<3 and can_offer(d,c,key):
                    offer(d,"admin",c["id"],key)


def advance_team(d,c,events):
    """Share one verified step ledger among consenting teammates; pay each once."""
    team=accepted(records(d,c))
    if len(team)<c["limit"]:
        return
    active=[q for q in team if q["status"]=="active"]
    if not active:
        return
    lead=active[0]
    for q in active:
        # A committed action can prove only its actor's contribution.
        quests._advance(d,lead,events,contributor=q["assignee"])
        if lead["index"]==len(lead["steps"]):
            break
    for q in active:
        if q is not lead:
            q["steps"]=deepcopy(lead["steps"])
            if q["index"]!=lead["index"]:
                q["index"]=lead["index"]
                quests._record(q,f"Team reached step {q['index']}")
        if q["index"]==len(q["steps"]):
            quests._pay(d,q,q.get("reward"))
            q["status"]="completed"
            quests._record(q,"Team completed quest")


def add_choices(d,p,world,ids,session):
    key=p["id"]
    menu=world["options"]
    private=not session.get("public")
    targets=[i for i in ids if i!=key] if private else []
    if p.get("private") and not (len(targets)==1 or (session.get("ambient") and len(ids)==1)):
        return
    def add(label,op,value):
        while label in menu:
            label+=" ·"
        menu[label]=(op,value)
    notices=[]
    work=[c for c in d["world"].get("commissions",[]) if c["giver"]==key and status(d,c)=="available"]
    if p.get("private") and targets:
        work=[c for c in work if can_offer(d,c,targets[0])]
    offset=p.get("quest_cursor",0)%max(1,len(work))
    ordered=work[offset:]+work[:offset]
    ordered.sort(key=lambda c:not any(can_offer(d,c,i) for i in targets))
    for c in ordered[:3]:
        willing=[i for i in targets if can_offer(d,c,i)]
        names=[person(d,i)["name"] for i in c["eligible"]
               if (not p.get("private") or not targets or i in targets)
               and not any(q["assignee"]==i for q in records(d,c))]
        notices.append(dict(title=c["title"],distribution="required duty" if c.get("required") else "optional",
                            recipients=names[:8] if c["eligible"] else c.get("audience","any"),
                            policy=c["policy"],reward=quests.reward_label(c.get("reward"))))
        for i in willing[:4]:
            add("Offer commission · "+c["title"]+" to "+person(d,i)["name"],"commission",(c["id"],i))
    if notices:
        p["physical"]["commissions"]=notices
    if not targets or p.get("private"):
        return
    for q in [q for q in d.get("quests",{}).values() if q["assignee"]==key and can_delegate(d,q)][:3]:
        step=q["steps"][q["index"]]
        for i in targets[:3]:
            if quests.can_receive(d,i) and i not in (step.get("target"),step.get("other")):
                add("Delegate "+step["kind"]+" · "+q["title"]+" to "+person(d,i)["name"],
                    "delegate",(q["id"],q["index"],i))


def admin(d):
    info=lore.admin(d)
    info.update(hours=round(hours(d),3),commissions=[],mysteries=d["world"].get("mysteries",[]))
    book=catalogue(d)
    links = d["world"].get("discoveries", [])
    for c in book.values():
        rows=records(d,c)
        state=status(d,c)
        blockers=[]
        if state=="blocked":
            blockers.extend("Waiting for "+book[k]["title"] for k in c["requires"] if not satisfied(d,book[k]))
        if state=="scheduled":
            blockers.append(f"Opens at hour {c['starts']}")
        if state=="available":
            if c["giver"]=="admin" and any(sum(q["assignee"]==i and q["status"] in ("offered","active")
                    for q in d.get("quests",{}).values())>=3 for i in c["eligible"] if can_offer(d,c,i)):
                blockers.append("Waiting for space in the recipient’s journal")
            if not any(can_offer(d,c,k) for k in [*d["npcs"],*d["users"]]):
                blockers.append("No eligible new recipients")
            if c["policy"]=="cooperative":
                blockers.append(f"Team · {len(accepted(rows))} of {c['limit']} accepted")
        if state not in ("completed","expired"):
            if c["giver"] == "discovery" and not any(c["id"] in a["commissions"] for a in links):
                blockers.append("Attach this opportunity to a readable document or an object to examine")
            blockers.extend(quests._warnings(d,dict(issuer=c["giver"],assignee=c["giver"],index=0,steps=c["steps"])))
            for step in c["steps"]:
                if step.get("fact"):
                    f=next((x for x in info["facts"] if x["id"]==step["fact"]),None)
                    originals = {a["item"] for a in links if step["fact"] in a["facts"]}
                    if not f or not (f.get("holders") or originals):
                        blockers.append("No known source · "+step.get("topic",step["fact"]))
                    elif step["kind"]=="confirm" and len(f["sources"]) + len(originals) < 2:
                        blockers.append("Needs two independent sources · "+f["topic"])
        info["commissions"].append(dict(c,status=state,blockers=blockers,issued=[q["id"] for q in rows]))
    return info
