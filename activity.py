"""Append world-time evidence alongside the atomic state update it describes."""

from zoneinfo import ZoneInfo
import roads
import sky
import community
from domain import message
from store import uid


def local(w):
    return (
        roads.world_now(w)
        .astimezone(ZoneInfo(w["timezone"]))
        .isoformat(timespec="seconds")
    )


def record(
    d, kind, summary, outcome="", *, p=None, location=None, log="", session="", **extra
):
    row = dict(
        id=uid(),
        at=local(d["world"]),
        kind=kind,
        summary=summary,
        outcome=outcome,
        npc=p["id"] if p else "",
        location=location if location is not None else (p or {}).get("location", ""),
        log=log,
        session=session,
        **extra,
    )
    d.setdefault("timeline", []).append(row)
    return row


def place(w, key):
    return next(
        (l["name"] for l in w["locations"] if l["id"] == key),
        "Town Square" if w.get("experiment") else w["name"],
    )


def result(d, p, s, choice, start, log, error=""):
    op, target = choice["selected"]
    w = d["world"]
    kinds = dict(
        reward="Quest reward",
        lore="Knowledge", commission="Commission", delegate="Delegation",
        quest="Quest",
        quest_offer="Quest",
        move="Movement",
        depart="Travel",
        private="Conversation",
        sleep="Sleep",
        rest="Rest",
        rise="Rest",
        item="Object",
        suggest="Proposal",
        wake="Sleep",
        invite="Visit",
        dismiss="Visit",
    )
    kind = kinds.get(op, "Conversation" if not s.get("ambient") else "Free turn")
    summary = choice.get("travel") or "Stay"
    outcome = "Stayed in place" if op == "stay" else "Completed"
    if op == "private":
        outcome = "Started a private conversation"
    if op == "item":
        outcome = p.get("observation", {}).get("text", "").split("\n")[0]
    elif op == "sleep":
        outcome = "Sleeping at " + place(w, p["location"])
        if choice.get("wake_reason"):
            outcome += "\nWake plan: " + choice["wake_reason"]
    elif op == "move":
        outcome = "Arrived at " + place(w, p["location"])
    elif op == "depart":
        outcome = "Journey started"
    elif op == "suggest":
        outcome = "Awaiting administrator review"
    if choice.get("market"):
        outcome = choice["market"]
        summary = "Trade"
        kind = "Trade"
    if op in ("invite", "dismiss", "wake") and not error:
        other = (d["npcs"] if op == "wake" else d["users"])[target]["name"]
        outcome = {
            "invite": "Invited ",
            "dismiss": "Ended visit of ",
            "wake": "Requested a wake check for ",
        }[op] + other
    if error:
        outcome = "Not completed · " + error
    if choice.get("disclosed"):
        outcome += " · Shared account · " + choice["disclosed"]
    if choice.get("share_error"):
        outcome += " · Disclosure failed · " + choice["share_error"]
    details = [outcome]
    if choice.get("speech"):
        details.append("Said: " + choice["speech"])
    if choice.get("action"):
        details.append("Gesture: " + choice["action"])
    if (
        choice.get("relationship_id") in s["active"] + s["players"]
        and choice.get("relationship")
        and choice["relationship_id"] != p["id"]
    ):
        details.append("Relationship updated")
    if choice.get("goal"):
        details.append("Goal updated")
    return record(
        d,
        kind,
        summary,
        "\n".join(details),
        p=p,
        location=start,
        destination=p["location"],
        log=log,
        session=s["id"],
        operation=op,
        failed=bool(error),
        item_op=target["op"] if op == "item" else "",
    )


def narration_draft(d, s, p, before):
    """Freeze the audience before inference. Nothing is published until validation."""
    draft = dict(s, witnesses=[], messages=[])
    message(draft, p)
    community.record(d, draft, 0)
    return before, draft["messages"][0]


def publish_narration(s, row, draft, text):
    before, draft = draft
    # Attach to the speaker's own line, or insert before any departure notice.
    for index, m in enumerate(s["messages"][before:], before):
        if m["sender"] != row["npc"]:
            continue
        if m["speech"]:
            m["action"] = text
            break
        draft["action"] = text
        s["messages"].insert(index, draft)
        for key, end in s["departures"].items():
            if end > index:
                s["departures"][key] += 1
        break
    else:
        draft["action"] = text
        s["messages"].append(draft)
    row["narration"] = text
    row["outcome"] += "\nNarration: " + text


def snapshot(d, busy):
    """Allowlist observable facts. Never send text from models, items, or private logs."""
    w = d["world"]
    residents = [
        dict(
            id=k,
            name=p["name"],
            portrait=p["portrait"]
            if p["portrait"].startswith("/static/portraits/")
            else "/static/portraits/1.svg",
            role=p["description"],
            location=p["location"],
            state=p["condition"]["state"],
            fatigue=round(p["condition"]["fatigue"]),
            busy=k in busy,
        )
        for k, p in d["npcs"].items()
        if p.get("status") == "released"
    ]
    feed = []
    for row in d.get("timeline", []):
        item = {
            k: row[k]
            for k in ("at", "npc", "id", "location", "destination", "kind")
            if k in row
        }
        op = row.get("operation")
        summary = row["kind"]
        if op == "item":
            summary = "Object · " + row["item_op"].capitalize()
        elif op == "stay":
            summary = "Stayed in place"
        elif op == "private":
            summary = "Private conversation"
        elif op == "move":
            summary = (
                "Moved to " + place(w, row["destination"])
                if not row.get("failed")
                else "Attempted move"
            )
        elif op:
            summary = op.capitalize()
        elif row["kind"] in (
            "Sleep",
            "Rest",
            "Travel",
            "Memory review",
            "Experiment",
            "Movement",
        ):
            summary = row["summary"]
        item.update(
            summary=summary,
            outcome="Not completed" if row.get("failed") else "",
        )
        feed.append(item)
    return dict(
        experiment={
            k: w["experiment"][k]
            for k in ("start", "hours", "duration", "status", "step")
        },
        now=local(w),
        sky=sky.phase(w, roads.world_now(w)),
        residents=residents,
        places=[dict(id="", name="Town Square")]
        + [dict(id=l["id"], name=l["name"]) for l in w["locations"]],
        timeline=feed,
    )
