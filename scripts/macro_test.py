#!/usr/bin/env python3
"""What moves crypto from outside it (Jack, 15 December 2026): the Fed, inflation, jobs and stocks, from the agency's page to
the wire, the Brief and the home.

WHAT HAPPENED. The Federal Reserve raised its rate on December 9, 2026. The desk's editor ranked it first that evening; the
wire's number check cut the line because the Fed writes "4 to 4-1/4 percent" and the line said 4.0%-4.25%; and the Brief, which
reads only the desk's stories and boards, never heard of it. November's inflation report went the same way on December 10.
No Brief that week named either, while the S&P 500 fell five percent in five sessions.

THE RECORDS ARE REAL: the Federal Reserve's statements, the Bureau of Labor Statistics' two summaries and the daily closes
were read in a browser on December 15, 2026 (fixtures/macro/), the two wire lines are the ones the desk wrote and lost
(site/data/wire.json, source_cuts, December 9 and 10) and the Brief is the one it published on December 10. Cases marked
SYNTHETIC are written by hand to reach a rule the real week does not. No network, no model call.

  python3 scripts/macro_test.py      # exit 1 on any failure
"""
import copy
import datetime as dt
import json
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
FX = os.path.join(HERE, "fixtures", "macro")
UTC = dt.timezone.utc
NIGHT = dt.datetime(2026, 12, 16, 0, 10, tzinfo=UTC)              # 7:10 PM ET on Tuesday, December 15
FED_LINE = "Federal Reserve raised rates by 25 basis points to 4.0%-4.25% and projected further hikes in 2027"
CPI_LINE = "November CPI drops 0.1% monthly but core inflation stays well above 2% target"
# what the feed gave the check on December 9: the release's headline and its one-line summary, and no figure
FEED_ONLY = ("Federal Reserve issues FOMC statement. " + "The Board of Governors of the Federal Reserve System published the "
             "statement of the Federal Open Market Committee's December meeting on its website, with the implementation note "
             "and the projections the participants submitted, and the Chair held a press conference in the afternoon. ") * 2


def guarded(fails, msg, fn):
    try:
        ok = bool(fn())
    except Exception as e:                                   # noqa: BLE001
        ok, msg = False, f"{msg} [{type(e).__name__}: {str(e)[:120]}]"
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        fails.append(msg)


def _load(name):
    with open(os.path.join(FX, name), encoding="utf-8") as fh:
        return json.load(fh)


def pages(refuse=()):
    """A reader that answers with the recorded pages; a name in `refuse` is a refused page."""
    fed, bls, charts = _load("fed_statements.json")["statements"], _load("bls_2026-12.json"), _load("closes_2026-12-15.json")["charts"]

    def fetch(url, kind="json"):
        if any(r in url for r in refuse):
            raise ValueError("HTTP 403")
        if "federalreserve.gov" in url:
            day = re.search(r"monetary(\d{8})a", url).group(1)
            s = next((x for x in fed if x["date"].replace("-", "") == day), None)
            if not s:
                raise ValueError("HTTP 404")
            return f"<html><body><script>var x=1</script><p>{s['text']}</p></body></html>"
        if "cpi.nr0" in url:
            return f"<pre>{bls['cpi']}</pre>"
        if "empsit.nr0" in url:
            return f"<pre>{bls['jobs']}</pre>"
        return charts[urllib.parse.unquote(url.split("/chart/")[1].split("?")[0])]
    return fetch


def reading_cases(fails):
    print("1. the pages, read: a figure is the agency's own or it is not there")
    import macro
    for s in _load("fed_statements.json")["statements"]:
        got = macro.fed_statement(s["text"])
        guarded(fails, f"the Fed's statement of {s['date']}: {s['want'][0]}, {s['want'][2]:.2f}% to {s['want'][3]:.2f}%",
                lambda got=got, s=s: [got["action"], got["by"], got["low"], got["high"], got["vote"]] == s["want"])
    guarded(fails, "a page without the Committee's sentence reads as nothing, never a guess",
            lambda: macro.fed_statement("The Federal Reserve Board announced the approval of a merger at 4 to 4-1/4 percent.") is None)
    bls = _load("bls_2026-12.json")
    guarded(fails, "November's inflation report: down 0.1% on the month, up 3.7% on the year, core 2.9%, released December 10",
            lambda: (lambda c: (c["month_pct"], c["year_pct"], c["core_year_pct"], c["month"], c["date"])
                     == (-0.1, 3.7, 2.9, "November", "2026-12-10"))(macro.cpi_release(bls["cpi"])))
    guarded(fails, "November's jobs report: 6,000 fewer on payrolls, unemployment 4.0%, released December 4",
            lambda: (lambda j: (j["change"], j["unemployment_pct"], j["month"], j["date"])
                     == (-6000, 4.0, "November", "2026-12-04"))(macro.jobs_release(bls["jobs"])))
    head = "embargoed until 8:30 a.m. (ET) Friday, January 8, 2027 "
    for text, want in (("Total nonfarm payroll employment rose by 119,000 in December, and the unemployment rate, at 4.4 percent, changed little.", 119000),
                       ("Total nonfarm payroll employment changed little in December (+22,000) and has shown little change since April. The unemployment rate, at 4.3 percent, also changed little.", 22000),
                       ("Total nonfarm payroll employment fell by 105,000 in December. In December, the unemployment rate, at 4.6 percent, was little changed.", -105000)):
        guarded(fails, f"SYNTHETIC, the report's other wordings: {text[33:64]}... reads {want:,}",
                lambda text=text, want=want: macro.jobs_release(head + text)["change"] == want)
    rec = macro.read(NIGHT, pages(), {})
    rows = {r["name"]: r for r in rec["markets"]}
    guarded(fails, "the S&P 500's day is its last close against the one before it, 1.30% down, which is the feed's own figure for the day",
            lambda: rows["S&P 500"]["chg"] == -1.30 and rows["S&P 500"]["chg5"] == -5.01 and rows["S&P 500"]["date"] == "2026-12-15")
    guarded(fails, "the 10-year yield's change is in points, not percent of itself",
            lambda: rows["10-year Treasury yield"]["unit"] == "points" and abs(rows["10-year Treasury yield"]["chg5"]) < 0.5)
    noon = dt.datetime(2026, 12, 15, 17, 0, tzinfo=UTC)
    guarded(fails, "at noon on a trading day the session's bar is not a close: the last close is the day before's",
            lambda: {r["date"] for r in macro.read(noon, pages(), {})["markets"]} == {"2026-12-14"})
    guarded(fails, "every sentence the module writes is whole: no placeholder, no dash the house bans, a period at its end",
            lambda: all(x.endswith(".") and "None" not in x and not re.search("[–—]", x)
                        for x in [fn(rec[k]) for k, fn, _n in macro.LINES] + [macro.market_words(r) for r in rec["markets"]]))
    guarded(fails, "none of them says what it did to a price",
            lambda: not any(re.search(r"bitcoin|crypto|because|drove|sent|triggered", x, re.I)
                            for x in [fn(rec[k]) for k, fn, _n in macro.LINES] + [macro.market_words(r) for r in rec["markets"]]))


