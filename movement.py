"""Private, per-world physical history. Inference never receives this ledger."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import roads


def positions(d):
    w = d["world"]
    places = roads._places(w)
    active = roads._active(w)
    kinds = {o["id"]: o["name"] for o in w["objects"]}
    people = {**d["npcs"], **d["users"]}
    items = d.get("items", {})
    rows = {}

    def place_name(key):
        if not key:
            return "Town Square" if w.get("experiment") else w["name"]
        return places.get(key, {}).get("name", "Unknown location")

    def spot(site):
        path, seen = [], set()
        while site not in seen:
            seen.add(site)
            path.append([site, place_name(site)])
            if site in active:
                trip = active[site]
                return dict(path=path[::-1], voyage={k: trip[k] for k in ("origin", "destination", "start", "end")},
                            passage=place_name(trip["origin"]) + " → " + place_name(trip["destination"]))
            parent = places.get(site, {}).get("parent")
            if not parent:
                break
            site = parent
        return dict(path=path[::-1])

    def title(item):
        return item.get("title") or kinds.get(item["type"], "Unknown object")

    for key, loc in places.items():
        if loc.get("vehicle"):
            rows["vehicle:"+key] = dict(kind="Vehicle", name=loc["name"], **spot(key))
    for key, p in people.items():
        if p.get("status", "released") == "draft":
            continue
        where = spot(p.get("location", ""))
        rows["person:"+key] = dict(kind="NPC" if key in d["npcs"] else "Player", name=p["name"], **where)
        for t, qty in p.get("inventory", {}).items():
            if qty:
                rows["stock:"+key+":"+t] = dict(kind="Supply", name=kinds.get(t, "Supply"), qty=qty,
                    carriers=[["person:"+key, p["name"]]], **where)
    for key, item in items.items():
        holder = item["holder"]
        chain, seen = [], set()
        while holder.startswith("item:") and holder not in seen and holder[5:] in items:
            seen.add(holder)
            outer = items[holder[5:]]
            chain.append([holder, title(outer)])
            holder = outer["holder"]
        if holder.startswith("person:") and holder[7:] in people:
            carrier = people[holder[7:]]
            chain.append([holder, carrier["name"]])
            where = spot(carrier.get("location", ""))
        elif holder.startswith("place:"):
            where = spot(holder[6:])
        else:
            where = dict(path=[[None,"Unknown location"]])
        rows["item:"+key] = dict(kind="Object", name=title(item), carriers=chain[::-1], **where)
    return rows


def signature(row):
    if row is not None:
        return ([x[0] for x in row["path"]], [x[0] for x in row.get("carriers", [])],
                row.get("qty"), row.get("voyage"))


def capture(d, cause="Update", stamp=None):
    """Snapshot at physical action boundaries and commit deltas with the world."""
    w = d["world"]
    if "clock_real" not in w:
        return
    at = (stamp or roads.world_now(w)).astimezone(ZoneInfo(w["timezone"])).isoformat()
    after = positions(d)
    if "movements" not in d:
        d["movements"] = dict(start=at, timeline_start=len(d.get("timeline", [])),
                              prior_trips=[dict(j) for j in w.get("journeys", [])], current=after, count=0)
        d["traces"] = []
        return
    ledger = d["movements"]
    before = ledger["current"]
    if before == after:
        return
    real = datetime.now(timezone.utc).isoformat()
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if signature(old) == signature(new):
            continue
        action = cause
        if new and new.get("voyage") and not (old or {}).get("voyage"):
            action = "Departure" if old else "Added aboard"
        elif old and old.get("voyage") and new and not new.get("voyage"):
            action = "Arrival"
        elif action == "Update":
            if not old:
                action = "Added"
            elif not new:
                action = "Removed"
            elif old.get("qty") != new.get("qty"):
                action = "Quantity changed"
            elif old.get("carriers") != new.get("carriers"):
                action = "Transferred"
            else:
                action = "Moved"
        ledger["count"] += 1
        d["traces"].append(dict(seq=ledger["count"], at=at, real=real, subject=key, cause=action,
                                origin=old, destination=new))
    ledger["current"] = after


def tick(d):
    return roads.tick(d["world"], lambda cause, at: capture(d, cause, at))


def view(d, since=0):
    """Only admins may retrieve the history, including concealed objects."""
    w = d["world"]
    ledger = d["movements"]
    previous = []
    if not since:
        # Keep older observations separate. A vehicle's parent today is not evidence
        # of its position then, so show the recorded endpoints without ancestry.
        places = roads._places(w)
        def label(site):
            if site == "":
                return "Town Square" if w.get("experiment") else w["name"]
            return places.get(site, {}).get("name", "Former location")
        for e in d.get("timeline", [])[:ledger["timeline_start"]]:
            if (e.get("npc") and not e.get("failed") and "destination" in e and "location" in e
                    and e["location"] != e["destination"]):
                previous.append(dict(at=e["at"], subject="person:"+e["npc"], cause="Earlier activity",
                    origin=dict(path=[[e["location"],label(e["location"])]]),
                    destination=dict(path=[[e["destination"],label(e["destination"])]])))
        for trip in ledger["prior_trips"]:
            key = "vehicle:" + trip["vehicle"]
            start, end = trip["origin"], trip["destination"]
            voyage = {k: trip[k] for k in ("origin", "destination", "start", "end")}
            passage = dict(path=[[trip["vehicle"], label(trip["vehicle"])]], voyage=voyage,
                           passage=label(start)+" → "+label(end))
            previous.append(dict(at=trip["start"], subject=key, cause="Earlier departure",
                                 origin=dict(path=[[start,label(start)]]), destination=passage))
            if trip.get("arrived"):
                previous.append(dict(at=trip["end"], subject=key, cause="Earlier arrival",
                                     origin=passage, destination=dict(path=[[end,label(end)]])))
        previous.sort(key=lambda row: datetime.fromisoformat(row["at"]))
    return dict(start=ledger["start"], current=ledger["current"], count=ledger["count"],
                earlier=previous, events=d["traces"][since:],
                at=roads.world_now(w).astimezone(ZoneInfo(w["timezone"])).isoformat(),
                places=w["locations"], routes=list({(r["origin"],r["destination"],r["vehicle"]):r
                    for r in w.get("routes", [])}.values()), timezone=w["timezone"])
