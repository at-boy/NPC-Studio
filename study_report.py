"""Read-only measurements from a controlled run. No model or server calls."""

import json
import re
from collections import Counter
from pathlib import Path
from itertools import groupby


def summarize(folder):
    base = Path(folder) / "worlds/default"

    def read(name):
        return json.loads((base / (name + ".json")).read_text())

    w = read("world")
    e = w["experiment"]
    timeline = read("timeline")
    logs = {k: read("model-logs/" + k) for k in read("log-index")}
    people = {
        f.parent.name: json.loads(f.read_text())
        for f in base.glob("npcs/*/profile.json")
    }
    per = {key: Counter() for key in people}
    choices = {k: [] for k in people}
    offered = Counter()
    models = Counter(l["request"]["model"] for l in logs.values() if l.get("request"))
    errors = []
    candidates = []
    for row in timeline:
        key = row["npc"]
        counts = per.get(key)
        log = logs.get(row["log"], {})
        if row.get("failed"):
            errors.append(row["id"])
        if counts is None:
            continue
        choice = log.get("decision", {})
        if row["kind"] == "Memory review":
            counts["reviews"] += int(bool(log.get("request")))
            counts["chose_reflection"] += int(bool(choice.get("reflect")))
            continue
        if not row.get("operation"):
            continue
        counts["decisions"] += 1
        if not row.get("failed"):
            op = row["operation"]
            counts[op] += 1
            if op == "item":
                counts["object." + row["item_op"]] += 1
            counts["boarded"] += int(
                op == "move"
                and row["destination"] == "swift"
                and row["location"] in ("harbour", "island")
            )
        if not (row.get("failed") and row["operation"] == "private"):
            counts["spoke"] += int(bool(choice.get("speech")))
            counts["memories"] += (
                len(row["memory_kinds"])
                if "memory_kinds" in row
                else int("Memory saved" in row["outcome"].splitlines())
            )
            for kind in row.get("memory_kinds", []):
                counts["memory." + kind] += 1
            counts["relationships"] += int(
                "Relationship updated" in row["outcome"].splitlines()
            )
            counts["goals"] += int("Goal updated" in row["outcome"].splitlines())
        choices[key].append((row["location"], row["summary"]))
        memory_log = logs.get(row.get("experience_log"), {})
        gesture = memory_log.get("decision", {}).get("narration", choice.get("action", ""))
        # Identify gestures worth reading. A text match is never proof an operation occurred.
        if (
            row.get("failed") or row.get("item_op") not in {"read", "write", "append"}
        ) and re.search(
            r"\b(reads?|reading|writes?|writing|wrote|jot(?:s|ted|ting)?|scribbl\w*|records?|recording|notes? down|pens?|copies|copying|signs?|inscribes?|transcribes?|documents?|drafts?|reviews?)\b",
            gesture,
            re.I,
        ):
            candidates.append(
                dict(
                    event=row["id"],
                    log=row["log"],
                    npc=people[key]["name"],
                    at=row["at"],
                    selected=row["summary"],
                    gesture=gesture,
                )
            )
        if not log.get("request"):
            continue
        context = json.loads(log["request"]["messages"][-1]["content"])
        menu = context.get("available_choices", [])
        for category, prefixes in {
            "writing": ("Write in ", "Append to "),
            "reading": ("Read ",),
            "private conversation": ("Talk privately to ",),
            "boarding": ("Move to The Swift",),
            "sleep": ("Return home and sleep", "Sleep aboard", "Sleep here"),
            "rest": ("Rest here",),
        }.items():
            if category == "boarding" and row["location"] not in ("harbour", "island"):
                continue
            if any(label.startswith(prefixes) for label in menu):
                offered[category] += 1
    runs = {}
    for key, p in people.items():
        history = read("npcs/" + key + "/sleep_history")
        per[key]["exhausted"] = sum(1 for entry in history if entry.get("forced"))
        per[key]["home_sleep"] = sum(
            1
            for entry in history
            if entry["state"] == "sleeping" and entry["location"] == p["home"]
        )
        longest = max(
            ((len(list(group)), pair[1]) for pair, group in groupby(choices[key])),
            default=(0, ""),
        )
        runs[p["name"]] = longest
    complete = e["status"] == "complete"
    links = [r[k] for r in timeline for k in ("log", "experience_log") if r.get(k)]
    return dict(
        experiment=e,
        events=len(timeline),
        model_requests=models,
        logs=len(logs),
        unlinked=len(set(logs) - set(links)),
        failed_events=errors,
        failed_logs=sum(l["status"] != "complete" for l in logs.values()),
        opportunities=offered,
        journeys=len(w["journeys"]),
        arrivals=sum(bool(j.get("arrived")) for j in w["journeys"]),
        scheduled=sum(j["actor"] == "schedule" for j in w["journeys"]),
        results={people[k]["name"]: per[k] for k in per},
        totals=sum(per.values(), Counter()),
        longest_repeat=runs,
        gestures_for_review=candidates,
        finished=complete and e["hours"] == e["duration"],
    )


if __name__ == "__main__":
    import sys

    print(json.dumps(summarize(sys.argv[1]), indent=2, ensure_ascii=False))
