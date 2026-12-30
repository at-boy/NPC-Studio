"""Build the Bellwater dialogue study in a new directory from the unused Phase 20 seed."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path

import employment
import goods
import life
from prepare_shifts import FACILITIES, SHIFTS
from prepare_trial import snapshot
import store


@dataclass(frozen=True)
class Witness:
    name: str
    trade: str
    manner: str
    past: str
    ambition: str
    city: str
    site: str
    hours: tuple
    rhythm: str
    supply: str
    dispatch: str
    facts: tuple
    colleagues: tuple
    furnishings: str


WITNESSES = (
    Witness("Nell Fen", "Stage carpenter", "Dry wit, prickly about borrowed tools.",
            "You built the concert stage and signed for the file at the foundry.",
            "Keep the stage safe and protect the reputation of the carpenters.",
            "cinder", "forge", ("07:00", "15:00"), "morning", "Bronze ingot",
            "scrap", ("f035", "f041", "f043"), ("Ewan", "Dara"),
            "A folding workbench stands beside a row of painted scenery flats."),
    Witness("Kit Reed", "Casting clerk", "Quiet, meticulous and fond of old craft stories.",
            "You logged the bronze batches during the last casting at Glassport Workshop.",
            "Keep the workshop records reliable even when old friends disagree.",
            "glass", "workshop", ("08:00", "16:00"), "morning", "Bronze ingot",
            "metal", ("f008", "f004"), ("Bram", "Ada"),
            "A narrow loft with a tiny stove and a shelf of clay bells."),
    Witness("Mara Voss", "Harbour dispatcher", "Direct, warm and wary of rumours.",
            "You kept the winter watch at the Glassport passenger terminal.",
            "Restore confidence in winter sailings and keep passengers safe.",
            "glass", "glass", ("06:00", "14:00"), "morning", "Clock oil",
            "pilot", ("f077", "f078"), ("Cleo", "Hale"),
            "The harbour lights shine through a round window above a chart table."),
    Witness("Orla Vale", "Press assistant", "Observant, often sketches while listening.",
            "You counted the concert proofs and helped salvage Willow Press after the flood.",
            "Protect the press from another flood and preserve the music printed here.",
            "reed", "press", ("08:00", "16:00"), "flexible", "Reed paper",
            "print", ("f056", "f055"), ("Fia", "Gus"),
            "A high, dry attic with lines of hand-coloured prints above the bed."),
    Witness("Soren Gale", "Clock keeper", "Patient, precise about times, slow to assign blame.",
            "You calibrated the north clock and observed the sun at Star Dome.",
            "Keep the time signals trustworthy for both musicians and rescue crews.",
            "frost", "dome", ("06:00", "14:00"), "flexible", "Clock oil",
            "error", ("f084", "f081"), ("Jory", "Iris"),
            "A quiet stone chamber lined with tiny wooden clock cases."),
)


def populate(d):
    w = d["world"]
    exp = w.get("experiment", {})
    cast = {p["name"].split()[0]: p for p in d["npcs"].values()}
    if (w["name"] != "Bellwater" or exp.get("duration") != 168 or exp.get("status") != "ready"
            or exp.get("hours") != 0 or len(w.get("commissions", [])) != 66
            or len(d["npcs"]) != 10 or set(cast) != set(SHIFTS)
            or any(not p.get("workplaces") for p in d["npcs"].values())
            or any(d.get(k) for k in ("logs", "sessions", "transactions", "timeline"))):
        raise ValueError("Expected the unused seven-day Bellwater shift seed")
    w.pop("conversation_limit", None)
    facts = {f["id"]: f for f in w["facts"]}
    book = {c["id"]: c for c in w["commissions"]}
    types = {obj["name"]: obj["id"] for obj in w["objects"] if not obj.get("unique")}
    sites = {place["id"]: place["name"] for place in w["locations"]}
    for index, role in enumerate(WITNESSES):
        p = store.character(role.name, f"/static/portraits/{1 + index % 3}.svg")
        key = p["id"]
        colleagues = [cast[first] for first in role.colleagues]
        contact = colleagues[0]
        p.update(support_only=True, status="released", location=role.site, home="home-" + key,
                 schedule=[], rhythm=dict(kind=role.rhythm), description=role.trade,
                 personality=role.manner, backstory=role.past, goals=role.ambition,
                 knowledge="Your colleagues include " + " and ".join(n["name"] for n in colleagues) + ".",
                 rules="You may commission others, share knowledge and exchange goods. You cannot take quests.",
                 provider=contact["provider"], model=contact["model"],
                 inventory={types[role.supply]: 2, types["Silver mark"]: 3})
        d["npcs"][key] = p
        w["locations"].append(dict(id=p["home"], name=role.name + "’s rooms",
                                   description=role.furnishings, home_owner=key, parent=role.city,
                                   size="", distance="", environment="", vehicle=""))
        goods.create(d, dict(type=types["Wool bed"], holder="place:" + p["home"], owner=key))
        life.init_npc(w, p)
        p["workplaces"] = employment.validate(w, [dict(
            location=role.site, start=role.hours[0], end=role.hours[1], required=True,
            break_start="12:00", break_end="12:30", duties=role.trade, facilities=FACILITIES[role.site])])
        for old in colleagues:
            p["relationships"][old["id"]] = old["description"] + " I know through work."
            old["relationships"][key] = role.trade + " at " + sites[role.site] + "."
        # Additional witnesses preserve every original source. Only the issuer
        # changes on these five dispatches, never the recipient, route or reward.
        for fact in role.facts:
            facts[fact]["sources"].append(key)
        book[role.dispatch]["giver"] = key
    return d


def build(source, destination):
    source, dest = Path(source).resolve(), Path(destination).resolve()
    if dest.exists() or source in dest.parents:
        raise ValueError("Choose a separate new destination")
    d = populate(snapshot(source))
    files = store.documents(d)
    for name in ("authentication", "providers"):
        key = f"config/{name}.json"
        files[key] = json.loads((source / key).read_text())
    dest.mkdir(parents=True, mode=0o700)
    store.Store(dest).commit(files)
    return d


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination")
    options = parser.parse_args()
    result = build(options.source, options.destination)
    print("Residents", len(result["npcs"]), "supporting", len(WITNESSES))
