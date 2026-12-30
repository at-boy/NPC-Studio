"""Optional archive study on top of the original Bellwater week."""

import goods
import store


def extend(d):
    w = d["world"]
    if w.get("discoveries") or len(w.get("commissions", [])) != 60:
        raise ValueError("Start with a fresh Bellwater week")
    token = store.trial_time.set(w["clock_world"])
    try:
        _archive(d, w)
    finally:
        store.trial_time.reset(token)


def _archive(d, w):
    people = {p["name"].split()[0]: p for p in d["npcs"].values()}
    coin = next(t["id"] for t in w["objects"] if t["name"] == "Silver mark")
    w["mysteries"].append(dict(id="night-ferry", title="The uncounted crossing",
        description="A ferry was struck from the winter register. What happened on its last run?",
        chains=["Night ferry"]))
    w["knowledge"] += (" The cities are reconstructing the lost night ferry register. Old notices "
                       "remain at Glassport and Reedwick. Weathered fittings survive on the other quays.")
    links = w["discoveries"] = []

    def claim(key, topic, text, witness=None, conflict=""):
        sources = [people[witness]["id"]] if witness else []
        w["facts"].append(dict(id=key, topic=topic, text=text, sources=sources,
                               conflict=conflict, importance="high"))

    claim("manifest", "Last cargo of the night ferry",
          "There were twelve children aboard, entered as twelve empty lamp cases.", "Jory", "cargo")
    claim("empty", "The ferryman’s sworn account",
          "The ferry carried only empty lamp cases. No passengers crossed.", conflict="cargo")
    claim("water", "Winter flood line", "A surge drowned the lower pier before the midnight bell.")
    claim("landing", "Where the passengers went", "The Willow Press cellar sheltered twelve children.")
    claim("ring", "A maker’s mark on the mooring ring",
          "The bronze ring bears the old rescue guild’s three notches.")
    claim("seal", "The printer of the replacement register",
          "The entries were reset under a false seal at the request of the rescue guild.", "Fia")
    claim("code", "The rescue guild’s lamp code",
          "A lamp in a cellar window promised sanctuary for one night.")
    people["Jory"]["knowledge"] += " You witnessed the night ferry crossing before the register was lost."
    people["Fia"]["knowledge"] += " You once reset a page in the night ferry register under pressure."

    def prop(name, site, note=None, facts=(), offers=(), *, hidden=False, fixed=False):
        # Object types are public. Keep the names of concealed copies on the instances.
        public_name = ("Folded paper" if site == "hall" else "Pocket notebook") if hidden else name
        kind = goods.definition(dict(name=public_name, writable=note is not None, portable=not fixed, unique=True))
        w["objects"].append(kind)
        obj = goods.create(d, dict(type=kind["id"], holder="place:" + site, text=note or "",
                                  title=name if hidden else "", visibility="hidden" if hidden else "visible"))
        if facts or offers:
            links.append(dict(item=obj["id"], kind="examine" if note is None else "read",
                              facts=list(facts), commissions=list(offers)))
        return obj["id"]

    prop("Night ferry appeal", "glass",
         "Who remembers our crossing? Search Bell Hall for the folded manifest. Compare it with "
         "Jory’s testimony in Frostmere. Fia may know who reset the page. Return your findings to Cleo.",
         offers=["crossing"], fixed=True)
    manifest = prop("Folded ferry manifest", "hall",
                    "12 lamp cases. In a child's hand beneath the tally: our names were safer this way.",
                    ["manifest"], ["check-landing"], hidden=True)
    prop("Ferryman’s affidavit", "reed", "I sailed without passengers and swear the cargo was empty.",
         ["empty"], ["counterclaim"], fixed=True)
    cellar = prop("Cellar register", "press", "Twelve extra bowls laid out below the press on flood night.",
                  ["landing"], ["cellar-dispatch"], fixed=True)
    flood = prop("Silt-stained steps", "frost", None, ["water"], ["flood-note"], fixed=True)
    ring = prop("Scarred mooring ring", "cinder", None, ["ring"], ["test-ring"], fixed=True)
    prop("Watchman’s pocket diary", "dome", "One lamp, one night. The guild shone a light below stairs.",
         ["code"], hidden=True)
    notice = prop("Flood bulletin", "frost", "")
    letter = prop("Cellar dispatch", "press", "")

    def visit(site):
        return dict(kind="visit", target=site)

    def task(key, title, *steps):
        w["commissions"].append(dict(id=key, title=title, giver="discovery", chain="Night ferry",
             starts=0, expires=168, steps=list(steps), policy="first", limit=1,
             cross_city=len({s["target"] for s in steps if s["kind"] == "visit"}) >= 2,
             reward=dict(type=coin, quantity=12 if key=="crossing" else 4, via="system")))

    task("crossing", "Reconstruct the crossing for Cleo · search Bell Hall, consult Jory and Fia",
         visit("glass"), dict(kind="locate", item=manifest), dict(kind="read", item=manifest),
         visit("frost"), dict(kind="confirm", fact="manifest"), visit("reed"),
         dict(kind="read", item=cellar), dict(kind="learn", fact="seal"),
         visit("glass"), dict(kind="report", fact="manifest", target=people["Cleo"]["id"]))
    task("check-landing", "Follow the tally to Willow Press",
         visit("glass"), visit("reed"), dict(kind="read", item=cellar))
    task("counterclaim", "Compare the affidavit with the hidden manifest in Bell Hall",
         visit("reed"), visit("glass"), dict(kind="read", item=manifest), dict(kind="investigate", fact="empty"))
    task("cellar-dispatch", "Record the cellar account in the dispatch and take it to Ada",
         visit("reed"), dict(kind="document", item=letter, fact="landing"), visit("glass"),
         dict(kind="deliver_document", item=letter, target=people["Ada"]["id"]))
    task("flood-note", "Record the high water on the bulletin and post it in Frostmere",
         dict(kind="document", item=notice, fact="water"),
         dict(kind="publish", item=notice, fact="water", target="frost"))
    task("test-ring", "Investigate the marks on the quay and report to Ewan",
         dict(kind="examine", item=ring), dict(kind="investigate", fact="ring"),
         dict(kind="report", fact="ring", target=people["Ewan"]["id"]))
