"""Private dialogue evidence. Never execute, rank or change a character's options."""
from collections import Counter
import json
import re


BUDGET = 1100  # UTF-8 bytes including keys. Conversation history never grows the prompt indefinitely.


def _size(obj):
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


def _private_pair(s, pair):
    return (not any(s.get(k) for k in ("public", "narrator", "players", "user", "ambient", "room"))
            and set(s.get("npcs", [])) == pair)


def _shared(s, pair):
    messages = s.get("messages", [])
    stop = min([len(messages)] + [s.get("departures", {}).get(k, len(messages)) for k in pair])
    return [m for m in messages[max(0, stop-24):stop] if m.get("sender") in pair
            and ("heard" not in m or pair <= set(m["heard"]) | {m["sender"]})]


def _wording(text):
    # Literal English cues, never a judgment about intent, acceptance or fulfilment.
    cues = ("?", "i promise", "i will ", "i'll ", "i’ll ", "i offer", "i can ",
            "i need ", "tell me", "please ", "could you", "would you", "can you")
    return [cue.strip() for cue in cues if cue in text.casefold()][:3]


def history(d, s, key):
    """Retrieve actual excerpts from earlier private meetings of exactly these two NPCs."""
    pair = set(s.get("active", []))
    if (len(pair) != 2 or key not in pair or not pair <= d["npcs"].keys()
            or s.get("reply_to") != key or not _private_pair(s, pair)):
        return None
    other = next(iter(pair - {key}))
    previous = [old for old in d["sessions"].values() if old["id"] != s["id"]
                and old.get("status") == "ended" and _private_pair(old, pair)]
    previous.sort(key=lambda old: old.get("updated", ""), reverse=True)
    context = dict(actor=key, partner=other, excerpts=[])
    # Projection may trim a long exchange down to a single system action.
    # Retain bounded, audience-checked speech cues before that trimming.
    recent = _shared(s, pair)
    words = next((m["speech"] for m in reversed(recent)
                  if m["sender"] == other and m.get("speech")), "")
    context["latest"] = words[:220]
    context["repeats"] = _repeats(recent, key, other)
    # One utterance per speaker per meeting, including requests and commitments in their own words.
    for old in previous[:2]:
        seen = set()
        messages = reversed(_shared(old, pair))
        for m in sorted(messages, key=lambda row: not _wording(row.get("speech", ""))):
            if not m.get("speech") or m["sender"] in seen:
                continue
            seen.add(m["sender"])
            context["excerpts"].append(dict(by="me" if m["sender"] == key else "partner",
                                            speech=m["speech"][:140]))
    # Only use ask/share events between these two people. A spoken answer may still have occurred.
    sessions = {old["id"] for old in previous} | {s["id"]}
    pending = {}
    for e in d["world"].get("lore_events", []):
        if e.get("session") not in sessions:
            continue
        if e["kind"] == "ask" and e["actor"] == other and e.get("target") == key:
            pending[e["fact"]] = pending.pop(e["fact"], 0) + 1
        elif e["kind"] == "share" and e["actor"] == key and e.get("target") == other:
            pending.pop(e["fact"], None)
    if pending:
        topics = {f["id"]: f["topic"][:100] for f in d["world"]["facts"] if not f.get("archived")}
        context["requests"] = [dict(topic=topics[k], times=pending[k])
                               for k in reversed(pending) if k in topics][:3]
    return context


def _words(text):
    return set(re.findall(r"\w{4,}", text.casefold())) - {
        "tell", "your", "what", "about", "when", "where", "that", "please", "this", "need", "know"}


def _repeats(messages, actor, partner):
    counts = Counter((m["sender"], m["speech"]) for m in messages
                     if m.get("sender") in (actor, partner) and m.get("speech"))
    for m in reversed(messages):
        count = counts.get((m.get("sender"), m.get("speech")), 0)
        if count > 1:
            return [dict(by="me" if m["sender"] == actor else "partner",
                         times=count, words=m["speech"][:75])]
    return []


def enrich(context, history=None):
    """Summarise the already filtered view for spontaneous, two-person replies only."""
    if "private_conversation" not in context or context.get("visibility") != "private":
        return context
    actor = context["self"]["id"]
    members = {p["id"]: p["name"] for p in context["participants"]}
    if actor not in members or len(members) != 2:
        return context
    partner = next(k for k in members if k != actor)
    if not history or history.get("actor") != actor or history.get("partner") != partner:
        history = {}
    out = {}

    def include(k, v):
        if v and _size({**out, k: v}) <= BUDGET:
            out[k] = v

    include("partner", members[partner][:80])
    messages = [m for m in context["conversation"] if m["sender"] == partner]
    speech = next((m["speech"] for m in reversed(messages) if m.get("speech")), "")
    speech = speech or history.get("latest", "")
    include("last_partner_words", speech[:220])
    lore = context["self"].get("physical", {}).get("lore", {})
    topics = lore.get("asked_about", [])
    pending = history.get("requests", [])
    incoming = [r["topic"] for r in pending] if history else topics
    if history:
        include("asks_without_later_share", pending[:2])
    else:
        include("asked_about", topics[:2])
    # Lexical overlap is only a possible connection. Never add facts outside the projected accounts.
    accounts = lore.get("accounts", [])
    linked = [a for topic in incoming for a in accounts if a["topic"] == topic]
    overlap = sorted((a for a in accounts if _words(a["topic"]) & _words(speech)),
                     key=lambda a: len(_words(a["topic"]) & _words(speech)), reverse=True)
    for account in (linked or overlap)[:1]:
        topic = account["topic"]
        ref = dict(topic=topic, basis="request" if linked else "word overlap")
        label = "Share "+topic+" with "+members[partner]
        if label in context.get("available_choices", []):
            ref["available_share"] = label
        include("related_account", ref)
        include("account_excerpt", account["text"][:180])
    if any(o["sender"] == partner and o["target"] == actor for o in context.get("pending", [])):
        include("incoming_trade", True)
    include("wording", _wording(speech[:220]))
    actions = [m["action"] for m in messages if m.get("action")]
    if actions:
        include("last_partner_action", actions[-1][:120])
    include("repeated_lines", history.get("repeats") or _repeats(context["conversation"], actor, partner))
    for row in history.get("excerpts", []):
        include("earlier_meetings", out.get("earlier_meetings", []) + [row])
    context["dialogue"] = out
    return context
