#!/usr/bin/env python3
"""
wire.py: the wire, the News page's surface (Jack, 5 October 2026, program section 9).

"Worry less about writing and more about putting the best relevant stories at the top
based on what the desk thinks is relevant and accurate; the desk vets, we publish, we do not
rewrite, we show the source." The daily written story ends. The wire is the day's ranked
clusters, each in the desk's own one line, its sources counted and linked; the top item that
clears the verifier carries a checked note of two sentences and the badge.

  THE EDITION RUN (run.py, the wire path): `build()` reads the editor's ranking (with its
  `wire_line`, written from the cluster's key fact in the same call that ranks), the
  clusters behind it and the verifier's verdicts (with the note's two sentences, written in
  the same call that verifies), and writes site/data/wire.json. No model call is made here.

  BETWEEN RUNS (`python3 wire.py --refresh`, in the Netlify build): the deterministic desk
  editor re-reads the keyless feeds, re-counts each item's sources against the clusters it
  finds now, and re-orders. It never imports the model client and never writes a line.

Rules, each proven in the canary:
  - A wire line is never an outlet's headline verbatim: it is checked against EVERY source
    title in its cluster, and a line that matches one is not printed; the item is dropped
    and logged.
  - The source count is the number of independent outlets (standing.outlets); the primary
    flag is set when one source is the company's or the regulator's own (standing.is_primary).
  - The Board reading an item touches comes from the tag rules (site_build.TAG_RULES), the
    same table the watcher's cage and the site's sections read.
  - The checked note exists only for the top item whose verdict is VERIFIED and whose
    sources can lead (two independent outlets, or one primary), and only when the verifier
    wrote both sentences. Its badge is one of the three of October 4.
  - Every line and both note sentences pass the twins gate (twins_gate.py).
"""

import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WIRE_PATH = os.path.join(HERE, "site", "data", "wire.json")
MAX_LINE = 160

# The tag rules name the subject; this names the Board reading a subject touches. A tag with
# no reading touches none, and the item says so by printing nothing, never a guess.
TAG_READING = {
    "etfs-funds": "ETF flows",
    "stablecoins": "Stablecoin supply",
    "exchanges": "Whale flows",
    "macro": "Fear & Greed",
    "bitcoin": "Bitcoin price",
    "markets": "Bitcoin price",
    "ethereum": "Ether price",
}

# SPRINT 9.5: the Markets readings were renamed (NAMES.md section 4), and the wire file the Edition run
# wrote before the rename still carries the old names. A line is read through this table when it is
# drawn, so no page prints an old name from a stored file.
READING_RENAMED = {"Spot ETF net": "ETF flows", "Stablecoin float": "Stablecoin supply",
                   "Whale net, exchange flows": "Whale flows", "Whale net": "Whale flows"}


def reading_label(name):
    """The name a reader sees for a stored board_reading."""
    return READING_RENAMED.get(str(name or "").strip(), str(name or "").strip())


WHAT_A_WIRE_LINE_IS = ("Each line is the desk's own one-line summary of a story it ranked, "
                       "with its sources counted and linked. It is not a story the desk "
                       "wrote or checked; only the item with a badge was checked.")

BADGES = {"corroborated": "Verified", "primary": "Verified, primary source",
          "single": "Unconfirmed, one report"}


def _norm(s):
    s = re.sub(r"\s+[-|–—]\s+[^-|–—]{2,40}$", "", str(s or ""))
    return " ".join(re.sub(r"[^a-z0-9$%.]+", " ", s.lower()).split()).strip(" .")


def is_verbatim(line, titles):
    """True when the line IS a source title: the same words in the same order once case,
    punctuation and an outlet suffix (" - CoinDesk") are set aside."""
    n = _norm(line)
    return bool(n) and any(n == _norm(t) for t in titles or [] if t)


def cluster_titles(cluster):
    out = []
    for t in [cluster.get("headline")] + [x.get("headline")
                                          for x in cluster.get("corroboration") or []]:
        if t and t not in out:
            out.append(t)
    return out


