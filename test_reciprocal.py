"""Private replies may carry testimony and a follow-up, each explicitly chosen."""
import json
import pytest
from fastapi import HTTPException
import engine
import lore
from test_lore import d, pair, act
from test_engine import BASE


def test_disclosure_requires_authority_and_a_matching_model_selection(d):
    s=pair("Cleo","Ada")
    s.update(reply_to="Ada",npcs=s["active"].copy())
    act(d,"Cleo","Ada","ask",session=s)
    def project():
        n=dict(d["npcs"]["Ada"],physical={})
        world=dict(options={})
        lore.add_choices(d,n,world,s["active"],s)
        return n["physical"]["lore"],world["options"]
    info,menu=project()
    assert info["asked_about"]==["Casting"]
    share="Share Casting with Cleo"
    for change,label in (({},"Ask Cleo about Casting"),(dict(public=True),share),
                         (dict(reply_to="Cleo"),share),({},"Share Metal with Cleo")):
        with pytest.raises(HTTPException):
            lore.disclose(d,d["npcs"]["Ada"],dict(s,**change),menu,label)
    assert not lore.known(d,"Cleo")
    lore.disclose(d,d["npcs"]["Ada"],s,menu,share)
    assert lore.known(d,"Cleo")[0]["topic"]=="Casting"
    assert not project()[0].get("asked_about")
    with pytest.raises(HTTPException):
        lore.disclose(d,d["npcs"]["Ada"],s,menu,share)
    act(d,"Cleo","Ada","ask",session=s)
    assert project()[0]["asked_about"]==["Casting"]


def test_private_reply_can_disclose_and_ask_or_decline():
    share="Share Casting with Cleo"
    ask="Ask Cleo about Metal"
    labels=["Stay",share,ask]
    ctx=dict(available_choices=labels,private_conversation=dict(turn=21,limit=4),
             visibility="private",participants=[dict(id=k,name=k) for k in ("Ada","Cleo")],
             self=dict(id="Ada"),conversation=[])
    props=engine._schema([],[],[])["properties"]
    del props["action"]
    schema,system=engine.reply_prompt(ctx,engine._choice_schema(labels,props),"role",[share])
    assert ctx["private_conversation"]==dict(turn=21)
    assert ctx["available_choices"]==["Stay",ask] and ctx["available_shares"]==[share]
    assert list(schema["properties"])[:3]==["speech","share","choice"]
    raw=dict(BASE,choice=ask,share=share,plan="",speech="It was bronze. What about the metal?")
    del raw["action"]
    def decision(**overrides):
        return engine._decision(json.dumps(dict(raw,**overrides)),schema,[])
    assert decision()["travel"]==ask and decision()["share"]==share
    assert decision(share="",leave=True,choice="Stay")["share"]==""
    for bad in (dict(share="Share Metal with Cleo"),dict(choice=share),dict(share=ask)):
        with pytest.raises(ValueError):
            decision(**bad)


def test_sharing_does_not_invalidate_simultaneous_followup(d):
    s=pair("Cleo","Ada")
    s.update(reply_to="Ada",npcs=s["active"].copy())
    act(d,"Cleo","Ada","ask",session=s)
    for i in range(7):
        d["world"]["facts"].insert(0,dict(id=str(i),topic="Extra "+str(i),text="Note",sources=["Ada"],conflict=""))
    n=dict(d["npcs"]["Ada"],physical={})
    world=dict(options={})
    lore.add_choices(d,n,world,s["active"],s)
    menu=world["options"]
    followup=menu["Ask Cleo about Casting"][1]
    lore.disclose(d,n,s,menu,"Share Casting with Cleo",followup)
    assert [row["kind"] for row in d["world"]["lore_events"]]==["ask","share","ask"]


def test_staged_conversation_defaults_to_unlimited(d):
    import domain
    assert domain.create_session(d,dict(npcs=["Ada","Cleo"]),True)["max_rounds"]==0
    assert domain.create_session(d,dict(npcs=["Ada","Cleo"],max_rounds=3),True)["max_rounds"]==3
