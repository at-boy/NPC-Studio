"""Export a stable, private copy without opening a writer on the source."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo
from store import Store, documents
import community, life, roads, greyhaven


def snapshot(source):
    def collect():
        if (source / "pending.json").exists():
            raise RuntimeError("Wait for the source commit to finish")
        return {
            f.relative_to(source): f.read_bytes()
            for f in (source / "worlds/default").rglob("*.json")
            if not set(f.relative_to(source).parts)
            & {"model-logs", "conversations", "transactions", "sessions"}
        }

    content = collect()
    if content != collect() or (source / "pending.json").exists():
        raise RuntimeError("Source changed during export")
    with tempfile.TemporaryDirectory() as temp:
        for path, value in content.items():
            f = Path(temp) / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(value)
        return Store(temp).load()["default"]


def prepare(source, destination):
    if source.resolve() in (destination.resolve(), *destination.resolve().parents):
        raise ValueError("Use a separate directory")
    d = snapshot(source)
    w = d["world"]
    d.update(logs={}, sessions={}, transactions={}, timeline=[])
    # Preserve references used in character memories, without bringing players online.
    references = {
        k: dict(id=k, name=u["name"], location="", inventory={})
        for k, u in d["users"].items()
    }
    community.initialize(d)
    start = (
        roads.world_now(w).astimezone(ZoneInfo(w["timezone"])) + timedelta(days=1)
    ).replace(hour=6, minute=0, second=0, microsecond=0)
    w.update(
        clock_world=start.astimezone(timezone.utc).isoformat(),
        speed=0,
        autonomous=False,
        experiment=dict(
            start=start.isoformat(), hours=0, duration=168, status="ready", step=0.5
        ),
    )
    d["users"] = {}
    greyhaven.prepare(d)
    d["users"] = references
    life.initialize(d)
    assert len(d["npcs"]) == 6 and w["speed"] == 0
    for p in d["npcs"].values():
        p.update(provider="llama.cpp", model="live-qwen35")
        p.pop("last_free_turn", None)
        assert p["condition"]["state"] == "awake"
    files = documents(d)
    for name in ("authentication", "providers"):
        key = f"config/{name}.json"
        files[key] = json.loads((source / key).read_text())
    files["config/providers.json"].update(
        provider="llama.cpp", llama_model="live-qwen35"
    )
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    Store(destination).commit(files)
    print(
        start,
        len(w["locations"]),
        len(d["items"]),
        [p["name"] for p in d["npcs"].values()],
    )


if __name__ == "__main__":
    import sys

    prepare(*map(Path, sys.argv[1:]))
