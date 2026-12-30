"""Build the seven-day study from a pristine three-day seed, in a new directory."""
import argparse
from graphlib import TopologicalSorter
from pathlib import Path
import json

import bellwater
import commissions
import store


def build(source, destination, *, archive=False):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists() or source in destination.parents or (source / "pending.json").exists():
        raise ValueError("Use a stable original seed and a new, separate destination")
    # Read JSON directly. Store(source) could recover a pending commit on the source.
    from prepare_trial import snapshot
    if (store.read(source / "worlds/default/log-index.json", {}) or
            any((source / "worlds/default/sessions").glob("*"))):
        raise ValueError("Use the original unused seed")
    d = bellwater.enrich(snapshot(source))
    if archive:
        import bellwater_archive
        bellwater_archive.extend(d)
    w = d["world"]
    w["commissions"] = [commissions.init(d,c,c["id"]) for c in w["commissions"]]
    tasks = commissions.catalogue(d)
    tuple(TopologicalSorter({k:c["requires"] for k,c in tasks.items()}).static_order())
    if (len(tasks) != (66 if archive else 60) or len(d["quests"]) != 10 or
            sum(bool(c.get("cross_city")) for c in tasks.values()) < 35):
        raise ValueError("Incomplete Bellwater catalogue")
    token = store.trial_time.set(w["clock_world"])
    try:
        commissions.sync(d)
    finally:
        store.trial_time.reset(token)
    files = store.documents(d)
    for key in ("providers","authentication"):
        rel = f"config/{key}.json"
        files[rel] = json.loads((source / rel).read_text())
    destination.mkdir(mode=0o700,parents=True)
    store.Store(destination).commit(files)
    return d


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination")
    parser.add_argument("--archive", action="store_true", help="Include the lost ferry documents and discoveries")
    args=parser.parse_args()
    data=build(args.source,args.destination,archive=args.archive)
    print("Bellwater prepared",len(data["quests"]),"initial assignments",
          sum(bool(c.get("cross_city")) for c in data["world"]["commissions"]),"intercity commissions")