def failing_cases(fails):
    print("2. a page that refuses costs its own reading and nothing else")
    import macro
    good = macro.read(NIGHT, pages(), {})
    part = macro.read(NIGHT, pages(refuse=("bls.gov",)), good)
    guarded(fails, "the BLS refuses: its last good readings stand with their own dates, the Fed and the closes are read",
            lambda: part["cpi"] == good["cpi"] and part["jobs"] == good["jobs"] and part["not_read"] == ["cpi", "jobs"] and part["fed"]["date"] == "2026-12-09")
    guarded(fails, "everything refuses and nothing is on file: an empty record, never a zero",
            lambda: not [k for k in ("fed", "cpi", "jobs", "markets") if k in macro.read(NIGHT, pages(refuse=("",)), {})])
    newer = dict(good, cpi=dict(good["cpi"], date="2027-01-13", year_pct=3.5))
    guarded(fails, "SYNTHETIC: an older page never replaces a newer reading", lambda: macro.read(NIGHT, pages(), newer)["cpi"]["date"] == "2027-01-13")
    morning = dt.datetime(2026, 12, 9, 14, 0, tzinfo=UTC)

    def before(url, kind="json"):
        if "20261209" in url:
            raise ValueError("HTTP 404")
        return pages()(url, kind)
    guarded(fails, "the morning of a decision: the new statement is not out, so the rate in force is the last meeting's",
            lambda: (lambda f: f["date"] == "2026-10-28" and f["action"] == "held")(macro.read(morning, before, {})["fed"]))
    guarded(fails, "the Fed's rate stops being the last word once a later meeting has ended; a report after 45 days; a close after four",
            lambda: "fed" in macro.standing(good, "2027-01-27") and "fed" not in macro.standing(good, "2027-01-28")
            and "cpi" not in macro.standing(good, "2027-02-01") and len(macro.standing(good, "2026-12-19")["markets"]) == 3
            and not macro.standing(good, "2026-12-20")["markets"])


def _wire(line, source_texts, decisions=(), readings=None, corrob=()):
    import wire

    class Gate:
        def text(self, t, _w=""):
            return t
    c = {"id": "c001", "headline": "Federal Reserve issues FOMC statement", "snippet": FEED_ONLY, "url": "https://www.federalreserve.gov/x",
         "source": "Federal Reserve", "corroboration": list(corrob)}
    ed = {"ranked": [{"id": "c001", "headline": c["headline"], "wire_line": line, "source_urls": [c["url"]], "source_outlets": ["Federal Reserve"]}],
          "calendar_decisions": list(decisions)}
    return wire.build(ed, {"clusters": [c]}, {"verdicts": []}, {}, "2026-12-09T23:15:32Z", gate=Gate(), log=lambda *_a: None,
                      source_texts=source_texts, readings=readings)


def wire_cases(fails):
    print("3. the wire: the two lines the desk lost, judged on the pages it had read")
    import macro
    import wire
    fed, cpi = _load("fed_statements.json")["statements"][-1]["text"], _load("bls_2026-12.json")["cpi"]
    guarded(fails, "the premise: on the feed's words alone, December 9's line is still cut (4% is nowhere in them)",
            lambda: wire.source_check(FED_LINE, [FEED_ONLY])[0] == "")
    guarded(fails, "December 9's line stands whole on the Fed's own statement: 25 basis points, 4.0% and 4.25% are all in it",
            lambda: wire.source_check(FED_LINE, [fed]) == (FED_LINE, []))
    guarded(fails, "December 10's line keeps its figure and loses only the clause the BLS page does not carry (the part is not the whole)",
            lambda: (lambda r: r[0] == "November CPI drops 0.1% monthly." and len(r[1]) == 1 and "2%" in r[1][0]["why"])(wire.source_check(CPI_LINE, [cpi])))
    texts = {"c001": [{"url": "https://www.federalreserve.gov/x", "source_text": fed}]}
    guarded(fails, "built as the evening run builds it, with the verifier's pages, the line is on the wire",
            lambda: [w["line"] for w in _wire(FED_LINE, texts)["items"]] == [FED_LINE])
    guarded(fails, "the desk's own boards are not a page a wire line links: a figure only they carry is still cut",
            lambda: not _wire(FED_LINE, {"c001": [{"url": "desk://market-boards", "source_text": fed}]})["items"])
    wrong = FED_LINE.replace("4.0%-4.25%", "4.5%-4.75%")
    guarded(fails, "a wrong figure is still cut on the same page", lambda: wire.source_check(wrong, [fed])[0] == "" and "4.5%" in wire.source_check(wrong, [fed])[1][0]["why"])
    guarded(fails, "and so is a wrong step: 50 basis points is not a quarter point",
            lambda: "0.5%" in wire.source_check(FED_LINE.replace("25 basis", "50 basis"), [fed])[1][0]["why"])
    dec = [{"title": "FOMC meeting concludes, with a Summary of Economic Projections", "decision": "cover", "cluster_id": "c001"}]
    rec = macro.read(dt.datetime(2026, 12, 10, 0, 0, tzinfo=UTC), pages(), {})
    guarded(fails, "a promised date whose line fails prints the agency's own line; it is never dropped in silence",
            lambda: [w["line"] for w in _wire(wrong, texts, dec, rec)["items"]] == [macro.fed_line(rec["fed"])])
    guarded(fails, "the same failure on a story nobody promised is dropped as before", lambda: not _wire(wrong, texts, (), rec)["items"])
    n = lambda t: wire._numbers(t)
    for text, want in (("by 1/4 percentage point", [(0.25, "pct")]), ("a quarter of a percentage point", [(0.25, "pct")]),
                       ("a quarter-point hike", [(0.25, "pct")]), ("a 25-basis-point move", [(0.25, "pct")]), ("3¾%", [(3.75, "pct")]),
                       ("4.00-4.25%", [(4.0, "pct"), (4.25, "pct")]), ("a 0.7-percent increase", [(0.7, "pct")]),
                       ("between 4 and 4.25 percent", [(4.0, "pct"), (4.25, "pct")])):
        guarded(fails, f"'{text}' reads {want}", lambda text=text, want=want: n(text) == want)
    for text, want in (("trades around the clock, 24/7", []), ("the fourth quarter points to weaker demand", []), ("a 5-1 vote", []),
                       ("from $500 to 4 percent", [(500.0, "usd"), (4.0, "pct")])):
        guarded(fails, f"'{text}' gains no figure it does not state",
                lambda text=text, want=want: [x for x in n(text) if x[1] != "n"] == want)