# ---- the source check on every wire line (Sprint 9.1, AUDIT.md 1.3 item 8) ----------------------
#
# The twins gate reads a wire line against the SNAPSHOT; nothing read it against the sources it
# cites. On 15 October the line "Hot US producer-price data triggered nearly $940 million in
# crypto liquidations as Fed rate-hike bets spiked to 50%" stood on one CoinDesk report that
# gives $483 million and "uncertainty about the Federal Reserve's next interest-rate decision",
# and carries neither the cause, nor $940 million, nor 50%. CLAUDE.md P6 names the cheapest
# check (a figure the source does not carry is smuggled); this is P6 applied to the wire, plus
# the cause: a clause whose figure, or whose named cause, its linked sources do not carry is cut.
# The part is not the whole: a later clause is cut and the line stands; a line whose first
# clause fails has no subject left and the item is out. Logged, never silent, no model call.

CAUSE_WORDS = re.compile(
    r"\b(?:triggered|triggers?|triggering|sparked|sparks?|sparking|prompted|spurred|fuell?ed|"
    r"caused|causes?|drove|driven|because|due to|owing to|thanks to|as a result of|"
    r"in response to|on the back of|led to|forced)\b", re.I)
_CLAUSE_SPLIT = re.compile(r"(?:,\s+|;\s+|\s+(?:as|while|after|amid|with|despite|following|but|though|although)\s+)", re.I)
_MAG = {"trillion": 1e12, "billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "m": 1e6,
        "thousand": 1e3, "k": 1e3}
_NUM_RE = re.compile(r"(\$)?\s?(\d[\d,]*(?:\.\d+)?)\s*(%|percentage points?|percent|trillion|billion|million|thousand|bn|m|k|b)?(?![a-z])",
                     re.I)
_MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_STOP = set("that this with from have been were will would their there which about after before "
            "over under into than then them they such other more most also only some what when "
            "while where whose being data".split())
MIN_SOURCE_CHARS = 300        # under this the sources were not read; the check cannot speak


# ---- a figure is the same figure however its source writes it (15 December 2026) --------------------------------
#
# On 9 December the Federal Reserve raised its rate. The editor ranked it first, and this check threw the line out:
# "its sources do not carry the figure 4%". The Fed had written "by 1/4 percentage point to 4 to 4-1/4 percent", so
# the line's 4.0%, 4.25% and 25 basis points were all there and none could be seen. The next evening November's
# inflation report went the same way. A true line must never be cut (Jack, 13 October 2026), so the text is read in
# the forms agencies and outlets use before its numbers are compared: a fraction, a mixed number, "25 basis points",
# "a quarter point", "0.7-percent", and a range whose unit is written once, at its end.

_DASHES = "-\u2010\u2011\u2012\u2013\u2014"
_WORD_STEPS = (("three[- ]quarters?(?: of an?)?", "0.75"), ("(?:an? )?quarters?(?: of an?)?", "0.25"),
               ("(?:an? )?half(?: of)?(?: an?)?", "0.5"))
_MIXED = re.compile(rf"(?<![\d/.$])(?:(\d{{1,3}})[{_DASHES} ])?([1-7])/([248])(?![\d/])")
_BPS = re.compile(rf"(\d+(?:\.\d+)?)[{_DASHES}\s]*(?:basis[{_DASHES}\s]points?|bps?)\b", re.I)
_PAIR = r"(?<![\d.,$])(\d{1,3}(?:\.\d+)?)\s?%s\s?(\d{1,3}(?:\.\d+)?)\s?(%%|percent\b)"
_RANGES = (re.compile(_PAIR % rf"(to|[{_DASHES}])", re.I), re.compile(r"(?<=between )" + _PAIR % "(and)", re.I))


def _spelled(text):
    """`text` with those forms written as plain figures: '4 to 4-1/4 percent' reads '4% to 4.25 percent'."""
    import macro
    t = macro.plain(text)
    for words, v in _WORD_STEPS:
        t = re.sub(rf"\b{words}[{_DASHES} ](?:percentage[{_DASHES} ]points?|point)\b", f"{v} percentage points", t, flags=re.I)

    def mixed(m):
        if int(m.group(2)) >= int(m.group(3)):
            return m.group(0)
        return f"{int(m.group(1) or 0) + int(m.group(2)) / int(m.group(3)):g}"
    t = _MIXED.sub(mixed, t)
    t = _BPS.sub(lambda m: f"{float(m.group(1)) / 100:g} percentage points", t)
    t = re.sub(rf"(\d)[{_DASHES}](percent(?:age points?)?)\b", r"\1 \2", t, flags=re.I)
    for rx in _RANGES:
        t = rx.sub(r"\1% \2 \3 \4", t)
    return t


