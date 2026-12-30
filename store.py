"""One writer. A durable redo journal commits a set of JSON documents together."""

import json
from contextvars import ContextVar
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path


def uid():
    return secrets.token_hex(12)


trial_time = ContextVar("trial_time", default=None)


def now():
    return trial_time.get() or datetime.now(UTC).isoformat()


def read(path, default=None):
    if path.exists():
        return json.loads(path.read_text())
    return default


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Store:
    def __init__(self, path):
        self.root = Path(path).resolve()
        self.journal = self.root / "pending.json"
        if self.journal.exists():
            self.recover()

    def recover(self):
        for key, value in read(self.journal).items():
            path = (self.root / key).resolve()
            if not path.is_relative_to(self.root) or path.suffix != ".json":
                raise ValueError("Invalid journal path")
            atomic(path, value)
        self.journal.unlink()

    def commit(self, changes):
        if changes:
            if self.journal.exists():
                raise RuntimeError("Restart to recover the pending transaction")
            atomic(self.journal, changes)
            self.recover()

    def load(self):
        result = {}
        for file in self.root.glob("worlds/*/world.json"):
            folder = file.parent
            w = read(file)
            w.setdefault("description", "")
            w.setdefault("environment", "")
            w.setdefault("timezone", "Europe/Copenhagen")
            for key in ("locations", "events"):
                w[key] = read(folder / f"{key}.json", [])
            for key in ("rules", "knowledge", "objects"):
                w[key] = read(folder / f"{key}.json")
            data = dict(
                world=w, users={}, npcs={}, sessions={}, transactions={}, logs={}
            )
            data["quests"] = read(folder / "quests.json", {})
            data["items"] = read(folder / "items.json", {})
            if (folder / "movements.json").exists():
                data["movements"] = read(folder / "movements.json")
                count = data["movements"]["count"]
                rows = data["traces"] = []
                for i in range(0, count, 256):
                    rows.extend(read(folder / "movements" / f"{i:09d}.json"))
                if len(rows) != count:
                    raise ValueError("Incomplete movement history")
            if (folder / "timeline.json").exists():
                data["timeline"] = read(folder / "timeline.json")
            for kind in ("npcs", "users"):
                for profile in folder.glob(kind + "/*/profile.json"):
                    p = read(profile)
                    for key in ["inventory"] + (NPC_FIELDS if kind == "npcs" else []):
                        p[key] = read(profile.parent / (key + ".json"))
                    if kind == "npcs":
                        for key in NPC_EXTRA:
                            path = profile.parent / (key + ".json")
                            if path.exists():
                                p[key] = read(path)
                    data[kind][p["id"]] = p
            for path in folder.glob("sessions/*/session.json"):
                s = read(path)
                s["messages"] = read(path.parent / "transcript.json")
                data["sessions"][s["id"]] = s
            for path in folder.glob("transactions/*.json"):
                data["transactions"][path.stem] = read(path)
            data["logs"] = read(folder / "log-index.json", {})
            result[w["id"]] = data
        return result


NPC_EXTRA = {
    "permanent": [],
    "important": {},
    "important_groups": {},
    "archive": [],
    "sleep_history": [],
    "condition": {},
    "proposal": None,
    "contacts": {},
}
NPC_FIELDS = [
    "backstory",
    "personality",
    "knowledge",
    "rules",
    "goals",
    "foundational",
    "memories",
    "relationships",
]