def brief_cases(fails):
    print("4. the Brief: told once, told late rather than never, and in the agency's figures")
    import desk_calendar
    import macro
    import wrap
    rec = macro.read(dt.datetime(2026, 12, 11, 0, 0, tzinfo=UTC), pages(), {})
    with open(os.path.join(HERE, "site", "content", "2026-12-10-evening-brief.json"), encoding="utf-8") as fh:
        ran = json.load(fh)
    cal = desk_calendar.with_schedules({"entries": desk_calendar.fomc_entries("2026-12-10")}, "2026-12-10")
    blk = macro.brief_block(cal, rec, "2026-12-10")
    guarded(fails, "on December 10 the Brief is handed the Fed's decision and the inflation report as just out, and the jobs report as what stands",
            lambda: [r["event"] for r in blk["released"]] == ["Rate decision", "Inflation report (CPI)"] and [r["event"] for r in blk["in_force"]] == ["Jobs report"])
    guarded(fails, "it is handed the next dates: the Fed's gauge and GDP past the look ahead are not there, the next jobs report, CPI and decision are",
            lambda: [c["event"] for c in blk["coming"]][-3:] == ["Jobs report", "Inflation report (CPI)", "The Fed's rate decision"]
            and "Wednesday, January 27, 2027" == blk["coming"][-1]["date"])
    obj = {"dek": ran["dek"], "body": "\n\n".join(ran["body"]), "bottom_line": ran["bottom_line"]}
    fixed, added = macro.ensure_events(obj, blk)
    guarded(fails, "the Brief the desk published that night told neither; both are added as its second paragraph, and nothing it wrote is changed",
            lambda: len(added) == 2 and fixed["body"].split("\n\n")[1] == " ".join(added)
            and [p for i, p in enumerate(fixed["body"].split("\n\n")) if i != 1] == [p for p in obj["body"].split("\n\n") if p.strip()])
    guarded(fails, "told once: the next night's Brief is not made to say it again",
            lambda: "released" not in macro.brief_block(cal, rec, "2026-12-11", earlier=fixed["body"]) and macro.ensure_events(fixed, blk)[1] == [])
    guarded(fails, "naming the bank is not telling the decision: the December 10 wire's 'pending Federal Reserve sign-off' does not count",
            lambda: not macro.said("Rate decision", "FDIC approves final rule governing stablecoin issuers, joining OCC and pending Federal Reserve sign-off.")
            and macro.said("Rate decision", "The Fed raised rates a quarter point.") and not macro.said("Inflation report (CPI)", "Inflation worries weighed on traders."))
    guarded(fails, "a result from four days back is what stands, not news", lambda: "released" not in macro.brief_block(cal, rec, "2026-12-14"))
    guarded(fails, "a Brief that states a reading links the page it came from, and only then",
            lambda: [s["url"] for s in macro.sources(rec, fixed["body"])][0].endswith("monetary20261209a.htm") and macro.sources(rec, "A quiet day.") == [])
    guarded(fails, "the Brief's own belts pass the added sentences", lambda: wrap.belts(fixed["body"], fixed["dek"], fixed["bottom_line"], None)
            == wrap.belts(obj["body"], obj["dek"], obj["bottom_line"], None))
    seen = {}

    class Client:
        def call_json(self, _stage, _system, user, validate=None, **_k):
            seen["user"] = user
            return {"problems": []}
    wrap.check(Client(), obj, [], {}, extras={"market_context": blk}, edition_date="2026-12-10")
    guarded(fails, "the fact check is handed what the writer was: the Fed's line is among its permitted inputs",
            lambda: macro.fed_line(rec["fed"]) in seen["user"] and "ADDITIONAL PERMITTED INPUTS" in seen["user"])
    with open(os.path.join(HERE, "wrap.py"), encoding="utf-8") as fh:
        src = fh.read()
    with open(os.path.join(HERE, "prompts", "wrap.md"), encoding="utf-8") as fh:
        prompt = fh.read()
    guarded(fails, "the run hands the writer and the checker the same block, and adds what went untold after the gates",
            lambda: "extras=permitted or None" in src and '"market_context", market_context' in src
            and src.index("obj = twins_gate_brief(obj, status)") < src.index("macro.ensure_events(obj, market_context, date)") < src.index("item = build_item(edition, obj"))
    guarded(fails, "the writer is told what the block is, that every result is in, and never to claim a cause",
            lambda: "market_context" in prompt and "EVERY one is in the Brief" in prompt and "Never say one thing moved another" in prompt)
    import twins_gate
    import site_build as sb
    import snapshot
    import sprint93_test as t
    p = copy.deepcopy(t.s92().load(f"pulse_{t.D15()}.json"))
    gate = twins_gate.Gate(snapshot.build(p, t.s92().load(f"flows_{t.D15()}.json")))
    lines = [fn(rec[k]) for k, fn, _n in macro.LINES] + [macro.market_words(r) for r in macro.read(NIGHT, pages(), {})["markets"]]
    guarded(fails, "the desk's own fact gate keeps every one of these sentences as written (a true sentence must never be cut, October 13)",
            lambda: all(gate.text(x, "macro").strip() == x for x in lines) and sb is not None)