def _numbers(text, with_kind=True):
    """[(value, kind)] for each number in `text`: kind is 'pct', 'usd' (a $ or a magnitude
    word), or 'n' (a bare number). A month's day number and a bare year carry no claim."""
    out = []
    text = _spelled(text)
    for m in _NUM_RE.finditer(text):
        dollar, raw, unit = m.group(1), m.group(2), (m.group(3) or "").lower()
        try:
            v = float(raw.replace(",", ""))
        except ValueError:
            continue
        before = (text[max(0, m.start() - 8):m.start()]).lower()
        if re.search(_MONTHS + r"\s*$", before) and not dollar and not unit:
            continue                                   # "Oct. 21": a date, not a figure
        if unit in ("%", "percent") or unit.startswith("percentage"):
            out.append((v, "pct"))
        elif dollar or unit in _MAG:
            out.append((v * _MAG.get(unit, 1.0), "usd"))
        elif "," not in raw and "." not in raw and 1900 <= v <= 2100:
            continue                                   # a year
        else:
            out.append((v, "n"))
    return out


def _significant(num):
    v, kind = num
    return kind in ("pct", "usd") or v >= 100


def _fig(num):
    v, kind = num
    if kind == "pct":
        return f"{v:g}%"
    if kind == "usd":
        for mag, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million"), (1e3, "thousand")):
            if v >= mag:
                return f"${v / mag:g} {word}"
        return f"${v:g}"
    return f"{v:g}"


def _carried(num, source_nums):
    v, kind = num
    for sv, sk in source_nums:
        if sk != kind:
            continue
        if abs(sv - v) <= max(1e-9, abs(v) * 0.005):
            return True
    return False


def _words(text):
    return {w[:6] for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _STOP}


def source_check(line, texts, min_chars=MIN_SOURCE_CHARS):
    """(kept_line, cuts). `cuts` is [{"clause", "why"}] for every clause the sources do not
    support; kept_line is "" when the first clause (the subject) is cut or nothing stands.
    With under `min_chars` of source text the sources were not read: (line, []) and the caller
    logs that it could not check."""
    blob = " ".join(t for t in texts or [] if t)
    if len(blob) < min_chars:
        return line, []
    src_nums, src_words = _numbers(blob), _words(blob)
    body = line.strip().rstrip(".")
    parts, last = [], 0
    for m in _CLAUSE_SPLIT.finditer(body):
        parts.append((body[last:m.start()], body[m.start():m.end()]))
        last = m.end()
    parts.append((body[last:], ""))
    cuts, kept = [], []
    for i, (clause, sep) in enumerate(parts):
        why = ""
        for num in _numbers(clause):
            if _significant(num) and not _carried(num, src_nums):
                why = f"its sources do not carry the figure {_fig(num)}"
                break
        if not why:
            cm = CAUSE_WORDS.search(clause)
            if cm:
                cause_words = _words(clause[:cm.start()])
                missing = sorted(w for w in cause_words if len(w) >= 6 and w not in src_words)
                if missing:
                    why = f"its sources do not carry the cause it names ({missing[0]})"
        if why:
            cuts.append({"clause": clause.strip(), "why": why})
            if i == 0:
                return "", cuts
            continue
        kept.append((clause, parts[i - 1][1] if i else ""))
    out = "".join((sep if j else "") + cl for j, (cl, sep) in enumerate(kept)).strip()
    # separators join with the clause that follows them; the first clause carries none
    if not out or len(out.split()) < 5:
        return "", cuts
    return (out + ".") if cuts else line, cuts


def board_reading(text):
    """The Board reading a story touches, from the first tag rule it matches that has one."""
    try:
        from site_build import TAG_RULES
    except Exception:
        return ""
    for tag, pat in TAG_RULES:
        if tag in TAG_READING and re.search(pat, text or "", re.I):
            return TAG_READING[tag]
    return ""


def _links(urls, outlets_by_url):
    import standing
    out, seen = [], set()
    for u in standing.primary_first(urls):
        h = standing.host(u)
        if not u or u in seen or not h:
            continue
        seen.add(u)
        out.append({"url": u, "outlet": outlets_by_url.get(u) or h,
                    "primary": standing.is_primary(u)})
    return out


