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


def prepare(source, destination, quest_trial=False):
    if source.resolve() in (destination.resolve(), *destination.resolve().parents):
        raise ValueError("Use a separate directory")
    d = snapshot(source)
    w = d["world"]
    d.update(logs={}, sessions={}, transactions={}, timeline=[], quests={})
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
            start=start.isoformat(), hours=0, duration=72 if quest_trial else 168, status="ready", step=0.5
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
    if quest_trial:
        seed_quests(d)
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


def seed_quests(d):
    """Three offers in the isolated fixture. No acceptance or decisions are seeded."""
    import goods, quests, quest_links, store
    actors = {p["name"]:p for p in d["npcs"].values()}
    token = store.trial_time.set(d["world"]["clock_world"])
    try:
        ink = goods.definition(dict(name="Bottle of Ink",description="Black ink for chart corrections."))
        d["world"]["objects"].append(ink)
        actors["Rowan Flint"]["inventory"][ink["id"]] = 1
        seal = goods.definition(dict(name="Harbour seal",unique=True,description="A brass seal for harbour permits."))
        quest_links.add_object(d,seal,dict(placement=dict(holder="place:library")))
        instance = next(i["id"] for i in d["items"].values() if i["type"]==seal["id"])
        def offer(name,title,*steps):
            quests.create(d,"admin",dict(title=title,assignee=actors[name]["id"],steps=list(steps)))
        mira = actors["Mira Vale"]["id"]
        offer("Rowan Flint","Deliver ink for Mira’s reef chart",
              dict(kind="obtain",item=ink["id"]),dict(kind="meet",target=mira),
              dict(kind="deliver",item=ink["id"],target=mira))
        offer("Elin Ward","Return the library’s harbour seal to the Harbour",
              dict(kind="obtain",item=instance),dict(kind="visit",target="harbour"),
              dict(kind="deliver",item=instance,target="place:harbour"))
        ness = actors["Nessa Reed"]["id"]
        offer("Perrin Bell","Tell Nessa about the ferry",dict(kind="meet",target=ness),
              dict(kind="message",target=ness,message="The ferry is called The Swift."))
        assert not any(q["alerts"] for q in quests.admin(d))
    finally:
        store.trial_time.reset(token)


if __name__ == "__main__":
    import sys

    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--quests",action="store_true",help="Three-day quest trial")
    args = parser.parse_args()
    prepare(args.source,args.destination,args.quests)