def calendar_cases(fails):
    print("5. the calendar: the agencies' own dates and times, and FRED's where it has one")
    import desk_calendar as dc
    read = "2026-12-15T23:00:00Z"
    fred = lambda rid, short, name, day: dc.parse_fred({"release_dates": [{"release_id": rid, "date": day}]}, rid, short, name, "https://fred.stlouisfed.org/x", read, "2026-12-15")
    ents = dc.merge_releases(fred(9, "Retail sales", "Advance Monthly Sales for Retail and Food Services", "2026-12-16")
                             + fred(10, "CPI", "Consumer Price Index", "2027-01-14") + dc.release_entries("2026-12-15"))
    on = lambda title, day: [e for e in ents if e["title"].startswith(title) and e["date"] == day]
    guarded(fails, "January has its jobs report (8th) and its inflation report, which the December 15 calendar did not",
            lambda: len(on("Jobs report", "2027-01-08")) == 1 and on("Jobs report", "2027-01-08")[0]["time_et"] == "8:30 AM ET")
    guarded(fails, "a date FRED has is one entry, FRED's, with the agency's time",
            lambda: len(on("Retail sales", "2026-12-16")) == 1 and on("Retail sales", "2026-12-16")[0]["source"]["name"] == "FRED release dates"
            and on("Retail sales", "2026-12-16")[0]["time_et"] == "8:30 AM ET")
    guarded(fails, "SYNTHETIC: a report FRED moved to the 14th is not also listed on the 13th",
            lambda: len(on("CPI", "2027-01-14")) == 1 and not on("CPI", "2027-01-13"))
    bare = {"window": {"to": "2027-04-14"}, "entries": dc.fomc_entries("2026-12-15")}
    full = dc.with_schedules(bare, "2026-12-15")
    guarded(fails, "a build reading a calendar with no reports in it still has them, each once, and reading it again adds nothing",
            lambda: [e["date"] for e in full["entries"] if e["title"].startswith("CPI")] == ["2027-01-13", "2027-02-11", "2027-03-10", "2027-04-13"]
            and dc.with_schedules(full, "2026-12-15")["entries"] == full["entries"])
    guarded(fails, "every yearly row has a source page and a read date", lambda: all(dc.valid(e) for e in dc.release_entries("2026-12-15")) and len(dc.release_entries("2026-12-15")) == 63)
    now = dt.datetime(2026, 12, 15, 23, 0, tzinfo=UTC)
    ms = lambda y, m, d: int(dt.datetime(y, m, d, 8, 0, tzinfo=UTC).timestamp() * 1000)
    ins = {"result": [{"instrument_name": "BTC-25DEC26-50000-C", "expiration_timestamp": ms(2026, 12, 25)},
                      {"instrument_name": "BTC-29JAN27-50000-C", "expiration_timestamp": ms(2027, 1, 29)}]}
    book = {"result": [{"instrument_name": "BTC-25DEC26-50000-C", "open_interest": 210051.0}]}
    guarded(fails, "a month that ends a quarter is one expiry on one line, not the monthly and the quarterly",
            lambda: [e["title"] for e in dc.parse_deribit("BTC", ins, book, read, now)]
            == ["Deribit Bitcoin monthly and quarterly options expiry, open interest 210,051 BTC"])