def _count(urls, names):
    import standing
    return len(standing.outlets(urls, names))


def _et(utc):
    try:
        from zoneinfo import ZoneInfo
        t = datetime.datetime.fromisoformat(str(utc).replace("Z", "+00:00"))
        return t.astimezone(ZoneInfo("America/New_York")).strftime("%-I:%M %p ET on %b %-d")
    except Exception:
        return ""


def read_pages(source_texts, cid):
    """The text of the pages the verifier fetched for one ranked item (out/source_texts.json): its linked reports as they
    read, not as the feed summed them up. The desk's own boards are not a source a wire line links, so they are left out."""
    return [t.get("source_text") or "" for t in (source_texts or {}).get(cid) or []
            if isinstance(t, dict) and not str(t.get("url") or "").startswith("desk://")]


def event_line(title, readings):
    """THE LINE FOR A DATE THE DESK PROMISED (15 December 2026). The editor decided to cover this scheduled event and its
    own line failed the check; a gate whose only answer is nothing lost the Federal Reserve's decision to the reader. The
    line is macro.py's, read from the agency's own page, so every figure in it is the agency's. "" when none is on file."""
    import macro
    key = ("fed" if re.search(r"FOMC|Federal Reserve", title or "") else "cpi" if re.match(r"CPI\b", title or "")
           else "jobs" if re.match(r"Jobs report\b", title or "") else "")
    rec = (readings or {}).get(key)
    return next((fn(rec) for k, fn, _n in macro.LINES if k == key and rec), "")


def build(editor_obj, items_obj, verifier_obj, snap, run_utc, gate=None, log=print, source_texts=None, readings=None):
    """The wire from one Edition run's own outputs. Returns the wire.json object. `source_texts` is the verifier's
    out/source_texts.json and `readings` macro.py's record; without them a line is judged on its feed text alone."""
    import standing
    import twins_gate
    gate = gate or twins_gate.Gate(snap)
    promised = {d.get("cluster_id"): d.get("title") for d in (editor_obj or {}).get("calendar_decisions") or []
                if d.get("decision") == "cover"}
    clusters = {c.get("id"): c for c in (items_obj or {}).get("clusters") or []}
    verdicts = {v.get("id"): v for v in (verifier_obj or {}).get("verdicts") or []}
    wire, dropped, source_cuts = [], [], []
    for rank, r in enumerate((editor_obj or {}).get("ranked") or [], 1):
        c = clusters.get(r.get("id")) or {}
        titles = cluster_titles(c) + [r.get("headline") or ""]
        line = " ".join(str(r.get("wire_line") or "").split())
        why = ""
        if not line:
            why = "the editor wrote no wire line"
        elif len(line) > MAX_LINE:
            why = f"the wire line runs {len(line)} characters, over {MAX_LINE}"
        elif is_verbatim(line, titles):
            why = "the wire line is a source's headline verbatim"
        else:
            from site_build import destyle
            line = destyle(line)
            # SPRINT 9.1: the line against the sources it cites. A clause whose figure or named
            # cause none of them carries is cut and logged; a line with no subject left is out.
            texts = ([c.get("headline"), c.get("snippet"), c.get("feed_text")]
                     + [x.get("headline") for x in c.get("corroboration") or []]
                     + [x.get("snippet") for x in c.get("corroboration") or []]
                     + read_pages(source_texts, r.get("id")))
            checked, cuts = source_check(line, texts)
            for cut in cuts:
                log(f"wire: #{rank} {r.get('id')} source check cut a clause: {cut['why']}: "
                    f"\"{cut['clause'][:120]}\"")
                source_cuts.append({"rank": rank, "id": r.get("id"), **cut})
            if not checked and r.get("id") in promised:
                checked = event_line(promised[r["id"]], readings)
                if checked:
                    log(f"wire: #{rank} {r.get('id')} covers a scheduled event; the agency's own line prints: \"{checked}\"")
            if not checked:
                why = "the source check left no clause its sources support"
            else:
                line = checked
        if not why:
            kept = gate.text(line, f"wire line #{rank}")
            if kept.strip() != line.strip():
                why = "the twins gate dropped the line"
        if why:
            dropped.append({"rank": rank, "id": r.get("id"), "why": why})
            log(f"wire: #{rank} {r.get('id')} not on the wire: {why}")
            continue
        urls = [u for u in r.get("source_urls") or [] if u]
        names = r.get("source_outlets") or []
        by_url = {c.get("url"): c.get("source")}
        by_url.update({x.get("url"): x.get("name") for x in c.get("corroboration") or []})
        links = _links(urls, by_url)
        st = standing.standing(urls, names)
        wire.append({
            "rank": rank, "id": r.get("id"), "line": line,
            "titles": cluster_titles(c)[:8],
            "board_reading": board_reading(" ".join(titles + [line])),
            "source_count": _count(urls, names),
            "primary": any(l["primary"] for l in links),
            "standing": st,
            "links": links,
            "reported_utc": c.get("timestamp") or "",
            "verdict": (verdicts.get(r.get("id")) or {}).get("verdict", ""),
        })
    note = checked_note(wire, verdicts, gate, log)
    for w in wire:
        w["mark"] = "checked" if note and w["id"] == note["id"] else "wire"
    return {"what": "the day's ranked clusters, in the desk's own one line, sources counted "
                    "and linked (Jack, 5 October 2026)",
            "what_a_wire_line_is": WHAT_A_WIRE_LINE_IS,
            "ranked_utc": run_utc, "ranked_et": _et(run_utc),
            "refreshed_utc": run_utc, "refreshed_et": _et(run_utc),
            "refreshes": 0,
            "snapshot_stamp_utc": (snap or {}).get("stamp_utc", ""),
            "items": wire, "checked": note, "dropped": dropped, "source_cuts": source_cuts}


