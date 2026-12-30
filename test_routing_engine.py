"""Model routing contract. No live model or simulation required."""
import asyncio
import json

import httpx
import pytest

import engine
from test_engine import BASE, NPC, PEOPLE


PRIMARY = dict(backend="primary", provider="llama.cpp", endpoint="http://127.0.0.1:18080",
               model="one", workload="chat")
SECONDARY = dict(backend="secondary", provider="ollama", endpoint="http://localhost:11435/",
                 model="two", workload="chat")


def decide(serve, log, targets=(PRIMARY, SECONDARY), partial=lambda _: None):
    npc = dict(NPC, provider="ollama", model="ignored-legacy-override")
    return asyncio.run(engine.decide(npc, {}, PEOPLE, [], {}, {"targets": list(targets)},
                                     partial, log, transport=httpx.MockTransport(serve)))


def llama_event(content, finish=None):
    return "data: " + json.dumps(dict(choices=[dict(delta=dict(content=content), finish_reason=finish)])) + "\n\n"


@pytest.mark.parametrize("reason", [429, 503, "connect", "timeout", "disconnect"])
def test_fallback_records_attempts_and_keeps_context(reason):
    log, calls, previews = {}, [], []

    def serve(request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            assert request.url == "http://127.0.0.1:18080/v1/chat/completions"
            assert body["model"] == "one"
            if reason == "connect":
                raise httpx.ConnectError("unavailable")
            if reason == "timeout":
                raise httpx.ReadTimeout("timeout")
            if reason == "disconnect":
                raise httpx.RemoteProtocolError("server disconnected")
            return httpx.Response(reason, text="temporarily busy")
        assert request.url == "http://localhost:11435/api/chat"
        assert body["model"] == "two"
        assert calls[0]["messages"] == body["messages"]
        assert calls[0]["response_format"]["json_schema"]["schema"] == body["format"]
        return httpx.Response(200, json=dict(message=dict(content=json.dumps(BASE)),done=True))

    answer = decide(serve, log, partial=previews.append)
    assert len(calls) == 2 and previews == [answer["speech"]]
    assert log["request"] == calls[1] and log["response"] == json.dumps(BASE)
    assert log["status"] == 200 and log["backend"] == "secondary"
    assert log["workload"] == "chat" and log["model"] == "two"
    first, last = log["attempts"]
    assert first["status"] == "failed" and first["backend"] == "primary"
    assert first["request"] == calls[0] and first["error"]
    if isinstance(reason, int):
        assert first["response"] == "temporarily busy"
        assert first["metrics"]["http_status"] == reason
    assert last["status"] == "complete" and "error" not in log
    assert log["metrics"]["elapsed_ms"] >= last["metrics"]["elapsed_ms"]
    assert log["metrics"]["first_content_ms"] >= last["metrics"]["first_content_ms"]
    assert log["attempts"][1]["endpoint"] == SECONDARY["endpoint"]
    json.dumps(log)


@pytest.mark.parametrize("case", ["malformed", "bad_decision", "incomplete", "invalid_endpoint",
                                  "cancelled", "provider", "partial_timeout"])
def test_not_retried(case):
    log, calls, previews = {}, [], []

    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield llama_event(json.dumps(BASE)).encode()
            raise httpx.ReadTimeout("too late")

    def serve(request):
        calls.append(request)
        if case == "malformed":
            return httpx.Response(200,text="data: !\n")
        if case == "bad_decision":
            return httpx.Response(200,text=llama_event("{}", "stop"))
        if case == "incomplete":
            return httpx.Response(200,text=llama_event(json.dumps(BASE)))
        if case == "invalid_endpoint":
            return httpx.Response(404)
        if case == "cancelled":
            raise asyncio.CancelledError
        if case == "provider":
            return httpx.Response(200,text='data: {"error":"invalid input"}\n')
        return httpx.Response(200,stream=Broken())

    with pytest.raises((ValueError, httpx.HTTPError, asyncio.CancelledError)):
        decide(serve, log, partial=previews.append)
    assert len(calls) == (2 if case == "bad_decision" else 1)
    assert len(log["attempts"]) == 1
    if case == "bad_decision":
        assert log["rejected"]["response"] == "{}"
        assert log["rejected"]["error"] in json.loads(calls[1].content)["messages"][0]["content"]
        assert calls[0].url == calls[1].url
    assert log["attempts"][0]["status"] == {
        "cancelled": "cancelled", "bad_decision": "complete"
    }.get(case,"failed")
    if case == "partial_timeout":
        assert previews == [BASE["speech"]] and log["response"] == json.dumps(BASE)


@pytest.mark.parametrize("targets", [[PRIMARY], [SECONDARY, PRIMARY]])
def test_all_unavailable_is_a_failure(targets):
    log = {}
    with pytest.raises(httpx.ConnectError):
        decide(lambda _: (_ for _ in ()).throw(httpx.ConnectError("down")), log, targets)
    assert len(log["attempts"]) == len(targets)
    assert all(a["status"] == "failed" for a in log["attempts"])
    assert "decision" not in log and log["response"] == ""


def test_success_does_not_contact_fallback():
    log, calls = {}, []
    def serve(request):
        calls.append(str(request.url))
        return httpx.Response(200,text=llama_event(json.dumps(BASE),"stop"))
    assert decide(serve,log)["speech"] == BASE["speech"]
    assert calls == ["http://127.0.0.1:18080/v1/chat/completions"]
    assert log["backend"] == "primary"
    assert len(log["attempts"]) == 1


@pytest.mark.parametrize("routed", [False, True])
def test_cancel_after_http_success_preserves_partial_exchange(routed):
    class Cancelled(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield llama_event('{"keep":').encode()
            raise asyncio.CancelledError

    log = dict(status="cancelled", purpose="experience")
    providers = dict(targets=[PRIMARY, SECONDARY]) if routed else dict(provider="llama.cpp", llama_model="one")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=Cancelled()))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(engine._generate({}, providers, {}, {}, "rules", lambda _: None, log, transport))
    assert log["status"] == "cancelled"
    assert log["metrics"]["http_status"] == 200 and log["response"] == '{"keep":'
    if routed:
        attempt, = log["attempts"]
        assert attempt["status"] == "cancelled" and attempt["metrics"]["http_status"] == 200