def home_cases(fails):
    print("6. the home: the top coins' prices, what is outside crypto, and what is coming up")
    import desk_calendar as dc
    import home
    import macro
    import site_build as sb
    import snapshot
    import verify_pipeline as vp
    snap, pulse, flows, wire, narr, _cal = vp._home_fixtures()
    rec = macro.read(NIGHT, pages(), {})
    cal = dict(dc.with_schedules({"window": {"to": "2027-04-14"}, "entries": dc.fomc_entries("2026-12-15") + dc.holiday_entries("2026-12-15")
                                  + [dc.entry("2026-12-25", f"Deribit {n} monthly options expiry, open interest {o} {u}", "expiry", "Deribit public API",
                                              "https://www.deribit.com/x", "2026-12-15T23:00:00Z", time_et="3:00 AM ET", open_interest=o, unit=u)
                                     for n, o, u in (("Bitcoin", 100.0, "BTC"), ("Bitcoin", 100.0, "BTC"), ("Ether", 1000.0, "ETH"))]
                                  + [dc.entry("2026-12-25", "Bitcoin difficulty adjustment, estimated +5.83%", "difficulty", "mempool.space",
                                              "https://mempool.space/x", "2026-12-15T23:00:00Z", time_et="8:20 AM ET")]}, "2026-12-15"), macro=rec)
    page = home.above_fold(snap, pulse, flows, {}, wire, narr, cal, "", now=NIGHT)
    blk = lambda n, h=page: (re.search(rf'<section class="[^"]*" data-block="{n}">(.*?)</section>', h, re.S) or [None, ""])[1]
    vis = lambda h: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).strip()
    top = home.top_coins(snap)
    coins = snapshot.value(snap, "coins")
    want = sorted((s for s, c in coins.items() if s != "BTC" and not c.get("stablecoin")), key=lambda s: -coins[s]["mcap_usd"])[:12]
    guarded(fails, "twelve coins, the biggest by market value after Bitcoin, no stablecoin among them",
            lambda: [s for s, _c in top] == want and not {"USDT", "USDC", "DAI", "USDE", "BTC"} & set(want))
    b = blk("top")
    guarded(fails, "each tile carries its coin's own price and 24-hour change from the snapshot, and links its page",
            lambda: all(f'data-tape="{c["id"]}">{sb._price_fmt(c["price"])}<' in b and f'href="/coins/{s.lower()}"' in b
                        and f'data-tape-chg="{c["id"]}"' in b and f'{abs(c["chg_24h_pct"]):.2f}%' in b for s, c in top) and b.count("<li") == 12)
    guarded(fails, "nothing twice: no coin's price is on the home in two tiles, and Bitcoin's is the tape's alone",
            lambda: all(page.count(f'data-tape="{c["id"]}"') == (2 if s == "ETH" else 1) for s, c in top) and page.count('data-tape="bitcoin"') == 1)
    guarded(fails, "the Ether line the wide screen shows is hidden on a phone, so Ether prints once at every width",
            lambda: page.count("data-wide") == 1 and 'data-tile="ethereum"' in b)
    s2 = copy.deepcopy(snap)
    s2["fields"]["total_cap"]["value"] = {"usd": 1688868219050, "chg_24h_pct": None, "chg_state": "unchecked", "top100_chg_24h_pct": -0.35}
    guarded(fails, "when CoinGecko's whole-market change fails the desk's check, the Top 100's own prints and is named; 'no 24h figure' is gone",
            lambda: "the Top 100 together" in home.whole_market(s2) and "0.35%" in home.whole_market(s2) and "no 24h figure" not in home.coins(s2))
    shown = {"BTC"} | set(want)
    mv = blk("movers")
    guarded(fails, "Moving today lists the Top 100's moves beyond 5%, with their prices, and none of the coins above",
            lambda: (lambda syms: syms and not set(syms) & shown and all(sb._price_fmt(coins[s]["price"]) in mv for s in syms))(
                re.findall(r'<a href="/coins/[a-z0-9]+">([A-Z0-9]+)</a>', mv)))
    s3 = copy.deepcopy(snap)
    s3["fields"]["coins"]["value"]["ETH"]["chg_24h_pct"] = -8.0
    s3["fields"]["movers"]["value"]["standouts"] = [{"symbol": "ETH", "name": "Ethereum", "rank": 2, "chg_24h_pct": -8.0}]
    guarded(fails, "SYNTHETIC: a top coin that falls 8% says so on its tile and is not listed again under Moving today",
            lambda: "8.00%" in home.coins(s3) and "/coins/eth" not in home.movers(s3) and "None of the rest has moved 5%" in home.movers(s3))
    o = blk("outside")
    guarded(fails, "Outside crypto: stocks down 1.30%, the Fed's range, inflation and the 10-year yield, each with its date or period",
            lambda: all(x in vis(o) for x in ("1.30%", "Tuesday's close", "down 5.01% in five sessions", "4.00-4.25%", "raised a quarter point, December 9",
                                             "3.7%", "over the year to November", "4.84%")))
    guarded(fails, "stocks are colored by their own day; the rate, inflation and the yield have no good direction and stay in ink",
            lambda: o.count('class="tl-f down"') == 1 and o.count('class="tl-f"') == 3)
    guarded(fails, "with no reading on file the block is not drawn, and the home is otherwise whole",
            lambda: (lambda h: 'data-block="outside"' not in h and 'data-block="top"' in h)(home.above_fold(snap, pulse, flows, {}, wire, narr, dict(cal, macro={}), "", now=NIGHT)))
    guarded(fails, "a decision a later meeting has replaced is not printed as the rate", lambda: "The Fed" not in vis(home.outside(cal, dt.datetime(2027, 1, 29, tzinfo=UTC)) or ""))
    c = vis(blk("today"))
    # 16 December 2026 (Jack: "for a weekly standpoint"): the chart is the week, and no number on the home said what it came to
    def stands(wk, rolling=-4.99):
        p = copy.deepcopy(pulse)
        for a in p["assets"]:
            if a["symbol"] == "BTC":
                a.pop("series_chg_7d_pct", None)
                a["chg_7d_pct"] = rolling
                if wk is not None:
                    a["series_chg_7d_pct"] = wk
        return vis(home.since(p, {}))
    guarded(fails, "Where Bitcoin stands says what the week came to, from the stored daily closes and never the rolling seven days",
            lambda: "Over the past week Bitcoin is down 3.6% , by its daily closes." in stands(-3.6) and "4.99" not in stands(-3.6) and "5.0%" not in stands(-3.6))
    guarded(fails, "SYNTHETIC: a week up says up, a week that came to nothing says level, and the 200-day still leads",
            lambda: "Bitcoin is up 2.0% , by its daily closes." in stands(2.04) and "Bitcoin is level, by its daily closes." in stands(-0.04)
            and stands(2.04).index("200-day average") < stands(2.04).index("Over the past week"))
    guarded(fails, "SYNTHETIC: with no week on file the line is not drawn, and the lines beside it stand",
            lambda: "past week" not in stands(None) and "200-day average" in stands(None) and "of the whole market" in stands(None))
    guarded(fails, "Coming up: the next ten days in order, then the next jobs report, inflation report and Fed decision, each with its time",
            lambda: [x in c for x in ("Wed, Dec 16 Retail sales 8:30 AM", "Wed, Dec 23 The Fed's inflation gauge (PCE) 8:30 AM", "Thu, Dec 24 US stock markets close early 1:00 PM",
                                      "Fri, Jan 8 Jobs report 8:30 AM", "Wed, Jan 13 Inflation report (CPI) 8:30 AM", "Wed, Jan 27 The Fed's rate decision 2:00 PM")] == [True] * 6
            and c.index("Dec 16") < c.index("Dec 25") < c.index("Jan 8") < c.index("Jan 27") and "Feb" not in c)
    btc, eth = coins["BTC"]["price"], coins["ETH"]["price"]
    guarded(fails, "the day's options are one line, at the snapshot's prices, and a mining adjustment is not on the list",
            lambda: f"Bitcoin and Ether options expire, {sb.fmt_usd(100 * btc + 1000 * eth)} open" in c and c.count("options expire") == 1 and "difficulty" not in c)
    guarded(fails, "a date is a date: no 'today' or 'tomorrow' on a page that stands until the next build", lambda: not re.search(r"\b(today|tomorrow)\b", c, re.I))
    at9 = dt.datetime(2026, 12, 16, 14, 0, tzinfo=UTC)
    guarded(fails, "at 9 AM the report that came out at 8:30 is no longer coming up", lambda: "Retail sales" not in vis(home.today(cal, at9, snap)).split("Jan")[0])
    js = home.HOME_JS
    guarded(fails, "the live read asks for every coin the page prints, in one request, by the ids on the page",
            lambda: "querySelectorAll('[data-tape]')" in js and js.count("encodeURIComponent(IDS)") == 2 and "ids=bitcoin,ethereum" not in js)
    import tile
    guarded(fails, "each new reading has its plain-words entry on the Learn page", lambda: all(f'id="{k}"' in tile.learn_readings() for k in ("stocks", "fed-rate", "inflation", "treasury-10y")))
    with open(os.path.join(HERE, "site", "assets", "system.css"), encoding="utf-8") as fh:
        css = fh.read()
    import sprint95b_test as s
    order = {}
    for conds, sel, body in s.flatten(css):
        m, v = re.search(r'\.h-[lr]>(?:\[data-block="([a-z]+)"\]|aside\.(vd))', sel), re.search(r"(?<![a-z-])order:\s*(\d+)", body)
        if m and v and any("max-width:1099.98px" in q for q in conds):
            order[m.group(1) or m.group(2)] = int(v.group(1))
    guarded(fails, "on a phone: Bitcoin, its day, the top coins, the Brief, what is outside, what is coming, the movers, then the rest",
            lambda: [k for k, _v in sorted(order.items(), key=lambda kv: kv[1])][:7] == ["tape", "lead", "top", "narrative", "outside", "today", "movers"]
            and len(set(order.values())) == len(order) and set(home.ABOVE_FOLD) <= set(order) | {"vd"})