def checked_note(wire, verdicts, gate, log=print):
    """The note for the top item that clears the verifier, or None."""
    for w in wire:
        v = verdicts.get(w["id"]) or {}
        if v.get("verdict") != "VERIFIED" or w["standing"] not in ("corroborated", "primary"):
            continue
        n = v.get("note") or {}
        says = " ".join(str(n.get("says") or "").split())
        unconf = " ".join(str(n.get("unconfirmed") or "").split())
        if not says or not unconf:
            log(f"wire: #{w['rank']} {w['id']} cleared the verifier but the note's two "
                f"sentences were not written; no checked note")
            return None
        from site_build import destyle
        says, unconf = destyle(says), destyle(unconf)
        k1 = gate.text(says, "checked note, what the source says")
        k2 = gate.text(unconf, "checked note, what could not be confirmed")
        if k1.strip() != says.strip() or k2.strip() != unconf.strip():
            log(f"wire: #{w['rank']} {w['id']} the twins gate dropped a note sentence; "
                f"no checked note")
            return None
        link, why = note_link(says, w["links"])
        if link is None:
            log(f"wire: #{w['rank']} {w['id']} the note {why}; no checked note")
            return None
        return {"id": w["id"], "rank": w["rank"], "says": says, "unconfirmed": unconf,
                "badge": BADGES[w["standing"]], "standing": w["standing"],
                "source": link.get("url", ""), "outlet": link.get("outlet", "")}
    return None


def _stem(name):
    """'CoinDesk' -> 'coindesk', 'www.theblock.co' -> 'theblock'."""
    n = (name or "").lower().strip()
    if "." in n and " " not in n:
        parts = [p for p in n.split(".") if p and p != "www"]
        n = parts[0] if parts else n
    return re.sub(r"[^a-z0-9]+", "", n)


def news_outlets():
    """The secondary outlets the desk reads (config sources not tiered primary)."""
    try:
        import common
        src = common.load_config().get("sources") or []
        src = src.get("rss", src) if isinstance(src, dict) else src
        return [s["name"] for s in src if isinstance(s, dict) and s.get("name")
                and s.get("tier") != "primary"]
    except Exception:
        return []


def note_link(says, links):
    """THE NOTE NAMES THE OUTLET IT LINKS (8 October 2026). The 7 October note said
    "Decrypt reports" and linked CoinDesk. Returns (link, why): the item's link whose
    outlet the sentence names; the first link when it names none of the item's outlets
    and no other outlet; (None, why) when it names an outlet the item does not link."""
    flat = re.sub(r"[^a-z0-9]+", "", (says or "").lower())
    for l in links or []:
        if _stem(l.get("outlet")) and _stem(l.get("outlet")) in flat:
            return l, ""
    linked = {_stem(l.get("outlet")) for l in links or []}
    for name in news_outlets():
        if _stem(name) and _stem(name) in flat and _stem(name) not in linked:
            return None, f"names {name}, which the item does not link"
    return ((links or [None])[0]), ""


