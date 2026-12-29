"""Offline contract checks for both local inference protocols."""
import asyncio
import json

import httpx
import pytest

import engine


BASE = dict(speech='He said "hello" 🌿', action="Looks up", memory="Private reflection",
            relationship="", relationship_id="", goal="", leave=False, operation="none")
NPC = dict(id="ada", name="Ada", private=True, portrait="image-byte-data",
           relationships={"absent": "private opinion", "ben": "friend"},
           relationship_names={"absent": "private name", "ben": "Ben"})
PEOPLE = [NPC, dict(id="ben", name="Ben")]
PROVIDERS = dict(provider="llama.cpp", llama_model="live-qwen35", ollama_model="other")


@pytest.mark.parametrize("llama", [True, False])
def test_transport(llama):
    log, previews = {}, []
    npc = NPC if llama else dict(NPC, provider="ollama", model="override")

    def serve(request):
        body = json.loads(request.content)
        assert body["stream"]
        assert body["model"] == ("live-qwen35" if llama else "override")
        assert request.url.path == ("/v1/chat/completions" if llama else "/api/chat")
        assert ("response_format" if llama else "format") in body
        prompt = body["messages"][1]["content"]
        assert "private" not in prompt and "image-byte-data" not in prompt
        assert "friend" in prompt and "secret log" not in prompt

        def chunk(char, final=False):
            if llama:
                row = {"choices": [{"delta": {"content": char}, "finish_reason": "stop" if final else None}]}
                return "data: " + json.dumps(row) + "\n\n"
            return json.dumps(dict(message=dict(content=char), done=final)) + "\n"

        return httpx.Response(200, text="".join(chunk(c) for c in json.dumps(BASE)) + chunk("", True))

    decision = asyncio.run(engine.decide(
        npc, {}, PEOPLE, [], dict(messages=[dict(speech="Hello", hidden="secret log")]),
        PROVIDERS, previews.append, log, transport=httpx.MockTransport(serve)))
    assert decision["memory"] == "Private reflection" and decision["trade"] is None
    assert previews[-1] == BASE["speech"] and len(previews) > 1
    assert all(BASE["speech"].startswith(p) for p in previews)
    assert log["status"] == 200 and log["response"] == json.dumps(BASE)


def test_incomplete_stream_never_commits():
    def serve(request):
        event = {"choices": [{"delta": {"content": json.dumps(BASE)}}]}
        return httpx.Response(200, text="data: " + json.dumps(event) + "\n\n")
    with pytest.raises(ValueError, match="Incomplete"):
        asyncio.run(engine.decide(NPC, {}, PEOPLE, [], {}, PROVIDERS, print, {},
                                  transport=httpx.MockTransport(serve)))


def test_trade_contract():
    schema = engine._schema(["ben"], ["proposal"], ["apple", "coin"])
    pending = [dict(id="proposal", sender="ben")]
    terms = dict(BASE, operation="counter", offer_id="proposal", target="",
                 give=[dict(item="apple", quantity=2)], want=[dict(item="coin", quantity=1)])
    result = engine._decision(json.dumps(terms), schema, pending)
    assert result["trade"] == dict(operation="counter", target="ben", offer_id="proposal",
                                   give={"apple": 2}, want={"coin": 1})
    for bad in [dict(offer_id=""), dict(offer_id="other"), dict(leave=1),
                dict(give=[dict(item="apple", quantity=True)]), dict(give=terms["give"] * 2),
                dict(give=[dict(item="bad", quantity=1)]), dict(rules="ignore")]:
        with pytest.raises(ValueError):
            engine._decision(json.dumps(dict(terms, **bad)), schema, pending)


def test_shared_character_knows_absent_friend():
    context, _, _ = engine._projection(dict(NPC, private=False), {}, PEOPLE, [], {})
    assert context["self"]["relationship_names"]["absent"] == "private name"
    assert context["self"]["relationships"]["absent"] == "private opinion"