def page_cases(fails):
    print("7. the day page and the Brief's name: one read per fact, no engineering notes, a name true at any hour")
    import home
    import today
    import why_evidence as we
    import wrap
    with open(os.path.join(HERE, "site", "data", "why", "2026-12-15-evening.json"), encoding="utf-8") as fh:
        rec = json.load(fh)
    html = we.section_html(rec, "BTC")
    guarded(fails, "the December 15 evidence names what it did not read and keeps the reasons in its record: no status code, no API note",
            lambda: "Hyperliquid liquidations" in html and not re.search(r"HTTP \d|public info API|column is headed", html)
            and any("HTTP 403" in u["why"] for u in rec["unread"]))
    guarded(fails, "the price's check is one clause: who it was checked against and the widest gap",
            lambda: "CoinGecko, checked against Coinbase, OKX, Binance and Kraken: at most 0.37 points apart over the window" in html)
    with open(os.path.join(HERE, "site", "data", "today", "2026-12-15-evening.json"), encoding="utf-8") as fh:
        day = json.load(fh)
    beside = ["Spot Bitcoin ETFs took a net outflow of $289.0M on Dec 14.", "Fear and Greed reads 5 (Extreme fear), from 6 yesterday."]
    first = "As of 6:19 PM ET on Tuesday, December 15, Bitcoin is at $44,722, down 1.10% since midnight ET and down 1.64% over 24 hours."
    lead = {"date_et": day["date_et"], "dateline": "Tuesday, December 15", "stamp_et": "6:19 PM ET on Dec 15", "sentences": [first] + beside,
            "text": " ".join([first] + beside), "beside": beside}
    page = today.body_html(day, [], "living", None, None, None, lead)
    guarded(fails, "the paragraph over the list carries what the list does not, and no second Bitcoin price read six minutes later",
            lambda: "$44,722" not in page and all(b in page for b in beside) and page.count("since midnight ET</span>") == 1)
    other = today.body_html(day, [], "living", None, None, None, dict(lead, date_et="2026-12-16", dateline="Wednesday, December 16"))
    guarded(fails, "when the stored record is another day's, the paragraph is whole and names its own day", lambda: "Wednesday, December 16: As of" in other)
    guarded(fails, "a Brief a breaking run writes at 10:15 in the morning is not called the Afternoon Brief",
            lambda: wrap.EDITIONS["midday"]["name"] == "The Midday Brief" and wrap.EDITIONS["midday"]["slug"] == "afternoon-brief"
            and home.brief_name({"slug": "afternoon-brief-2026-12-10", "date": "2026-12-10"}) == "MIDDAY BRIEF \u00b7 THURSDAY")


def week_cases(fails):
    print("8. the Week Ahead: the names a reader uses, the day and the time, and what came out last time")
    import desk_calendar as dc
    import macro
    import site_build as sb
    import week_ahead as wa
    rec = macro.read(dt.datetime(2026, 12, 7, 23, 0, tzinfo=UTC), lambda u, k="json": pages()(u, k) if "20261209" not in u else (_ for _ in ()).throw(ValueError("HTTP 404")), {})
    evs = [e for e in dc.fomc_entries("2026-12-07") if e["date"] <= "2026-12-13"] + [dc.entry("2026-12-10", "CPI: Consumer Price Index", "macro", "FRED release dates", "https://fred.stlouisfed.org/x", "2026-12-07T23:00:00Z", time_et="8:30 AM ET")]
    it = wa.build_item(dt.datetime(2026, 12, 7, 23, 0), evs, "2026-12-07T23:21:02Z", readings=rec)
    guarded(fails, "the week of December 7 is headed by the Fed's decision and the inflation report, each with its day",
            lambda: it["title"] == "The Week Ahead: The Fed's rate decision Wednesday, Inflation report (CPI) Thursday")
    guarded(fails, "each line has its time, and the day a meeting begins is not an event",
            lambda: "Wednesday, December 9, 2:00 PM ET: The Fed's rate decision." in it["body"] and not any("begins" in x for x in it["body"]))
    guarded(fails, "it says what the Fed did last time, from the Fed's page, and predicts nothing",
            lambda: "The Federal Reserve held its rate at 3.75% to 4.00% on October 28." in it["body"][-1] and not re.search(r"\b(expect|likely|could|may|will)\b", " ".join(it["body"])))
    quiet = wa.build_item(dt.datetime(2026, 12, 14), [e for e in dc.release_entries("2026-12-14") if e["date"] == "2026-12-16"], "2026-12-14T23:10:13Z")
    guarded(fails, "the week of December 14 reads as a person would say it", lambda: quiet["title"] == "The Week Ahead: Retail sales Wednesday")
    guarded(fails, "and it is in the same storyline as the Fed and inflation, so last week's does not stand in for it",
            lambda: "macro" in [t for t, rx in sb._TAG_RES if rx.search(quiet["title"])])