def write(obj, path=None):
    path = path or WIRE_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1)
        fh.write("\n")


def load(path=None):
    try:
        return json.load(open(path or WIRE_PATH, encoding="utf-8"))
    except Exception:
        return None


# ---- between runs: the deterministic desk editor ------------------------------------------

def refresh(wire, clusters, now_utc):
    """Re-count each item's sources against the clusters read now and re-order: most
    independent outlets first, the Edition's rank breaking ties. Lines, notes and badges
    are never rewritten. Pure: no network, no model."""
    import dedupe
    if not wire or not wire.get("items"):
        return wire
    out = dict(wire)
    items = []
    for w in wire["items"]:
        w = dict(w)
        urls = [l["url"] for l in w.get("links") or []]
        names = [l.get("outlet") for l in w.get("links") or []]
        titles = w.get("titles") or []
        known = set(urls)
        for c in clusters or []:
            members = [(c.get("url"), c.get("source"), c.get("headline"))] + [
                (x.get("url"), x.get("name"), x.get("headline"))
                for x in c.get("corroboration") or []]
            # the same story: a URL already behind the item, or a cluster headline the
            # intake's own matcher calls the same event as one of the item's source titles
            if not (known & {m[0] for m in members if m[0]}) and not any(
                    dedupe.same_event(t, "", c.get("headline") or "", "") for t in titles):
                continue
            for u, n, h in members:
                if u and u not in known:
                    known.add(u)
                    urls.append(u)
                    names.append(n)
        by_url = {l["url"]: l.get("outlet") for l in w.get("links") or []}
        for c in clusters or []:
            by_url.setdefault(c.get("url"), c.get("source"))
            for x in c.get("corroboration") or []:
                by_url.setdefault(x.get("url"), x.get("name"))
        w["links"] = _links(urls, by_url)
        w["source_count"] = _count(urls, [n for n in names if n])
        w["primary"] = any(l["primary"] for l in w["links"])
        items.append(w)
    items.sort(key=lambda w: (-w["source_count"], w.get("rank") or 10 ** 6))
    out["items"] = items
    # the note's link is re-resolved from its own sentence on every refresh, so a note
    # stored before the rule (7 October: "Decrypt reports", CoinDesk linked) links what it
    # names; one naming an outlet the item does not link is withdrawn (8 October 2026)
    if wire.get("checked"):
        ck = dict(wire["checked"])
        item = next((w for w in items if w["id"] == ck.get("id")), None)
        link, _why = note_link(ck.get("says"), (item or {}).get("links") or [])
        if link is None:
            out["checked"] = None
            for w in items:
                if w["id"] == ck.get("id"):
                    w["mark"] = "wire"
        else:
            ck["source"], ck["outlet"] = link.get("url", ""), link.get("outlet", "")
            out["checked"] = ck
    out["refreshed_utc"] = now_utc
    out["refreshed_et"] = _et(now_utc)
    out["refreshes"] = int(wire.get("refreshes") or 0) + 1
    return out


def _read_clusters():
    """The keyless feeds, clustered the way intake clusters them. RSS only: the lanes that
    need a key do not run in the build."""
    import aggregate
    cfg = aggregate.load_config()
    raw, ok, _total = aggregate.gather_rss(cfg)
    fresh = aggregate.within_lookback(raw, cfg["lookback_hours"])
    return aggregate.dedupe(fresh, cfg), ok


def main():
    if "--refresh" not in sys.argv[1:]:
        print("usage: python3 wire.py --refresh   (the Edition run writes the wire via run.py)")
        return 2
    w = load()
    if not w or not w.get("items"):
        print("wire: no wire.json to refresh; nothing changed")
        return 0
    try:
        clusters, ok = _read_clusters()
    except Exception as e:
        print(f"wire: feeds unreadable ({type(e).__name__}: {e}); the wire stands as written")
        return 0
    if not ok:
        print("wire: no feed answered; the wire stands as written")
        return 0
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    new = refresh(w, clusters, now)
    write(new)
    print(f"wire: re-counted {len(new['items'])} item(s) against {len(clusters)} cluster(s) "
          f"from {ok} feed(s); no model call")
    return 0


if __name__ == "__main__":
    sys.exit(main())
