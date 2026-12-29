"""Run python3 example.py http://127.0.0.1:8780 Robin"""

import json
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def chat(host, username):
    base = host.rstrip("/") + "/api/v1/worlds/default"

    def api(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        with urlopen(
            Request(base + path, data, {"Content-Type": "application/json"}), timeout=15
        ) as result:
            return json.load(result)

    identity = {"username": username}
    api("/users", identity)
    npc = next(
        (n for n in api("/state?" + urlencode(identity))["npcs"] if not n["busy"]), None
    )
    if not npc:
        raise SystemExit("No characters available")
    s = api("/sessions", dict(identity, npcs=[npc["id"]]))
    path = "/sessions/" + s["id"]
    try:
        api(
            path + "/messages",
            dict(identity, speech="Who keeps the lighthouse?", action="Unfolds a map."),
        )
        while True:
            s = api(path + "/messages?" + urlencode(identity))
            if not s["busy"]:
                break
            time.sleep(0.5)
        if s["error"]:
            raise SystemExit(s["error"])
        for m in s["messages"]:
            print(m["name"], m["action"], m["speech"])
    finally:
        if s["status"] == "open":
            api(path + "/end", identity)


if __name__ == "__main__":
    chat(*sys.argv[1:])