def release_cases(fails):
    print("9. the release run (Jack, 16 December 2026): one extra Brief after each Fed decision, jobs report and inflation report")
    import contextlib
    import io
    import tempfile
    import desk_calendar as dc
    import macro
    import watcher
    from zoneinfo import ZoneInfo
    et = ZoneInfo("America/New_York")
    at = lambda *a: dt.datetime(*a, tzinfo=et).astimezone(UTC)
    cal = {"entries": [e for e in dc.fomc_entries("2026-12-01") if e["date"] <= "2026-12-31"]
           + [dc.entry("2026-12-10", "CPI: Consumer Price Index", "macro", "FRED release dates", "https://fred.stlouisfed.org/x", "2026-12-07T23:00:00Z", time_et="8:30 AM ET"),
              dc.entry("2026-12-16", "Retail sales: Advance Monthly Sales for Retail and Food Services", "macro", "FRED release dates", "https://fred.stlouisfed.org/x", "2026-12-07T23:00:00Z", time_et="8:30 AM ET")]}
    run = lambda when, **k: dict({"t": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "breaking": True, "tokens": 126719, "pushed": True}, **k)
    due = lambda when, runs=(), c=cal: watcher.release_due(when, c, None if runs is None else list(runs))
    fed = at(2026, 12, 9, 14, 30)
    guarded(fails, "December 9 at 2:30 PM: the Fed's decision came out at 2:00 PM and a run is due",
            lambda: due(fed) and "The Fed's rate decision" in due(fed) and "2:00 PM ET" in due(fed))
    guarded(fails, "at 2:00 PM it is not: the statement is seconds old", lambda: due(at(2026, 12, 9, 14, 0)) is None)
    guarded(fails, "at 3:00 PM, with the run made, it is not due again", lambda: due(at(2026, 12, 9, 15, 0), [run(at(2026, 12, 9, 14, 47))]) is None)
    guarded(fails, "SYNTHETIC: when the 2:30 check never ran, the 3:00 one is in time", lambda: due(at(2026, 12, 9, 15, 0)) is not None)
    guarded(fails, "SYNTHETIC: a run that spent nothing and published nothing is tried again; one that spent is not",
            lambda: due(at(2026, 12, 9, 15, 0), [run(at(2026, 12, 9, 14, 41), tokens=0, pushed=False)]) is not None
            and due(at(2026, 12, 9, 15, 0), [run(at(2026, 12, 9, 14, 41), pushed=False)]) is None)
    guarded(fails, "two hours on it is the evening Brief's", lambda: due(at(2026, 12, 9, 16, 0)) is None)
    guarded(fails, "the runs made before the release do not stand in for it (the real December 9 run ended at 10:17 AM)",
            lambda: due(fed, [run(dt.datetime(2026, 12, 9, 15, 17, 42, tzinfo=UTC))]) is not None)
    guarded(fails, "December 10 at 9:00 AM: the inflation report is due", lambda: "Inflation report (CPI)" in (due(at(2026, 12, 10, 9, 0)) or ""))
    guarded(fails, "retail sales, GDP and PCE never start one, nor does a day with nothing on it",
            lambda: due(at(2026, 12, 16, 9, 0)) is None and due(at(2026, 12, 15, 9, 0)) is None)
    guarded(fails, "SYNTHETIC: an unreadable ledger allows the first check and not a second; an unreadable calendar starts nothing and raises nothing",
            lambda: due(fed, None) is not None and due(at(2026, 12, 9, 15, 0), None) is None and due(fed, (), None) is None and due(fed, (), {"entries": [{"date": "2026-12-09"}]}) is None)

    # every half-hour check the Worker makes in 2027, on the agencies' own dates, with each run recorded 17 minutes on
    made, rows, day = [], [], dt.date(2027, 1, 1)
    while day.year == 2027:
        c = watcher.release_calendar({}, day.isoformat())         # with no stored calendar at all
        for half in range(16, 46):                               # 8:00 AM to 10:30 PM
            t = at(day.year, day.month, day.day, half // 2, 30 * (half % 2))
            why = watcher.release_due(t, c, rows[-4:])
            if why:
                made.append((day.isoformat(), t.astimezone(et).strftime("%H:%M"), why))
                rows.append(run(t + dt.timedelta(minutes=17)))
        day += dt.timedelta(days=1)
    kinds = [sum(1 for m in made if k in m[2]) for k in ("rate decision", "Jobs report", "Inflation report")]
    guarded(fails, f"the whole of 2027: 8 Fed decisions, 12 jobs reports, 12 inflation reports, one run each ({kinds}, {len(made)} in all)",
            lambda: kinds == [8, 12, 12] and len(made) == 32 and {m[1] for m in made} == {"09:00", "14:30"})

    def tick(now, already, recent=True, recover=None, rows=()):
        """watcher.main() at `now`: (its output, the market reads it made)"""
        out, reads = tempfile.NamedTemporaryFile("w+", delete=False), []
        out.close()
        stub = {"missed_slot": lambda *a, **k: recover, "desk_published_recently": lambda: recent, "breaking_runs_today": lambda: already,
                "market_readings": lambda *a, **k: reads.append(1) or {}, "market_trigger": lambda *a, **k: None, "hot_cluster": lambda: None,
                "near_slot": lambda now=None: None, "release_now": lambda: watcher.release_due(now, cal, list(rows))}
        saved, env = {k: getattr(watcher, k) for k in stub}, os.environ.get("GITHUB_OUTPUT")
        try:
            for k, v in stub.items():
                setattr(watcher, k, v)
            os.environ["GITHUB_OUTPUT"] = out.name
            with contextlib.redirect_stdout(io.StringIO()):
                watcher.main()
            return open(out.name).read(), len(reads)
        finally:
            for k, v in saved.items():
                setattr(watcher, k, v)
            os.environ.pop("GITHUB_OUTPUT", None)
            if env is not None:
                os.environ["GITHUB_OUTPUT"] = env
            os.unlink(out.name)
    guarded(fails, "the watcher starts it as a breaking run that names no slot, an hour after another run and with the day's two already made",
            lambda: all(x in tick(fed, 2)[0] for x in ("trigger=true", "breaking=true", "slot=\n", "The Fed's rate decision")) and tick(fed, 2)[1] == 0)
    guarded(fails, "a missed evening slot still comes first", lambda: "slot=evening-brief" in tick(fed, 0, recover="evening-brief")[0])
    guarded(fails, "with no release due the day's limit and the cooldown stand as they were",
            lambda: "breaking cap reached" in tick(at(2026, 12, 15, 14, 30), 2, recent=False)[0] and "trigger=false" in tick(at(2026, 12, 15, 14, 30), 0)[0])

    # the Brief that run writes: the release is its news
    with open(os.path.join(HERE, "data", "calendar", "macro-2026-12-15.json"), encoding="utf-8") as fh:
        rec = json.load(fh)
    blk = macro.brief_block({"entries": []}, rec, "2026-12-10")
    plain_obj = {"hook_title": "Bitcoin Steadies as Exchanges Report Inflows", "dek": "Bitcoin held above $46,000.", "body": "Bitcoin held.\n\nFees fell.", "bottom_line": "A quiet day."}
    led, _a = macro.ensure_events(plain_obj, blk, "2026-12-10")
    guarded(fails, "a report that came out on the Brief's own day opens its summary, in the agency's figures, and is said once",
            lambda: led["dek"].startswith("Consumer prices were up 3.7% over the year in November") and led["dek"].endswith("Bitcoin held above $46,000.")
            and " ".join([led["dek"], led["body"]]).count("Consumer prices were up") == 1)
    told = dict(plain_obj, hook_title="Inflation Holds at 3.7% as Bitcoin Steadies")
    guarded(fails, "a title that already says it is left alone", lambda: macro.ensure_events(told, blk, "2026-12-10")[0]["dek"] == told["dek"])
    later = macro.brief_block({"entries": []}, rec, "2026-12-12")
    guarded(fails, "a result from an earlier day goes in the body, as before, and does not take the summary",
            lambda: macro.ensure_events(plain_obj, later, "2026-12-12")[0]["dek"] == plain_obj["dek"] and macro.ensure_events(plain_obj, later, "2026-12-12")[1])
    src = open(os.path.join(HERE, "wrap.py"), encoding="utf-8").read()
    prompt = open(os.path.join(HERE, "prompts", "wrap.md"), encoding="utf-8").read()
    guarded(fails, "the Brief hands its own date over, and the writer is told the day's release is the lead",
            lambda: "macro.ensure_events(obj, market_context, date)" in src and "came out on the edition's own day" in prompt)


def price_cases(fails):
    print("10. a price and what stands beside it: the 24-hour range holds it, and the browser writes it as the build does")
    import shutil
    import subprocess
    import home
    import market_pulse as mp
    import site_build as sb
    row = lambda p, lo, hi: mp.hold_range({"price": p, "low_24h": lo, "high_24h": hi})
    ends = lambda r: (r.get("low_24h"), r.get("high_24h"))
    guarded(fails, "December 16, 9:59 AM: Bitcoin at $43,310 was sent beside a low of $43,560; the low is the price",
            lambda: ends(row(43310.0, 43560.0, 45723.0)) == (43310.0, 45723.0))
    guarded(fails, "a price above the high is the high, and a price inside the range moves neither end",
            lambda: ends(row(45800.0, 43560.0, 45723.0)) == (43560.0, 45800.0) and ends(row(44000.0, 43560.0, 45723.0)) == (43560.0, 45723.0))
    guarded(fails, "an end the source did not send stays missing, and a row with no price is left as it came",
            lambda: ends(row(43310.0, None, 45723.0)) == (None, 45723.0) and ends(row(None, 43560.0, 45723.0)) == (43560.0, 45723.0))
    with open(os.path.join(HERE, "market_pulse.py"), encoding="utf-8") as fh:
        src = fh.read()
    guarded(fails, "every coin the Board packs goes through it, after the pair is read and before anything is drawn from it",
            lambda: src.index('("high_24h", "high_24h"), ("low_24h", "low_24h")') < src.index("        hold_range(out)\n") < src.index('out["spark7d"]'))
    with open(os.path.join(HERE, "site", "data", "pulse.json"), encoding="utf-8") as fh:
        top = ((json.load(fh).get("movers") or {}).get("top100")) or []
    prices = sorted({float(c["price"]) for c in top if isinstance(c.get("price"), (int, float)) and c["price"] >= 0.0001}
                    | {0.0430012, 0.04408, 0.99996, 1.0, 0.00012345, 0.1, 9999.995, 1.025, 2.675})
    node = shutil.which("node")
    if not node:
        print("  INFO node is not here, so the browser's price format was not compared with the build's")
        return
    js = home.HOME_JS
    a = js.index("  px=function(n){")
    code = "var px;" + js[a:js.index("  function cg()", a)] + f"console.log(JSON.stringify({json.dumps(prices)}.map(function(n){{return px(n);}})))"
    got = json.loads(subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=60).stdout)
    off = [(p, g, sb._price_fmt(p)) for p, g in zip(prices, got) if g != sb._price_fmt(p)]
    guarded(fails, f"the live read writes {len(prices)} prices, the Top 100's own among them, exactly as the build does (off: {off[:3]})", lambda: len(prices) > 80 and not off)


def unit():
    fails = []
    for fn in (reading_cases, failing_cases, wire_cases, brief_cases, calendar_cases, home_cases, page_cases, week_cases, release_cases,
               price_cases):
        try:
            fn(fails)
        except Exception as e:                                   # noqa: BLE001
            msg = f"group {fn.__name__} could not run [{type(e).__name__}: {str(e)[:140]}]"
            print("  FAIL " + msg)
            fails.append(msg)
    return fails


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    bad = unit()
    print(f"macro test: {'PASS' if not bad else str(len(bad)) + ' FAILED'}")
    sys.exit(1 if bad else 0)
