import asyncio
import json

import httpx
import pytest

import engine


class Body(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


def generate(log, serve, provider="llama.cpp"):
    providers = dict(provider=provider, llama_model="local", ollama_model="local")
    asyncio.run(engine._generate({},providers,dict(text="ø"),{}, "rules", lambda _:None,
                                 log,httpx.MockTransport(serve)))


@pytest.mark.parametrize("llama",[True,False])
def test_model_measurements(llama):
    log = {}
    chunks = []
    sizes = []
    def serve(req):
        sizes.append(len(req.content))
        if llama:
            events = [dict(choices=[dict(delta=dict(content="🌿"))]),
                      dict(choices=[dict(delta={},finish_reason="stop")],
                           timings=dict(cache_n=0,prompt_n=7,prompt_ms=10,
                                        predicted_n=2,predicted_ms=50))]
        else:
            events = [dict(message=dict(content="🌿")),
                      dict(done=True,prompt_eval_count=7,prompt_eval_duration=10000000,
                           eval_count=2,eval_duration=50000000,total_duration=60000000)]
        for event in events:
            chunks.append((("data: " if llama else "")+json.dumps(event)+"\n").encode())
        return httpx.Response(200,stream=Body(chunks))

    generate(log,serve,"llama.cpp" if llama else "ollama")
    m=log["metrics"]
    assert engine.datetime.fromisoformat(log["real_time"]).tzinfo is not None
    assert m["elapsed_ms"]>=m["first_content_ms"]>=0
    assert m["response_bytes"]==4 and m["request_bytes"]==sizes[0]
    assert m["stream_bytes"]==sum(map(len,chunks))
    assert m["http_status"]==200 and m["tokens_per_second"]==40
    assert m["provider_ms"]==60 and m["generation_ms"]==50
    assert m["prompt_tokens"]==7 and m["output_tokens"]==2
    assert m["max_tokens"]==800
    if llama:
        assert m["cached_tokens"]==0
    log.pop("metrics")
    old=engine.metrics_for(log)
    assert old["reconstructed"] and old["response_bytes"]==4
    assert "elapsed_ms" not in old and "stream_bytes" not in old
    assert "metrics" not in log and engine.metrics_for({})=={}


def test_failure_retains_transfer_stats():
    log={}
    with pytest.raises(httpx.HTTPStatusError):
        generate(log, lambda req:httpx.Response(503,stream=Body([b"busy"])))
    m=log["metrics"]
    assert engine.datetime.fromisoformat(log["real_time"]).tzinfo is not None
    assert m["http_status"]==503 and m["elapsed_ms"]>=0 and m["stream_bytes"]==4
    assert "first_content_ms" not in m and "tokens_per_second" not in m


def test_cache_is_part_of_prompt_and_bad_optional_stats_are_ignored():
    log=dict(request={"model":"local"},response="", final_event=dict(timings=dict(prompt_n=171,cache_n=181)))
    assert engine.metrics_for(log)["prompt_tokens"]==352
    log["final_event"]["usage"]=dict(prompt_tokens=352)
    assert engine.metrics_for(log)["prompt_tokens"]==352
    log["final_event"].update(timings="bad",usage=[1])
    assert "prompt_tokens" not in engine.metrics_for(log)