def documents(data):
    w = data["world"]
    base = "worlds/" + w["id"] + "/"
    files = {
        "world": {
            k: v
            for k, v in w.items()
            if k not in ("knowledge", "objects", "rules", "locations", "events")
        },
        "log-index": data["logs"],
        "items": data.get("items", {}),
        "quests": data.get("quests", {}),
    }
    if "movements" in data:
        files["movements"] = data["movements"]
        for i in range(0, len(data["traces"]), 256):
            files[f"movements/{i:09d}"] = data["traces"][i:i+256]
    if "timeline" in data:
        files["timeline"] = data["timeline"]
    for key in ("knowledge", "objects", "rules", "locations", "events"):
        files[key] = w[key]
    for kind in ("users", "npcs"):
        fields = ["inventory"] + (NPC_FIELDS if kind == "npcs" else [])
        for key, person in data[kind].items():
            fields = ["inventory"] + (
                NPC_FIELDS + [k for k in NPC_EXTRA if k in person]
                if kind == "npcs"
                else []
            )
            prefix = f"{kind}/{key}/"
            files[prefix + "profile"] = {
                k: v for k, v in person.items() if k not in fields
            }
            for field in fields:
                files[prefix + field] = person[field]
    for key, s in data["sessions"].items():
        prefix = f"sessions/{key}/"
        files[prefix + "session"] = {k: v for k, v in s.items() if k != "messages"}
        files[prefix + "transcript"] = s["messages"]
        for actor in s.get(
            "witnesses", s.get("players", [s["user"]] if s["user"] else [])
        ):
            parties = (
                ["public"]
                if s.get("public")
                else (["narrator"] if s.get("narrator") else s["npcs"] or ["players"])
            )
            for npc in parties:
                end = s["departures"].get(npc)
                files[f"users/{actor}/conversations/{npc}/{key}"] = [
                    {k: v for k, v in m.items() if k != "heard"}
                    for m in s["messages"][:end]
                    if not s.get("public") or actor in m.get("heard", [])
                ]
    for key, record in data["transactions"].items():
        files["transactions/" + key] = record
    return {base + k + ".json": v for k, v in files.items()}


def new_world(key, name):
    return dict(
        world=dict(
            id=key,
            name=name,
            version=1,
            knowledge="",
            rules="",
            objects=[],
            description="",
            environment="",
            timezone="Europe/Copenhagen",
            locations=[],
            events=[],
        ),
        items={},
        users={},
        npcs={},
        sessions={},
        transactions={},
        logs={},
    )


def character(name, portrait):
    return dict(
        id=uid(),
        revision=uid(),
        name=name,
        portrait=portrait,
        description="",
        personality="",
        backstory="",
        knowledge="",
        rules="",
        goals="",
        foundational="",
        private=False,
        relationships={},
        memories=[],
        inventory={},
        provider="",
        model="",
    )


def founding():
    data = new_world("default", "Greyhaven")
    w = data["world"]
    w["knowledge"] = (
        "Greyhaven is a fogbound port. The lighthouse has been dark for three nights."
    )
    for name, description in [
        ("Silver coin", "Currency of the harbour"),
        ("Sea chart", "A map of the shoals"),
        ("Lantern", "A hooded brass lantern"),
        ("Tea", "A packet of smoked tea"),
    ]:
        w["objects"].append(dict(id=uid(), name=name, description=description))
    coin, chart, lamp, tea = [o["id"] for o in w["objects"]]
    cast = [
        (
            "Mira Vale",
            "Cartographer",
            "You once mapped a passage beneath the lighthouse. You misplaced a chart.",
            "Precise, dry humour. You sketch when nervous.",
            {chart: 2, coin: 7},
        ),
        (
            "Rowan Flint",
            "Harbour master",
            "You once kept the lighthouse. A strange signal drew you out last winter.",
            "Gruff, protective of your crew. Speak plainly.",
            {lamp: 3, coin: 15},
        ),
        (
            "Nessa Reed",
            "Tea merchant",
            "You hear the sailors' gossip and know the names of every ship in port.",
            "Warm, curious, always looking for a fair bargain.",
            {tea: 12, coin: 20},
        ),
    ]
    for i, (name, role, story, personality, stock) in enumerate(cast, 1):
        p = character(name, f"/static/portraits/{i}.svg")
        p.update(
            description=role, backstory=story, personality=personality, inventory=stock
        )
        data["npcs"][p["id"]] = p
    mira, rowan, nessa = data["npcs"].values()
    mira["relationships"][rowan["id"]] = "An old friend who knows the shoals."
    rowan["relationships"][nessa["id"]] = "I buy tea from her after my night watch."
    return data
