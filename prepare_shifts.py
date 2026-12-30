"""Copy an unused Bellwater archive seed, retaining all original entity IDs and evidence links."""
import argparse
import json
from pathlib import Path

import employment
from prepare_trial import snapshot
import store


SHIFTS = {
    "Ada": ("workshop", "08:00", "16:00", "Casting and repairs. Coordinate the eastern bell with Bram."),
    "Bram": ("workshop", "07:00", "15:00", "Metalwork, supplies and the arch fittings."),
    "Cleo": ("hall", "10:00", "18:00", "Manage the accounts, rehearsal and concert committee."),
    "Dara": ("forge", "08:00", "16:00", "Receive metal and carry foundry orders."),
    "Ewan": ("forge", "07:00", "17:00", "Keep the tool counter, issue tools and check moulds."),
    "Fia": ("press", "08:00", "15:00", "Prepare type and print song sheets."),
    "Gus": ("press", "09:00", "17:00", "Bind scores and manage paper stocks."),
    "Hale": ("glass", "07:00", "17:00", "Carry letters and equipment between the four cities."),
    "Iris": ("dome", "16:00", "00:00", "Take sights and compare time signals."),
    "Jory": ("dome", "00:00", "08:00", "Catalogue the music archive and maintain the clock."),
}
FACILITIES = {
    "workshop": "Casting benches, moulds and an anvil",
    "hall": "Concert stage and accounts desk",
    "forge": "Sand moulds and a public tool counter",
    "press": "Printing press and a binding bench",
    "glass": "Passenger and parcel terminals",
    "dome": "Telescope, clock and music archive",
}


def staff(d):
    w = d["world"]
    exp = w.get("experiment", {})
    cast = {p["name"].split()[0]: p for p in d["npcs"].values()}
    if (w["name"] != "Bellwater" or exp.get("duration") != 168 or exp.get("status") != "ready"
            or exp.get("hours") != 0 or len(w.get("commissions", [])) != 66 or d.get("timeline")
            or d.get("logs") or d.get("sessions") or len(d["npcs"]) != 10 or set(cast) != set(SHIFTS)
            or any(t["id"] == "workshop" for t in w["locations"])):
        raise ValueError("Expected the unused seven-day archive seed")
    w["locations"].append(dict(id="workshop", name="Glassport Workshop", parent="glass",
        description="A bell caster’s yard shared by the founder and metalworker.",
        environment="", size="", distance="", vehicle=""))
    for name, (place, start, end, duties) in SHIFTS.items():
        p = cast[name]
        # Replace only the old generic daily city attendance in the new experiment.
        p["schedule"] = [s for s in p.get("schedule", []) if not (
            s["time"] == "09:00" and s["minutes"] == 360 and not s["mandatory"]
            and not s.get("date") and s["location"] == p["location"])]
        pause = "04:00" if name == "Jory" else "20:00" if name == "Iris" else "12:00"
        p["workplaces"] = employment.validate(w, [dict(
            location=place, start=start, end=end, days=list(range(7)),
            required=name!="Hale", travel=name=="Hale", duties=duties,
            facilities=FACILITIES[place], break_start=pause, break_end=pause[:2]+":30")])
    return d


def build(source, dest):
    source, dest = Path(source).resolve(), Path(dest).resolve()
    if dest.exists() or source in dest.parents:
        raise ValueError("Choose a separate new destination")
    d = staff(snapshot(source))
    files = store.documents(d)
    for name in ("authentication", "providers"):
        key = f"config/{name}.json"
        files[key] = json.loads((source/key).read_text())
    dest.mkdir(parents=True,mode=0o700)
    store.Store(dest).commit(files)
    return d


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination")
    opts = parser.parse_args()
    d = build(opts.source, opts.destination)
    print("Workplaces assigned",len(d["npcs"]),"hours",d["world"]["experiment"]["duration"])
