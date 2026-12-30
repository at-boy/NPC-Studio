from copy import deepcopy
import json

import dialogue


def session(key, *speech, **opts):
    rows = [dict(speech=line, sender=sender) for sender, line in speech]
    return dict(id=key, public=False, npcs=["a","b"], players=[], messages=rows,
                active=["a","b"], status="ended", **opts)


def world():
    old = session("old", ("a","I'll check it"), ("b","Could you report back?"), ("a","Bye."))
    now = session("now", reply_to="a")
    now["status"] = "open"
    d = dict(npcs={"a": {}, "b": {}}, sessions={"old":old, "now":now},
             world=dict(facts=[dict(id="f",topic="Concert hour",text="HIDDEN")],lore_events=[]))
    return d,now


def recorded():
    ask = dict(sender="b", speech="Please tell me the concert hour?")
    return dict(visibility="private", private_conversation=dict(turn=2),
                participants=[dict(id="a", name="Iris"),dict(id="b", name="Jory")],
                self=dict(id="a", physical=dict(lore=dict(
                    accounts=[dict(topic="Concert hour", text="16:40 at the meridian")]))),
                conversation=[ask], available_choices=["Stay","Share Concert hour with Jory"])


def test_replay_preserves_all_options_and_distinguishes_spoken_evidence():
    context = recorded()
    before = deepcopy(context)
    result = dialogue.enrich(context)
    evidence = result.pop("dialogue")
    assert result == before
    assert evidence["related_account"] == dict(topic="Concert hour", basis="word overlap",
                                               available_share="Share Concert hour with Jory")
    assert evidence["wording"] == ["?", "tell me", "please"]
    assert evidence["account_excerpt"] == "16:40 at the meridian"
    context["available_choices"] = ["Stay"]
    assert "available_share" not in dialogue.enrich(context)["dialogue"]["related_account"]


def test_private_memory_excludes_other_audiences_and_departed_speech():
    d,s = world()
    for i,override in enumerate([dict(public=True),dict(players=["x"]),dict(npcs=["a","b","c"]),
                                 dict(npcs=["a","c"]),dict(ambient=True),dict(narrator=True),
                                 dict(departures={"a":0}),dict(user="x"),dict(status="open")]):
        other = session(str(i), ("b","HIDDEN"))
        other.update(override,updated="later")
        d["sessions"][str(i)] = other
        assert "HIDDEN" not in json.dumps(dialogue.history(d,s,"a"))
        del d["sessions"][str(i)]
    evidence = dialogue.history(d,s,"a")
    assert {row["speech"] for row in evidence["excerpts"]} == {"I'll check it","Could you report back?"}
    assert dialogue.history(d,dict(s,public=True),"a") is None
    assert dialogue.history(d,dict(s,players=["x"]),"a") is None
    assert dialogue.history(d,s,"b") is None
    context = recorded()
    assert "earlier_meetings" not in dialogue.enrich(context,dict(evidence,partner="c"))["dialogue"]
    context["visibility"]="public"
    context.pop("dialogue")
    assert "dialogue" not in dialogue.enrich(context,evidence)


def test_asks_across_sessions_and_committed_shares():
    d,s = world()
    request = dict(kind="ask",actor="b",target="a",session="old",fact="f")
    events = d["world"]["lore_events"]
    events.extend([request,dict(request,session="now"),dict(request,session="foreign")])
    context = recorded()
    context["conversation"] *= 2
    context["pending"] = [dict(sender="b", target="a")]
    evidence = dialogue.enrich(context,dialogue.history(d,s,"a"))["dialogue"]
    assert evidence["asks_without_later_share"] == [dict(topic="Concert hour", times=2)]
    assert evidence["related_account"]["basis"] == "request"
    assert evidence["repeated_lines"][0]["times"] == 2
    assert evidence["incoming_trade"]
    assert "HIDDEN" not in json.dumps(evidence)
    events.append(dict(request,session="now",kind="share",actor="a",target="b"))
    assert not dialogue.history(d,s,"a").get("requests")
    events.append(dict(request,session="now"))
    assert dialogue.history(d,s,"a")["requests"][0]["times"] == 1


def test_only_projected_knowledge_can_surface_and_context_stays_bounded():
    d,s = world()
    d["world"]["lore_events"].append(dict(kind="ask",actor="b",target="a",session="old",fact="f"))
    context = recorded()
    context["self"]["physical"].clear()
    context["conversation"] = [dict(sender="b", speech="🙋"*800,action="Ask"*300)]*24
    evidence = dialogue.enrich(context,dialogue.history(d,s,"a"))["dialogue"]
    assert "related_account" not in evidence
    assert "HIDDEN" not in json.dumps(evidence)
    assert dialogue._size(evidence) <= dialogue.BUDGET


def test_repetition_survives_projection_trimming_without_using_unheard_words():
    d,s=world()
    s["messages"]=[dict(sender="a",speech="Old line")] * 25
    s["messages"] += [dict(sender="b",speech="Can you tell me?")] * 3
    s["messages"].append(dict(sender="b",speech="Private",heard=["b"]))
    ctx=recorded()
    ctx["conversation"]=[dict(sender="system",action="Weather")]
    result=dialogue.enrich(ctx,dialogue.history(d,s,"a"))["dialogue"]
    assert result["last_partner_words"]=="Can you tell me?"
    assert result["repeated_lines"]==[dict(by="partner",times=3,words="Can you tell me?")]
    assert "Private" not in str(result) and "Old line" not in str(result)
