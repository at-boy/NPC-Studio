"""Populate a fresh copy of the original Bellwater trial. No runtime decisions here."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import goods
import roads
import store


# Only the topic is safe to show a character without the corresponding knowledge.
# Some witnesses disagree. A second account from the same original is not corroboration.
ACCOUNTS = {
    "Ada": [
        ("Inside the cracked bell", "I saw a fresh file cut on the inside of the east bell."),
        ("Cause of the fracture", "I suspect someone weakened the bell after casting."),
        ("Size of the clapper", "The east clapper weighs seventeen pounds."),
        ("Arch hardware", "A copper pin secures the crown to its yoke."),
        ("Old tuning practice", "A pot of water under the bell reveals a double tone."),
        ("Maker's mark", "My castings bear a three-leaf stamp under the lip."),
        ("Bell Hall keys", "The keeper left the west door unlocked on rehearsal night."),
        ("Casting lot", "The east bell used metal from lot seven."),
        ("Safety inspection", "The scaffold has a split rung above the arch."),
        ("The choir's wish", "The choir wants a soft opening note for the youngest singers."),
    ],
    "Bram": [
        ("Test of the bronze", "A shaving from lot seven left a streak of lead on my stone."),
        ("Cause of the fracture", "I think an impurity alone cracked the bell."),
        ("East bell inspection", "Two new scratches crossed the old patina before rehearsal."),
        ("Proof of purchase", "A matching weight slip should have gone to the foundry."),
        ("Cold metal", "A warm chisel keeps the edge from crumbling in frost."),
        ("Bell hanger", "The hanger accepts a square bolt and rejects a round one."),
        ("Repair estimate", "A new yoke would cost six marks plus carriage."),
        ("Furnace colours", "At pouring heat a green flame is a warning."),
        ("Repair tools", "A fine ratchet turns the crown pin without moving the bell."),
        ("Workshop debts", "I still owe the tool keeper two days of labour."),
    ],
    "Cleo": [
        ("Treasury balance", "The concert purse is twenty silver marks short."),
        ("Last entry in the ledger", "The final debit reads 'winter passage' in violet ink."),
        ("Reason for the debit", "I suspect the missing sum was a private fare."),
        ("Cashbox seal", "The box had its original seal when I counted the coins."),
        ("Bell Hall rent", "The hall committee waived the rent this winter."),
        ("Printing allowance", "I set aside six marks for printing."),
        ("Rehearsal receipts", "Only numbered receipts can be matched to the register."),
        ("Freight protocol", "Emergency carriage is paid at double the ordinary rate."),
        ("Committee vote", "The committee rejected a plan to sell the old bell."),
        ("The last toll", "A toll collector gave me a receipt numbered forty-one."),
    ],
    "Dara": [
        ("Late sale", "A customer bought a fine file just after the night shift."),
        ("Cargo on the quay", "The shipment stamped seven spent a night on the wet quay."),
        ("The buyer's coat", "The late customer wore the blue coat of a stage hand."),
        ("Tool return", "A filed-down copper pin was left on the counter."),
        ("Shipping marks", "Green chalk indicates salvage metal."),
        ("Furnace closure", "The south furnace has been cold since the flood."),
        ("Fastest crossing", "The afternoon Heron takes freight after the passengers board."),
        ("Damaged packaging", "One sack on the winter shipment had a broken tie."),
        ("Casting teacher", "Old moulds in the loft carry the founders' measurements."),
        ("Foundry tally", "My tally records seven ingots and one bag of scrap."),
    ],
    "Ewan": [
        ("Name on the tool chit", "A stage carpenter called Nell signed the file out."),
        ("Inspection of lot seven", "An ingot in lot seven bore the green salvage mark."),
        ("What the carpenter ordered", "Nell ordered a replacement clapper pin, too."),
        ("Origin of the sale", "The file came from the case beside the foundry scales."),
        ("Counter hours", "I counted the drawer at dusk on the day of the sale."),
        ("The broken seal", "A hot seam can split a wax seal in a closed box."),
        ("Supplier's rate", "Salvage bronze sells for half the rate of new metal."),
        ("Accounts deadline", "The island accounts close on the seventh day."),
        ("Tools on loan", "A loan is recorded in chalk until the tool returns."),
        ("Mould repair", "The old sand mould needs a fresh clay lining."),
    ],
    "Fia": [
        ("The second edition", "I set a second version of the winter score for a smaller choir."),
        ("Programme numbering", "The winter print run skips number forty-one."),
        ("The coloured ink", "Violet ink was reserved for flood relief vouchers."),
        ("Last bar of the tune", "The second edition leaves a full bar of silence before the final note."),
        ("Plate condition", "A corner of the original plate chipped in the flood."),
        ("The print run", "Fifty sheets made it through the press on the first pass."),
        ("Auditor's copy", "I printed a duplicate bill for the ferry clerk."),
        ("Reed paper quality", "The best sheets have a watermark shaped like a reed."),
        ("Printer's shorthand", "The symbol of an oar means emergency dispatch."),
        ("Choir broadside", "A broadside advertised a second performance for children."),
    ],
    "Gus": [
        ("Where the printing plate went", "I put the original plate by the drying rack in Willow Press."),
        ("Score binding", "The two scores have different thread colours."),
        ("What the bindery received", "I counted forty-nine numbered programmes."),
        ("Bookbinder's knot", "The loose end of a blue stitch identifies my copies."),
        ("Hall copy", "The choir received an edition bound in blue thread."),
        ("The missing leaf", "A page was removed before I stitched the winter book."),
        ("The press ledger", "I found a transfer slip in the binding ledger."),
        ("Condition of the proof", "There is a water stain across the last note."),
        ("Wagon rates", "The Flint carries a box of books for one mark."),
        ("Lost property", "Two paper tickets turned up under the drying rack."),
    ],
    "Hale": [
        ("The unlisted package", "A passenger brought a waxed parcel onto the Lark after the manifest closed."),
        ("Passage voucher", "A violet voucher paid for an emergency crossing worth twenty marks."),
        ("Destination of the parcel", "I saw the parcel go up the Frostmere dome steps."),
        ("Reason for the debit", "I believe the fare covered an emergency delivery for the observatory."),
        ("Condition of the lens", "The blue lens had no scratches when I packed it."),
        ("Courier's receipt", "The courier receipt has a bell-shaped punch."),
        ("The winter pilot", "A relief pilot took the north channel."),
        ("Departure clock", "The quay clock ran five minutes slow that morning."),
        ("Pilot's custom", "Two short whistles mean ice in the channel."),
        ("Cargo satchel", "My canvas satchel has a second compartment for dispatches."),
    ],
    "Iris": [
        ("The concert hour", "The shadow crosses the meridian at 16:40 on the final day."),
        ("Observatory delivery", "A waxed parcel of replacement gears arrived for the dome."),
        ("Meridian signal", "Three blue flashes signal the moment of alignment."),
        ("Clock error", "The north clock gains one minute a day."),
        ("Silence in the score", "I think the silent bar marked a missed astronomical signal."),
        ("Lens mount", "The brass rim has a shallow notch at the zenith."),
        ("Dome repair", "The dome shutters failed during last month's freeze."),
        ("Pilot's sightline", "The west lantern disappears from view below the spit."),
        ("Cloud records", "The last concert night was cloudless."),
        ("Timekeeper's fee", "The dome never charges a fee for a time signal."),
    ],
    "Jory": [
        ("Reason the concert stopped", "The council stopped the concerts after a mistimed bell sent a rescue boat out early."),
        ("Silence in the score", "The silent bar was written to leave the rescue channel clear."),
        ("Old safety rule", "The final bell may sound only after the lookout's all-clear."),
        ("Rescue signal", "Four quick notes summon the winter lifeboat."),
        ("The archive index", "Volume four lists all rescue launches by date."),
        ("Composer's signature", "The composer drew a star instead of signing a name."),
        ("The lost rehearsal", "An empty page marks the rehearsal cancelled during the thaw."),
        ("Clockwork record", "My brass cylinder can play back the last concert."),
        ("The paper seal", "Dome dispatches used a crescent stamp that winter."),
        ("Last tuning", "The clock was tuned at noon on the day before the old concert."),
    ],
}

# (owner, position in their account list) -> another independent witness
WITNESSES = {
    ("Bram", 2): "Ada", ("Dara", 1): "Ewan", ("Hale", 1): "Fia",
    ("Gus", 2): "Fia", ("Iris", 2): "Jory", ("Jory", 2): "Iris",
}
DISPUTES = {
    "Cause of the fracture": "crack",
    "Reason for the debit": "fare",
    "Silence in the score": "silence",
}

# The directory gives leads, never the contents of another person's account.
LEADS = {
    "Ada": "Bram tests metal. Cleo keeps the accounts at Glassport. Ewan records tool sales on Cinder Quay.",
    "Bram": "Ada inspected the bell. Dara handles foundry shipments. Ewan runs the tool counter at Cinder Quay.",
    "Cleo": "Ask Ada and Bram in Glassport about the bell. Hale knows fares. Fia and Gus handle programmes in Reedwick.",
    "Dara": "Ewan keeps the tool chits. Bram tests metal and Ada casts bells in Glassport.",
    "Ewan": "Dara saw the evening customers. Ada and Bram know the Glassport workshop.",
    "Fia": "Gus keeps the printing plates in Reedwick. Hale travels with the Lark. Cleo keeps Glassport accounts.",
    "Gus": "Fia knows print runs. Cleo in Glassport has the concert budget. Jory keeps scores in Frostmere.",
    "Hale": "Cleo checks tolls in Glassport. Fia handles vouchers in Reedwick. Iris works with Jory at Frostmere.",
    "Iris": "Jory remembers the old concert. Hale carries dispatches. Fia prints music in Reedwick.",
    "Jory": "Iris knows the signals. Hale travels on the Lark. Gus binds music at Willow Press in Reedwick.",
}

# Previous experiences are individual recollections, never simulated transactions.
HISTORY = {
    "Ada": ("Bram held the tongs during my first pour.", "Cleo heard me take the blame.",
            "I learned to tune bells by ear.", "I missed the last Heron after a long shift.",
            "I promised the choir a kinder sound."),
    "Bram": ("Ada taught me the old maker's stamp.", "I used to sweep the foundry.",
             "Cleo paid me for a hinge repair.", "The forge burned a hole in my apron.",
             "I broke a tuning fork in a hurry once."),
    "Cleo": ("My mother counted tolls aloud.", "I heard Ada speak to the committee.",
             "Hale helped me count a long queue.", "I kept a concert ticket from childhood.",
             "I misplaced the box key and found it in my scarf."),
    "Dara": ("I won a race past the furnaces.", "I asked Ewan about apprenticeships.",
             "I watched the tide rise over the cobbles.", "I missed a shipment while warming my hands.",
             "I recognised a foundry song at the quay."),
    "Ewan": ("I inherited the counter from my aunt.", "I once lent Bram a pair of tongs.",
             "Dara brought me bread during the flood.", "I lost my chalk in the rain.",
             "I weighed my first ingot alone at twelve."),
    "Fia": ("Gus and I moved the press above the water.", "I printed a leaflet for the dock choir.",
            "I watched Cleo count out a printing fee.", "The press caught my sleeve once.",
            "I gave away the last of a cheap song sheet."),
    "Gus": ("Fia saved my press from the flood.", "I learned to bind with sail thread.",
            "A reader returned a book wrapped in silk.", "I sang a verse at the winter market.",
            "I saw a wagon wheel break on the cobbles."),
    "Hale": ("I carried charts for Iris as an apprentice.", "I learned to read channel ice.",
             "Cleo helped me find a lost passenger.", "A fog bank once hid the whole dome.",
             "I slept on the Lark during a snowstorm."),
    "Iris": ("I taught Hale to polish glass.", "Jory held a lantern while I adjusted the clock.",
             "I sketched a shadow on the dome wall.", "I saw blue ice drift past the quay.",
             "The shutter jammed during a storm."),
    "Jory": ("I heard the last winter concert.", "My maker fitted a new mainspring.",
             "I indexed the council minutes.", "I watched Iris take the noon sight.",
             "I counted footsteps at the archive door."),
}

TIES = [
    ("Ada", "Dara", "Exchanged letters about an apprenticeship."),
    ("Bram", "Ewan", "Worked the same furnace shift."),
    ("Bram", "Cleo", "Negotiated a workshop repair."),
    ("Cleo", "Hale", "Worked the winter toll queue together."),
    ("Cleo", "Fia", "Negotiated the choir printing budget."),
    ("Hale", "Jory", "Old acquaintances at the archive."),
    ("Gus", "Jory", "Once restored a damaged book together."),
    ("Fia", "Hale", "Know each other through the dispatch office."),
    ("Gus", "Cleo", "Disagree about the price of binding."),
    ("Iris", "Fia", "Share an interest in concert timing."),
    ("Ada", "Hale", "Met while waiting at the Glassport terminal."),
    ("Dara", "Bram", "Met on a tour of the foundry."),
]

# Contents are available only on reading. Object names are visible in the catalogue.
RELICS = [
    ("East bell rubbing", "hall", "A thin line runs against the grain."),
    ("Crown pin", "glass", ""),
    ("Assay stone", "glass", ""),
    ("Tool chit", "forge", "Nell, stage carpentry. Return the file by winter's end."),
    ("Weight slip", "cinder", "Lot seven. Check the salvage allowance before invoicing."),
    ("Foundry tally stick", "forge", ""),
    ("Concert cashbook", "hall", "Winter passage. Twenty marks. Voucher missing."),
    ("Toll receipt", "glass", "No. 41. Compare the duplicate in Reedwick."),
    ("Copper printing plate", "press", ""),
    ("Violet proof", "press", "Emergency passage. Two fares at ten marks each."),
    ("Blue binding sample", "reed", ""),
    ("Dome repair bill", "dome", "Replacement gears. Urgent passage paid from the concert purse."),
    ("Meridian dial", "frost", ""),
    ("Rescue cylinder", "dome", ""),
    ("Lookout's log", "frost", "The river launch left before the all-clear."),
    ("Conductor's baton", "hall", ""),
]

MYSTERIES = [
    ("fracture", "The broken east bell", "What caused the bell to crack?",
     ["Fracture", "Foundry"]),
    ("purse", "The short purse", "Can the committee account for the difference?",
     ["Treasury", "Print run"]),
    ("rest", "The silent bar", "Why did Bellwater stop performing the winter score?",
     ["Meridian", "Rescue", "Concert"]),
]


def _week(w, start):
    w["experiment"]["duration"] = 168
    w["knowledge"] += (
        " At a terminal, move inside the named vehicle before its scheduled departure. "
        "Remain aboard until arrival, then move out to enter the destination city. "
        "Between outer cities change at Glassport. Heron sails at 08 and 16, "
        "returns at 12 and 20. Flint leaves at 09 and 15, returns at 11 and 17. "
        "Lark sails at 07 and 17, returns at 12 and 22. Times are local."
    )
    # Reuse the published first-day timetable, including different journey durations.
    day_one = [r for r in w["routes"] if r["departure"].startswith(start.date().isoformat())]
    if len(day_one) != 12 or len(w["routes"]) != 36:
        raise ValueError("Expected the three-day Bellwater timetable")
    for day in range(3, 7):
        for route in day_one:
            when = datetime.fromisoformat(route["departure"]) + timedelta(days=day)
            w["routes"].append(dict(route, id=store.uid(), departure=when.isoformat(timespec="minutes")))
    w["routes"] = list(roads._routes(w["routes"], roads._places(w), ZoneInfo(w["timezone"])))
    w["events"].append(dict(
        id=store.uid(), name="Winter concert gathering", location="hall",
        date=(start + timedelta(days=6)).date().isoformat(), time="15:00", minutes=180,
        description="The four cities have been invited. No one yet knows whether the bells will ring.",
    ))


def _residents(w, cast, start):
    ids = {short: p["id"] for short, p in cast.items()}
    for a, b, text in TIES:
        for actor, other in ((a, b), (b, a)):
            cast[actor]["relationships"][ids[other]] = text
    for name, p in cast.items():
        p["knowledge"] = LEADS[name]
        for i, line in enumerate(HISTORY[name]):
            stamp = (start - timedelta(days=(5 - i) * 9)).astimezone(timezone.utc)
            p["memories"].append(dict(
                text=line, time=stamp.isoformat(), participants=[p["id"]],
                kind="observed", source="history", session="",
            ))
    w["facts"] = []
    by_source = {}
    for who, claims in ACCOUNTS.items():
        for i, (topic, answer) in enumerate(claims):
            key = f"f{len(w['facts']) + 1:03}"
            by_source[who, i] = key
            sources = [ids[who]]
            if (who, i) in WITNESSES:
                sources.append(ids[WITNESSES[who, i]])
            fact = dict(id=key, topic=topic, text=answer, sources=sources)
            if topic in DISPUTES:
                fact.update(topic=topic + " · " + who + "’s account", conflict=DISPUTES[topic])
            w["facts"].append(fact)
    return ids, by_source


CITIES = {"glass": "Glassport", "reed": "Reedwick", "cinder": "Cinder Quay", "frost": "Frostmere"}


# Travel commissions place the briefing before the journey. Sources are explicit
# in the seed only. Titles and previews describe the question, never the answer.
# Chain, ID, giver, candidates, start hour, origin, destination, source, claim
# index, report recipient, prerequisites.
DISPATCHES = [
    ("Fracture", "metal", "Ada", "Bram Hale", 6, "glass", "cinder", "Ada", 7, "Ewan", ()),
    ("Fracture", "yoke", "Bram", "Ada Cleo", 36, "glass", "cinder", "Bram", 6, "Dara", ("inspect",)),
    ("Fracture", "seam", "admin", "Ewan", 48, "cinder", "glass", "Ewan", 5, "Bram", ()),
    ("Fracture", "findings", "Ewan", "Dara", 66, "cinder", "glass", "Ewan", 2, "Ada", ("buyer",)),
    ("Foundry", "scrap", "Dara", "Ewan", 4, "cinder", "glass", "Dara", 4, "Bram", ()),
    ("Foundry", "debt", "admin", "Bram", 60, "glass", "cinder", "Bram", 9, "Ewan", ()),
    ("Foundry", "apprentice", "Ewan", "Dara", 18, "cinder", "glass", "Dara", 8, "Ada", ()),
    ("Foundry", "witness", "admin", "Dara", 96, "cinder", "glass", "Ewan", 0, "Cleo", ("buyer",)),
    ("Treasury", "check", "Cleo", "Hale Ada", 10, "glass", "reed", "Cleo", 9, "Fia", ()),
    ("Treasury", "tariff", "Fia", "Gus", 40, "reed", "glass", "Gus", 8, "Cleo", ()),
    ("Treasury", "dispatch", "admin", "Iris", 72, "frost", "glass", "Iris", 1, "Cleo", ()),
    ("Treasury", "seal", "admin", "Cleo", 80, "glass", "frost", "Cleo", 3, "Jory", ("balance",)),
    ("Print run", "print", "Gus", "Fia", 6, "reed", "glass", "Fia", 5, "Cleo", ()),
    ("Print run", "proofs", "admin", "Gus", 24, "reed", "glass", "Fia", 6, "Hale", ()),
    ("Print run", "funds", "Cleo", "Bram Ada", 64, "glass", "reed", "Cleo", 5, "Gus", ()),
    ("Print run", "copies", "admin", "Fia", 102, "reed", "glass", "Gus", 4, "Ada", ("plate",)),
    ("Meridian", "pilot", "Hale", "Cleo Ada", 18, "glass", "frost", "Hale", 6, "Iris", ()),
    ("Meridian", "error", "Iris", "Jory", 30, "frost", "glass", "Iris", 3, "Hale", ()),
    ("Meridian", "time", "admin", "Jory", 92, "frost", "glass", "Iris", 0, "Cleo", ("hour",)),
    ("Rescue", "council-order", "Jory", "Iris", 12, "frost", "glass", "Jory", 2, "Cleo", ()),
    ("Rescue", "lifeboat", "admin", "Iris", 52, "frost", "glass", "Jory", 3, "Ada", ()),
    ("Rescue", "weather", "admin", "Hale", 102, "glass", "frost", "Hale", 8, "Jory", ()),
    ("Concert", "childrens", "Fia", "Gus", 54, "reed", "glass", "Fia", 9, "Ada", ()),
    ("Concert", "tuning", "Ada", "Bram Cleo", 78, "glass", "reed", "Ada", 4, "Fia", ()),
    ("Concert", "edition", "admin", "Gus", 116, "reed", "glass", "Fia", 3, "Cleo", ("ink",)),
]


def _commissions(w, ids, facts):
    items = {t["name"]: t["id"] for t in w["objects"]}
    rows = w["commissions"] = []

    def step(kind, witness, n, target=None):
        value = dict(kind=kind, fact=facts[witness, n])
        if target:
            value["target"] = ids[target]
        return value

    def visit(site):
        return dict(kind="visit", target=site)

    def intro(a, b):
        return dict(kind="introduce", target=ids[a], other=ids[b])

    def carry(item, dest, origin=None):
        obtain = dict(kind="obtain", item=items[item], quantity=1)
        deliver = dict(kind="deliver", item=items[item], target="place:" + dest, quantity=1)
        return [visit(origin), obtain, visit(dest), deliver] if origin else [obtain, deliver]

    def task(key, title, giver, candidates, steps, *, after=(), starts=0, expires=168,
             policy="first", required=False, marks=3, via="system"):
        people = [ids[name] for name in candidates.split()]
        if giver == "admin":
            policy = "individual"
        cities = {s["target"] for s in steps if s["kind"] == "visit" and s["target"] in CITIES}
        rows.append(dict(
            cross_city=len(cities) >= 2,
            id=key, title=title, chain=chain, giver=ids.get(giver, giver), eligible=people,
            policy=policy, limit=1 if policy == "first" else len(people), required=required,
            starts=starts, expires=expires, requires=list(after), steps=steps,
            reward=dict(type=items["Silver mark"], quantity=marks,
                        via="person:" + ids[via] if via in ids else via),
        ))

    chain = "Fracture"
    task("inspect", "Ask Ada about the inside of the east bell", "admin", "Bram",
         [step("learn", "Ada", 0), step("investigate", "Ada", 0)], via="place:glass")
    task("test", "Ask Bram about the bronze test", "Cleo", "Ada Hale",
         [step("learn", "Bram", 0), step("report", "Bram", 0, "Cleo")],
         required=True, via="Cleo")
    task("hear", "Compare two witnesses to the east bell inspection", "admin", "Cleo",
         [step("confirm", "Bram", 2)], after=["inspect"])
    task("rubbing", "Carry the Bell Hall rubbing from Glassport to Cinder Quay", "Bram", "",
         carry("East bell rubbing", "cinder", "glass"), after=["inspect"], via="Bram")
    task("panel", "Introduce Ada and Bram at the inquiry", "admin", "Cleo",
         [intro("Ada", "Bram")], after=["hear", "test"], marks=6)

    chain = "Foundry"
    task("buyer", "Find the name on Ewan’s tool chit", "admin", "Dara",
         [step("learn", "Ewan", 0), step("investigate", "Ewan", 0)])
    task("coat", "Tell Ewan about the late customer", "Ewan", "Dara",
         [step("inform", "Dara", 2, "Ewan")], required=True, via="Ewan")
    task("tool", "Bring the foundry chit to Cinder Quay", "Dara", "Ewan",
         carry("Tool chit", "cinder"), after=["buyer"], via="place:cinder")
    task("lot", "Consult the quay witnesses about the cargo", "admin", "Bram",
         [visit("glass"), visit("cinder"), step("confirm", "Dara", 1)], starts=18, marks=6)
    task("audit", "Return from Cinder Quay and explain the evidence to Ada", "admin", "Bram",
         [visit("cinder"), visit("glass"), step("report", "Dara", 1, "Ada")], after=["lot", "inspect"], via="Ada")

    chain = "Treasury"
    task("balance", "Consult Cleo about the concert purse", "admin", "Hale",
         [step("learn", "Cleo", 0), step("investigate", "Cleo", 0)])
    task("fare", "Trace the passage voucher with Hale", "Cleo", "Bram Ada",
         [step("learn", "Hale", 1), step("report", "Hale", 1, "Cleo")],
         policy="individual", starts=8, expires=120, via="place:hall")
    task("books", "Bring the cashbook from Bell Hall to Glassport", "Hale", "",
         carry("Concert cashbook", "glass"), after=["balance"])
    task("match", "Check the voucher with Hale and Fia", "admin", "Cleo",
         [visit("glass"), visit("reed"), step("confirm", "Hale", 1)], after=["balance"], marks=7)
    task("explain", "Report the ledger entry to the metalworker", "admin", "Cleo",
         [step("inform", "Cleo", 1, "Bram")], after=["match", "books"], via="Bram")

    chain = "Print run"
    task("plate", "Ask Gus to account for the printing plate", "admin", "Fia",
         [step("learn", "Gus", 0), visit("press")])
    task("ink", "Tell the binder about the coloured ink", "Gus", "Fia",
         [step("inform", "Fia", 2, "Gus")], via="Gus", expires=96)
    task("proof", "Carry the Willow Press proof from Reedwick to Glassport", "Fia", "Gus",
         carry("Violet proof", "glass", "reed"), after=["plate"], via="place:reed")
    task("count", "Check the programme count with Gus and Fia", "admin", "Hale",
         [visit("glass"), visit("reed"), step("confirm", "Gus", 2)], starts=24, marks=6)
    task("numbers", "Report the verified programme count to Cleo", "admin", "Hale",
         [visit("reed"), visit("glass"), step("report", "Gus", 2, "Cleo")], after=["count", "balance"], via="Cleo")

    chain = "Meridian"
    task("hour", "Find the concert hour from Iris", "admin", "Jory",
         [step("learn", "Iris", 0), step("investigate", "Iris", 0)], via="place:dome")
    task("record", "Give Iris the old clockwork account", "Iris", "Jory",
         [step("inform", "Jory", 7, "Iris")], required=True, via="Iris")
    task("signal", "Check the meridian signal with Jory and Iris", "admin", "Hale",
         [visit("glass"), visit("frost"), step("confirm", "Iris", 2)], starts=12, marks=6)
    task("gears", "Carry the Star Dome repair bill from Frostmere to Glassport", "Jory", "",
         carry("Dome repair bill", "glass", "frost"), after=["hour"], via="place:frost")
    task("clock", "Report the signal to the concert committee", "admin", "Hale",
         [visit("frost"), visit("glass"), step("report", "Iris", 2, "Cleo")], after=["signal", "hour"], via="Cleo")

    chain = "Rescue"
    task("history", "Ask Jory why the old concert stopped", "admin", "Iris",
         [step("learn", "Jory", 0), step("investigate", "Jory", 0)])
    task("launch", "Take the lookout’s log to Star Dome", "Iris", "Jory Hale",
         carry("Lookout's log", "dome"), starts=12, expires=144, via="Iris")
    task("account", "Tell Jory your reading of the silent bar", "Jory", "Iris",
         [step("inform", "Iris", 4, "Jory")], after=["history"])
    task("silence", "Find Jory’s account of the silent bar", "admin", "Iris",
         [step("learn", "Jory", 1), step("investigate", "Jory", 1)], after=["history"])
    task("warning", "Give Cleo the archive account of the old concert", "admin", "Iris",
         [visit("frost"), visit("glass"), step("report", "Jory", 0, "Cleo")], after=["silence", "hour"], marks=8)

    chain = "Concert"
    task("ushers", "Learn the choir’s wishes and visit Bell Hall together", "Cleo", "Bram Hale",
         [step("learn", "Ada", 9), visit("hall")], policy="cooperative", starts=6,
         required=True, marks=4, via="Cleo")
    task("invite", "Recruit a pair of ushers for Bell Hall", "admin", "Cleo",
         [dict(kind="recruit", commission="ushers")], starts=6)
    task("council", "Introduce the treasurer to the courier", "admin", "Ada",
         [intro("Cleo", "Hale")], starts=16)
    task("baton", "Bring the baton from Bell Hall to Glassport", "Ada", "",
         carry("Conductor's baton", "glass"), after=["invite"], starts=48, via="place:glass")
    task("concert", "Bring the confirmed inspection to Bell Hall", "admin", "Cleo",
         [visit("hall"), step("investigate", "Bram", 2)], after=["hear", "ushers"],
         starts=96, marks=10)

    for chain, key, giver, candidates, hour, origin, dest, source, index, target, reqs in DISPATCHES:
        topic = ACCOUNTS[source][index][0]
        title = f"{CITIES[origin]} to {CITIES[dest]} · Brief {target} on {topic.lower()}"
        task(key, title, giver, candidates,
             [visit(origin), step("learn", source, index), visit(dest),
              step("inform", source, index, target)],
             starts=hour, after=reqs, marks=5, via=target)


def enrich(d):
    """Expand a clean in-memory trial seed without touching a running world or prior records."""
    w = d["world"]
    exp = w.get("experiment", {})
    cast = {p["name"].split()[0]: p for p in d["npcs"].values()}
    if (w.get("name") != "Bellwater" or exp.get("status") != "ready" or exp.get("hours") != 0
            or exp.get("duration") != 72 or set(cast) != set(ACCOUNTS) or len(d["npcs"]) != 10
            or len(d.get("quests", {})) != 10 or d.get("logs") or d.get("sessions")
            or any(w.get(key) for key in ("facts", "commissions", "mysteries"))):
        raise ValueError("Expected a fresh original Bellwater seed")
    start = datetime.fromisoformat(exp["start"])
    _week(w, start)
    ids, facts = _residents(w, cast, start)
    token = store.trial_time.set(w["clock_world"])
    try:
        for name, site, note in RELICS:
            t = goods.definition(dict(name=name, writable=bool(note), unique=True))
            w["objects"].append(t)
            goods.create(d, dict(type=t["id"], holder="place:" + site, text=note))
    finally:
        store.trial_time.reset(token)
    w["mysteries"] = [dict(id=k, title=t, description=desc, chains=chains)
                      for k, t, desc, chains in MYSTERIES]
    _commissions(w, ids, facts)
    return d
