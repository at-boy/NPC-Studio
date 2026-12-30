"""Resolve a complete, immutable-by-convention model plan before a turn starts."""

import os
from urllib.parse import urlsplit

from domain import require, text

ROUTES = dict(autonomous="primary", memory="primary", chat="secondary",
              chat_memory="secondary", narrator="secondary", reflection="primary",
              authoring="primary")
BACKENDS = ("primary", "secondary")


def defaults(config):
    llama = config["provider"] == "llama.cpp"
    primary = dict(
        provider=config["provider"],
        endpoint=(os.getenv("LLAMA_URL", "http://127.0.0.1:18080") if llama else
                  os.getenv("OLLAMA_URL", "http://127.0.0.1:11435")).rstrip("/"),
        model=config["llama_model" if llama else "ollama_model"],
    )
    return dict(mode="legacy", fallback=False, primary=primary,
                secondary=dict(provider="llama.cpp", endpoint="http://127.0.0.1:18082",
                               model=config["llama_model"]), routes=ROUTES.copy())


def backend(value):
    require(isinstance(value, dict), "Missing model backend")
    provider = value.get("provider")
    require(provider in ("llama.cpp", "ollama"), "Unknown model provider")
    endpoint = text(value.get("endpoint"), 512, True)
    try:
        uri = urlsplit(endpoint)
        valid = (uri.scheme in ("http", "https") and uri.hostname
                 and uri.username is None and uri.port != 0
                 and uri.path in ("", "/") and not uri.netloc.endswith(":")
                 and not any(c.isspace() or ord(c) < 32 or c in "\\?#%" for c in endpoint))
    except ValueError:
        valid = False
    require(valid, "Use an HTTP or HTTPS origin with an optional port and no credentials")
    return dict(provider=provider, endpoint=endpoint.rstrip("/"),
                model=text(value.get("model"), 256, True))


def validate(value):
    require(isinstance(value, dict), "Invalid inference settings")
    mode = value.get("mode")
    require(mode in ("legacy", "single", "split"), "Choose a routing mode")
    require(type(value.get("fallback")) is bool, "Invalid fallback option")
    routes = value.get("routes")
    require(isinstance(routes, dict) and routes.keys() == ROUTES.keys()
            and all(key in BACKENDS for key in routes.values()), "Invalid workload assignment")
    return dict(mode=mode, fallback=value["fallback"], routes=routes.copy(),
                **{k: backend(value.get(k)) for k in BACKENDS})


def plan(config, workload):
    routing = config.get("routing")
    if not routing or routing["mode"] == "legacy":
        return config
    split = routing["mode"] == "split"
    first = routing["routes"][workload] if split else "primary"
    keys = [first]
    if split and routing["fallback"] and routing["primary"] != routing["secondary"]:
        keys.append("secondary" if first == "primary" else "primary")
    return dict(config, targets=[dict(routing[k], backend=k, workload=workload) for k in keys])


def conversation(session):
    if session.get("narrator"):
        return "narrator"
    if session.get("ambient") or session.get("reply_to"):
        return "autonomous"
    return "chat" if session.get("room") or session.get("user") or session.get("players") else "autonomous"


def summary(record):
    """Expose timing metadata in the list. Keep request bodies in log detail only."""
    row = {k: record[k] for k in ("backend", "endpoint", "model", "workload") if k in record}
    if "attempts" in record:
        row["attempts"] = [
            {k: a[k] for k in ("backend", "endpoint", "model", "provider", "status", "metrics", "error") if k in a}
            for a in record["attempts"]
        ]
    return row
