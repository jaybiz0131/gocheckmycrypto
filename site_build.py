#!/usr/bin/env python3
"""
site_build.py: build the public GoCheckMyCrypto site from committed content.

Reproducible + lossless (the GoCheckMyPet lesson D2: everything the page needs is emitted
here from the templates, so rebuilding never strips the footer, disclaimer, or schema). Reads
site/content/*.json (one file per published item; _-prefixed files are ignored) and renders a
static deploy folder site/publish/: home, archive, one page per article, plus the static
editorial pages (about / how we work / standards) and a 404. No third-party dependency; no em
dashes; not-financial-advice baked into every article and the footer.

CONTENT FLOW
  A story is published only after a human approves it (publish.py, Stage 6). Promote approved
  payloads into committed site content with --ingest, then rebuild:

    python3 site_build.py --ingest      # out/published/*.json -> site/content/*.json, then build
    python3 site_build.py               # build site/publish/ from committed content

USAGE
  python3 site_build.py [--ingest]
"""

import glob
import hashlib
import json
import dedupe
from zoneinfo import ZoneInfo

import standing  # the three-badge rule, shared with autopilot (4 October 2026)
import os
import re
import sys

import boundary
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "site")
CONTENT = os.path.join(SITE, "content")
ASSETS = os.path.join(SITE, "assets")
PUBLISH = os.path.join(SITE, "publish")

# U-11's other half (24 September 2026). EVERY PAGE CARRIES THE COMMIT THAT BUILT IT, and so
# does /stamp.txt. Without it a live read cannot name the deploy it is reading, and on
# 24 September neither desk could show that a documents-only push had NOT rebuilt the site:
# Netlify posts no status to GitHub, so a skipped build and a paused site read identically.
#
# Netlify supplies COMMIT_REF; locally git answers. If neither can, the stamp says "unknown"
# rather than something plausible, because a live read asserts against this value and a
# guessed stamp is worse than none. cwd is HERE: the first draft of this on the Sports desk
# said ROOT, which does not exist, and the swallowed NameError turned the stamp into
# "unknown" silently. The except stays but now prints why.
def _build_commit():
    ref = (os.environ.get("COMMIT_REF") or "").strip()
    if not ref:
        try:
            import subprocess
            ref = subprocess.run(["git", "rev-parse", "HEAD"], cwd=HERE,
                                 capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception as exc:
            print(f"build stamp: no COMMIT_REF and git could not answer ({exc}); "
                  f"the stamp will read 'unknown'")
            ref = ""
    return (ref[:40] or "unknown")


BUILD_COMMIT = _build_commit()
PUBLISHED = os.path.join(HERE, "out", "published")

# Brand: one name, GoCheckMyCrypto (Program 6, Sprint 6.1, 11 October 2026). The desk persona and
# its old name are retired from every page, tag, card and byline. Stories stored with the old
# author render under the one name. Whale Watch is the on-chain tools sub-brand.
NAME = "GoCheckMyCrypto"            # the one name (Program 6, 6.1: the desk persona is retired)
DESK_LINE = "The honest voice in a shill-filled space."   # secondary descriptor
FAMILY = "GoCheckMyCrypto"                     # family/domain tie: gocheckmycrypto.com
FAMILY_HUB = "https://gocheckmy.com/"          # the GoCheckMy family hub (canonical footer link)
ORIGIN = "https://gocheckmycrypto.com"         # canonical origin for canonical/og:url/sitemap
SHORT_NAME = "GoCheckMyCrypto"                # home-screen label (manifest)
THEME_COLOR = "#0F1B2D"                       # browser chrome + manifest
OG_IMAGE = ORIGIN + "/og-image.png"            # 1200x630 social card, generated at build time
CF_ANALYTICS_TOKEN = "ee5216c8411a41d78c7c4f679406ef4b"  # Cloudflare Web Analytics site token; empty renders no beacon
DESC = ("GoCheckMyCrypto is an independent crypto site built with one intention: get the "
        "stories right and keep the data honest. News, Markets and Whale Watch. "
        "We report events, we never advise trades.")
FAMILY_DESC = ("Why crypto moved today, in five minutes: the Board, the big movers in the top 20 and the top 100, the Brief and the dates ahead. No hype. Never financial advice.")
NFA = ("Not financial advice. GoCheckMyCrypto reports events and explains what they may mean. "
       "It never tells you to buy or sell anything. Do your own research.")
YEAR = "2026"
MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]

# ---- accessibility statement: the testing record the page reports --------------
# These are claims about testing that was actually run. Do not edit them to make the page
# read better. Edit them only when a new sweep has been run, in the same commit that
# records it. See render_accessibility().
ACCESSIBILITY_TESTED_ON = "28 July 2026"
ACCESSIBILITY_AXE_VERSION = "4.12.1"
ACCESSIBILITY_PAGE_COUNT = "30"       # 20 standalone + 8 Board pages + 2 article samples
ACCESSIBILITY_ARTICLE_COUNT = "141"

# C1, Artboard 1. "Market Pulse" is "The Board" everywhere in chrome, titles and
# copy; /pulse.html stays the URL and /market-pulse keeps its 301, so no link that
# ever worked stops working. "Home" leaves the row because the wordmark already
# goes home and the Board is now the front page's own subject; "News desk" and
# "The Edition" split what one entry used to carry, which is the whole point of the
# inversion: the checked stories and the composed daily read are different things.
# C-4: seven items. Chart Master leaves the nav - its read becomes a quote card on the
# Board and /chartmaster becomes a dated archive under Learn (C-14) - and Archive leaves
# because it is already in the footer. The Record was reachable from nothing.
# N-1 and N-2 amend C-4: Home leads, and the Chart Master is reachable from the nav
# again - its archive is the dated list of reads C-14 asked for.
# K-1: WHERE THE NEWS IS.
#
# The nav offered "News desk", "The Record" and "The Edition", the home page carried a
# Board brief, an Edition card, a "From the news desk" lane, a Record lane and a Record
# index, and the Wire was in the nav at all. A first-time visitor could not tell which
# of those was the news. One word does it: News.
#
# "The Board" leaves the nav because the HOME PAGE IS THE BOARD. Nothing moves and no
# URL changes: /pulse.html is still the full Board, reached from the hero's "The Top 100
# and how to read the Board" and from every tile's Explained link.
#
# The Record and The Edition keep their names, because they are named things a reader
# comes back for, and the Record's nav entry now says what it is on hover.
# SPRINT 6.3 (12 October 2026): ONE NAME PER THING. Program 5, section 6 sets two names for
# each destination: the task name a reader scans for, and the brand name it keeps. The task
# name leads everywhere; the brand name sits small under it in the desktop nav and is the
# page's eyebrow. Nav, tab bar, footer, H1, eyebrow, title tag and breadcrumb all read this
# one table, so they cannot disagree. URLs never change.
NAMES = {
    # SPRINT 9.5 (20 October 2026): ONE NAME PER THING, Jack's ruling of 16 October (3) and NAMES.md
    # section 4's recommended column in full. The second (brand) name is gone: the field stays in
    # each tuple so every reader of the table keeps its shape, and it is empty. The tab bar and the
    # nav read the same names; the tab bar abbreviates only through TAB_LABEL.
    "why":     ("Why it moved", "", "/today/"),
    "markets": ("Markets", "", "/pulse.html"),
    "movers":  ("Big movers", "", "/pulse/movers.html"),
    "flows":   ("Whale Watch", "", "/flows.html"),
    "charts":  ("Charts", "", "/chartmaster.html"),
    "news":    ("News", "", "/news.html"),
    "brief":   ("The Brief", "", "/bottom-line.html"),
    "record":  ("Storylines", "", "/record.html"),
    "learn":   ("Learn", "", "/learn.html"),
}


def task_name(key):
    return NAMES[key][0]


def brand_name(key):
    """Kept for the callers that still ask; there is one name per thing now, so there is no brand name."""
    return NAMES[key][1]


def name_title(key):
    """The title tag's lead: the one name ("Markets")."""
    return NAMES[key][0]


# The desktop row. Home and About are not named things and carry no brand line. The why leads the
# row after Home (NAMES.md section 4: "earns a nav slot and a tab").
NAV = [("home", "Home", "", "/index.html"),
       ("why",) + NAMES["why"],
       ("markets",) + NAMES["markets"],
       ("movers",) + NAMES["movers"],
       ("flows",) + NAMES["flows"],
       ("charts",) + NAMES["charts"],
       ("news",) + NAMES["news"],
       ("brief",) + NAMES["brief"],
       ("record",) + NAMES["record"],
       ("learn",) + NAMES["learn"],
       ("about", "About", "", "/about.html")]

# Which destination a page belongs to, by URL, so the nav and the tab bar mark the same
# one on every page of a group (the labels the callers pass were never consistent).
_NAV_GROUPS = [
    ("why", ("/today/", "/why/")),
    ("movers", ("/pulse/movers.html",)),
    ("markets", ("/pulse.html", "/pulse/", "/coins/", "/tables/")),
    ("flows", ("/flows.html", "/onchain-flows.html")),
    ("charts", ("/chartmaster.html", "/chartmaster/")),
    ("news", ("/news.html", "/news/", "/articles/", "/wire.html", "/coverage/")),
    ("brief", ("/bottom-line.html", "/bottom-line/", "/edition/")),
    ("record", ("/record.html",)),
    ("learn", ("/learn.html", "/learn/")),
    ("about", ("/about.html",)),
]


def nav_group(path):
    for key, prefixes in _NAV_GROUPS:
        if any(path == p or (p.endswith("/") and path.startswith(p)) for p in prefixes):
            return key
    return None


# The one nav entry whose name does not say what it holds.
NAV_TITLES = {"/record.html": "what stays true after the news moves on"}


# ---- helpers -----------------------------------------------------------------

try:
    import family_modules as _fam
except ImportError:      # resolver absent: articles carry no module
    _fam = None

def esc(s):
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s or "story"


def fmt_date(iso):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(iso or ""))
    if not m:
        return str(iso or "")
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{MONTHS[mo]} {d}, {y}"


def _parse_utc(item):
    """datetime for a story's publish moment: published_utc when stamped (new stories),
    else midnight of its date (legacy stories carry a date only)."""
    from datetime import datetime, timezone
    for fmt, val in (("%Y-%m-%dT%H:%M:%SZ", item.get("published_utc") or ""),
                     ("%Y-%m-%d", item.get("date") or "")):
        try:
            return datetime.strptime(val, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


_ET = ZoneInfo("America/New_York")


def _utc_dt(iso):
    """Parse a UTC stamp in any shape the data files use. None when it is not one."""
    import datetime as _dt
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%MZ", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(iso or "", fmt).replace(tzinfo=_dt.timezone.utc)
        except Exception:
            continue
    return None


_SENT_END = re.compile(r"(?<=[.!?])\s+")


def clamp_sentences(text, limit, tail="\u2026"):
    """UX-11 (C-6): a dek ends at a sentence, never an ellipsis.

    Takes as many whole sentences as fit. If not even the first one fits, the first
    sentence runs long rather than being cut, because authored text is not truncated;
    a first sentence more than half again the limit is the one case that still falls
    back to a word cut, since a dek that swallows its card is its own defect."""
    t = " ".join(str(text or "").split())
    if len(t) <= limit:
        return t
    parts = [x for x in _SENT_END.split(t) if x]
    out = ""
    for p in parts:
        nxt = (out + " " + p).strip() if out else p
        if len(nxt) > limit:
            break
        out = nxt
    if out:
        return out
    first = parts[0] if parts else t
    if len(first) <= limit * 1.5 and re.search(r"[.!?][\"\u2019\u201d)]*$", first):
        return first
    return clamp_words(t, limit, tail)


def clamp_words(text, limit, tail="\u2026"):
    """Cut at a word boundary, never mid-word (G-11). Stops at a sentence end when one
    falls inside the limit, so the text reads as written rather than as cut."""
    t = " ".join(str(text or "").split())
    if len(t) <= limit:
        return t
    head = t[:limit]
    stop = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
    if stop >= limit * 0.6:
        return head[:stop + 1]
    cut = head.rsplit(" ", 1)[0].rstrip(",;:-\u2014 ")
    return (cut or head.rstrip()) + tail


def fmt_short_date(iso):
    """'Sep 11' - the meta form (G-7)."""
    import re as _re
    m = _re.match(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return f"{MONTHS[int(m.group(2))][:3]} {int(m.group(3))}" if m else str(iso or "")


def _et_clock(dt):
    """An aware datetime to '6:17 PM ET' (G-7, C-19).

    This file used to argue for UTC throughout, on the grounds that crypto has no
    closing bell and an Eastern stamp would imply one. The audit overrules that with
    named strings: the reader is American and reads a clock, and 'deltas since
    yesterday's close' already sets the daily boundary the old note worried about."""
    return dt.astimezone(_ET).strftime("%-I:%M %p ET") if dt else ""


def _et_from_utc_hhmm(hhmm):
    """'23:08' (UTC, how the slot is scheduled) to '7:08 PM ET', computed not written,
    so it stays right when the clocks change."""
    import datetime as _dt
    try:
        h, m = [int(x) for x in str(hhmm).split(":")[:2]]
    except Exception:
        return str(hhmm)
    now = _dt.datetime.now(_dt.timezone.utc)
    return _et_clock(now.replace(hour=h, minute=m, second=0, microsecond=0))


def fmt_when(item):
    """Dateline with the publish time.

    C-2 / H-5: ONE CONVERSION, THEN BOTH HALVES. This took the date from
    item["date"] and the time from the UTC timestamp converted to Eastern, so the
    two halves sat in different zones and every story published between 8 PM and
    midnight Eastern showed the wrong day: 47 of them on this desk. The audit caught
    it as datelines a day ahead, last night's stories reading "September 17" at 8 AM
    on the 17th.

    The sports desk had the same bug and the same fix; this desk did not get it,
    which is the cost of fixing a shared function on one side only.
    """
    dt = _parse_utc(item) if item.get("published_utc") else None
    if dt:
        et = dt.astimezone(_ET)
        return f"{MONTHS[et.month]} {et.day}, {et.year} \u00b7 {_et_clock(dt)}"
    return esc(fmt_date(item.get("date")))


def _rfc822(item):
    dt = _parse_utc(item)
    return dt.strftime("%a, %d %b %Y %H:%M:%S +0000") if dt else ""


# Source attribution: outlet names read better (and more honestly) than raw feed URLs.
OUTLETS = {
    "coindesk.com": "CoinDesk", "theblock.co": "The Block",
    "cointelegraph.com": "Cointelegraph", "decrypt.co": "Decrypt",
    "bitcoinmagazine.com": "Bitcoin Magazine", "blockworks.co": "Blockworks",
    "dlnews.com": "DL News", "thedefiant.io": "The Defiant", "protos.com": "Protos",
    "reuters.com": "Reuters", "bloomberg.com": "Bloomberg", "cnbc.com": "CNBC",
    "wsj.com": "The Wall Street Journal", "ft.com": "Financial Times",
    "sec.gov": "SEC", "cftc.gov": "CFTC", "justice.gov": "U.S. Department of Justice",
    "federalreserve.gov": "Federal Reserve", "treasury.gov": "U.S. Treasury",
    "imf.org": "IMF", "whitehouse.gov": "The White House", "congress.gov": "Congress.gov",
    "ethereum.org": "Ethereum Foundation", "blog.ethereum.org": "Ethereum Foundation",
    "bitcoincore.org": "Bitcoin Core", "whale-alert.io": "Whale Alert",
    # C-DONE (25 November 2026): every host the stored stories cite without a title, now that the name is the whole label.
    "cryptobriefing.com": "Crypto Briefing", "cryptoslate.com": "CryptoSlate", "dailyhodl.com": "The Daily Hodl",
    "u.today": "U.Today", "beincrypto.com": "BeInCrypto", "banking.senate.gov": "Senate Banking Committee",
    "fred.stlouisfed.org": "FRED, St. Louis Fed", "deribit.com": "Deribit", "mempool.space": "mempool.space",
    "stocktitan.net": "Stock Titan", "nyse.com": "NYSE", "bls.gov": "Bureau of Labor Statistics",
}


# SPRINT A, A3: stored quiet-day Briefs name their source "The desk's own market boards (quiet-day edition)"; the reader
# sees the source, not the desk's internal name for the path that wrote it.
QUIET_LABEL = " (quiet-day edition)"


def source_label(src):
    """The outlet's name: 'CoinDesk'. A real title (anything that is not just the URL) is kept as written.

    C-DONE point 4 (25 November 2026): THE LINK IS THE OUTLET. 1,900 of the 1,914 stored sources carry no title, and
    this used to make one from the link's address: 'CoinDesk: u s sec maps out crypto custody in new proposal that
    furthers its digital...', lowercased, its punctuation gone, cut at 80 characters with three dots, under every
    story. An address is not a headline. The reader gets the outlet and the link."""
    from urllib.parse import urlparse
    url = src.get("url") or ""
    title = (src.get("title") or "").strip().replace(QUIET_LABEL, "")
    if title and title != url:
        return title
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return OUTLETS.get(host, host)


def source_labels(srcs):
    """One label per source, in order. A second link to the same outlet is numbered: 'CoinDesk', 'CoinDesk (2)'."""
    seen, out = {}, []
    for s in srcs or []:
        lab = source_label(s)
        n = seen[lab] = seen.get(lab, 0) + 1
        out.append(lab if n == 1 else f"{lab} ({n})")
    return out


# RETIRED ARTICLES: retired slug -> the canonical slug that absorbed it.
#
# The desk published the same Treasury designation three times on 2026-07-30 (15:25 Protos,
# 18:40 and 18:55 both off one Defiant URL). The fullest of the three survives, the reporting
# only the others carried was folded into it, and these two 301 there. Deleting them would
# 404 anyone who linked or shared them, which turns our filing error into the reader's
# problem.
#
# This map is the audit trail as well as the mechanism: every entry is a URL the desk retired
# and where it went. Add here, never remove.
RETIRED_ARTICLES = {
    "39-u-s-banking-associations-form-bankchain-alliance-to-build-proprietary-blockchain-by-2027":
        "state-banking-associations-announce-bankchain-alliance-for-2027-launch",
    # owner audit 2026-08-29: one event told two or three times in 72 hours
    "coinbase-better-make-token-backed-mortgages-generally-available":
        "coinbase-and-better-take-bitcoin-backed-mortgages-from-waitlist-to-general-availability",
    "revolut-launches-euro-stablecoin-eurr-across-select-eu-markets":
        "revolut-starts-eurr-rollout-with-bridge-as-regulated-issuer",
    "revolut-rolls-out-eurr-stablecoin-across-three-eu-markets-with-bridge-as-issuer":
        "revolut-starts-eurr-rollout-with-bridge-as-regulated-issuer",
    "us-treasury-adds-digital-assets-to-iran-sanctions-authority":
        "u-s-treasury-brings-iran-s-crypto-sector-under-sanctions-authority",
    # cross-day audit 2026-08-25: the same anticipatory CoinDesk-sourced story told
    # twice three days apart, zero novel claims in the retelling
    "new-clarity-act-draft-may-drop-this-week-sources-tell-coindesk":
        "new-clarity-act-draft-may-arrive-as-soon-as-next-week-sources-say",
    "aave-approves-deprecation-of-50-assets-and-exit-from-six-chains":
        "aave-retires-50-assets-and-exits-six-chains-consolidating-away-from-low-value-markets",
    # re-pointed 2026-08-31: the old target was itself retired into the 07-20 telling,
    # and a redirect must land on a live page, never on another redirect
    "ai-compute-stocks-bounce-as-hut-8-iren-land-billions-in-new-contracts":
        "hut-8-and-iren-book-billions-in-ai-capacity-lifting-miner-equities",
    "amazon-japan-logistics-firm-az-com-maruwa-to-pay-2-300-partners-with-regulated-yen-stablecoin-jpyc":
        "amazon-japan-supplier-to-pay-2-300-contractors-using-regulated-yen-stablecoin",
    "bitcoin-s-largest-holder-saylor-opposes-bip-110-spam-filter-on-neutrality-grounds":
        "michael-saylor-warns-bip-110-spam-filter-threatens-bitcoin-s-neutrality",
    "bitmex-sued-for-collateral-theft-and-insider-trading-as-shutdown-looms":
        "bitmex-faces-class-action-lawsuit-alleging-collateral-theft-and-insider-trading-as-exchange-announces-shutdown",
    "cftc-blocks-michigan-court-order-mandates-kalshiex-fulfill-trades":
        "cftc-overrides-michigan-court-order-mandates-kalshiex-fulfill-pending-trades",
    "cftc-orders-kalshiex-to-honor-trades-a-michigan-state-court-directed-it-to-cancel":
        "cftc-overrides-michigan-court-order-mandates-kalshiex-fulfill-pending-trades",
    "cftc-overrides-michigan-court-order-orders-kalshiex-to-fulfill-pending-trades":
        "cftc-overrides-michigan-court-order-mandates-kalshiex-fulfill-pending-trades",
    "cftc-overrides-michigan-court-orders-kalshiex-to-fulfill-prediction-market-trades":
        "cftc-overrides-michigan-court-order-mandates-kalshiex-fulfill-pending-trades",
    "cftc-overrides-michigan-court-orders-kalshiex-to-fulfill-trades":
        "cftc-overrides-michigan-court-order-mandates-kalshiex-fulfill-pending-trades",
    "coreum-bridge-loses-99-7-of-xrp-reserve-in-200k-exploit-via-fake-deposit-transactions":
        "xrp-bridge-drained-for-200-000-after-software-mistook-fake-deposits-for-real-ones",
    "ecb-picks-36-firms-including-deutsche-bank-and-revolut-for-digital-euro-pilot":
        "ecb-selects-36-firms-for-digital-euro-pilot-starting-in-2027",
    "ethereum-foundation-confirms-validator-crash-bug-surfaced-by-ai":
        "ethereum-foundation-discloses-validator-crash-bug-found-with-ai-help",
    "ostium-suffers-18-million-exploit-as-oracle-attack-wave-continues-to-hit-defi":
        "ostium-loses-18-million-to-oracle-manipulation-attack-via-priceupkeep-exploit",
    "solana-network-came-within-minutes-of-full-freeze-after-routing-glitch-knocked-out-28-of-stake":
        "solana-came-within-4-5-percentage-points-of-network-halt-after-teraswitch-routing-failure",
    "tether-posts-1-5-billion-operating-profit-in-q2-as-reserve-buffer-falls-by-half":
        "tether-q2-profit-falls-69-as-reserve-buffer-halves-to-4-1-billion",
    "trump-targets-brazil-s-pix-while-dollar-stablecoins-dominate-country-s-crypto-payments":
        "trump-tariffs-brazil-s-pix-while-dollar-stablecoins-already-own-90-of-crypto-payments",
    "u-s-sanctions-iran-linked-maritime-insurance-scheme-that-accepted-bitcoin":
        "us-sanctions-iranian-marine-insurers-accepting-bitcoin-for-strait-of-hormuz-passage",
    "u-s-treasury-sanctions-iran-linked-maritime-insurance-scheme-accepting-bitcoin":
        "us-sanctions-iranian-marine-insurers-accepting-bitcoin-for-strait-of-hormuz-passage",
    "uk-parliament-launches-formal-inquiry-into-banking-restrictions-on-crypto-firms":
        "u-k-parliament-launches-formal-inquiry-into-bank-restrictions-on-crypto-firms",
    "us-treasury-sanctions-iranian-firms-using-bitcoin-for-maritime-extortion":
        "us-sanctions-iranian-marine-insurers-accepting-bitcoin-for-strait-of-hormuz-passage",
    "us-treasury-sanctions-iranian-maritime-firms-behind-bitcoin-denominated-hormuz-insurance-scheme":
        "us-sanctions-iranian-marine-insurers-accepting-bitcoin-for-strait-of-hormuz-passage",
    "visa-launches-stablecoin-platform-with-open-usd-pressuring-circle-s-business-model":
        "visa-launches-stablecoin-platform-for-open-usd-upending-issuer-revenue-model",
    "visa-launches-visa-stablecoin-platform-for-open-usd-as-circle-s-competitive-moat-narrows":
        "visa-launches-stablecoin-platform-for-open-usd-upending-issuer-revenue-model",
    # family audit 2026-08-31: retroactive cleanup of the duplicate clusters that predate
    # the 2026-08-30 merge-path fix, one event told twice in each; the fullest telling
    # survives (sources first, then body length) and the other's sourcing was folded in
    "bitmex-to-shut-down-operations-on-september-23-2026":
        "bitmex-shuts-down-after-11-years-as-perpetuals-pioneer",
    "brazilian-farmers-tokenize-dairy-cows-to-bypass-bank-lending-restrictions":
        "brazilian-farmers-tokenize-dairy-cows-for-credit-on-b3-exchange",
    "deribit-ends-daily-proof-of-reserves-check-as-90-of-assets-move-to-coinbase-custody":
        "deribit-consolidates-90-of-assets-at-coinbase-ends-public-daily-proof-of-reserves",
    "fed-cbdc-set-to-be-banned-until-2031-under-housing-law-provision":
        "housing-bill-with-cbdc-ban-becomes-law-without-trump-s-signature",
    "hut-8-and-iren-announce-multi-billion-dollar-ai-data-center-contracts-mining-stocks-surge":
        "hut-8-and-iren-book-billions-in-ai-capacity-lifting-miner-equities",
    "sbi-group-consolidates-asia-s-digital-asset-infrastructure-targeting-yen-settlement-dominance":
        "japan-s-sbi-group-is-building-asia-s-first-cross-border-digital-asset-empire",
    "u-s-fbi-intelligence-agent-arrested-in-connection-with-theft-of-1-million-in-crypto":
        "fbi-supervisory-agent-arrested-for-stealing-1-million-in-cryptocurrency-from-seized-wallets",
    "uk-parliament-launches-inquiry-into-banking-restrictions-on-crypto-firms":
        "u-k-parliament-launches-formal-inquiry-into-bank-restrictions-on-crypto-firms",
}

# Topic tags: deterministic keyword rules over the story text, computed at build time so
# every story (old and new) gets them without touching the pipeline. Order = priority;
# a story keeps at most 3.
# TAG_RULES is in DISPLAY ORDER, most specific first, and that ordering is load-bearing:
# tags_for returns matches in this order and _hero_tag shows the first, so whatever sits at
# the top of this list is the label most of the site ends up wearing.
#
# It used to be "regulation", with the broadest pattern in the file, and the result was
# measurable: 111 of 156 published stories rendered "regulation" on the homepage, 71% of the
# site under one chip. "treasury" matched corporate treasury operations, "bill", "law",
# "approval" and "charge[sd]?" matched ordinary body prose, and a story could not be about
# litigation at all because there was no bucket for it. It also degraded related_stories,
# which scores on shared tags and so was matching almost everything to almost everything.
#
# Two changes. "regulation" now means an agency or a legislature ACTING, not any sentence
# that mentions a law; litigation moved to its own "legal" bucket where it belongs. And the
# list is ordered by how much the tag narrows the story down rather than by accident of
# authorship. "bitcoin" sits near the bottom on purpose: nearly every story on this desk
# mentions bitcoin, so it is the least informative thing the desk can say about one.
#
# "exchanges" is the tag that reads the Board's Whale net (wire.TAG_READING), so it must mean an
# exchange: "custody" and "shuts down" / "winds down" were in it by themselves and a bank's
# custody approval and an L2's shutdown read "Whale net, exchange flows" (13 October 2026;
# 34 of 561 stories lost the tag, all custody rules, protocol shutdowns and chain exits). An
# exchange that shuts down still tags, because it is an exchange by name.
TAG_RULES = [
    ("security", r"\b(exploit\w*|hack\w*|stolen|theft|vulnerabilit\w*|drained|breach\w*|"
                 r"ponzi|fraud|scam\w*|phishing|attacker\w*|rug ?pull)\b"),
    ("etfs-funds", r"\b(etf\w*|grayscale|blackrock|ishares|fund flows)\b"),
    ("stablecoins", r"\b(stablecoin\w*|usdt|usdc|tether|dai)\b"),
    ("legal", r"\b(lawsuit\w*|sue[sd]?|suing|court|judge|judicial|indict\w*|prosecutor\w*|"
              r"plea|pleaded|guilty|settlement|subpoena\w*|sentenc\w*|litigation|"
              r"attorney general|class action)\b"),
    ("macro", r"\b(fomc|federal reserve|rate (?:decision|cut|hike)|interest rates?|"
              r"cpi|inflation|jobs report|treasury yield\w*|ecb|bank of england|"
              r"retail sales|economic growth|gdp|pce|payrolls?)\b"),
    ("regulation", r"\b(sec|cftc|occ|fincen|doj|finra|esma|fca|"
                   r"regulat\w*|rulemaking|congress|senate|parliament|lawmaker\w*|"
                   r"legislat\w*|cbdc|inquiry|executive order|sanction\w*|"
                   r"comment period|federal register)\b"),
    ("exchanges", r"\b(exchange\w*|binance|coinbase|kraken|okx|bitmex|bybit|bitfinex|"
                  r"gemini|custodian\w*|delist\w*)\b"),
    ("ethereum", r"\b(ethereum|eth|validator\w*|staking|vitalik)\b"),
    ("defi", r"\b(defi|tvl|oracle\w*|lending|dex|liquidity pool\w*|amm|"
             r"aave|uniswap|curve finance|compound|makerdao|tokeniz\w*)\b"),
    ("protocols", r"\b(cardano|solana|zcash|near|avalanche|polkadot|cosmos|chainlink|"
                  r"litecoin|monero|governance|hard ?fork|soft ?fork|mainnet|testnet|"
                  r"node software|upgrade\w*|shielded|privacy pool\w*)\b"),
    ("bitcoin", r"\b(bitcoin|btc|bip ?-?\d+|miner\w*|mining|halving)\b"),
    ("markets", r"\b(price\w*|rally|selloff|sell-off|surge\w*|plunge\w*|all-time high|"
                r"market cap|liquidation\w*|volume\w*|institutional|trading)\b"),
]
_TAG_RES = [(tag, re.compile(pat, re.I)) for tag, pat in TAG_RULES]


# TAGS ARE PURE AND THEY ARE COMPUTED O(n^2) (2026-09-04). related_stories asks for the
# tags of every candidate against every item, so a 483-story corpus makes ~233,000
# tags_for calls in one build. At 3.5ms each that is fourteen minutes, and the build has
# to finish inside Netlify's limit. The function is a pure read of fields that do not
# change during a build, so it is memoised on the story's own id. This was found by the
# build blowing past ten minutes right after the tag rules were widened: the quadratic
# call pattern was always here, the longer patterns only made each call expensive enough
# to notice.
_TAGS_CACHE = {}


def tags_for(item):
    # SLUG, NOT ID. "id" is a per-run sequence number and it repeats: c001 appears 13
    # times in the sports corpus, so keying on it served one story's tags to twelve
    # others. Measured before it shipped: 231 of 483 stories got the wrong tags. A
    # shallow key is not an identity, which is the rule this desk keeps relearning.
    _ck = item.get("slug")
    if _ck is not None:
        _hit = _TAGS_CACHE.get(_ck)
        if _hit is not None:
            return _hit
    _res = _tags_for_uncached(item)
    if _ck is not None:
        _TAGS_CACHE[_ck] = _res
    return _res


def _tags_for_uncached(item):
    """Up to three topic tags, most specific first. See TAG_RULES for why the order matters.

    Matched against the headline, dek and key fact ONLY, never the body. A tag is a claim
    about what the story IS about, and a 600-word body mentions enough to match most rules
    in the list: that is how "regulation" ended up on 71% of the site."""
    text = " ".join([item.get("title") or "", item.get("dek") or "",
                     item.get("key_fact") or ""])
    return [tag for tag, rx in _TAG_RES if rx.search(text)][:3]



_STORY_STOP = {"the","a","an","and","or","of","to","for","in","on","with","from","as","at",
               "its","it","that","this","after","over","amid","says","said","new","first",
               "crypto","bitcoin","btc","report","reports",
               # A DATE IS NOT A SUBJECT (ported from the sports/news desks, 2026-08-31).
               # On the general-news corpus the storyline test merged two unrelated
               # obituaries whose ONLY shared capitalized token was "August", from the
               # datelines in both key facts. Months, weekdays and the day's other
               # furniture words carry no subject identity, so none of them may count as
               # a shared name or a content word here.
               "january","february","march","april","may","june","july",
               "august","september","october","november","december",
               "monday","tuesday","wednesday","thursday","friday","saturday","sunday",
               "today","yesterday","tomorrow","week","month","year",
               "his","her","their","officials","authorities","federal","state",
               "u.s","u.s.","us"}


def _content_words(*texts):
    out = set()
    for t in texts:
        out |= {w for w in re.findall(r"[a-z][a-z0-9.]{2,}", (t or "").lower())
                if w not in _STORY_STOP}
    return out


def _proper_nouns(*texts):
    out = set()
    for t in texts:
        out |= {w.lower() for w in re.findall(r"\b[A-Z][A-Za-z0-9&.-]{2,}", t or "")
                if w.lower() not in _STORY_STOP}
    return out


def _same_storyline(a, b, names_floor=0.22):
    """True when two stories visibly share a subject, by their own words.

    THE BAR MATCHES THE CLAIM (owner SEO audit 2026-08-25). Measured on the 58 declared
    update edges, vocabulary overlap runs a median of 0.10 and the band from 0.14 to 0.22
    is a coin flip: "Russia passes crypto law" over "Russia's parliament passes crypto
    law" is the same story, but "Storj files Chapter 11" over "Movement Labs files
    Chapter 11" is two different bankruptcies that merely share the words. So the DEFAULT
    is strict, because the Update callout asserts a lineage in the desk's own voice and a
    false assertion is worse than a missing link. A "read next" link claims far less, so
    the related picker passes a lower floor deliberately."""
    at, bt = a.get("title") or "", b.get("title") or ""
    ak, bk = a.get("key_fact") or "", b.get("key_fact") or ""
    aw, bw = _content_words(at, ak), _content_words(bt, bk)
    if not aw or not bw:
        return False
    overlap = len(aw & bw) / min(len(aw), len(bw))
    shared_names = _proper_nouns(at, ak) & _proper_nouns(bt, bk)
    return overlap >= 0.55 or (bool(shared_names) and overlap >= names_floor)


def _watchlist_rx():
    """The editor-in-chief's narrative watchlist, compiled once: name -> regex."""
    global _WATCH_RX
    try:
        return _WATCH_RX
    except NameError:
        pass
    out = []
    try:
        wl = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8")) \
            .get("narratives", {}).get("watchlist", [])
        for n in wl:
            kws = n.get("keywords") or []
            if kws:
                out.append((n.get("name", ""), re.compile(
                    r"\b(?:" + "|".join(re.escape(k) for k in kws) + r")\b", re.I)))
    except Exception:
        out = []
    _WATCH_RX = out
    return out


def _narratives_of(item):
    """Which tracked storylines this story belongs to, from its own title and key fact.

    The watchlist tag lives on the intake cluster and never reaches the published item,
    so it is recomputed here from the same fields tracking_match trusts. Title and
    key_fact only: a 600-word body mentions enough to match almost anything."""
    text = " ".join([item.get("title") or "", item.get("key_fact") or ""])
    return {name for name, rx in _watchlist_rx() if rx.search(text)}


def _coverage_slug(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


_HUB_CACHE = {}


def coverage_hubs(items):
    """The Full coverage layer (consolidation program, 2026-09-01): each watchlist
    narrative with three or more published chapters earns an evergreen hub page at
    /coverage/<slug>, the page a crawler can keep coming back to while individual
    chapters age out of the sitemap.

    Returns [(slug, name, stories newest-first)] in watchlist order. Same pool as the
    home Tracking chips: published stories only, never the example, never a superseded
    duplicate, and never an edition (editions summarise stories; a hub lists chapters).
    Membership is tracking_match, the same bar a chip's story has to clear."""
    key = len(items or ())
    if key in _HUB_CACHE:
        return _HUB_CACHE[key]
    out = []
    for name, rx in _watchlist_rx():
        hits = [i for i in (items or [])
                if not i.get("example") and not _is_wrap(i)
                and i.get("category") != "daily edition"
                and not i.get("superseded_by") and i.get("slug")
                and tracking_match(i, rx)]
        if len(hits) < 3:
            continue
        hits.sort(key=lambda i: i.get("published_utc") or i.get("date") or "",
                  reverse=True)
        out.append((_coverage_slug(name), name, hits))
    _HUB_CACHE.clear()
    _HUB_CACHE[key] = out
    return out


def storyline_for(item, all_items, cap=6):
    """The desk's OWN prior and subsequent coverage of this story, oldest first.

    THE ONE THING NO SOURCE ARTICLE HAS (owner directive 2026-08-25). Every outlet can
    report today's event; only this desk knows what it published about the same
    development three weeks ago, because it is the desk's own archive. Rendering that as
    a dated timeline gives a reader the shape of a story instead of one more isolated
    page, and gives a crawler a reason this page is not a rewrite of somebody else's.

    Three signals, strongest first: the declared update chain walked in BOTH directions
    transitively, then the editor-in-chief's narrative watchlist, then a shared subject
    by the same test the Update callout uses. Editions and the example page are never
    part of a storyline; near-duplicates are excluded so a timeline never lists the same
    event twice.
    """
    slug = item.get("slug")
    pool = [i for i in (all_items or [])
            if not i.get("example") and not _is_wrap(i)
            and i.get("category") != "daily edition" and i.get("slug")]
    by = {i["slug"]: i for i in pool}
    if slug not in by:
        return []

    # 1. transitive update_of component
    kids = {}
    for i in pool:
        p = i.get("update_of")
        if p and p in by and _same_storyline(i, by[p]):
            kids.setdefault(p, []).append(i["slug"])
    parent = {i["slug"]: i.get("update_of") for i in pool
              if i.get("update_of") in by and _same_storyline(i, by[i["update_of"]])}
    comp, stack = set(), [slug]
    while stack:
        cur = stack.pop()
        if cur in comp:
            continue
        comp.add(cur)
        if parent.get(cur):
            stack.append(parent[cur])
        stack.extend(kids.get(cur, []))
    comp.discard(slug)

    # 2. THE SAME DEVELOPMENT, NOT THE SAME BEAT (owner check 2026-08-25). The first
    # build grouped "Storj files Chapter 11" with "SummerFi winds down" and "BitMEX
    # shuts down" because all three matched the "Crypto failures" watchlist entry and
    # cleared a loose word-overlap floor. Those are three different companies, not one
    # story developing, and a timeline that says "how this story developed" must not
    # claim otherwise. A watchlist entry is a BEAT; the beat sections on /news are where
    # that belongs. So membership beyond the declared chain now requires a shared
    # distinctive SUBJECT and a strong overlap, which is the same bar the Update callout
    # passes: the same actor doing the same thing, not two firms failing in one quarter.
    # 2. NOTHING ELSE. Word overlap cannot tell one development from one THEME, and every
    # loosening tried on the live corpus produced a timeline that was confidently wrong:
    # at 0.20 it presented Storj, SummerFi and BitMEX as one story because three separate
    # companies failed the same month; tightened to 0.26 with a shared subject it still
    # strung a BitClub prosecution, a Goliath Ventures suit and a Las Vegas conviction
    # into one thread because all three are Ponzi cases. "How this story developed" is a
    # claim about causation between chapters, and only the desk's own declared update
    # chain actually carries it. So the timeline renders on few stories and is right on
    # all of them, and More-on below carries the breadth with a claim it can support.

    chain = [by[s] for s in comp if not dedupe_same_event(item, by[s])]
    chain.sort(key=lambda i: (i.get("date") or "", i.get("published_utc") or ""))
    if len(chain) > cap:  # keep the earliest chapters and the most recent ones
        chain = chain[:2] + chain[-(cap - 2):]
    return chain


def render_timeline(item, all_items):
    """The storyline timeline module: the desk's own coverage, dated, in order."""
    chain = storyline_for(item, all_items)
    if len(chain) < 2:
        return ""   # two chapters is a link, not a timeline; related-stories covers that
    rows = []
    placed = False
    for c in chain:
        if not placed and (c.get("date") or "") > (item.get("date") or ""):
            rows.append(f'<li class="tl-now"><span class="tl-date">'
                        f'{esc(fmt_date(item.get("date")))}</span>'
                        f'<span class="tl-title">{esc(item.get("title"))} '
                        f'<em>(this story)</em></span></li>')
            placed = True
        rows.append(f'<li><span class="tl-date">{esc(fmt_date(c.get("date")))}</span>'
                    f'<span class="tl-title"><a href="/articles/{esc(c["slug"])}">'
                    f'{esc(c.get("title"))}</a></span></li>')
    if not placed:
        rows.append(f'<li class="tl-now"><span class="tl-date">'
                    f'{esc(fmt_date(item.get("date")))}</span>'
                    f'<span class="tl-title">{esc(item.get("title"))} '
                    f'<em>(this story)</em></span></li>')
    return (f'<section class="timeline"><h2>How this story developed</h2>'
            f'<p class="mut">The desk\'s own reporting on this development, in order. '
            f'{len(chain)} earlier and later stories.</p>'
            f'<ol class="tl">{"".join(rows)}</ol></section>')


_ENT_CACHE = {}
_ENT_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august",
               "september", "october", "november", "december"}
_ENT_STOP = {"the", "this", "that", "with", "from", "after", "before", "new", "its", "and",
             "but", "for", "million", "billion", "percent", "first", "second", "report",
             "reports", "update", "breaking",
             # A CORPORATE SUFFIX IS NOT A SUBJECT (owner check 2026-08-25): the first
             # build produced "More on LABS", grouping Storj with Movement Labs because
             # both companies end in the same word. Readers of one care nothing for the
             # other, and a module that says otherwise is worse than no module.
             "labs", "inc", "corp", "group", "capital", "ventures", "holdings", "partners",
             "foundation", "protocol", "network", "networks", "finance", "financial",
             "technologies", "systems", "global", "digital", "markets", "exchange",
             "chain", "chains", "coin", "token", "tokens", "fund", "funds", "bank",
             "act", "bill", "rule", "rules", "law", "court", "committee", "department",
             # too broad to be a subject: nearly every story on this desk touches these
             "u.s", "us", "u.k", "btc", "eth", "usd", "etf", "etfs", "defi", "nft"}


def _entity_stats(all_items):
    """Corpus-wide capitalised vs lowercase counts, computed once per build."""
    key = len(all_items or ())
    if key in _ENT_CACHE:
        return _ENT_CACHE[key]
    cap, low = {}, {}
    for i in (all_items or []):
        b = i.get("body")
        t = " ".join(x for x in b if isinstance(x, str)) if isinstance(b, list) else str(b or "")
        for w in re.findall(r"\b[A-Z][A-Za-z0-9&.]{2,}", t):
            k = w.lower().rstrip(".")
            cap[k] = cap.get(k, 0) + 1
        for w in re.findall(r"\b[a-z][a-z0-9&.]{2,}\b", t):
            k = w.rstrip(".")
            low[k] = low.get(k, 0) + 1
    _ENT_CACHE.clear()
    _ENT_CACHE[key] = (cap, low)
    return cap, low


def entities_of(item, all_items):
    """The subjects a story is about: companies, agencies, protocols, people, places.

    A PROPER NOUN IS ONE THE CORPUS RARELY LOWERCASES. "Coinbase" and "CFTC" are almost
    always capitalised; "act", "million" and "market" are not, even though every one of
    them appears capitalised at the start of a sentence. Measuring the ratio across the
    desk's own 225-article body text separates them without a hand-maintained list, and
    outlet names are dropped because who reported a story is not what it is about."""
    cap, low = _entity_stats(all_items)
    try:
        import dedupe
        outlets = dedupe._OUTLETS
    except Exception:
        outlets = set()
    out = set()
    txt = " ".join([item.get("title") or "", item.get("key_fact") or ""])
    for w in re.findall(r"\b[A-Z][A-Za-z0-9&.]{2,}", txt):
        k = w.lower().rstrip(".")
        if k in _ENT_MONTHS or k in _ENT_STOP or k in outlets or len(k) < 3:
            continue
        if w.isupper() and len(w) <= 6:
            out.add(k)
            continue
        c, l = cap.get(k, 0), low.get(k, 0)
        if c + l >= 3 and c / (c + l) >= 0.65:
            out.add(k)
    return out


def render_more_on(item, all_items, per=4):
    """"More on <subject>": the desk's other coverage of the same company, agency or
    protocol.

    Distinct from the timeline, and labelled as what it is. The timeline says these
    stories are chapters of ONE development; this says only that the desk has covered
    this subject before, which is true far more often and is exactly what a reader who
    cares about that subject wants next. Together they reach most of the archive without
    either one overstating what it knows."""
    mine = entities_of(item, all_items)
    if not mine:
        return ""
    pool = [i for i in (all_items or [])
            if not i.get("example") and not _is_wrap(i)
            and i.get("category") != "daily edition"
            and i.get("slug") and i.get("slug") != item.get("slug")]
    chain = {c.get("slug") for c in storyline_for(item, all_items)}
    best = None
    for ent in sorted(mine):
        hits = [i for i in pool
                if ent in entities_of(i, all_items)
                and i.get("slug") not in chain
                and not dedupe_same_event(item, i)]
        if len(hits) >= 2 and (best is None or len(hits) > len(best[1])):
            best = (ent, hits)
    if not best:
        return ""
    ent, hits = best
    hits.sort(key=lambda i: i.get("published_utc") or i.get("date") or "", reverse=True)
    label = ent.upper() if len(ent) <= 5 else ent.title()
    lis = "".join(f'<li><a href="/articles/{esc(i["slug"])}">{esc(i.get("title"))}</a>'
                  f'<span class="mut"> &middot; {fmt_when(i)}</span></li>'
                  for i in hits[:per])
    return (f'<section class="more-on"><h2>More on {esc(label)}</h2>'
            f'<p class="mut">Other reporting from this desk on {esc(label)}.</p>'
            f'<ul class="link-list">{lis}</ul></section>')

def related_stories(item, items, n=6):
    """The stories a reader of this one should read next, best first. Six, not three
    (ported from sports 2026-08-25): article-to-article links are the scarcest signal
    the desk emits, and the module is the cheapest place to widen the story graph.

    REBUILT (owner SEO audit 2026-08-25). The old picker scored on shared topic tags
    alone and was measured actively harmful on the live corpus: 8% of its picks were
    good, 46% of the 849 internal links it emitted pointed at DAILY EDITIONS rather than
    stories, 38 article pages carried a related block that was 100% editions, and 64% of
    real stories received no inbound related link at all while two pages absorbed 55 and
    54 each. A funnelling link graph where most of the corpus is an internal orphan is a
    mechanical cause of "crawled, currently not indexed".

    Now, in order: the article's own storyline (its update chain, both directions, which
    the old picker hit 0.1% of the time and is the single most useful link there is),
    then same-subject stories by the shared-proper-noun test, then shared tags as a
    fallback. Editions are never linked from a story: they are summaries OF stories and
    linking them dilutes the story graph. A near-duplicate of this story is never linked
    either, because that teaches a crawler the two pages are interchangeable.
    """
    slug = item.get("slug")
    pool = [o for o in items
            if o is not item and not o.get("example")
            and o.get("slug") != slug
            and not _is_wrap(o) and o.get("category") != "daily edition"
            and not o.get("superseded_by")]
    if not pool:
        return []
    chain = set()
    if item.get("update_of"):
        chain.add(item["update_of"])
    chain |= {o.get("slug") for o in pool if o.get("update_of") == slug}
    mine = set(tags_for(item))
    scored = []
    for o in pool:
        # THE UPDATE CHAIN OUTRANKS THE NEAR-DUPLICATE SKIP (Avici audit 2026-08-31): a
        # declared update of this story is dedupe_same_event-positive almost by
        # definition, so testing dedupe first silently discarded the one link a
        # superseded page needs most.
        in_chain = o.get("slug") in chain
        if not in_chain and dedupe_same_event(item, o):
            continue  # a near-duplicate is not a "read next"
        if in_chain:
            rank = 3
        elif _same_storyline(item, o, names_floor=0.16):
            rank = 2
        elif mine and (mine & set(tags_for(o))):
            rank = 1
        else:
            continue
        scored.append((rank, o, abs(_date_gap(item, o))))
    # WITHIN A RANK, NEAREST IN TIME (owner SEO audit 2026-08-25). Sorting the tag
    # fallback by recency alone funnelled the whole corpus into a handful of hub pages:
    # the first rebuild left 75% of stories with no inbound link while two pages absorbed
    # 130 and 87. Coverage is the point of this module, so neighbours in time win, which
    # spreads inbound links across the archive instead of stacking them on the newest
    # broadly-tagged story.
    scored.sort(key=lambda t: (-t[0], t[2]))
    return [o for _, o, _ in scored[:n]]


def _date_gap(a, b):
    """Days between two items, large when either date is unusable."""
    import datetime as _dt
    try:
        da = _dt.date.fromisoformat(str(a.get("date"))[:10])
        db = _dt.date.fromisoformat(str(b.get("date"))[:10])
        return (da - db).days
    except Exception:
        return 9999


def dedupe_same_event(a, b):
    """dedupe.same_event on two published items, fail-open."""
    try:
        import dedupe
        return dedupe.same_event(a.get("title", ""), a.get("key_fact", ""),
                                 b.get("title", ""), b.get("key_fact", ""))
    except Exception:
        return False


def _w3c_dt(raw):
    """A valid W3C datetime for sitemaps: full ISO 8601 with timezone when a time is
    present, else a bare YYYY-MM-DD date. A time WITHOUT a timezone (e.g.
    '2026-07-19T15:32:39') is NOT valid W3C datetime, which is what Search Console flags as
    'Invalid date' on <lastmod>. Returns UTC times with a trailing 'Z'."""
    import datetime as _dt
    raw = (raw or "").strip()
    if not raw:
        return ""
    try:
        dt = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except Exception:
        return raw[:10]  # last resort: keep just the date part (still valid W3C)
    if "T" not in raw:
        return dt.strftime("%Y-%m-%d")           # date-only input stays date-only
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)  # a naive time gets an explicit UTC zone
    return dt.isoformat().replace("+00:00", "Z")  # e.g. 2026-07-19T15:32:39Z


def render_news_sitemap(items, window_hours=48, extra=None):
    """Google News sitemap: articles published within window_hours of the NEWEST item
    (relative, so the build is reproducible and never reads a wall clock). Every published
    story and daily edition qualifies as news. Regenerated on every deploy. `extra` (Sprint 9.3)
    is the graded verdicts' pages, [{loc, published_utc, title}], each a URL of its own under the
    same window."""
    import datetime as _dt

    def _ts(it):
        raw = (it.get("published_utc") or (it.get("date", "") + "T00:00:00Z"))
        try:
            return _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except Exception:
            return None

    live = [it for it in items if not it.get("example") and _ts(it)]
    for x in extra or []:
        if x.get("loc") and x.get("published_utc"):
            live.append({"slug": None, "loc": x["loc"], "published_utc": x["published_utc"],
                         "title": x.get("title") or ""})
    if not live:
        return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset '
                'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">\n</urlset>\n')
    newest = max(_ts(it) for it in live)
    cutoff = newest - _dt.timedelta(hours=window_hours)
    rows = []
    for it in sorted(live, key=_ts, reverse=True):
        if _ts(it) < cutoff:
            continue
        pub = _w3c_dt(it.get("published_utc") or it.get("date"))
        rows.append(
            f"  <url><loc>{ORIGIN}{esc(it['loc']) if it.get('loc') else '/articles/' + esc(it['slug'])}</loc>\n"
            f"    <news:news><news:publication><news:name>{esc(NAME)}</news:name>"
            f"<news:language>en</news:language></news:publication>\n"
            f"    <news:publication_date>{esc(pub)}</news:publication_date>\n"
            f"    <news:title>{esc(it.get('title',''))}</news:title></news:news></url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset '
            'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


def render_feed(items):
    """RSS 2.0 feed of the published stories. The desk consumes RSS; now it emits it."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
           "<channel>",
           f"<title>{esc(NAME)} &#8212; {esc(FAMILY)}</title>",
           f"<link>{ORIGIN}/news.html</link>",
           f"<description>{esc(DESC)}</description>",
           "<language>en-us</language>",
           f'<atom:link href="{ORIGIN}/feed.xml" rel="self" type="application/rss+xml"/>']
    for it in [i for i in items if not i.get("example")][:30]:
        url = f"{ORIGIN}/articles/{it['slug']}.html"
        pd = _rfc822(it)
        cats = "".join(f"<category>{esc(t)}</category>" for t in tags_for(it))
        out += ["<item>",
                f"<title>{esc(it.get('title') or '')}</title>",
                f"<link>{url}</link>",
                f'<guid isPermaLink="true">{url}</guid>',
                (f"<pubDate>{pd}</pubDate>" if pd else ""),
                f"<description>{esc(it.get('dek') or '')}</description>",
                cats,
                "</item>"]
    out += ["</channel>", "</rss>", ""]
    return "\n".join(x for x in out if x)


def fmt_num(n):
    """A supply figure, short. 19,700,000 reads as 19.7M; the value is not changed,
    only its spelling, which is the same rule the sports desk's figure chips follow."""
    try:
        v = float(n)
    except (TypeError, ValueError):
        return ""

    def trim(x):
        t = f"{x:.2f}".rstrip("0").rstrip(".")
        return t

    a = abs(v)
    if a >= 1e12:
        return f"{trim(v / 1e12)}T"
    if a >= 1e9:
        return f"{trim(v / 1e9)}B"
    if a >= 1e6:
        return f"{trim(v / 1e6)}M"
    if a >= 1e3:
        return f"{v:,.0f}"
    return trim(v)


def _coin_pin(sym):
    """C-L1 and C-L4: pin this coin, on the store the ticker already uses (gcmc_coins),
    so a coin pinned here is pinned there. Device-only: no account, no cookie, nothing
    sent. The wrapper carries data-watchlist because that is the hook the existing
    script binds to, and the script hides the control where storage is unavailable
    rather than offering a button that cannot remember anything."""
    if not sym:
        return ""
    return (f'<span class="cn-pinwrap" data-watchlist>'
            f'<button type="button" class="wl-pick cn-pin" data-pick="{esc(sym)}" '
            f'aria-pressed="false">Pin {esc(sym)}</button></span>')


def fmt_usd(n):
    n = float(n or 0)
    sign = "-" if n < 0 else ""
    a = abs(n)
    if a >= 1e12:
        return f"{sign}${a/1e12:.2f}T"
    if a >= 1e9:
        return f"{sign}${a/1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}${a/1e6:.1f}M"
    if a >= 1e3:
        return f"{sign}${a/1e3:.0f}K"
    return f"{sign}${a:.0f}"


def load_flows():
    path = os.path.join(SITE, "data", "flows.json")
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    return None


CM_ARCHIVE = os.path.join(SITE, "data", "chartmaster")


def load_chartmaster():
    path = os.path.join(SITE, "data", "chartmaster.json")
    if not os.path.exists(path):
        return None
    cm = json.load(open(path, encoding="utf-8"))
    # C-14: keep a dated copy. chartmaster.json is overwritten every build, so the
    # archive the audit asks for has no history unless the desk starts keeping one.
    # Written once per day and never overwritten, so a later build cannot rewrite what
    # the day actually said.
    day = str(cm.get("date") or "")[:10]
    if day:
        try:
            os.makedirs(CM_ARCHIVE, exist_ok=True)
            dst = os.path.join(CM_ARCHIVE, f"{day}.json")
            if not os.path.exists(dst):
                json.dump(cm, open(dst, "w", encoding="utf-8"), indent=1)
        except Exception as e:
            print(f"chartmaster: archive skipped ({type(e).__name__})")
    return cm


def load_cm_archive(limit=60):
    """Every dated read this desk holds, newest first."""
    import glob as _glob
    out = []
    for f in sorted(_glob.glob(os.path.join(CM_ARCHIVE, "*.json")), reverse=True)[:limit]:
        try:
            out.append(json.load(open(f, encoding="utf-8")))
        except Exception:
            continue
    return out


SNAP = None    # the data contract's one object, set by build(); see snapshot.py


def load_pulse():
    path = os.path.join(SITE, "data", "pulse.json")
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    return None



def tracking_match(story, rx):
    """True when a story is genuinely ABOUT a tracked storyline, not merely mentioning
    it. A title hit qualifies alone; otherwise two or more hits across title+key_fact.
    The dek and body never qualify: the dek is where comparative asides live and the
    body mentions everything, which is how one GENIUS Act article wore three chips.
    Module level so the canary can pin the regression (ported from sports/news)."""
    title = story.get("title") or ""
    if rx.search(title):
        return True
    text = " ".join([title, story.get("key_fact") or ""])
    return len(rx.findall(text)) >= 2

def destyle(text):
    return _fix_venue_names(_destyle_core(text))


def _destyle_core(text):
    """House style: no em/en dashes in site copy (model drafts sometimes use them).

    ENTITIES COUNT. This handled the literal characters only, and the gap was not
    theoretical: three em dashes shipped on a sister site written as &mdash;, including one
    in an H2, and a lint that counted literal characters reported zero. A dash a reader sees
    is a dash whatever it is spelled as in the source, so the numeric and named entity forms
    are normalised here too, before the literal pass runs on whatever they decode to.

        NEVER PUNCTUATE TWICE, AND NEVER REWRITE A QUOTATION (owner audit 2026-08-25).
    The old pass replaced every em dash with ", " unconditionally, so a dash that
    already followed punctuation produced the published string "government. , and",
    and a dash INSIDE a verbatim quotation was silently repunctuated, which changes
    what a named person is quoted as saying. House style still bans the desk's own
    dashes; a source's own words inside quotation marks are left exactly as spoken.
    """
    import re as _re
    s = str(text or "")
    for ent in ("&mdash;", "&#8212;", "&#x2014;", "&#X2014;"):
        s = s.replace(ent, "\u2014")
    for ent in ("&ndash;", "&#8211;", "&#x2013;", "&#X2013;"):
        s = s.replace(ent, "\u2013")

    def _clean(seg):
        # en dash between digits is a numeric range and stays a hyphen
        seg = _re.sub(r"(?<=\d)\s*\u2013\s*(?=\d)", "-", seg)
        seg = seg.replace("\u2013", "-")
        # an em dash following punctuation needs no comma of its own
        seg = _re.sub(r"(?<=[.,;:!?])\s*\u2014\s*", " ", seg)
        # ...nor does one immediately before punctuation or at the end
        seg = _re.sub(r"\s*\u2014\s*(?=[.,;:!?])", "", seg)
        seg = _re.sub(r"\s*\u2014\s*$", "", seg)
        seg = _re.sub(r"\s*\u2014\s*", ", ", seg)
        return _re.sub(r",\s*,", ",", seg)

    # S-15, owner ruling 2026-09-15: house style beats the quotation exemption. The
    # 2026-08-25 audit had carved quoted speech out of this pass so a source's own words
    # were never repunctuated; Jack has now ruled no em dashes anywhere, quotes
    # included, which is what the September audit asked for. The exemption is gone.
    #
    # THE OTHER HALF OF THAT RULING STANDS. "Never punctuate twice" is a separate rule
    # and _clean still enforces it: a dash already following punctuation does not get a
    # comma of its own, which is what produced the published string "government. , and".
    return _clean(s)



def also_reported(names):
    """'Also reported by CoinDesk, Decrypt.' THE OUTLETS, BY NAME, ONCE EACH (C-DONE point 4, 25 November 2026). The
    stored list holds 'Outlet: its headline, lowercased and cut', which printed on the page as
    'CoinDesk: u s sec maps out crypto custody in new proposal that furthers its digital...'. Only the outlet is said."""
    seen, out = set(), []
    for x in names or []:
        name = str(x).split(":", 1)[0].strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return f'<p class="also-reported">Also reported by {esc(", ".join(out[:8]))}.</p>' if out else ""


def resolve_retired(url):
    """Point a link at the canonical when it names a slug that has since been merged away.

    The daily editions cite the desk's OWN stories by URL, and those URLs are frozen in the
    edition's data the day it publishes. Merge a duplicate later and every edition that cited
    it is left pointing at a page that no longer builds. The redirect catches the reader, so
    nothing is broken, but a site that links to its own redirects has quietly decided the
    link check will always have a little noise in it, and a link check with acceptable noise
    stops being a link check.

    Resolving at render time rather than migrating the stored data is the point: the next
    merge fixes its own back-references, with no data migration to remember and no second
    place for the mapping to live."""
    m = re.match(r"^(?:https?://[^/]+)?/articles/(.+?)(?:\.html)?$", str(url or ""))
    if not m:
        return url
    canon = RETIRED_ARTICLES.get(m.group(1))
    return f"/articles/{canon}.html" if canon else url


_DESTYLE_SKIP = {"url", "href", "link", "slug", "id", "image", "src", "canonical",
                 "published_utc", "date", "event_utc"}


def _destyle_item(obj):
    """S-15: house style over every text field of an item, however deep.

    A fixed list of keys was not enough. The last em dash in the built output sat in
    boundary.fixed - a nested dict - and enumerating fields would only hold until the
    next nested one appeared. This walks the item instead and rewrites every string,
    skipping the keys that are identifiers rather than prose: a dash inside a URL or a
    slug is structure, not punctuation."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in _DESTYLE_SKIP:
                continue
            if isinstance(v, str):
                obj[k] = destyle(v)
            else:
                _destyle_item(v)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, str):
                obj[i] = destyle(v)
            else:
                _destyle_item(v)


WIRE_HOURS = 48
WIRE_MAX = 120


def fit_toggle(ident, label="Show all columns"):
    """ONE SHARED RULE FOR A TABLE AT 375 (Sprint 9.5, AUDIT.md 3.4 move 3). The columns a table can lose on a phone
    carry class xs-x; below 521 px system.css hides them, and this checkbox and its label (no script) bring them
    back inside the table's own scrolling box. Above 520 px it is not drawn. Put it directly before the table's
    wrapper, which carries class fit-tbl."""
    return (f'<input type="checkbox" class="fit-cb" id="{esc(ident)}">'
            f'<label class="fit-more" for="{esc(ident)}">{esc(label)}</label>')


_FIT_RX = re.compile(r'<input type="checkbox" class="fit-cb" id="([^"]+)"><label class="fit-more" for="\1">[^<]*</label>'
                     r'(.*?</table>)', re.S)


def prune_fit_toggles(html):
    """SPRINT B, B4: a "Show all columns" control that reveals nothing is not drawn. It stays only when the table after it
    carries at least one xs-x column (the ones system.css hides at 375 px)."""
    return _FIT_RX.sub(lambda m: m.group(0) if 'xs-x' in m.group(2) else m.group(2), html)


# The wire's kind labels as a reader reads them (the data-kind attribute and the kind keys stay).
KIND_LABEL = {"Board": "Markets", "Edition": "Brief"}


def _wire_filter(rows):
    """Same control as the Sports desk's, for the same reason and with the same rule: a
    kind with nothing on the page today gets no button."""
    kinds = [(k, pl) for k, pl in (("Story", "Stories"), ("Board", "Markets"),
                                   ("Edition", "Briefs"))
             if any(r["kind"] == k for r in rows)]
    if len(kinds) < 2:
        return ""
    bs = "".join(
        f'<button type="button" class="lens-b" data-wire="{k.lower()}" '
        f'aria-pressed="false">{esc(pl)}</button>' for k, pl in kinds)
    return ('<div class="lens wr-f" role="group" hidden '
            'aria-label="Filter the wire by what happened">'
            '<span class="lens-k">Show</span>'
            '<button type="button" class="lens-b on" data-wire="all" '
            'aria-pressed="true">All</button>' + bs + '</div>')


WIRE_JS = """<script>(function(){
  var g = document.querySelector('.wr-f');
  if (!g) return;
  g.hidden = false;
  function apply(v){
    document.querySelectorAll('.wr-r').forEach(function(r){
      r.hidden = (v !== 'all' && r.getAttribute('data-kind') !== v);
    });
    document.querySelectorAll('.wr-l').forEach(function(l){
      var any = l.querySelector('.wr-r:not([hidden])');
      l.hidden = !any;
      var h = l.previousElementSibling;
      if (h && h.classList.contains('wr-d')) h.hidden = !any;
    });
    g.querySelectorAll('.lens-b').forEach(function(b){
      var on = b.getAttribute('data-wire') === v;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }
  g.addEventListener('click', function(e){
    var b = e.target.closest('.lens-b');
    if (!b) return;
    e.preventDefault();
    apply(b.getAttribute('data-wire'));
  });
})();</script>"""


def _wire_empty_page(items, dateline, now=None):
    """HOTFIX 9.6w (October 25, 2026): the Wire is a URL, and a URL is a promise. With no entry inside the window
    (the Edition and morning runs stopped, so nothing new aged in while the old entries aged out) the page used to
    be left out of the build, the canary's "no URL removed" case went red, and that red stopped the runs that would
    have refreshed the data. Now the page is built with the Wire's own frame, the window named, one plain line, and
    the newest entry the desk has, stamped by the site's stale rule. No entry is invented."""
    import datetime as _dt
    now = now or _build_now()
    newest = _wire_rows(items, now, hours=24 * 3650)[:1]
    if newest:
        t = newest[0]["t"]
        # The date is the newest entry's own time, not a refresh time, and the page carries no numbers: the line says
        # only what the date is. The `stale` class and data-asof leave the age to the site's asof script.
        stamp = (f'<p class="data-stamp stale"{_asof_attr_ts(t.strftime("%Y-%m-%dT%H:%M:%SZ"))}>'
                 f'<b>Newest entry on record:</b> {_et_clock(t)}, '
                 f'{t.astimezone(_ET).strftime("%b %d, %Y").replace(" 0", " ")}.</p>')
    else:
        stamp = ('<p class="data-stamp stale"><b>The Wire may be out of date.</b> '
                 'The desk has no entry on record to stamp it with.</p>')
    return shell(
        f"The Wire - {NAME}",
        "Everything this desk published and every Markets reading it took, newest first, "
        "with the time it happened.",
        "News",
        '<section class="page wrap wr-page">'
        '<div class="wr-head"><h1>The Wire</h1>'
        '</div>'
        '<p class="bd-src">Nothing is written for this page and nothing is computed '
        'for it. Every line is something that happened, stamped when it happened, '
        'linking to the thing itself.</p>'
        f'<p class="wr-none">No wire entries fall in the last {WIRE_HOURS} hours. '
        'This page fills again as the desk publishes and takes its readings.</p>'
        + stamp + '</section>',
        dateline, path="/wire.html")


def render_wire(items, dateline, now=None):
    rows = _wire_rows(items, now)
    if not rows:
        return _wire_empty_page(items, dateline, now)
    body, day = [], None
    for r in rows:
        et = r["t"].astimezone(_ET)
        # US order: "Sunday, September 20".
        d = et.strftime("%A, %B %-d")
        if d != day:
            if day is not None:
                body.append("</ol>")
            body.append(f'<h2 class="wr-d">{esc(d)}</h2><ol class="wr-l">')
            day = d
        body.append(
            f'<li class="wr-r" data-kind="{esc(r["kind"].lower())}">'
            f'<span class="wr-t">{esc(et.strftime("%-I:%M %p"))} ET</span>'
            f'<span class="wr-k wr-k-{esc(r["kind"].lower())}">{esc(KIND_LABEL.get(r["kind"], r["kind"]))}</span>'
            f'<a class="wr-x" href="{r["href"]}">{esc(r["text"])}</a></li>')
    body.append("</ol>")
    return shell(
        f"The Wire - {NAME}",
        "Everything this desk published and every Markets reading it took, newest first, "
        "with the time it happened.",
        "News",
        '<section class="page wrap wr-page">'
        '<div class="wr-head"><h1>The Wire</h1>'
        f'<span class="wr-c">{len(rows)} entries, last {WIRE_HOURS} hours</span></div>'
        '<p class="bd-src">Nothing is written for this page and nothing is computed '
        'for it. Every line is something that happened, stamped when it happened, '
        'linking to the thing itself.</p>'
        + _wire_filter(rows) + "".join(body) + '</section>' + WIRE_JS,
        dateline, path="/wire.html")


def _wire_rows(items, now=None, hours=None):
    """C-L2 / E-2: THE WIRE. Everything this desk did, newest first, stamped.

    The Sports desk's Wire answers "what has happened since I last looked" and the
    crypto reader asks it harder: this is a market that does not close, and the Edition
    runs once a day. Between editions the desk's work was invisible.

    A LOG, NOT A FEED. Every line is something that happened and links to the thing
    itself. Nothing is written for this page, and nothing is computed for it: the Board
    lines are the readings the desk already took and committed, quoted back with their
    own timestamps.
    """
    import datetime as _dt
    now = now or _build_now()
    cut = now - _dt.timedelta(hours=hours or WIRE_HOURS)
    rows = []

    for it in (items or []):
        if it.get("example") or it.get("superseded_by"):
            continue
        t = _parse_utc(it)
        if not t or t < cut:
            continue
        wrap = _is_wrap(it)
        rows.append({"t": t, "kind": "Edition" if wrap else "Story",
                     "text": it.get("title") or "",
                     "href": f'/articles/{esc(it.get("slug") or "")}.html',
                     "note": ""})

    # The Board's own readings, from the snapshots already on disk. One line per
    # snapshot naming what Bitcoin read at that stamp, because that is the number the
    # whole desk is organised around and the one a returning reader checks first.
    import glob as _glob
    import json as _json
    for fn in sorted(_glob.glob(os.path.join(SITE, "data", "snapshots",
                                             "pulse-*.json")))[-6:]:
        try:
            d = _json.load(open(fn, encoding="utf-8"))
        except Exception:
            continue
        # _parse_utc takes an ITEM, not a string, so the snapshot's stamp is handed
        # over in the shape it expects rather than a second parser being written that
        # could read a timestamp differently from the rest of the desk.
        t = _parse_utc({"published_utc": d.get("generated_utc") or ""})
        if not t or t < cut:
            continue
        btc = next((a for a in (d.get("assets") or [])
                    if (a.get("symbol") or "").upper() == "BTC"), None)
        if not btc or btc.get("price") is None:
            continue
        chg = btc.get("chg_24h_pct")
        # NOT fmt_usd: it rounds to "$81K", which is right for a market cap and wrong
        # for the one price this desk is organised around. C-14's rule is that a coin's
        # price reads the same everywhere on the site, and the Board tile shows cents.
        txt = f'Bitcoin ${btc["price"]:,.2f}'
        if chg is not None:
            txt += f', {"+" if chg >= 0 else ""}{chg:.1f}% in 24 hours'
        rows.append({"t": t, "kind": "Board", "text": txt,
                     "href": "/pulse.html", "note": ""})

    seen, out = set(), []
    for r in sorted(rows, key=lambda r: r["t"], reverse=True):
        key = (r["kind"], r["text"])
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
        if len(out) >= WIRE_MAX:
            break
    return out


def load_content():
    items = []
    if os.path.isdir(CONTENT):
        for fn in sorted(os.listdir(CONTENT)):
            if fn.startswith("_") or not fn.endswith(".json"):
                continue
            c = json.load(open(os.path.join(CONTENT, fn), encoding="utf-8"))
            c.setdefault("slug", slugify(c.get("title", "")))
            # S-15: house style applies to every text field of every item, whatever
            # path it arrived by. destyle ran only in the brief loader, so stories
            # already committed under CONTENT kept their dashes - the four the audit
            # found were all in this set. Normalising at load covers both.
            _destyle_item(c)
            # Derived, not stored, so the 103 stories published before the flag existed are
            # labelled too. Editions are excluded: a daily wrap cites the day's stories and
            # is not a single-outlet claim.
            if "developing" not in c:
                c["developing"] = ((not _is_wrap(c)) and len(c.get("sources") or []) < 2
                                   and not c.get("also_reported_by"))
            # a story resting on a primary source lists it first, back catalogue included
            if c.get("sources"):
                c["sources"] = standing.primary_first(c["sources"])
            items.append(c)
    # newest first by date then id
    # newest date first; within a date, the editor's rank (1 = lead); unranked (intro,
    # example) after the day's ranked stories
    items.sort(key=lambda c: (c.get("date", ""), -(c.get("rank") or 999), c.get("id", "")),
               reverse=True)
    return items


# ---- shared chrome -----------------------------------------------------------

try:
    from zoneinfo import ZoneInfo as _ZI
    _ET_ZONE = _ZI("America/New_York")
except Exception:                                  # pragma: no cover
    import datetime as _dtz
    _ET_ZONE = _dtz.timezone(_dtz.timedelta(hours=-4))


import glow as _glow                                # noqa: E402  (the one line style)
import datetime as _dtmod                           # noqa: E402
_dt_utc = _dtmod.timezone.utc


def masthead(active, dateline, brand="site"):
    """ONE MASTHEAD, EVERY PAGE (C-1).

    One masthead and one name on every page. `brand` is kept in the signature so the callers
    that pass "cronkite" keep working; it no longer selects anything."""
    nav = "".join(
        f'<a href="{esc(href)}"'
        + (' class="active" aria-current="page"' if key == active else "")
        + (f' title="{esc(NAV_TITLES[href])}"' if href in NAV_TITLES else "")
        + f'><span class="nv-task">{esc(task)}</span>'
        + (f' <span class="nv-brand">{esc(brand_label)}</span>' if brand_label else "")
        + '</a>'
        for key, task, brand_label, href in NAV)
    fam = f'<a class="mh-family" href="{FAMILY_HUB}">A GoCheckMy site</a>'
    brand_row = f"""<a class="mh-brand" href="/index.html">
    <span class="mh-word">GoCheckMy<em class="mh-accent">Crypto</em></span>
    <span class="mh-slogan">Crypto, checked.</span>
  </a>"""
    # C-16: the motion control moved to the right end of the ticker (see market_strip).
    # It is a control for the page's motion, not a piece of the site's identity, and a
    # masthead is identity. WCAG 2.2.2 is unaffected: it is still on every page that
    # carries the ticker, which is every page that carries motion.
    motion_toggle = ""
    # THE MASTHEAD BAND (Program 7, Sprint 7.1). The date is the BUILD CLOCK'S, in Eastern
    # time ("MON · OCT 12, 2026"), never the Edition's: on 12 October the masthead said
    # October 11 (the newest story's date) while the numbers under it were October 12's.
    # The stamp beside it is the build's time and says so ("UPDATED"); it turns to a lit
    # "LIVE" only when the home page's live read has answered with a price (home.HOME_JS),
    # so a page that is not live never wears the word.
    et = _build_now().astimezone(_ET_ZONE)
    day = f"{et.strftime('%a').upper()} \u00b7 {et.strftime('%b').upper()} {et.day}, {et.year}"
    clock = et.strftime("%-I:%M %p ET")
    return f"""<header class="masthead mh-band"><div class="wrap">
  <div class="mh-top">
    <span class="mh-meta"><span class="mh-dateline" data-build-date="{et.date().isoformat()}">{esc(day)}</span><span class="mh-live" data-mh-live data-asof="{et.astimezone(_dt_utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"><i aria-hidden="true"></i><span class="mh-lw">UPDATED</span> <span class="mh-lt">{esc(clock)}</span></span>{motion_toggle}</span>
    {fam}
  </div>
  {brand_row}
</div></header>
<nav class="mh-nav" aria-label="Primary"><div class="wrap">{nav}</div></nav>"""


def _ticker_built(pulse):
    """What the ticker says BEFORE any live price arrives: the vintage of the numbers the
    build actually shipped. Marked stale when that vintage has outrun the refresh promise,
    so a blocked live fetch can never leave old numbers wearing a live label."""
    import datetime as _dt
    # C-DONE point 1: the ticker prints prices, so its vintage is the prices' own read (the movers section), and a
    # section carried from an earlier run elsewhere on the Board does not age it
    ts = ((((pulse or {}).get("sections_utc") or {}).get("movers") or "").strip()
          or ((pulse or {}).get("generated_utc") or "").strip())
    if not ts:
        return '<span class="stale">vintage unknown</span>'
    try:
        gen = _dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
    except ValueError:
        return "as of build"
    # Zone AND date (5 October 2026): "as of 7:26 PM ET on Oct 3", never a bare clock.
    # SPRINT 9.1: the age is printed in hours once the reading is past three, at the build
    # AND again in the browser at the moment of reading (asof.js, from data-asof).
    import snapshot as _snapshot
    label = f"as of {_snap_stamp_et(ts)}"
    age = _snapshot.age_phrase(ts, _build_now())
    return f'<span class="stale">{label}<span class="asof-age">, {age}</span></span>' if age else label


def _asof_of(pulse):
    """The data-asof attribute for a surface that stands on the pulse's stamp."""
    import snapshot as _snapshot
    return _snapshot.asof_attr(((pulse or {}).get("generated_utc") or "").strip())


def _snap_asof(pulse):
    """The build's stamp in one line, zone and date: "As of 7:12 PM ET on Oct 4"."""
    st = _snap_stamp_et((pulse or {}).get("generated_utc") or "")
    return f"As of {st}." if st else ""


def _snap_stamp_et(ts):
    import snapshot as _snapshot
    return _snapshot.stamp_et(ts)


def market_strip(pulse=None):
    """A live markets ticker, pre-filled server-side from the build's own pulse snapshot so the
    first paint is NEVER dashes; the reader's browser then overwrites with live CoinGecko data.
    Clearly labelled and separate from the verified news: a price is live factual data, not a
    story that went through the human gate. A failed client fetch quietly leaves the built
    values standing."""
    assets = {a.get("symbol"): a for a in ((pulse or {}).get("assets") or [])}

    def tick(cid, sym):
        a = assets.get(sym) or {}
        px = _price_fmt(a.get("price")) if a.get("price") else "--"
        chg = a.get("chg_24h_pct")
        chg_html = (f'<span class="chg {"up" if chg >= 0 else "down"}">{chg:+.1f}%</span>'
                    if chg is not None else '<span class="chg"></span>')
        # CR-2: every coin in the strip is a link to its coin page. The hundred coin
        # pages existed and a reader with no pins could not reach one from the front
        # page; the ticker is where they already look for a coin.
        return (f'<a class="tick" href="/coins/{esc(sym.lower())}" '
                f'data-id="{cid}" data-sym="{esc(sym)}">'
                f'<span class="sym">{esc(sym)}</span>'
                f'<span class="px">{esc(px)}</span>{chg_html}</a>')

    ticks = (tick("bitcoin", "BTC") + tick("ethereum", "ETH") +
             tick("solana", "SOL") + tick("ripple", "XRP"))
    mkt = (pulse or {}).get("market") or {}
    cap = mkt.get("total_mcap_usd")
    cap_px = fmt_tick(cap) if cap else "--"
    cap_chg = mkt.get("mcap_change_24h_pct")
    cap_chg_html = (f'<span class="chg {"up" if cap_chg >= 0 else "down"}">{cap_chg:+.1f}%</span>'
                    if cap_chg is not None else
                    ('<span class="chg unchecked" title="The reported 24-hour change disagreed '
                     'with Bitcoin, Ether and the Top 100, so the desk does not print it">'
                     'unchecked</span>' if mkt.get("mcap_change_state") == "unchecked"
                     else '<span class="chg"></span>'))
    # THE LIVE LAYER (5 October 2026). The ticker is the ONLY surface that moves after
    # the page loads, so it carries only what it refreshes: coin prices and the total cap
    # from CoinGecko, and BTC dominance from the same /global answer. Fear & Greed is
    # gone (it changes once a day and showed 65 beside the Board's 67 on 4 October), and
    # so is BTC funding, which the browser never refreshed and would sit build-old under
    # the word "live". Both are on the Board, under the snapshot's stamp.
    extras = ""
    if mkt.get("btc_dominance_pct"):
        extras += (f'<span class="tick" id="btcdom"><span class="sym">BTC dom</span>'
                   f'<span class="px">{mkt["btc_dominance_pct"]:.1f}%</span>'
                   f'<span class="chg"></span></span>')
    # D-5: THE LABEL COMES OFF THE RUN ON A PHONE. At 375 it held 109px of a 375px
    # strip, so two coins were visible at rest and everything from Solana rightward
    # could only be reached by swiping a strip that gives no sign it scrolls. It is the
    # same row on a desktop and its own line on a phone, which is a stylesheet decision,
    # so it sits outside the scrolling run and the run holds nothing but market facts.
    return f"""<section class="markets" id="markets"><div class="wrap mk-outer">
  <span class="lab">Markets &middot; <span class="mkt-asof" id="mktAsOf"{_asof_of(pulse)}>{_ticker_built(pulse)}</span></span>
  <div class="mk-run" tabindex="0" role="region" aria-label="Live crypto markets ticker (scrollable)">
  {ticks}
  <span class="tick" id="mcap"><span class="sym">Total cap</span><span class="px">{esc(cap_px)}</span>{cap_chg_html}</span>
  {extras}
  {motion_button()}
  {pin_control(pulse)}
</div></div>""" + """
<script>
(function(){
  /* D-5: the fade appears only while the run actually overflows, so a desktop strip
     with room to spare is not faded for nothing and a phone strip that is cut says so.
     Re-checked on resize and after the prices land, because a longer price is a wider
     tick and the answer changes with the numbers. */
  function markMore(){
    /* K-9: THE NAV IS THE SAME PROBLEM AS THE STRIP. At 375 it scrolls, but only three
       of eight links are visible at rest and nothing said the other five existed: the
       row simply stopped after "Chart Master". News, which K-1 had just made the answer
       to "where is the news", was one of the five a phone reader could not see.
       One function marks both, because they are one behaviour. */
    ['.markets .mk-run', '.mh-nav .wrap'].forEach(function(sel){
      var r = document.querySelector(sel);
      if (!r) return;
      if (r.scrollWidth > r.clientWidth + 1) r.setAttribute('data-more', '');
      else r.removeAttribute('data-more');
    });
  }
  markMore();
  window.addEventListener('resize', markMore);
  var CG="https://api.coingecko.com/api/v3";
  /* C-14: the strip's stamp reads like every other stamp on the site, in Eastern,
     rather than the browser's "09:34". */
  function etClock(){
    try {
      return new Date().toLocaleTimeString("en-US",
        {timeZone:"America/New_York", hour:"numeric", minute:"2-digit"}) + " ET";
    } catch(e){ return ""; }
  }
  function coinPx(n){
    return "$" + Number(n).toLocaleString("en-US",
      {minimumFractionDigits: n >= 1 ? 2 : 6, maximumFractionDigits: n >= 1 ? 2 : 6});
  }
  function money(n){ if(n>=1e12)return "$"+(n/1e12).toFixed(2)+"T"; if(n>=1e9)return "$"+(n/1e9).toFixed(1)+"B";
    if(n>=1000)return "$"+Math.round(n).toLocaleString(); return "$"+n.toFixed(2); }
  function chg(el,p){ if(p==null){return;} var s=(p>=0?"+":"")+p.toFixed(1)+"%";
    el.textContent=s; el.className="chg "+(p>=0?"up":"down"); }
  /* "live" is EARNED (5 October 2026): only an OK answer that actually carried a price
     re-labels the strip. A 429 arrives as JSON too, and without this the strip said
     "live" over the build's numbers. No price landed, no "live": the build stamp stands. */
  var liveP=false, liveG=false;
  function labelStrip(){
    var as=document.getElementById("mktAsOf"); if(!as)return;
    if(liveP&&liveG){ as.textContent = "live \u00b7 " + etClock(); as.classList.remove("stale","is-stale"); as.removeAttribute("data-asof"); }
    else if(liveP){ as.setAttribute("data-live-part","prices"); }
  }
  var pricesP=fetch(CG+"/simple/price?ids=bitcoin,ethereum,solana,ripple&vs_currencies=usd&include_24hr_change=true")
    .then(function(r){if(!r.ok)throw new Error(r.status);return r.json();});
  pricesP.then(function(d){
      var landed=0;
      document.querySelectorAll(".markets .tick[data-id]").forEach(function(t){
        var k=t.getAttribute("data-id"), v=d[k]; if(!v||typeof v.usd!=="number")return;
        landed++;
        var px=t.querySelector(".px");
        /* D-1: a coin's price is rendered the same everywhere. money() rounds above a
           thousand, which is right for a market cap and wrong beside a tile showing
           the cents: "$80,848" under "$80,848.00" is one price looking like two. */
        var shown=coinPx(v.usd);
        if(px.textContent!==shown){
          px.textContent=shown;
          px.classList.remove("flash","flash-dn");void px.offsetWidth;
          px.classList.add((v.usd_24h_change||0)<0?"flash-dn":"flash");
          if(px.animate&&!matchMedia("(prefers-reduced-motion: reduce)").matches)
            px.animate([{transform:"translateY(-5px)",opacity:.2},{transform:"translateY(0)",opacity:1}],{duration:160,easing:"ease-out"});
        }
        chg(t.querySelector(".chg"), v.usd_24h_change);
      });
      /* RETIRED 5 October 2026 by the data contract: the Board no longer follows the
         ticker. It keeps the build's snapshot and its stamp; the ticker alone is live.
         What D-1 said, kept for the record: THE BOARD FOLLOWS THE SAME SOURCE. The tile was the build's number
         and the strip was live, so at 9:04 the page showed $77,985.78 on the tile and
         $78,176 two inches below it, on one coin, with nothing reconciling them. The
         tile now takes its price and its 24-hour change from this same answer, so the
         tile, the strip and the coin pages agree to the tenth at every stamp, and the
         delta has ONE basis per page: 24 hours.

         Upgraded only once real prices have arrived, which is the same promise the
         strip's label already made: a blocked or failed fetch leaves the build's
         number and the build's stamp standing rather than dressing old data as live. */
      markMore();
      if(!landed)return;
      /* SPRINT 9.1: "live" is claimed for the whole strip or not at all. The strip holds the
         coins' prices (this answer) and the total cap and dominance (/global). Until /global
         has answered too, the label says which part is live and the stamp keeps the rest. */
      liveP=true; labelStrip();
    }).catch(function(){});
  /* SPRINT 9.1: the whole-market change is checked here as the build checks it. /global's figure
     is printed only when live Bitcoin and Ether do not both contradict it; otherwise the build's
     checked figure (or its "unchecked") stands. The level and dominance still update. */
  function okChg(g,p){ var a=p&&p.bitcoin&&p.bitcoin.usd_24h_change, b=p&&p.ethereum&&p.ethereum.usd_24h_change;
    if(typeof g!=="number"||typeof a!=="number"||typeof b!=="number")return false;
    var sd=function(v){return Math.abs(v)<0.5?0:(v>0?1:-1);};
    return !(sd(a)&&sd(a)===sd(b)&&sd(g)===-sd(a)); }
  Promise.all([fetch(CG+"/global").then(function(r){if(!r.ok)throw new Error(r.status);return r.json();}),
               pricesP.catch(function(){return null;})]).then(function(both){
      var d=both[0], g=d.data||{}, m=document.getElementById("mcap"); if(!m)return;
      if(g.total_market_cap&&g.total_market_cap.usd) m.querySelector(".px").textContent=money(g.total_market_cap.usd);
      if(okChg(g.market_cap_change_percentage_24h_usd, both[1])) chg(m.querySelector(".chg"), g.market_cap_change_percentage_24h_usd);
      var dm=document.querySelector("#btcdom .px"), pc=(g.market_cap_percentage||{}).btc;
      if(dm&&pc!=null) dm.textContent=pc.toFixed(1)+"%";
      if(g.total_market_cap&&g.total_market_cap.usd&&okChg(g.market_cap_change_percentage_24h_usd, both[1])){ liveG=true; labelStrip(); }
    }).catch(function(){});
})();
</script>
</section>"""


def newsletter():
    """NO EMAIL CAPTURE (family law, reaffirmed by directive v2 2026-09-12).

    The desk collected addresses through Netlify Forms for a newsletter that was
    never launched, which means it held personal data it had no use for and no
    schedule to justify. The markup is gone rather than hidden: a form that is
    display:none still posts if a crawler or a script reaches it.

    Returns empty so every historical call site is a no-op. If a newsletter is
    ever deliberately approved, rebuild this from the approval, not from here.
    """
    return ""


def trust_block():
    return f"""<section class="trust"><div class="wrap">
  <div class="sec-head"><h2>The desk's promise</h2><span class="bar"></span></div>
  <p class="trust-line">We aggregate stories from a wide range of primary and major sources,
  audit every one for credibility, and surface only what genuinely matters, with the shill
  and the hype stripped out. Sources are linked on every story, and nothing here is ever
  financial advice.</p>
</div></section>"""


def footer(brand="site"):
    """One identity on every page: the site closes as GoCheckMyCrypto. `brand` is kept in the
    signature for the callers that still pass it; it no longer selects anything."""
    links = "".join(f'<a href="{esc(h)}">{esc(l)}</a>' for l, h in
                    # About, Archive and Learn (the Explainers page) live in the masthead
                    # nav; repeating them here gave every page two links to each and
                    # helped invert the link graph. The footer keeps what the nav does
                    # not carry (same trim the sibling desks shipped 2026-08-25).
                    #
                    # C-17 adds The Record. C-4 assumed "Archive stays in the footer
                    # where it already is" - it did not: after Archive left the nav the
                    # homepage linked it zero times. Both are here now. That is two more
                    # site-wide links than the 2026-08-25 trim wanted, and the trade is
                    # deliberate: a page the reader cannot click from the front door is
                    # closer to not existing than the link graph is to inverted.
                    [(task_name("news"), NAMES["news"][2]),
                     (task_name("charts"), NAMES["charts"][2]),
                     (task_name("record"), NAMES["record"][2]),
                     (task_name("learn"), NAMES["learn"][2]),
                     ("About", "/about.html"),
                     ("Archive", "/archive.html"),
                     ("How we check", "/method.html"),
                     ("Corrections", "/corrections.html"),
                     ("How we make money", "/how-we-make-money.html"),
                     ("Accessibility", "/accessibility.html"),
                     ("Privacy", "/privacy.html"), ("Terms", "/terms.html"),
                     ("Contact", "mailto:desk@gocheckmycrypto.com"),
                     ("RSS", "/feed.xml")])
    who = f"{esc(FAMILY)}"
    note = ("GoCheckMyCrypto is an independent crypto site, built with one intention: get "
            "the stories right and keep the data honest. Whale Watch and Markets show "
            "market data, not news. Sources are linked on every story.")
    return f"""<footer class="site"><div class="wrap">
  <div class="frow">
    <div class="fbrand">{who}</div>
    <div class="flinks">{links}</div>
  </div>
  <p class="fnote"><b>{esc(NFA)}</b> {note}
    <br>&copy; {YEAR} Go Check My Brands LLC.</p>
</div></footer>"""


_ASSET_VER = {}


def _fingerprint_assets(html):
    """Version every /assets/ URL with a content hash (site.css?v=ab12cd34ef). netlify.toml
    caches assets in the browser for 7 days; without this, a changed stylesheet leaves
    returning visitors on week-old CSS. The HTML itself always revalidates, so a new hash
    reaches every browser on the next page load."""
    import hashlib

    def ver(path):
        if path not in _ASSET_VER:
            f = os.path.join(HERE, "site", path.lstrip("/"))
            try:
                _ASSET_VER[path] = hashlib.md5(open(f, "rb").read()).hexdigest()[:10]
            except OSError:
                _ASSET_VER[path] = "0"
        return _ASSET_VER[path]

    # V-7: FONTS ARE EXEMPT, and they have to be. A woff2 is requested twice over: once
    # by the preload in the HTML, which this function versions, and once by the
    # @font-face url() inside site.css, which it does not. Two different URLs for the
    # same bytes is two downloads, measured on the phone build: seven font requests for
    # five files. The preload then preloads something the page never asks for, which is
    # the opposite of what a preload is for.
    #
    # Cache-busting for fonts rides on the filename instead. They are subset artifacts
    # that change only when the subsetting changes, and a changed subset ships under a
    # new name.
    # R-4: the hero posters join the fonts in the exemption, and for the same reason.
    # The preload in the HTML was versioned and the background url() in site.css was
    # not, so the phone requested hero-poster-phone.webp twice: once with the hash and
    # once without. Two URLs for the same bytes is two downloads.
    return re.sub(r'((?:src|href)=")(/assets/(?!fonts/)(?!hero/)[^"?#]+)(")',
                  lambda m: f'{m.group(1)}{m.group(2)}?v={ver(m.group(2))}{m.group(3)}', html)


# The motion layer's shared guard: reduced-motion strips every video to its poster and
# freezes the micro-details; otherwise videos play only while on screen and story cards
# fade up once. Inline (one request), transform/opacity only, no layout shift.
ATMOS_MOTION_JS = """<script>(function(){
  /* A-16: five moves and no more.
     (1) the live dot pulses, only while a game is live - CSS.
     (2) the lead number counts up once on first paint.
     (3) sparklines draw on, staggered in reading order, once.
     (4) the band's slow zoom - CSS, desktop only, already shipped.
     (5) card lift on hover - CSS, pointer devices only.
     prefers-reduced-motion:reduce stops all five and the loop. */
  try{
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    /* (2) COUNT-UP: REMOVED (C-13). It animated from zero to the value over 600ms,
       so for 600ms the page showed a price that was not the price: screenshots on two
       consecutive days caught the Bitcoin tile at $11,953.88 and $13,908.07 on its way
       to eighty thousand. A number that is not the number, even for a frame, is a
       fabricated number on the front page, and no amount of polish buys that. The
       figure is set at once; the tile's wash settles instead, which is move (1). */

    /* (3) DRAW-ON. The stroke is measured, dashed to its own length and the offset
       animated to zero. The element keeps its size throughout, so again no shift. */
    var lines = document.querySelectorAll('.tile-series polyline, .cb-leadchart polyline');
    [].forEach.call(lines, function(ln, i){
      var len;
      try { len = ln.getTotalLength(); } catch(e) { return; }
      if (!len) return;
      ln.style.strokeDasharray = len + ' ' + len;
      ln.style.strokeDashoffset = len;
      setTimeout(function(){
        ln.style.transition = 'stroke-dashoffset 900ms ease-out';
        ln.style.strokeDashoffset = '0';
      }, 60 * i);
    });
  }catch(e){}
})();</script>
"""


MOTION_JS = (
    '<script>(function(){var rm=matchMedia("(prefers-reduced-motion: reduce)").matches;'
    'var vids=[].slice.call(document.querySelectorAll(".motion-video"));'
    'var toggles=[].slice.call(document.querySelectorAll("[data-motion]"));'
    # Reduced-motion users: strip every video (zero bytes, zero decode); the toggle is
    # hidden by CSS, and the animation-kill media block freezes the decorative layer.
    'if(rm){vids.forEach(function(v){v.parentNode.removeChild(v)});return;}'
    'document.documentElement.classList.add("mjs");'
    # Manual pause state (WCAG 2.2.2), remembered across pages. Paused => freeze the CSS
    # motion layer (html.motion-off) and hold every video; the scroll observer will not
    # resume a video while paused.
    'var root=document.documentElement,KEY="cc_motion",paused=false;'
    'try{paused=localStorage.getItem(KEY)==="off"}catch(e){}'
    'function inView(v){var r=v.getBoundingClientRect();'
    'return r.bottom>0&&r.top<(window.innerHeight||0)&&r.right>0&&r.left<(window.innerWidth||0)}'
    'function sync(){toggles.forEach(function(b){b.setAttribute("aria-pressed",paused?"true":"false");'
    'b.setAttribute("aria-label",paused?"Play motion":"Pause motion")})}'
    'function apply(){if(paused){root.classList.add("motion-off");'
    'vids.forEach(function(v){if(!v.paused)v.pause()})}'
    'else{root.classList.remove("motion-off");'
    'vids.forEach(function(v){if(inView(v)&&v.paused)v.play().catch(function(){})})}sync()}'
    'toggles.forEach(function(b){b.addEventListener("click",function(){paused=!paused;'
    'try{localStorage.setItem(KEY,paused?"off":"on")}catch(e){}apply()})});'
    'if("IntersectionObserver" in window){'
    'var vo=new IntersectionObserver(function(es){es.forEach(function(e){var v=e.target;'
    'if(!paused&&e.isIntersecting&&e.intersectionRatio>=.12){if(v.paused)v.play().catch(function(){})}'
    'else if(!v.paused)v.pause()})},{threshold:.12});'
    'vids.forEach(function(v){if(!v.classList.contains("motion-lazy"))vo.observe(v)});'
    'var lz=vids.filter(function(v){return v.classList.contains("motion-lazy")});'
    'if(lz.length){var arm=function(){lz.forEach(function(v){vo.observe(v)});'
    'removeEventListener("scroll",arm)};addEventListener("scroll",arm,{passive:true});'
    # A lazy video already on screen at load (short page, restored scroll position) would
    # otherwise wait for a scroll that may never come: arm its observer right away.
    'if(lz.some(inView))arm()}'
    'var ro=new IntersectionObserver(function(es){es.forEach(function(e){'
    'if(e.isIntersecting){e.target.classList.add("in");ro.unobserve(e.target)}})},'
    '{rootMargin:"0px 0px -5% 0px"});'
    '[].slice.call(document.querySelectorAll(".reveal")).forEach(function(el){ro.observe(el)})}'
    'else{[].slice.call(document.querySelectorAll(".reveal")).forEach(function(el){el.classList.add("in")})}'
    'apply();'
    # Hidden-tab loads (cmd-click, session restore): Chrome rejects play() for background
    # media to save power and never retries on its own, so re-apply when the tab becomes
    # visible again, and on pageshow for bfcache restores.
    'document.addEventListener("visibilitychange",function(){if(!document.hidden)apply()});'
    'window.addEventListener("pageshow",function(){apply()});'
    '})()</script>')


def _em_dash_belt(html):
    """Replace em dashes in desk copy, never inside a quotation.

    Splits on the quotation marks the desk actually emits, and rewrites only the odd
    segments (outside quotes). A no-op today: crypto built output carries zero em
    dashes, which is the point. This is a belt, and a belt that alters a quotation
    would be worse than the drift it guards against.
    """
    if "\u2014" not in html and "&mdash;" not in html:
        return html
    import re as _re
    parts = _re.split(r'(&ldquo;.*?&rdquo;|\u201c.*?\u201d|&quot;.*?&quot;)', html,
                      flags=_re.S)
    for i in range(0, len(parts), 2):          # even indexes are outside quotations
        if "\u2014" in parts[i] or "&mdash;" in parts[i]:
            parts[i] = destyle(parts[i])
    return "".join(parts)


def _asof_inline():
    """The stale-state script (site/assets/asof.js) as an inline script, comments stripped (Sprint 9.5, CLS zero). As a
    deferred file it ran after the first frame on a first visit, so a stale page painted its stamps and then grew
    them (" . 14 hours ago") and moved everything under them. Inline, at the foot of the body, it runs in the
    same task that finishes parsing, before the first frame. The file stays published, and is the source."""
    try:
        js = open(os.path.join(ASSETS, "asof.js"), encoding="utf-8").read()
    except OSError:
        return ""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return "\n".join(ln.strip() for ln in js.splitlines() if ln.strip())


ASOF_JS = _asof_inline()


def shell(title, desc, active, body, dateline, body_class="", path="/", noindex=False,
          live_js=False, brand="site", og_type="website", schema_extra="", og_image=None,
          canonical_path=None, system_css=True, third_party=True, og_image_size=None, og_image_alt=None,
          twitter_card="summary_large_image"):
    # R-4: the preconnects to Google are gone with the fonts they were for. A
    # preconnect to a host the page never contacts costs a DNS lookup and a TLS
    # handshake for nothing, on the critical path, which is the opposite of the point.
    fonts = (
             # V-7: THE FONTS ARE OURS NOW. Five woff2 files in site/assets/fonts,
             # 59.9 KB together, served from this origin. Google Fonts cost two DNS
             # lookups, two TLS handshakes and a stylesheet round trip BEFORE the first
             # font byte moved, all of it on the LCP path, and it was the slowest thing
             # on the page that we controlled.
             #
             # Preload the two faces that block first paint: the serif the masthead and
             # every headline use, and the sans the body uses. The mono and the italic
             # are wanted below the fold and load on their own.
             '<link rel="preload" as="font" type="font/woff2" crossorigin '
             'href="/assets/fonts/newsreader-roman.woff2">'
             '<link rel="preload" as="font" type="font/woff2" crossorigin '
             'href="/assets/fonts/plexsans.woff2">'
             # SPRINT 9.5 (CLS zero): the three small faces the masthead and the stamps use are preloaded too (12 KB),
             # so their swap-in cannot reflow a line after the first frame: the wordmark's italic "Crypto" and
             # the mono 400 and 700 of every stamp, figure and tile line.
             '<link rel="preload" as="font" type="font/woff2" crossorigin '
             'href="/assets/fonts/newsreader-italic-700.woff2">'
             '<link rel="preload" as="font" type="font/woff2" crossorigin '
             'href="/assets/fonts/plexmono-400.woff2">'
             '<link rel="preload" as="font" type="font/woff2" crossorigin '
             'href="/assets/fonts/plexmono-700.woff2">')
    # ONE URL PER PAGE (2026-08-17, ported from news/sports). Netlify's Pretty URLs serve
    # every page at both /articles/foo and /articles/foo.html and rewrite internal links to
    # the extensionless form. A .html canonical meant Google crawled the linked URL, read a
    # canonical pointing elsewhere, and filed every story as "Alternate page with proper
    # canonical tag"; the same mismatch made og:url disagree with the URL people share, so
    # scrapers cached previews under a URL nobody sends. If Pretty URLs is ever disabled
    # this must revert with it, or every canonical points at a 404.
    # CANONICAL MAY POINT ELSEWHERE (owner SEO audit 2026-08-25): a composite page whose
    # unique content already lives on its own URL should name that URL as canonical
    # rather than compete with it. Everything else keeps the self-referential canonical.
    _cp = canonical_path or path
    url = ORIGIN + (_cp[:-5] if _cp.endswith(".html") else _cp)
    # one identity per page: site-brand pages carry the umbrella in the title tail and
    # social tags
    site_name = NAME if brand == "cronkite" else FAMILY
    if brand != "cronkite" and title.endswith(f"- {NAME}"):
        title = title[: -len(NAME)] + FAMILY
    # C-21: the Board band's backdrop poster is the LCP element by design (hero
    # addendum item 2), so the front page preloads it at high priority. The loop is
    # injected after the load event by script and is never preloaded. 1280 wide, the
    # widest source in the repo (owner call, 2026-09-15).
    # V-7: THE PHONE NEVER FETCHES THE FULL POSTER. The poster is a CSS background,
    # not an <img>, so <picture> and imagesrcset do not apply: with imagesizes the
    # browser still resolves a 390 CSS-pixel viewport at 2x to 780 and takes the large
    # file. A media-gated preload is the tool that actually works here, and it pairs
    # with the matching media query on the background in site.css, so exactly one of
    # the two is ever requested.
    # PROGRAM 5 SPRINT 2: the home page's LCP is the tape's Bitcoin figure, text in the
    # self-hosted mono, so the poster is no longer preloaded at high priority there.
    lcp = ""
    robots = '<meta name="robots" content="noindex">\n' if noindex else f'<link rel="canonical" href="{esc(url)}">\n'
    robots = lcp + robots
    beacon = ""
    # EVERY PAGE, THE HOME PAGE INCLUDED (Jack, 12 October 2026, 3:29 PM ET). Program 5
    # kept the home page free of this one script; the ruling reverses that. It is
    # cookie-free, the page-weight rule names it (verify_pipeline.BEACON_BYTES), and the
    # canary fails any built page that does not carry exactly one. `third_party` is kept
    # as a parameter so old callers still bind, and it no longer switches anything off.
    if CF_ANALYTICS_TOKEN:
        beacon = ('\n<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
                  f'data-cf-beacon=\'{{"token": "{CF_ANALYTICS_TOKEN}"}}\'></script>')
    # THE LIVE LAYER (5 October 2026): pulse-live.js is retired. It moved Board prices,
    # the movers, the Top 100 and fees in the browser and stamped them "updated 14:08",
    # with no zone, under a page stamp from the build. The ticker is the only live
    # surface; `live_js` is accepted and ignored so no caller can bring it back.
    livejs = ""
    # accessibility: id the page's first <main> landmark as the skip-link target, and emit
    # the skip-link ONLY when such a target exists (list pages built from bare <section>s
    # get no dangling link). tabindex=-1 lets the non-interactive <main> receive focus so
    # the skip link actually moves keyboard focus (WCAG 2.4.1). The .skip-link CSS is in
    # site.css.
    skip = ""
    if re.search(r'<main(\s|>)', body):
        body = re.sub(r'<main(\s|>)', r'<main id="main" tabindex="-1"\1', body, count=1)
        skip = '<a class="skip-link" href="#main">Skip to main content</a>\n'
    # THE VISUAL SYSTEM (Program 5, section 7): the tokens and the one tile, on the pages
    # that carry tiles or the Learn anchors.
    _system_css = ('\n<link rel="stylesheet" href="/assets/system.css">' if system_css else "")
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<meta name="build-commit" content="{BUILD_COMMIT}">
{_live_meta()}<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{robots}<link rel="alternate" type="application/rss+xml" title="{esc(NAME)} feed" href="/feed.xml">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="{esc(og_type)}">{schema_extra}
<meta property="og:url" content="{esc(url)}">
<meta property="og:site_name" content="{esc(site_name)}">
<meta property="og:image" content="{og_image or OG_IMAGE}">
<meta property="og:image:width" content="{(og_image_size or (1200, 630))[0]}">
<meta property="og:image:height" content="{(og_image_size or (1200, 630))[1]}">
<meta property="og:image:type" content="image/png">
<meta property="og:image:alt" content="{esc(og_image_alt or NAME + " share card")}">
<meta name="twitter:card" content="{esc(twitter_card)}">
<meta name="twitter:image" content="{og_image or OG_IMAGE}">
<meta name="twitter:image:alt" content="{esc(og_image_alt or NAME + " share card")}">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta property="og:locale" content="en_US">
<link rel="icon" type="image/svg+xml" href="/assets/favicon.svg">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
<meta name="theme-color" content="{THEME_COLOR}">
{fonts}
<link rel="stylesheet" href="/assets/site.css">{_system_css}
</head>
<body class="{esc(body_class)}">
{skip}{_glow.DEFS}{masthead(nav_group(path), dateline, brand)}
<script>{ASOF_JS}</script>
{body}
<script>gcmAsof()</script>
{footer(brand)}{beacon}{livejs}
<script>gcmAsof()</script>
{tab_bar(path)}
{MOTION_JS}{ATMOS_MOTION_JS}{SW_REGISTER}{WATCHLIST_JS if 'data-watchlist' in body else ''}{COINS_MINI_JS if 'class="cb-mini"' in body else ''}
</body>
</html>"""
    # C-D: an em-dash belt at render, for desk-generated copy. destyle already runs at
    # ingest, so article bodies arrive clean; this catches a dash written into a
    # TEMPLATE, which nothing else would see until a reader did. It is deliberately
    # quotation-aware, reusing destyle's own rule: the 2026-08-25 owner ruling is that
    # a source's own words are never repunctuated, and the sports desk ships six em
    # dashes today that are correct for exactly that reason.
    page = _em_dash_belt(page)
    return _fingerprint_assets(prune_fit_toggles(page))   # B4: no "Show all columns" that reveals nothing


# ---- article ----------------------------------------------------------------

# When a story cites the desk's own boards ("the desk's Whale Watch board showed..."),
# the mention becomes a link to that board. Escape-then-link, longest names first.
BOARD_LINKS = [("Whale Watch", "/flows.html"), ("The Board", "/pulse.html"),
               ("Leverage board", "/pulse/leverage.html"),
               ("ETF flows board", "/pulse/etf.html"), ("ETF Flows board", "/pulse/etf.html")]


def _link_boards(escaped_text):
    for name, href in BOARD_LINKS:
        escaped_text = escaped_text.replace(esc(name), f'<a href="{href}">{esc(name)}</a>', 1)
    return escaped_text


def render_body(body):
    out = []
    for b in body or []:
        if isinstance(b, dict) and "h2" in b:
            out.append(f"<h2>{esc(b['h2'])}</h2>")
        else:
            out.append(f"<p>{_link_boards(esc(b))}</p>")
    return "\n".join(out)


def verdict_badge(verdict, item=None):
    """Three badges, and only three (Jack, 4 October 2026), decided by standing.py, the
    same rule the Edition uses to pick the day's story:

      "Verified"                  VERIFIED, two or more independent sources
      "Verified, primary source"  VERIFIED, one source and it is primary
      "Unconfirmed, one report"   one secondary outlet, whatever the verdict

    The badge it replaces, "Verified, one source so far", said Verified about a story
    resting on one outlet while Standards said such a claim is labeled unconfirmed. A
    story that is not VERIFIED and not single carries no badge: there is no fourth."""
    if item is not None and _is_wrap(item):
        return ""  # an Edition cites the day's stories; it is not a single-outlet claim
    st = standing.item_standing(item or {})
    if st == "single":
        return ('<span class="badge review single" title="Only one outlet has reported '
                'this so far.">Unconfirmed, one report</span>')
    if verdict != "VERIFIED":
        return ""
    if st == "primary":
        return '<span class="badge verified">Verified, primary source</span>'
    return '<span class="badge verified">Verified</span>'


def sig_block():
    """The desk's closing mark. It states what was DONE to the story, not how the desk is
    built: ranked, source-checked, independently reviewed. Owner's call, 2026-07-30, to drop
    the "automated newsroom" caption and the "passed our automated editorial review" framing.

    The claim stays literally true, which is the only thing that matters here. The method
    link is kept on "independent review pass" so a reader can still see what the phrase
    means, and the stamp's visible and accessible text match the caption rather than saying
    something the caption no longer says.

    Stamp reads SOURCES VERIFIED / ON THE RECORD (owner's pick, 2026-07-30). Both halves
    describe what was done to the story and neither describes how the desk is built, which
    is the whole point: nothing here should help anyone reproduce the process."""
    return """<p class="attest">Ranked, source-checked, and verified by the desk's
  <a href="/method.html">independent review pass</a>.</p>"""


def share_row(url, title):
    """Share buttons for growing the audience: LinkedIn and X get the story with one click,
    copy-link covers everything else. Plain links, no tracking scripts."""
    u, t = quote(url, safe=""), quote(title, safe="")
    return f"""<div class="sharerow">
  <span class="share-lab">Share this story</span>
  <a class="share-btn" href="https://www.linkedin.com/sharing/share-offsite/?url={u}"
     target="_blank" rel="noopener">LinkedIn</a>
  <a class="share-btn" href="https://twitter.com/intent/tweet?text={t}&amp;url={u}"
     target="_blank" rel="noopener">X</a>
  <button class="share-btn" type="button" data-url="{esc(url)}">Copy link</button>
</div>
<script>
(function(){{
  var b=document.querySelector('.sharerow button');if(!b)return;
  b.addEventListener('click',function(){{
    var u=b.getAttribute('data-url');
    function ok(){{b.textContent='Copied';setTimeout(function(){{b.textContent='Copy link';}},1600);}}
    function fb(){{var t=document.createElement('textarea');t.value=u;t.style.position='fixed';t.style.opacity='0';
      document.body.appendChild(t);t.select();try{{document.execCommand('copy');ok();}}catch(e){{}}
      document.body.removeChild(t);}}
    if(navigator.clipboard&&window.isSecureContext){{navigator.clipboard.writeText(u).then(ok,fb);}}else{{fb();}}
  }});
}})();
</script>"""


def _brief_cites(item, html_text):
    """PROGRAM 9, SPRINT 9.4 (AUDIT.md 3.2, "Linked"): the Brief cites the Big movers it mentions. On an Edition's page,
    each coin on that day's Big movers list links at its first mention to its verdict, or to its coin page where it
    has none (movers.cite, in code, no model call). Every other page's text is as it was."""
    try:
        import edition as _ed
        if not _ed._is_edition(item):
            return html_text
        import movers as _mv
        return _mv.cite(html_text, str(item.get("date") or "")[:10])
    except Exception as e:                       # fail open: the text as it was
        print(f"::warning::movers: the Brief's citations were not drawn ({type(e).__name__}: {e})")
        return html_text


def render_article(item, all_items=None):
    dateline = fmt_date(item.get("date"))
    badge = verdict_badge(item.get("verdict"), item)
    tag = f'<span class="tag">{esc(item.get("category","news"))}</span>' if item.get("category") else ""
    topic_chips = " ".join(f'<span class="tag topic">{esc(t)}</span>' for t in tags_for(item))   # B6: spaced, so the text never runs together
    ribbon = ""
    if item.get("example"):
        ribbon = ('<div class="callout"><b>Example, not a real story.</b> This page shows the '
                  'format GoCheckMyCrypto publishes in. The content is illustrative only.</div>')
    if item.get("update_of"):
        prev = next((i for i in (all_items or []) if i.get("slug") == item["update_of"]), None)
        # ONLY CLAIM A LINEAGE THE PAGES ACTUALLY SHARE (owner SEO audit 2026-08-25). This
        # callout tells the reader, in the desk's own voice, that the piece develops an
        # earlier story, and autopilot writes update_of automatically from a fuzzy
        # matcher. An audit of the 58 live edges found roughly 30 that share no proper
        # noun and under 0.50 headline overlap: a Trezor shipping breach "developing" a
        # BitMEX shutdown, a UK tax-letter story "developing" a New York lawsuit against
        # Kalshi. Each one is a false statement to the reader and an internal link that
        # teaches a crawler the wrong thing. The edge still rides in the data (nothing is
        # deleted); it simply is not ASSERTED unless the two pages visibly share the
        # story, which is a deterministic check, not a judgement call.
        if prev and _same_storyline(item, prev):
            ribbon += (f'<div class="callout"><b>Update.</b> This story develops our earlier '
                       f'reporting: <a href="/articles/{esc(item["update_of"])}">'
                       f'{esc(prev.get("title"))}</a>.</div>')
    # THE ORIGIN SIDE OF THE SAME EDGE (Avici audit 2026-08-31). update_of renders a
    # callout on the NEW page only, so a superseded story stayed live, VERIFIED-badged,
    # with no hint that later reporting replaced it. Same honesty gate as above: the
    # edge is asserted only when the two pages visibly share the story. The link goes to
    # the NEWEST chain member, walked forward, because an update of the update
    # supersedes this page too.
    succ = [i for i in (all_items or [])
            if i is not item and i.get("slug")
            and i.get("update_of") == item.get("slug")
            and _same_storyline(item, i)]
    if succ:
        seen = {item.get("slug")} | {s.get("slug") for s in succ}
        frontier = list(succ)
        while frontier:
            cur = frontier.pop()
            for i in (all_items or []):
                if (i.get("slug") and i.get("slug") not in seen
                        and i.get("update_of") == cur.get("slug")
                        and _same_storyline(cur, i)):
                    seen.add(i.get("slug"))
                    succ.append(i)
                    frontier.append(i)
        newest = max(succ, key=lambda i: i.get("published_utc") or i.get("date") or "")
        ribbon += (f'<div class="callout"><b>Update.</b> This story has been superseded '
                   f'by later reporting: <a href="/articles/{esc(newest["slug"])}">'
                   f'{esc(newest.get("title"))}</a>.</div>')
    # A correction is a feature of an honest desk (standards page): show it plainly. The
    # aging loop (corrections.py) and manual reconciliations both write item["corrected"].
    if (item.get("corrected") or "").strip():
        ribbon += (f'<div class="callout corrected"><b>Correction.</b> '
                   f'{esc(destyle(item["corrected"]))}</div>')
    # A CONSOLIDATION is a structural error, not a factual one: the desk published the same
    # development more than once and merged them. It gets its own label rather than reusing
    # Correction, because "Correction" has to keep meaning "we got a fact wrong" or it stops
    # meaning anything. Same instinct as the corrections policy, applied one level up.
    if (item.get("consolidated") or "").strip():
        ribbon += (f'<div class="callout"><b>Editor\'s note.</b> '
                   f'{esc(destyle(item["consolidated"]))}</div>')
    # THE BOUNDARY PANEL sits ABOVE the prose, unlike every other panel on the page, because
    # it answers the only question a reader of a security advisory has before they will read
    # anything else: am I affected. Values are the vendor's own words, copied through the
    # pipeline by assignment (writer._carry_boundary) and never restated in prose, so there
    # is no sentence here that can come back inverted. See boundary.py.
    bnd = ""
    brows = boundary.rows(item.get("boundary") or {})
    if brows:
        lis = ""
        for label, value in brows:
            cell = (f'<a href="{esc(value)}" rel="nofollow noopener">{esc(value)}</a>'
                    if label == "Advisory" else esc(value))
            lis += f'<div class="brow"><dt>{esc(label)}</dt><dd>{cell}</dd></div>'
        bnd = (f'<section class="boundary" aria-labelledby="bnd-h">'
               f'<h2 id="bnd-h">Who this affects</h2>'
               f'<p class="mut">Quoted from the advisory linked below. The desk does not '
               f'restate it.</p><dl>{lis}</dl></section>')
    key = ""
    if item.get("key_fact"):
        key = (f'<div class="keyfact"><span class="lab">The key fact</span>'
               f'<p>{esc(item["key_fact"])}</p></div>')
    bottom = ""
    if (item.get("bottom_line") or "").strip():
        bottom = (f'<div class="bottomline"><span class="lab">The Brief</span>'
                  f'<p>{esc(item["bottom_line"])}</p></div>')
    take = ""
    if (item.get("human_take") or "").strip():
        take = (f'<div class="take"><span class="lab">The take</span>'
                f'<p>{esc(item["human_take"])}</p></div>')
    srcs = item.get("sources") or []
    src_html = ""
    if srcs:
        def _src_li(s, label):
            url = resolve_retired(s.get("url", ""))
            # THE DESK'S OWN INSTRUMENT IS NOT A LINK (owner audit 2026-08-25). A
            # board-verified market story cites desk://market-boards, which rendered in
            # the Sources block as a dead anchor reading "market-boards". It is a real
            # source and it should say what it is, in plain words, and point at the
            # boards the reader can actually see.
            if url.startswith("desk://"):
                return ('<li>The desk\'s own market boards, measured this run '
                        '(<a href="/">see the live boards</a>)</li>')
            return (f'<li><a href="{esc(url)}" rel="nofollow">'
                    f'{esc(label)}</a></li>')
        lis = "".join(_src_li(s, label) for s, label in zip(srcs, source_labels(srcs)))
        src_html = f'<div class="sources"><h2>Sources</h2><ol>{lis}</ol></div>'
    src_html += also_reported(item.get("also_reported_by"))
    rel_html = ""
    for rel in related_stories(item, all_items or []):
        rel_html += (f'<li><a href="/articles/{esc(rel["slug"])}">{esc(rel.get("title"))}</a>'
                     f'<span class="mut"> &middot; {fmt_when(rel)}</span></li>')
    if rel_html:
        rel_html = f'<div class="related"><h2>Related stories</h2><ul>{rel_html}</ul></div>'
    # THE DESK'S OWN ARCHIVE, RENDERED (owner directive 2026-08-25). Every outlet can
    # report today's event; only this desk can show what it published about the same
    # development earlier, and which other stories it has run on this subject. Both
    # modules derive at render time from items already on disk: no fetching, no model
    # call, no change to wrap or ingest, and the whole archive gains them on the next
    # build. Measured coverage on the live corpus: timeline 14% of articles (the strict
    # claim), More-on 76% (the honest weaker one).
    if not (item.get("example") or _is_wrap(item)
            or item.get("category") == "daily edition"):
        # editions summarise stories; they are not chapters of one, and the example page
        # is a format demo. Neither gets an archive module (owner check 2026-08-25).
        # Full coverage pointer(s) above the archive modules (consolidation program,
        # 2026-09-01): the hub is where a reader who wants the whole storyline should
        # land, and the inbound link that consolidates the long tail. Two at most, in
        # watchlist order; membership reuses _narratives_of rather than recomputing.
        fullcov = ""
        mine = _narratives_of(item)
        hub_links = [(nm, sl) for sl, nm, _st in coverage_hubs(all_items or [])
                     if nm in mine][:2]
        if hub_links:
            fullcov = ('<div class="callout"><b>Full coverage:</b> '
                       + " and ".join(f'<a href="/coverage/{esc(sl)}.html">{esc(nm)}</a>'
                                      for nm, sl in hub_links) + '.</div>')
        rel_html = (fullcov + render_board_panel(item)
                    + render_timeline(item, all_items or [])
                    + render_more_on(item, all_items or [])
                    + rel_html)
    # consistent desk attribution (the byline is the desk, never a person): aggregators and
    # Google News check for a stable byline, and this reads honestly as a newsroom, not a
    # named human author
    # ONE tool module, only when the headline says the story is about it. Here
    # the destination is usually this site's own cold-storage explainer, so it
    # is an internal route rather than a cross-site one, but it still carries
    # attribution so the family rollup counts it the same way.
    tool_html = ""
    if _fam is not None:
        _m = _fam.tool_module("crypto", item.get("slug", ""), _fam.story_text(item))
        if _m:
            tool_html = (f'<aside class="tool-module"><p class="tm-k">Practical next step</p>'
                         f'<p><a href="{esc(_m["url"])}" rel="noopener">{esc(_m["text"])}</a>'
                         f'. Free, no account.</p></aside>')
    # THE EDITOR'S BYLINE (Jack, 24 November 2026): every story runs under Crypto Cronkite, whatever name it was stored
    # under, and no personal name appears. (Program 6.1 had printed the site's name here.)
    author = esc(EDITOR)
    body = f"""<main class="wrap narrow">
  <article class="article">
    <div class="ey">{badge} {tag} {topic_chips} <span class="dateline">{fmt_when(item)}</span></div>
    <h1>{esc(item.get("title"))}</h1>
    {f'<p class="dek">{esc(item["dek"])}</p>' if item.get("dek") else ""}
    <div class="byline">By {author}</div>
    {ribbon}
    {bnd}
    <div class="prose">{_brief_cites(item, render_body(item.get("body")))}</div>
    {key}
    {take}
    {bottom}
    {sig_block()}
    {share_row(ORIGIN + f"/articles/{item['slug']}", item.get("title") or "")}
    {tool_html}
    {src_html}
    {rel_html}

  </article>
</main>"""
    title = f'{item.get("title")} - {NAME}'
    desc = item.get("dek") or (item.get("body", [""])[0] if item.get("body") else DESC)
    url = f"{ORIGIN}/articles/{item['slug']}.html"
    # per-article OG card: rendered into the publish output at build time by
    # _render_og_card (pure-Python Pillow, so it runs on Netlify). og:image points at it
    # when the render succeeded; a failed render fell back to the site-wide card already.
    card_out = os.path.join(PUBLISH, "og", f"{item['slug']}.png")
    og_image = f"{ORIGIN}/og/{item['slug']}.png" if os.path.exists(card_out) else OG_IMAGE
    schema = json.dumps({"@context": "https://schema.org", "@graph": [
        {"@type": "NewsArticle", "headline": item.get("title"),
         "description": item.get("dek") or "", "url": url, "mainEntityOfPage": url,
         "image": og_image,
         "datePublished": item.get("published_utc") or item.get("date"),
         "dateModified": item.get("published_utc") or item.get("date"),
         "author": {"@type": "Organization", "name": EDITOR, "url": ORIGIN + "/about.html"},
         # ONE PUBLISHER IDENTITY (crawl audit 2026-08-25): the @id is the same node the
         # homepage Organization block defines, so a crawler resolves both to one entity.
         # The full object stays because Google News wants a sized publisher logo here.
         "publisher": {"@type": "Organization", "@id": ORIGIN + "/#publisher",
                       "name": FAMILY, "url": ORIGIN + "/",
                       "logo": {"@type": "ImageObject", "url": ORIGIN + "/publisher-logo-512.png",
                                "width": 512, "height": 512}}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "News", "item": ORIGIN + "/news.html"},
            {"@type": "ListItem", "position": 2, "name": item.get("title"), "item": url}]}
    ]}, ensure_ascii=False)
    return shell(title, desc if isinstance(desc, str) else DESC, "Latest", body, dateline.upper(),
                 path=f"/articles/{item['slug']}.html", noindex=bool(item.get("example")),
                 brand="cronkite", og_type="article", og_image=og_image,
                 schema_extra=f'\n<script type="application/ld+json">{schema}</script>')


# ---- cards / index / archive -------------------------------------------------

def _ends_sentence(t):
    return bool(re.search(r"[.!?][\"\u2019\u201d)]*$", (t or "").strip()))


def dek_for(item, limit):
    """UX-11: the card's line, ending at a sentence. The desk writes four fields that
    can serve as one, and a brief's dek is sometimes a single 400-character sentence
    that no limit can end cleanly; rather than cut it, the card takes the first of the
    four that does end at a sentence inside the limit."""
    cands = [item.get("dek"), item.get("key_fact"), item.get("bottom_line")]
    body = item.get("body") or []
    if body:
        b = body[0]
        cands.append(b.get("h2") if isinstance(b, dict) else b)
    for c in cands:
        if not c:
            continue
        t = clamp_sentences(str(c), limit)
        if _ends_sentence(t):
            return t
    for c in cands:
        if c:
            return clamp_sentences(str(c), limit)
    return ""


def card(item):
    badge = verdict_badge(item.get("verdict"), item)
    tag = f'<span class="tag">{esc(item.get("category","news"))}</span>' if item.get("category") else ""
    tag += " " + " ".join(f'<span class="tag topic">{esc(t)}</span>' for t in tags_for(item)[:2])
    href = f'/articles/{esc(item["slug"])}.html'
    summ = dek_for(item, 180)
    if isinstance(summ, dict):
        summ = summ.get("h2", "")
    nsrc = len(item.get("sources") or [])
    return f"""<article class="card reveal">
  <div class="row">{badge}{tag}</div>
  <h3><a href="{href}">{esc(item.get("title"))}</a></h3>
  <p class="summary">{esc(summ)}</p>
  <div class="foot"><span class="dateline">{fmt_when(item)}</span>
    <span class="src">{nsrc} source{"s" if nsrc != 1 else ""}</span></div>
</article>"""


def desk_strip():
    # Retired (Program 6, 6.1): the anchor-desk strip. Formerly the portrait coin (the YouTube channel
    # face) beside the desk line. The masthead checkmark badge stays the site mark; this is
    # the anchor's face at the top of the front page. No link yet (channel tie post-launch).
    # C-1 / G-10 (revised): the anchor's portrait coin was a 5.7MB autoplaying loop in
    # page chrome. The coin logo and the second tagline leave the chrome; the desk line
    # itself is the desk's voice and stays. Imagery on this site is the hero backdrop
    # and section marks, nothing else.
    return ""


_NOW_CACHE = None


def _build_now():
    """Build-time 'now' for the editions staleness rule, ported from the sports desk.
    SITE_BUILD_NOW (ISO timestamp) overrides the wall clock so a build stays
    reproducible when it has to be."""
    import datetime as _dt
    global _NOW_CACHE
    if _NOW_CACHE is None:
        env = os.environ.get("SITE_BUILD_NOW", "")
        try:
            _NOW_CACHE = _dt.datetime.fromisoformat(env.replace("Z", "+00:00"))
        except ValueError:
            _NOW_CACHE = _dt.datetime.now(_dt.timezone.utc)
    return _NOW_CACHE


def _fresh_hours(item, now):
    import datetime as _dt
    try:
        ts = (item.get("published_utc") or "").replace("Z", "+00:00")
        return (now - _dt.datetime.fromisoformat(ts)).total_seconds() / 3600.0
    except (ValueError, TypeError):
        return 1e9


def _blink_when(item):
    """Edition timestamp with a clock-style blinking colon (CSS animates .tick-colon)."""
    t = fmt_when(item)
    if ":" in t:
        head, rest = t.split(":", 1)
        return f'{head}<span class="tick-colon">:</span>{rest}'
    return t


def _is_wrap(item):
    return str(item.get("id", "")).startswith("wrap-")


BL_FRESH_HOURS = 24  # an edition's read is a read of THAT day; see current_bottom_line


def current_bottom_line(items, max_age_hours=BL_FRESH_HOURS):
    """The newest edition read, or None when it has aged out. ONE selector, two callers.

    There was no staleness rule at all here, and the cost was visible on the front page: on
    2026-07-31 the hero still carried the July 28 Evening Brief telling readers to watch an
    FOMC decision that had happened two days before the build. Both call sites took wraps[0]
    unconditionally, and the only edition-recency rule in the file is relative (the archive's
    sorted({dates})[:2]) so it can never expire and governs a different surface anyway.

    AGED AGAINST THE NEWEST CONTENT, NOT A WALL CLOCK. Every reader-facing date in this build
    is derived from the content (see build(): "never a wall clock"), because a build has to be
    reproducible: reading the clock would make two builds of the same commit differ. The
    newest item is the right reference regardless. What makes a Bottom Line stale is not the
    passage of time as such, it is the desk having published things since that the read does
    not account for. If the desk went completely silent the wrap IS the newest item, its age
    is zero, and it stands, which is correct: it remains the last thing the desk said, and
    there is no newer reporting for it to be out of step with.

    An empty slot beats a three-day-old brief framing a past decision as upcoming."""
    wraps = [i for i in items if _is_wrap(i) and i.get("bottom_line") and not i.get("example")]
    if not wraps:
        return None
    ed = wraps[0]  # load_content sorts newest-first; wraps outrank stories within a date
    ref = max((d for d in (_parse_utc(i) for i in items if not i.get("example")) if d),
              default=None)
    when = _parse_utc(ed)
    if ref and when and (ref - when).total_seconds() / 3600 > max_age_hours:
        return None
    return ed


def bottom_line_card(items):
    """THE BOTTOM LINE (owner directive 2026-07-15): the desk's signature element, the
    newest edition's 3-5 sentence read, refreshed every slot (and by breaking runs).
    Rendered as the compact card that rides beside the lead story (owner directive
    2026-07-17: lead first, Bottom Line to its right, same arrangement as the front
    page), reusing the home hero's card styling."""
    ed = current_bottom_line(items)
    if not ed:
        return ""
    name = esc((ed.get("title") or "").split(":")[0].strip() or "The Daily Edition")
    return (f'<a class="hero-bl news-bl" href="/articles/{esc(ed["slug"])}.html">'
            f'<span class="hero-kick"><span class="kicker">The Brief</span></span>'
            f'<span class="hero-bl-src">{name} &middot; {_blink_when(ed)}</span>'
            f'<span class="hero-bl-read">{esc(ed["bottom_line"])}</span>'
            f'<span class="hero-bl-more">Read the full edition &rarr;</span></a>')


def _brief_months(items):
    """{'2026-10': [editions newest first], ...}, newest month first (Sprint 9.5: the Brief archive is one
    page per month, so /bottom-line.html is no longer every Brief ever written on one page)."""
    wraps = [i for i in items if _is_wrap(i) and i.get("bottom_line") and not i.get("example")]
    by = {}
    for ed in wraps:
        by.setdefault(str(ed.get("date") or "")[:7] or "undated", []).append(ed)
    return dict(sorted(by.items(), key=lambda kv: kv[0], reverse=True))


def _month_label(m):
    mm = re.match(r"^(\d{4})-(\d{2})$", m or "")
    return f"{MONTHS[int(mm.group(2))]} {mm.group(1)}" if mm else (m or "Undated")


def _brief_month_page(month, months, dateline, newest):
    """One month of Briefs. The newest month is /bottom-line.html itself, so the address every link
    already uses stays the front of the archive; an older month is /bottom-line/<YYYY-MM>.html."""
    rows = []
    for ed in months[month]:
        name = esc((ed.get("title") or "").split(":")[0].strip())
        rows.append(f"""<div class="bl-hist">
      <div class="bl-head"><span class="bl-label">{name}</span>
        <span class="dateline">{fmt_when(ed)}</span></div>
      <p class="bl-read">{esc(ed["bottom_line"])}</p>
      <p style="margin:6px 0 0"><a href="/articles/{esc(ed['slug'])}.html">The full Brief &rarr;</a></p>
    </div>""")
    items_nav = []
    for m, es in months.items():
        href = "/bottom-line.html" if m == newest else "/bottom-line/" + m + ".html"
        cur = ' aria-current="page"' if m == month else ""
        # the month and its count are one target, styled as the chart's range tabs (designer, Sprint 9.5)
        items_nav.append(f'<li><a href="{href}"{cur}>{esc(_month_label(m))} '
                         f'<span class="bl-n">{len(es)}<span class="sr-only"> Briefs</span></span></a></li>')
    nav = "".join(items_nav)
    path = "/bottom-line.html" if month == newest else f"/bottom-line/{month}.html"
    body = f"""<main class="wrap narrow"><section class="page">
  <h1>{esc(task_name("brief"))}</h1>
  <p class="lede">Every morning and every evening the desk publishes The Brief: a short read of what
     happened, why it mattered, and what the calendar says comes next. Synthesis of the desk's
     verified reporting, never a prediction and never advice. Every Brief is kept, a month to a page.</p>
  <nav class="bl-months" aria-label="Briefs by month"><ul class="link-list">{nav}</ul></nav>
  <h2 class="bl-mh">{esc(_month_label(month))}</h2>
  {"".join(rows) if rows else '<p class="lede">The first Brief lands soon.</p>'}
</section></main>"""
    ttl = name_title("brief") + ("" if month == newest else f": {_month_label(month)}")
    return shell(f"{ttl} - {NAME}", "The desk's morning and evening Brief: what happened, why it "
                 "mattered, and what comes next. Synthesis, never advice.",
                 "Brief", body, dateline, path=path, brand="cronkite")


def render_bottom_line_history(items, dateline):
    """/bottom-line.html: the newest month of Briefs and the list of every earlier month."""
    months = _brief_months(items)
    if not months:
        months = {"": []}
    newest = next(iter(months))
    return _brief_month_page(newest, months, dateline, newest)


def render_bottom_line_months(items, dateline):
    """[(relative file, html, path)] for every month but the newest: /bottom-line/<YYYY-MM>.html."""
    months = _brief_months(items)
    if len(months) < 2:
        return []
    newest = next(iter(months))
    return [(f"bottom-line/{m}.html", _brief_month_page(m, months, dateline, newest), f"/bottom-line/{m}.html")
            for m in list(months)[1:] if re.match(r"^\d{4}-\d{2}$", m)]


# The beats the desk actually covers, with a standing description. A hub page whose only
# content is links is a page with nothing of its own to say, which is what Google reports
# as "crawled, currently not indexed" (owner SEO audit 2026-08-25).
NEWS_BEATS = [
    ("Regulation and enforcement", ("regulation", "enforcement", "policy", "legal", "sec", "cftc"),
     "Rulemaking, enforcement actions and court decisions, from the agencies' own filings "
     "wherever the desk can read them. The desk reports what a regulator did, not what it "
     "is rumoured to be considering."),
    ("Market structure", ("markets", "etf", "etfs", "flows", "derivatives", "liquidity", "price"),
     "Prices, ETF flows, leverage and liquidations, measured on the desk's own boards as "
     "well as reported. Where a number comes from the desk's instruments, the story says so."),
    ("Protocol and infrastructure", ("protocol", "upgrade", "ethereum", "bitcoin", "layer2",
                                     "network", "mining"),
     "Upgrades, forks, client releases and the plumbing beneath them, sourced to the "
     "protocol teams' own announcements where they exist."),
    ("Security and exploits", ("security", "hack", "exploit", "breach", "scam", "fraud"),
     "Exploits, breaches and the money that moved, cross-checked against an independent "
     "exploit ledger so a missed incident shows up as a gap, not silence."),
    ("Business and institutions", ("business", "company", "exchange", "institutional",
                                  "funding", "adoption", "stablecoin"),
     "Exchanges, issuers, banks and the institutions moving into the asset class: what was "
     "announced, by whom, and what was actually signed."),
]


def _beat_of(item):
    t = set(tags_for(item)) | {(item.get("category") or "").lower()}
    text = " ".join([item.get("title") or "", item.get("key_fact") or ""]).lower()
    for name, keys, _desc in NEWS_BEATS:
        if t & set(keys) or any(k in text for k in keys):
            return name
    return None


def _news_beats(live, per=6):
    """The corpus grouped by beat, each with a standing description of what it covers."""
    buckets = {}
    for i in sorted(live, key=lambda x: x.get("published_utc") or x.get("date") or "",
                    reverse=True):
        b = _beat_of(i)
        if b:
            buckets.setdefault(b, []).append(i)
    secs = []
    for name, _keys, desc in NEWS_BEATS:
        rows = buckets.get(name) or []
        if len(rows) < 3:
            continue
        lis = "".join(
            f'<li><a href="/articles/{esc(i["slug"])}">{esc(i.get("title"))}</a>'
            f'<span class="mut"> &middot; {fmt_when(i)}</span></li>' for i in rows[:per])
        secs.append(f'<section class="sec"><div class="wrap">'
                    f'<div class="sec-head"><h2>{esc(name)}</h2><span class="bar"></span></div>'
                    f'<p class="lede">{esc(desc)}</p>'
                    f'<p class="mut">{len(rows)} stories on this beat.</p>'
                    f'<ul class="link-list">{lis}</ul></div></section>')
    return "".join(secs)


def _news_threads(live, max_threads=6):
    """Ongoing storylines, built from the desk's OWN declared update chains.

    This is the part no aggregator can copy: the desk knows which of its stories develop
    which, so a reader can follow a thread from its origin instead of meeting each chapter
    as an unconnected page."""
    by_slug = {i.get("slug"): i for i in live}
    kids = {}
    for i in live:
        p = i.get("update_of")
        if p and p in by_slug and _same_storyline(i, by_slug[p]):
            kids.setdefault(p, []).append(i)
    threads = sorted(kids.items(), key=lambda kv: -len(kv[1]))[:max_threads]
    if not threads:
        return ""
    out = []
    for root, children in threads:
        chain = [by_slug[root]] + sorted(children, key=lambda x: x.get("date") or "")
        lis = "".join(f'<li><a href="/articles/{esc(c["slug"])}">{esc(c.get("title"))}</a>'
                      f'<span class="mut"> &middot; {fmt_when(c)}</span></li>' for c in chain)
        out.append(f'<div class="thread"><h3>{esc(by_slug[root].get("title"))}</h3>'
                   f'<ol class="link-list">{lis}</ol></div>')
    return ('<section class="sec"><div class="wrap">'
            '<div class="sec-head"><h2>Storylines the desk is following</h2>'
            '<span class="bar"></span></div>'
            '<p class="lede">Developments the desk has covered more than once, in order. '
            'Each thread is the desk\'s own reporting on one story as it moved.</p>'
            + "".join(out) + '</div></section>')


def _news_collection_schema(live):
    """CollectionPage + ItemList so the hub declares what it is."""
    newest = sorted(live, key=lambda x: x.get("published_utc") or "", reverse=True)[:10]
    data = {"@context": "https://schema.org", "@type": "CollectionPage",
            "name": f"Crypto news by beat and storyline - {NAME}",
            "url": ORIGIN + "/news",
            "mainEntity": {"@type": "ItemList", "itemListElement": [
                {"@type": "ListItem", "position": n + 1,
                 "url": f"{ORIGIN}/articles/{i.get('slug')}",
                 "name": i.get("title")} for n, i in enumerate(newest)]}}
    return f'<script type="application/ld+json">{json.dumps(data, ensure_ascii=False)}</script>'

def render_news(items, dateline, pulse=None):
    live = [i for i in items if not i.get("example")]
    bl = bottom_line_card(live)
    live = [i for i in live if not _is_wrap(i)]  # editions speak through the Bottom Line card
    if live:
        lead = live[0]
        rest = live[1:]
        badge = verdict_badge(lead.get("verdict"), lead)
        lead_tags = tags_for(lead)
        tag = (f'<span class="tag topic">{esc(lead_tags[0])}</span>' if lead_tags
               else f'<span class="tag">{esc(lead.get("category", "news"))}</span>')
        lead_inner = f"""<span class="kicker">Lead story</span> {tag}
    <h1><a href="/articles/{esc(lead["slug"])}.html" style="color:inherit">{esc(lead.get("title"))}</a></h1>
    {f'<p class="dek">{esc(lead["dek"])}</p>' if lead.get("dek") else ""}
    <div class="meta">{badge}<span class="dateline">{fmt_when(lead)}</span>
      <a href="/articles/{esc(lead["slug"])}.html">Read the story &rarr;</a></div>"""
        # Lead first, The Bottom Line beside it (front-page arrangement); without an
        # edition the lead simply spans the row.
        lead_html = (f"""<section class="lead"><div class="wrap"><div class="news-grid">
    <div class="news-lead">{lead_inner}</div>
    {bl}
  </div></div></section>""" if bl else f"""<section class="lead"><div class="wrap">
    {lead_inner}
  </div></section>""")
        grid = ""
        if rest:
            grid = (f'<section class="sec"><div class="wrap"><div class="sec-head" id="latest">'
                    f'<h2>More from the desk</h2><span class="bar"></span></div>'
                    f'<div class="grid">{"".join(card(i) for i in rest)}</div></div></section>')
    else:
        lead_html = f"""<section class="lead"><div class="wrap">
    <span class="kicker">The desk is live</span>
    <h1>Honest crypto news, on a cadence we can keep.</h1>
    <p class="dek">{esc(DESK_LINE)} The first published brief lands here. In the meantime, read how
       the desk checks its work.</p>
    <div class="meta"><a href="/method.html">How we check &rarr;</a>
      <a href="/about.html">Why this exists &rarr;</a></div>
  </div></section>"""
        grid = ('<section class="sec"><div class="wrap"><div class="empty">'
                '<span class="k">No brief published yet</span>'
                '<p style="margin:.6em 0 0">Every story here will have been ranked for significance, '
                'checked against its sources by an independent verification pass, and held if it '
                'fails that check. That gate is the whole point, so we would rather publish '
                'nothing than publish junk.</p>'
                '</div></div></section>')
    # news first: lead story (Bottom Line beside it), then the rest of the day's stories;
    # the promise strip and the whale teaser read as the footer beats, never above the
    # journalism
    # the ticker and desk strip are secondary chrome; the news itself is the main landmark
    body = (market_strip(pulse) + desk_strip() + '<main class="news-main">' + lead_html + grid
            + _news_beats(live) + _news_threads(live)
            + trust_block() + flow_teaser() + '</main>')
    return shell(f"Crypto news by beat and storyline - {NAME}",
                 "Every story the desk has published, grouped by beat and by the "
                 "storylines it follows, with what each beat covers and how the desk "
                 "verifies it.",
                 "Latest", body, dateline, path="/news.html", brand="cronkite",
                 schema_extra=_news_collection_schema(live))



def home_schema():
    """Organization + WebSite for the homepage.

    Article pages have carried NewsArticle and BreadcrumbList since launch and /news now
    carries CollectionPage, but the HOMEPAGE, the page a crawler reaches first and the one
    that should establish who publishes everything else, emitted no structured data at all
    (crawl audit 2026-08-25). The publisher block here is the same identity the article
    schema names, so the two agree."""
    org = {"@type": "NewsMediaOrganization", "@id": ORIGIN + "/#publisher",
           "name": FAMILY, "url": ORIGIN + "/",
           "logo": {"@type": "ImageObject", "url": ORIGIN + "/publisher-logo-512.png",
                    "width": 512, "height": 512},
           "description": FAMILY_DESC}
    site = {"@type": "WebSite", "@id": ORIGIN + "/#website", "url": ORIGIN + "/",
            "name": FAMILY, "publisher": {"@id": ORIGIN + "/#publisher"}}
    return ('<script type="application/ld+json">'
            + json.dumps({"@context": "https://schema.org", "@graph": [org, site]},
                         ensure_ascii=False) + "</script>")

# EVERGREEN PICKS (newsroom work order 2026-09-12). The homepage linked the newest
# stories and the editions; nothing linked the desk's best work, so an article's only
# inbound link was a related-stories slot on a page nobody crawls either. This is the
# curated set: 25 articles linked directly from the front door with their own headlines as
# anchor text.
#
# "Best" is scored from what the desk already records rather than invented, because this
# desk has no quality score and making one up is how a ranking starts lying. Four signals,
# all of them proxies for SEARCH SHELF-LIFE, which is the thing the work order actually
# asks for:
#   - sources: a story checked against four sources outlives one checked against one
#   - depth: body length, which separates a real piece from a two-paragraph recap
#   - lineage: a story other stories update is a running subject, not a result
#   - subject: rulemaking, enforcement, exploits and explainers keep being searched;
#     a daily price move is searched that afternoon and never again
# A pure recap is demoted hard, which is the whole point: those are the pages that decay.
_EVERGREEN_SUBJECT = re.compile(
    r"\b(regulat\w*|\bsec\b|\bcftc\b|lawsuit|sue[sd]?|court|ruling|settle\w*|fine[sd]?|"
    r"clarity act|legislation|\bbill\b|rulemaking|licence|license|charter|custod\w*|"
    r"\betf\b|approv\w*|listing|delist\w*|halving|upgrade|fork|exploit|hack\w*|breach|"
    r"stablecoin|reserve\w*|audit|tokeniz\w*|how to|what is|explain\w*|guide|"
    r"framework|compliance|sanction\w*)\b", re.I)


def evergreen_picks(items, n=25):
    live = [i for i in items
            if not i.get("example") and not i.get("superseded_by") and not _is_wrap(i)]
    scored = []
    for it in live:
        body = it.get("body") or []
        words = sum(len(str(b).split()) for b in body)
        srcs = len(it.get("sources") or [])
        blob = " ".join([it.get("title") or "", it.get("dek") or "", it.get("key_fact") or ""])
        tags = set(tags_for(it))
        score = 0.0
        score += min(srcs, 5) * 2.0                      # corroboration, capped
        score += min(words / 250.0, 4.0)                 # depth, capped
        if it.get("continued_by") or it.get("update_of"):
            score += 3.0                                 # a running subject
        if _EVERGREEN_SUBJECT.search(blob):
            score += 4.0                                 # searched for months
        if words < 200:
            score -= 6.0                                 # a wire-length price note
        scored.append((score, it.get("published_utc") or "", it))
    scored.sort(key=lambda t: (-t[0], t[1]), reverse=False)
    # One per subject line, so the module does not spend six of its slots on one saga.
    picked, seen = [], set()
    for _sc, _when, it in scored:
        # This desk has no _subject_words (it never needed the supersede floor), so the
        # de-duplication uses a local split: 4+ letter title words minus the ones every
        # crypto headline carries, which would otherwise collapse unrelated stories.
        _generic = {"crypto", "bitcoin", "market", "price", "after", "amid", "with",
                    "from", "over", "into", "says", "report", "reports", "first",
                    "billion", "million", "week", "year", "launch", "launches"}
        key = frozenset(w for w in re.findall(r"[a-z]{4,}", (it.get("title") or "").lower())
                        if w not in _generic)
        if any(len(key & k) >= 2 for k in seen):
            continue
        seen.add(key)
        picked.append(it)
        if len(picked) >= n:
            break
    return picked


def evergreen_block(items):
    picks = evergreen_picks(items)
    if len(picks) < 6:
        return ""
    lis = "".join(
        f'<li><a href="/articles/{esc(i["slug"])}.html">{esc(i.get("title"))}</a></li>'
        for i in picks)
    return (f'<section class="evergreen"><div class="sec-head"><h2>Stories worth keeping</h2>'
            f'<span class="bar"></span></div>'
            f'<p class="lede" style="margin:0 0 12px">The reporting that holds up after the '
            f'news cycle moves on: contracts and lawsuits, broadcast and ownership changes, '
            f'and the rulings that decide seasons.</p>'
            f'<ul class="eg-list">{lis}</ul></section>')


# ---- C1: The Board ------------------------------------------------------------
# Artboards 1 and 2. Every tile binds to a real pulse.json key; a tile whose value
# is missing is DROPPED, not rendered empty, and a tile with no prior-day value
# renders without its delta row (the 2026-09-13 delta ruling). Nothing here
# fabricates a number, and nothing prints a zero to stand in for "unknown".

_ARROW_UP = ('<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">'
             '<path d="M6 10V2M2.5 5.5L6 2l3.5 3.5" fill="none" stroke="currentColor" '
             'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"></path></svg>')
_ARROW_DN = ('<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">'
             '<path d="M6 2v8M2.5 6.5L6 10l3.5-3.5" fill="none" stroke="currentColor" '
             'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"></path></svg>')


def _bd_spark(values, w=64, h=22, signed=False):
    """A 64x22 sparkline, or nothing at all. Two points cannot show a shape, and a
    flat line drawn from one repeated value would be a picture of data we do not have.

    ON A SIGNED SERIES, ZERO IS IN FRAME AND DRAWN. The stroke is deliberately neutral
    here, so the line alone cannot say which side of zero a flow sits on - and on a
    flows tile that is the whole question. Scaling to include zero and drawing the
    crossing answers it without colouring anything."""
    vals = [v for v in (values or []) if isinstance(v, (int, float))]
    if len(vals) < 4:
        return ""
    lo, hi = min(vals), max(vals)
    if signed:
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    span = (hi - lo) or 1.0
    step = w / (len(vals) - 1)

    def _y(v):
        return h - 3 - ((v - lo) / span) * (h - 6)

    pts = " ".join(f"{i * step:.0f},{_y(v):.0f}" for i, v in enumerate(vals))
    zero = ""
    if signed and lo < 0 < hi:
        zero = (f'<line x1="0" y1="{_y(0):.1f}" x2="{w}" y2="{_y(0):.1f}" '
                f'stroke="var(--line)" stroke-width="1"></line>')
    # Program 7: the one line style (glow.py), at sparkline size
    _d = _glow.direction(vals)
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-hidden="true" '
            f'style="overflow:visible">'
            f'{zero}{_glow.line(pts, _d, width=2)}'
            f'{_glow.marks(_glow.parse(pts), vals, _d, scale=0.6)}</svg>')


def _bd_pct(p):
    return f"{p:+.1f}%".replace("+-", "-")


def _bd_delta_pct(pct, since="since yesterday"):
    if pct is None:
        return ""
    cls = "up" if pct >= 0 else "down"
    arrow = _ARROW_UP if pct >= 0 else _ARROW_DN
    return (f'<div class="bd-delta {cls}">{arrow}{_bd_pct(pct)}'
            f'<span class="bd-since">{esc(since)}</span></div>')


# THE FEAR & GREED BANDS, one table (Sprint 2 item 0): the tile's word, the narrative line's
# band and the Learn page's printed table all read this, so they cannot disagree. Each row is
# (highest value in the band, inclusive, word).
FNG_WORD_BANDS = ((24, "Extreme fear"), (44, "Fear"), (55, "Neutral"), (74, "Greed"),
             (100, "Extreme greed"))


def _fng_band(v):
    """The Fear and Greed band word, from FNG_WORD_BANDS."""
    if v is None:
        return ""
    for top, word in FNG_WORD_BANDS:
        if v <= top:
            return word
    return FNG_WORD_BANDS[-1][1]


def _fee_band(f):
    if f is None:
        return ""
    if f <= 5:
        return "fees low"
    if f <= 30:
        return "fees moderate"
    return "fees high"


def us_date(txt):
    """A date the desk RECEIVED, rendered the way the desk writes dates.

    The ETF flow board upstream reports "18 Sep 2026". The desk does not control how a
    source formats a date, only how it prints one, and house style is month first. A
    string that does not parse is returned untouched rather than guessed at: a date the
    desk cannot read is not a date it should rewrite.
    """
    import datetime as _d
    t = (txt or "").strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return _d.datetime.strptime(t, fmt).strftime("%b %-d, %Y")
        except ValueError:
            continue
    return t


def _etf_streak(recent, latest):
    """How many consecutive sessions the flow has kept its sign, latest included.
    Returns (n, word) or (0, "") when the series is too short to make the claim."""
    if not isinstance(latest, (int, float)) or latest == 0:
        return 0, ""
    seq = [r.get("net_usd_m") for r in (recent or [])
           if isinstance(r.get("net_usd_m"), (int, float))]
    if not seq or seq[-1] != latest:
        seq = seq + [latest]
    sign = 1 if latest > 0 else -1
    n = 0
    for v in reversed(seq):
        if (v > 0) - (v < 0) != sign:
            break
        n += 1
    if n < 2:
        return 0, ""
    return n, ("day of inflows" if sign > 0 else "day of outflows")


def _ordinal(n):
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


# A-18: the lead tile's read. Two lines of a double-width tile, so up to 90 characters.
# Authored once and changed by hand. It is NOT assembled from the day's numbers: a read
# that rewrites itself every build is a caption, and the tile already states its figures.
def _dir_of(v):
    """A-9: which way a signed delta points. None, or a zero change, is neither."""
    if not isinstance(v, (int, float)) or v == 0:
        return ""
    return "up" if v > 0 else "down"


# D-4: the read has to be true of the tile AS RENDERED. The long version names a
# thirty-day chart and a 200-day line that the tile does not draw until A-10 lands, and
# it wrapped to four lines and broke the row. The long read ships in the same commit as
# the 2 by 2 tile, the chart and the 200-day line - not before them.
BITCOIN_READ = "Nothing stretched, nothing broken."


# ---- UX-11 (C-6): one appearance per fact per page -------------------------------
# The Chart Master writes one sentence a day and the homepage carried it three times:
# the Board's twelfth tile, the Board's foot, and the Chart Master's own card. A fact
# repeated on one screen does not read as emphasis, it reads as a page that does not
# know what it has already said. The surface that owns the read claims it, and the
# others fall back to what they carry when there is no read at all, which every one of
# them already knows how to do.

_PAGE_USED = set()


def _page_reset():
    """A new page starts with nothing claimed."""
    _PAGE_USED.clear()


def _claim(key):
    if not key:
        return True
    if key in _PAGE_USED:
        return False
    _PAGE_USED.add(key)
    return True


def _cm_read(cm):
    """The day's read, by the two keys chartmaster.json actually carries."""
    cm = cm or {}
    if cm.get("data_only"):
        return ""
    read = (cm.get("headline") or "").strip()
    if not read:
        ps = cm.get("paragraphs") or []
        read = (ps[0] if ps else "").strip()
    return read


# ---- C-L5: provenance on tap ------------------------------------------------------
# What "checked" means to a skeptical reader is being able to see where a number came
# from and when it was read, without leaving the tile it is on. Every tile carries that
# behind one control.
#
# THE MAP IS EXPLICIT. A source is a name, and a name is not something to infer, so this
# is written down rather than derived from a key. A tile whose source is not on the map
# gets no control rather than a guess, which is the same rule the venue names follow.
#
# The read time is the section's own, not the page's: the Board is built from eight
# sections that resolve at different moments, and a tile stamped with the page's clock
# would be claiming a freshness it may not have. That is the same defect the
# carried-forward ETF section was already stamped against.

TILE_SOURCES = {
    "bitcoin":  ("CoinGecko", "movers"),
    "market":   ("CoinGecko", "market"),
    "movers":   ("CoinGecko", "movers"),
    "fng":      ("alternative.me", "fng"),
    "stables":  ("DefiLlama", "stables"),
    "leverage": ("OKX", "leverage"),
    "network":  ("mempool.space", "network"),
    "etf":      ("Farside Investors", "etf_flows"),
    "whales":   ("Whale Alert", None),
}


def tile_provenance(tile, pulse):
    """One tile's source and the moment that section was read."""
    hit = TILE_SOURCES.get((tile or {}).get("key") or "")
    if not hit:
        return ""
    src, section = hit
    when = ""
    if section:
        t = _utc_dt(((pulse or {}).get("sections_utc") or {}).get(section) or "")
        if t:
            when = f" \u00b7 read {_et_clock(t)}"
    return (f'<details class="tp"><summary aria-label="Where this number comes from">'
            f'Source</summary><span class="tp-b">{esc(src)}{esc(when)}</span></details>')


def board_tiles(pulse, flows, deltas):
    """The eight Board tiles as dicts, in Artboard 1 order. A tile whose value is
    missing is omitted entirely: rule 5, a module with no data is omitted, not faked.

    `phone` marks the six tiles Artboard 2 keeps at 390; the other two are reachable
    through the "See all eight tiles" link rather than hidden behind a truncation the
    reader cannot see.
    """
    pulse = pulse or {}
    out = []
    d = deltas or {}

    btc = _btc(pulse)
    if isinstance(btc.get("price"), (int, float)):
        rsi, above = btc.get("rsi14"), btc.get("above_sma200")
        bits = []
        if above is True:
            bits.append("Above its 200-day average.")
        elif above is False:
            bits.append("Below its 200-day average.")
        if isinstance(rsi, (int, float)):
            word = ("reads stretched" if rsi >= 70 else
                    "reads washed out" if rsi <= 30 else "sits mid-range")
            bits.append(f"RSI at {rsi:g} {word}.")
        out.append({
            "key": "bitcoin", "label": "Bitcoin", "phone": True,
            "value": _price_fmt(btc["price"]),
            "spark": _bd_spark(btc.get("spark") or btc.get("price_history")),
            "delta": _bd_delta_pct((d.get("bitcoin") or {}).get("pct")),
            "dir": _dir_of((d.get("bitcoin") or {}).get("pct")),
            "read": BITCOIN_READ,
            "learn": "bitcoin-200-day-rsi"})

    mkt = (pulse.get("market") or {}).get("total_mcap_usd")
    if isinstance(mkt, (int, float)):
        out.append({
            "key": "market", "label": "Whole market", "phone": False,
            "value": fmt_usd(mkt), "spark": "",
            "delta": _bd_delta_pct((d.get("market") or {}).get("pct")),
            "dir": _dir_of((d.get("market") or {}).get("pct")),
            "read": "Every coin combined. Rises with Bitcoin.",
            "learn": "total-market-cap"})

    etf = (pulse.get("etf_flows") or {}).get("btc") or {}
    net_m = etf.get("latest_net_usd_m")
    if isinstance(net_m, (int, float)):
        n, word = _etf_streak(etf.get("recent"), net_m)
        # D-3 / C-6c: the tile had a delta line only when a streak existed, so on most
        # days it carried none at all while whale flows carried one. A flow tile's
        # direction is a fact about every reading, not only a streak: inflow or outflow,
        # the session it is from, and what the session before it did.
        cls = "up" if net_m > 0 else ("down" if net_m < 0 else "")
        arrow = _ARROW_UP if net_m > 0 else (_ARROW_DN if net_m < 0 else "")
        dirword = "inflow" if net_m > 0 else ("outflow" if net_m < 0 else "flat")
        _rec = [r for r in (etf.get("recent") or [])
                if isinstance(r.get("net_usd_m"), (int, float))]
        prior = ""
        if len(_rec) >= 2:
            pm = _rec[-2]["net_usd_m"]
            prior = (f", {'+' if pm > 0 else ''}{fmt_usd(pm * 1_000_000)} "
                     f"the day before")
        streak = f"{_ordinal(n)} {word}, " if n else ""
        drow = (f'<div class="bd-delta {cls}">{arrow}{esc(dirword)}'
                f'<span class="bd-since">{esc(streak)}'
                f'{esc(us_date(etf.get("latest_date")) or "last trading day")}{esc(prior)}'
                f'</span></div>')
        out.append({
            "key": "etf", "label": "Spot ETF flows", "phone": True,
            # D-6: a flat session is "flat", not "$0".
            "value": (f"{'+' if net_m > 0 else ''}{fmt_usd(net_m * 1_000_000)}"
                      if net_m else "flat"),
            "dir": cls,
            "spark": _bd_spark([r.get("net_usd_m") for r in (etf.get("recent") or [])],
                               signed=True),
            "delta": drow,
            "read": "Money entering U.S. spot Bitcoin ETFs.",
            "learn": "spot-etf-flows"})

    vol = (flows or {}).get("volatile") or {}
    wnet = vol.get("net_usd")
    if isinstance(wnet, (int, float)) and _flows_have_data(flows):
        onto = wnet < 0
        out.append({
            "key": "whales", "label": "Whale flows", "phone": True,
            "value": fmt_usd(abs(wnet)),
            # C-6 asks for one sparkline per tile, in the label row. This carried a
            # "24h" badge instead, and the window it named is already in the tile foot
            # and in the delta line below ("24h net"). The series is signed, so it
            # scales to include zero and draws the crossing - which is the whole
            # question on a flows tile and cannot be read off a badge.
            "spark": _bd_spark([r.get("net_usd") for r in ((flows or {}).get("history") or [])],
                               signed=True),
            "dir": "down" if onto else "up",
            # K-6: the words ride beside the number every time, and the tile's headline
            # value is signed like every other flow figure on the site.
            "delta": f'<div class="bd-delta {"down" if onto else "up"}">'
                     f'{_ARROW_DN if onto else _ARROW_UP}'
                     f'{"onto exchanges" if onto else "off exchanges"}'
                     # "all coins" (4 October 2026): the Whale section's per-coin
                     # lines sum to this. The window is the file's own, never a
                     # hardcoded 24h over a widened 48-hour reading.
                     f'<span class="bd-since">'
                     f'{_win_phrase((flows or {}).get("window_hours", 24))} net, all coins'
                     f'</span></div>',
            "read": "Coins moving onto exchanges, often to sell.",
            "learn": "whale-exchange-flows"})

    _lv_val, _lv_sub, _lv_btc = leverage_figure(pulse)
    if _lv_val:
        out.append({
            "key": "leverage", "label": "Leverage", "phone": True,
            "value": _lv_val, "spark": "",
            "sub": _lv_sub,
            "delta": _bd_delta_pct((d.get("leverage") or {}).get("pct"), "open interest"),
            "read": "Borrowed money betting on price. Bigger swings.",
            "learn": "open-interest-funding"})

    st = (pulse.get("stables") or {}).get("total_usd")
    if isinstance(st, (int, float)):
        out.append({
            "key": "stables", "label": "Stablecoin supply", "phone": True,
            "value": fmt_usd(st),
            "spark": _bd_spark((pulse.get("stables") or {}).get("spark")),
            "delta": _bd_delta_pct((d.get("stables") or {}).get("pct")),
            "dir": _dir_of((d.get("stables") or {}).get("pct")),
            "read": "Dollars parked inside crypto, waiting.",
            "learn": "stablecoin-dry-powder"})

    fng = pulse.get("fng") or {}
    fv = fng.get("value")
    if isinstance(fv, (int, float)):
        band = esc(_fng_band(fv))      # the site's one band table, the one /learn prints (C-DONE point 7)
        fd = d.get("fng") or {}
        since = ""
        if isinstance(fd.get("prev"), (int, float)):
            pts = fd.get("points") or 0
            since = (f'<span class="bd-since">'
                     f'{"up" if pts > 0 else "down" if pts < 0 else "level"} from '
                     f'{fd["prev"]:g} yesterday</span>')
        out.append({
            "key": "fng", "label": "Crowd sentiment", "phone": True,
            "value": f"{fv:g}", "spark": "",
            "dir": _dir_of((d.get("fng") or {}).get("points")),
            "delta": f'<div class="bd-delta band"><span class="bd-dot"></span>{band}{since}</div>',
            "read": "Extremes mark turning points, not entries.",
            "learn": "fear-and-greed"})

    net = pulse.get("network") or {}
    fee = net.get("fastest_fee")
    if isinstance(fee, (int, float)):
        nd = d.get("network") or {}
        pts = nd.get("points")
        if pts is None:
            tail = ""
        elif pts == 0:
            tail = '<span class="bd-since">unchanged</span>'
        else:
            tail = f'<span class="bd-since">{pts:+g} sat/vB since yesterday</span>'
        out.append({
            "key": "network", "label": "Network", "phone": False,
            "value": f"{fee:g} sat/vB", "spark": "",
            "dir": _dir_of((d.get("network") or {}).get("points")),
            "delta": f'<div class="bd-delta flat">{esc(_fee_band(fee))}{tail}</div>',
            "read": "Cheap fees mean a quiet chain.",
            "learn": "network-fees"})
    return out


CM_DATA = None       # A-11: the day's Chart Master read, for the twelfth slot
CC_DATA = None       # set at build by living_tables.load()
CC_BUILT = set()     # which C-C tables actually built this run

_SER_PULSE = None    # set by board_tile_grid so tiles can draw their series
_SER_FLOWS = None


# A-18/A-10: the lead tile's read, authored, and now true of the tile as rendered - it
# draws the thirty days and the 200-day line (D-4 withheld this until the tile existed).
BITCOIN_READ_LONG = ("Nothing stretched, nothing broken. Thirty days below, "
                     "with the 200-day line for scale.")


def _lead_window(btc, days=30):
    """A-10: the last `days` of the series, and the dates that slice actually covers.

    The feed's spark is 64 points evenly spaced across its own window (Jun 19 to Sep 15
    today), so "30 days" is a slice of it, not the whole thing. The dates come from the
    window's ISO pair (D-9) rather than from counting back from today, so the caption
    names the span the points really cover."""
    import datetime as _dt
    sp = [v for v in (btc.get("spark") or []) if isinstance(v, (int, float))]
    sm = [v for v in (btc.get("spark_sma200") or []) if isinstance(v, (int, float))]
    w = btc.get("window") or {}
    try:
        a = _dt.date.fromisoformat(str(w.get("start_iso")))
        b = _dt.date.fromisoformat(str(w.get("end_iso")))
    except Exception:
        return (sp, sm, "", "")
    if len(sp) < 2:
        return (sp, sm, "", "")
    per = (b - a).days / (len(sp) - 1)
    n = max(2, min(len(sp), int(round(days / per)) + 1)) if per else len(sp)
    start = b - _dt.timedelta(days=round(per * (n - 1)))
    return (sp[-n:], sm[-n:] if len(sm) >= n else [],
            fmt_short_date(start.isoformat()), fmt_short_date(b.isoformat()))


def _lead_chart(btc, w=640, h=190):
    """A-10: the lead tile's chart. A filled area over the 30-day series, with the
    200-day average as a dashed line, labelled with its value. The fill takes its colour
    from the sign of the 30-day change, which is the same rule as the tile's own wash.

    No series, no chart - the tile keeps its number and its read rather than drawing an
    empty frame."""
    pts, sma, _d0, _d1 = _lead_window(btc)
    if len(pts) < 6:
        return ""
    vals = pts + [v for v in sma if isinstance(v, (int, float))]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pad = 16
    step = (w - pad * 2) / (len(pts) - 1)

    def _y(v):
        return h - 22 - ((v - lo) / span) * (h - 46)

    line = " ".join(f"{pad + i * step:.1f},{_y(v):.1f}" for i, v in enumerate(pts))
    up = pts[-1] >= pts[0]
    col = "var(--up-line)" if up else "var(--down-line)"
    area = (f'<polygon fill="{col}" fill-opacity="0.18" points="'
            f'{pad:.1f},{h-22:.1f} {line} {pad + (len(pts)-1)*step:.1f},{h-22:.1f}"></polygon>')
    dash, label = "", ""
    if len(sma) == len(pts) and isinstance(btc.get("sma200"), (int, float)):
        d = " ".join(f"{pad + i * step:.1f},{_y(v):.1f}" for i, v in enumerate(sma))
        dash = (f'<polyline fill="none" stroke="rgba(235,233,227,.45)" stroke-width="1.2" '
                f'stroke-dasharray="5 4" points="{d}"></polyline>')
        label = (f'<text x="{pad}" y="{_y(sma[-1]) - 7:.1f}" font-family="var(--mono)" '
                 f'font-size="11" fill="rgba(235,233,227,.62)">200-day average '
                 f'{esc(_price_fmt(btc["sma200"]))}</text>')
    return (f'<svg class="cb-leadchart" viewBox="0 0 {w} {h}" preserveAspectRatio="none" '
            f'role="img" aria-label="Thirty days of the Bitcoin price, low '
            f'{lo:,.0f}, high {hi:,.0f}, latest {pts[-1]:,.0f}, with the 200-day average.">'
            f'{area}{dash}'
            f'{_glow.line(line, "up" if up else "down", stretched=True)}'
            f'{_glow.marks(_glow.parse(line), pts, "up" if up else "down", stretched=True)}'
            f'{label}</svg>')


# SPRINT 9.5, move 4 (AUDIT.md 3.4: charts that read on a phone, 12 px minimum). A chart that draws its own labels
# is drawn twice: the wide geometry the page always had, and a narrow one, NARROW_W units wide with NARROW_FS-unit
# labels, so a label reads at about 13 px in the 297 px a chart card gives it at 375 (12.5 x 297 / 280). CSS shows
# the narrow one below 600 px and the wide one above; the hidden one is display:none, so a screen reader meets one.
NARROW_W = 280
NARROW_FS = 12.5


def both_geometries(fn, *a, **kw):
    """One chart in both geometries, as a pair of wrappers the stylesheet switches between."""
    wide = fn(*a, **kw)
    if not wide:
        return wide
    return f'<div class="rc-w">{wide}</div><div class="rc-n">{fn(*a, narrow=True, **kw)}</div>'


def _axis_price(v):
    """An axis label: whole dollars from $1,000 up (AUDIT.md 3.4 move 4), the desk's price format below."""
    return f"${v:,.0f}" if abs(v) >= 1000 else _price_fmt(v)


def _cm_axis(lo, hi, x0, x1, y0, y1, fmt, ticks=4, fs=10):
    """K-3: a y-axis and its gridlines, in the page's own tokens.

    The Board's lead chart is a shape without a scale, which is right for a tile beside
    a number. A page whose whole subject is the chart needs to say what the numbers are.
    """
    out, span = [], (hi - lo) or 1.0
    for i in range(ticks + 1):
        v = lo + span * i / ticks
        y = y1 - (v - lo) / span * (y1 - y0)
        out.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" '
                   f'stroke="var(--line)" stroke-width="1"></line>')
        out.append(f'<text x="{x0 - 6}" y="{y + fs * 0.35:.1f}" text-anchor="end" '
                   f'font-family="var(--mono)" font-size="{fs}" fill="var(--faint)">'
                   f'{esc(fmt(v))}</text>')
    return "".join(out)


def _cm_dates(window, x0, x1, y, n=3, fs=10):
    """Date ticks from the window the series already carries."""
    w = window or {}
    a, b = w.get("start"), w.get("end")
    if not (a and b):
        return ""
    out = [f'<text x="{x0}" y="{y}" font-family="var(--mono)" font-size="{fs}" '
           f'fill="var(--faint)">{esc(a)}</text>',
           f'<text x="{x1}" y="{y}" text-anchor="end" font-family="var(--mono)" '
           f'font-size="{fs}" fill="var(--faint)">{esc(b)}</text>']
    return "".join(out)


def cm_price_chart(btc, w=660, h=240, narrow=False, _svg_only=False):
    """K-3, chart one: the price over its window with the 50-day and 200-day averages.

    The golden cross the read keeps describing in prose, drawn. When the 50-day is above
    the 200-day the caption says so, because that is the whole reason both lines are on
    the chart.
    """
    pts = [v for v in (btc.get("spark") or []) if isinstance(v, (int, float))]
    s50 = [v for v in (btc.get("spark_sma50") or []) if isinstance(v, (int, float))]
    s200 = [v for v in (btc.get("spark_sma200") or []) if isinstance(v, (int, float))]
    if len(pts) < 6:
        return ""
    if not narrow and not _svg_only:
        return _cm_figure(cm_price_chart, btc, _cm_price_cap)
    fs = NARROW_FS if narrow else 10
    if narrow:
        w, h = NARROW_W, 230
    allv = pts + s50 + s200
    lo, hi = min(allv), max(allv)
    x0, x1, y0, y1 = (62 if narrow else 64), w - 12, 16, h - (36 if narrow else 34)
    step = (x1 - x0) / (len(pts) - 1)

    def _y(v):
        return y1 - (v - lo) / ((hi - lo) or 1.0) * (y1 - y0)

    def _poly(vals, stroke, width, dash=""):
        if len(vals) != len(pts):
            return ""
        d = " ".join(f"{x0 + i * step:.1f},{_y(v):.1f}" for i, v in enumerate(vals))
        da = f' stroke-dasharray="{dash}"' if dash else ""
        return (f'<polyline fill="none" stroke="{stroke}" stroke-width="{width}"{da} '
                f'stroke-linejoin="round" points="{d}"></polyline>')

    up = pts[-1] >= pts[0]
    _d = "up" if up else "down"
    _main = " ".join(f"{x0 + i * step:.1f},{_y(v):.1f}" for i, v in enumerate(pts))
    body = (_cm_axis(lo, hi, x0, x1, y0, y1, _axis_price, fs=fs)
            + _poly(s200, "var(--faint)", 1.2, "5 4")
            + _poly(s50, "var(--muted)", 1.2, "2 3")
            + _glow.line(_main, _d)
            + _glow.marks(_glow.parse(_main), pts, _d, scale=1.2)
            + _cm_dates(btc.get("window"), x0, x1, h - 10, fs=fs))
    return (f'<svg class="cm-chart" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="Bitcoin price with the 50-day and 200-day averages. '
            f'Low {lo:,.0f}, high {hi:,.0f}, latest {pts[-1]:,.0f}.">{body}</svg>')


def _cm_price_cap(btc):
    cross = btc.get("golden_cross")
    cap = ("The 50-day average is above the 200-day: what chartists call a golden cross."
           if cross else
           "The 50-day average is below the 200-day.")
    return (f'<figcaption class="cm-cap"><b>Bitcoin, with its 50-day and 200-day '
            f'averages.</b> {esc(cap)} Solid line is the price; the dashes are the '
            f'averages.</figcaption>')


def _cm_figure(svg_fn, data, caption_fn):
    """A chart-master figure: both geometries of the chart, and its caption once."""
    wide = svg_fn(data, _svg_only=True)
    if not wide:
        return ""
    return (f'<figure class="cm-fig"><div class="rc-w">{wide}</div><div class="rc-n">{svg_fn(data, narrow=True)}</div>'
            f'{caption_fn(data)}</figure>')


def cm_rsi_chart(btc, w=660, h=150, narrow=False, _svg_only=False):
    """K-3, chart two: the 14-day RSI against its 30 and 70 lines.

    ONE READING, NOT A SERIES, AND THE CHART SAYS SO. The desk stores rsi14 as a single
    number; there is no history behind it. Drawing a line through one point would be
    inventing 63 more, so this is a scale with a marker on it, which is what the number
    actually is: a position between two thresholds.
    """
    r = btc.get("rsi14")
    if not isinstance(r, (int, float)):
        return ""
    if not narrow and not _svg_only:
        return _cm_figure(cm_rsi_chart, btc, _cm_rsi_cap)
    fs = NARROW_FS if narrow else 10
    if narrow:
        w, h = NARROW_W, 140
    x0, x1, y0, y1 = (16 if narrow else 64), w - (16 if narrow else 12), 24 if narrow else 20, h - 40
    def _x(v):
        return x0 + (max(0.0, min(100.0, v)) / 100.0) * (x1 - x0)
    band = (f'<rect x="{_x(30):.1f}" y="{y0}" width="{_x(70) - _x(30):.1f}" '
            f'height="{y1 - y0}" fill="var(--line)" fill-opacity="0.35"></rect>')
    lines = "".join(
        f'<line x1="{_x(v):.1f}" y1="{y0}" x2="{_x(v):.1f}" y2="{y1}" '
        f'stroke="var(--faint)" stroke-width="1" stroke-dasharray="4 4"></line>'
        f'<text x="{_x(v):.1f}" y="{y1 + 14 + (fs - 10)}" text-anchor="middle" '
        f'font-family="var(--mono)" font-size="{fs}" fill="var(--faint)">{v}</text>'
        for v in (30, 70))
    ends = "".join(
        f'<text x="{_x(v):.1f}" y="{y1 + 14 + (fs - 10)}" text-anchor="{a}" '
        f'font-family="var(--mono)" font-size="{fs}" fill="var(--faint)">{v}</text>'
        for v, a in ((0, "start"), (100, "end")))
    col = "var(--down)" if r >= 70 else ("var(--up)" if r <= 30 else "var(--ink)")
    mark = (f'<line x1="{_x(r):.1f}" y1="{y0 - 4}" x2="{_x(r):.1f}" y2="{y1 + 4}" '
            f'stroke="{col}" stroke-width="2.5"></line>'
            f'<text x="{_x(r):.1f}" y="{y0 - 8}" text-anchor="middle" '
            f'font-family="var(--mono)" font-size="{max(12, fs)}" fill="{col}">{r:.1f}</text>')
    return (f'<svg class="cm-chart" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="The 14-day RSI is {r:.1f}, on a scale of 0 to 100 '
            f'with lines at 30 and 70.">{band}{lines}{ends}{mark}</svg>')


def _cm_rsi_cap(btc):
    r = btc.get("rsi14")
    where = ("above 70, which chartists read as overbought" if r >= 70
             else "below 30, which chartists read as oversold" if r <= 30
             else "between 30 and 70, the middle of its range")
    return (f'<figcaption class="cm-cap"><b>The 14-day RSI, one reading.</b> It sits '
            f'{esc(where)}. The desk holds today\u2019s figure and no history behind it, '
            f'so this is the scale and where today falls on it, not a line through '
            f'time.</figcaption>')


def _cm_lev_asset(lev):
    return next((x for x in ((lev or {}).get("assets") or [])
                 if str(x.get("symbol") or "").upper() == "BTC"), None)


def cm_leverage_chart(lev, w=660, h=200, narrow=False, _svg_only=False):
    """K-3, chart three: funding and open interest, with the venue in the title.

    Two series on one panel and two scales, so each axis belongs to one line and the
    chart says which. The venue is named because one exchange's book is not the market's,
    which is the same rule K-4's belt puts on the prose.
    """
    a = _cm_lev_asset(lev)
    if not a:
        return ""
    fh = [v for v in (a.get("funding_history_pct") or []) if isinstance(v, (int, float))]
    oh = [v for v in (a.get("oi_history_usd") or []) if isinstance(v, (int, float))]
    if len(fh) < 4 and len(oh) < 4:
        return ""
    if not narrow and not _svg_only:
        return _cm_figure(cm_leverage_chart, lev, _cm_lev_cap)
    fs = NARROW_FS if narrow else 10
    if narrow:
        w, h = NARROW_W, 210
    x0, x1, y0, y1 = (56 if narrow else 64), w - (50 if narrow else 64), 18, h - 34
    out = []
    if len(oh) >= 4:
        lo, hi = min(oh), max(oh)
        st = (x1 - x0) / (len(oh) - 1)
        d = " ".join(f"{x0 + i * st:.1f},"
                     f"{y1 - (v - lo) / ((hi - lo) or 1) * (y1 - y0):.1f}"
                     for i, v in enumerate(oh))
        out.append(f'<polygon fill="var(--muted)" fill-opacity="0.15" points="'
                   f'{x0:.1f},{y1:.1f} {d} {x1:.1f},{y1:.1f}"></polygon>')
        out.append(f'<polyline fill="none" stroke="var(--muted)" stroke-width="1.4" '
                   f'points="{d}"></polyline>')
        for v, anch, xx in ((hi, "end", x0 - 6), (lo, "end", x0 - 6)):
            yy = y1 - (v - lo) / ((hi - lo) or 1) * (y1 - y0)
            out.append(f'<text x="{xx}" y="{yy + fs * 0.35:.1f}" text-anchor="{anch}" '
                       f'font-family="var(--mono)" font-size="{fs}" '
                       f'fill="var(--faint)">{esc(fmt_usd(v))}</text>')
    if len(fh) >= 4:
        lo, hi = min(fh), max(fh)
        st = (x1 - x0) / (len(fh) - 1)
        d = " ".join(f"{x0 + i * st:.1f},"
                     f"{y1 - (v - lo) / ((hi - lo) or 1) * (y1 - y0):.1f}"
                     for i, v in enumerate(fh))
        _fd = _glow.direction(fh)      # its own window: first reading to last (Jack, 12 Oct)
        out.append(_glow.line(d, _fd))
        out.append(_glow.marks(_glow.parse(d), fh, _fd, scale=1.2))
        for v in (hi, lo):
            yy = y1 - (v - lo) / ((hi - lo) or 1) * (y1 - y0)
            out.append(f'<text x="{x1 + 6}" y="{yy + fs * 0.35:.1f}" '
                       f'font-family="var(--mono)" font-size="{fs}" '
                       f'fill="var(--faint)">{v * 1095:.0f}%</text>')
    venue = (a.get("venue") or "").strip() or "one venue"
    return (f'<svg class="cm-chart" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="Open interest and funding for Bitcoin on '
            f'{esc(venue)}.">{"".join(out)}</svg>')


def _cm_lev_cap(lev):
    venue = (_cm_lev_asset(lev).get("venue") or "").strip() or "one venue"
    return (f'<figcaption class="cm-cap"><b>{esc(venue)}, Bitcoin: open interest and '
            f'funding.</b> The filled area is open interest, read on the left; the green '
            f'line is the funding rate annualized, read on the right. One exchange\u2019s '
            f'book, not the market\u2019s.</figcaption>')


def _last_week_value(btc):
    """A-10: "this time last week", from the same series, or "" when it does not reach
    back a week."""
    import datetime as _dt
    sp = [v for v in (btc.get("spark") or []) if isinstance(v, (int, float))]
    w = btc.get("window") or {}
    try:
        a = _dt.date.fromisoformat(str(w.get("start_iso")))
        b = _dt.date.fromisoformat(str(w.get("end_iso")))
    except Exception:
        return ""
    if len(sp) < 2:
        return ""
    per = (b - a).days / (len(sp) - 1)
    back = int(round(7 / per)) if per else 0
    if back < 1 or back >= len(sp):
        return ""
    return _price_fmt(sp[-1 - back])


def pct_text(v, dp=1):
    """UX-16 (C-8). A reading that rounds to nothing is written as nothing: 0.0%, with
    no sign. "-0.0%" is an artefact of a float and a format string, and on a stablecoin
    page it rendered in red, which told the reader a peg had broken when it had not."""
    if v is None:
        return ""
    if round(float(v), dp) == 0:
        return f"{0:.{dp}f}%"
    return f"{float(v):+.{dp}f}%"


def pct_class(v, dp=1):
    """Neutral grey at zero, so the colour agrees with the number."""
    if v is None or round(float(v), dp) == 0:
        return "chip-flat"
    return "chip-up" if float(v) > 0 else "chip-down"


# ---- UX-16 (C-8): venue names --------------------------------------------------
# The feeds hand over "coinbase institutional", "bitfinex", "bybit". Lower-case is how
# an API writes a key, not how a name is spelled, and a reader who knows these venues
# reads the lower-case as a mistake. The map is small and explicit because these are
# names and a name is not something to infer; anything not on it gets its first letters
# raised and nothing else, so an unknown venue is never renamed, only tidied.

# The name table lives in venues.py so whale_flows and the page cannot spell an
# exchange two ways (4 October 2026).
from venues import VENUE_NAMES, fix_names as _fix_venue_names  # noqa: E402

_VENUE_SMALL = {"and", "of", "the"}


def venue_name(s):
    t = " ".join(str(s or "").split())
    if not t:
        return ""
    hit = VENUE_NAMES.get(t.lower())
    if hit:
        return hit
    out = []
    for n, w in enumerate(t.split(" ")):
        if any(c.isupper() for c in w) or (n and w.lower() in _VENUE_SMALL):
            out.append(w)
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


# CR-2 over UX-16, for one tile. C-7 made the whole tile the link to its explainer,
# which is right for "Dry powder" and wrong for the one tile that is a coin: a reader
# tapping the Bitcoin price wants Bitcoin, not a glossary entry. The band's own "How to
# read the Board" link is what C-7 left standing for the explainers, so nothing is lost.
TILE_COIN = {"bitcoin": "btc"}


def _tile_link(t, learn_href):
    """UX-16 (C-7). "Explained" appeared nine times on one band, which is eight times
    more than it said anything. The tile itself is the link now: an anchor stretched
    over the card, carrying the name of what it explains for a reader who cannot see
    the tile it covers. The band keeps one visible link, "How to read Markets"."""
    label = (t.get("label") or t.get("key") or "this number").replace("&middot;", "-")
    coin = TILE_COIN.get((t.get("key") or "").lower())
    if coin:
        return (f'<a class="bd-tile-a" href="/coins/{esc(coin)}">'
                f'<span class="sr-only">{esc(label)}: the coin page</span></a>')
    return (f'<a class="bd-tile-a" href="{esc(learn_href(t))}">'
            f'<span class="sr-only">How to read {esc(label)}</span></a>')


# board_tile_grid, the old tile, retired 7 October 2026 (Program 5 Sprint 2): every tile on
# the site is drawn by tile.render, and the home page's Board is home.board.

WHALE_WAITING = "waiting for a $50M or larger move in a volatile coin onto or off an exchange"


def _flows_have_data(flows):
    """Does the whale feed have a reading, or a window it could not fill?

    THE FAKE-ZERO RULE (CLAUDE.md P3, "never a fake zero"). On the 01:06Z build
    flows.json came back with by_asset [] and inflow, outflow and net all 0, and
    every surface bound to it published that as fact: a "$0" Whale flows tile
    reading "off exchanges", and a Since yesterday row saying exchange balances
    fell by -$0. Neither is true. Nothing was measured. A day with genuinely no
    qualifying transfer would still carry per-asset rows, so an empty by_asset
    with zeroed totals is an ABSENT reading, and every whale surface omits itself
    rather than print a zero it did not observe.
    """
    if not flows or flows.get("example"):
        return False
    if flows.get("by_asset"):
        return True
    vol = flows.get("volatile") or {}
    return bool((vol.get("inflow_usd") or 0) or (vol.get("outflow_usd") or 0))


def flow_words(net):
    """K-6: ONE CONVENTION for an exchange flow, on every tile, chart, row and table.

    The site used two at once. The tiles printed an unsigned amount with the direction
    in words, "$307.6M net off exchanges", while the by-asset chart, the 13-week trend
    and the exchange table printed signed numbers in which a minus means onto. So the
    same movement appeared as a positive number on one surface and a negative one on
    the next, and the morning build's stablecoin tile printed "-$255.4M net stablecoins
    onto exchanges" with the direction hardcoded under a value that was already saying
    it with its sign.

    The convention, stated once and used everywhere: OFF EXCHANGES IS POSITIVE AND
    GREEN, ONTO EXCHANGES IS NEGATIVE AND RED, and the words ride beside the number
    every time. A reader should never have to know which surface they are on to know
    which way the coins went.

    Returns (amount, words, cls). A missing reading returns (None, None, None) so the
    caller can say so rather than print a zero, which is the fake-zero rule.
    """
    if not isinstance(net, (int, float)):
        return (None, None, None)
    if net == 0:
        return ("0", "no net movement", "flat")
    onto = net < 0
    return (("-" if onto else "+") + fmt_usd(abs(net)),
            "onto exchanges" if onto else "off exchanges",
            "down" if onto else "up")


def stable_net(s):
    """SPRINT B, B1: a stablecoin board's net in THE convention (positive = off exchanges). New snapshots carry net_usd;
    one written before Sprint B carries only net_buying_power_usd, the same fact with the opposite sign."""
    s = s or {}
    if isinstance(s.get("net_usd"), (int, float)):
        return s["net_usd"]
    bp = s.get("net_buying_power_usd")
    return -bp if isinstance(bp, (int, float)) else None


def stable_flow_words(net):
    """SPRINT B, B1 (supersedes Sprint 9.1's inverted stablecoin sign): ONE CONVENTION. `net` is in the convention
    (positive = off exchanges, negative = onto), so this is flow_words. Callers get the number from stable_net()."""
    return flow_words(net)


def flow_tag(net):
    """B1: a flow figure with its direction word beside it, for tables and cells: "+$201.1M off", "-$100.0M onto".
    A true zero says "none"; a missing reading says "no reading"."""
    if not isinstance(net, (int, float)):
        return "no reading"
    if net == 0:
        return "none"
    return f"{'+' if net > 0 else '-'}{fmt_usd(abs(net))} {'off' if net > 0 else 'onto'}"


def flow_kind_sums(flows):
    """B1: (stablecoin net, volatile net) summed from the By exchange rows, or None when the snapshot has no rows."""
    rows = (flows or {}).get("by_exchange_kind")
    if not rows:
        return None
    sums = {"stablecoins": 0, "volatile": 0}
    for r in rows:
        if r.get("kind") in sums and isinstance(r.get("net_usd"), (int, float)):
            sums[r["kind"]] += r["net_usd"]
    return sums["stablecoins"], sums["volatile"], len(rows)


def flows_assert(flows):
    """B1: THE BUILD ASSERTION. The Whale Watch stablecoin tile equals the sum of the stablecoin rows in the By exchange
    table, and the volatile tile equals the volatile rows (each row is rounded to the dollar, so the tolerance is one
    dollar a row). Returns the problems found; the page prints a warning and draws the ROWS' figures, so a tile that
    disagrees with its table cannot reach a reader."""
    k = flow_kind_sums(flows)
    if not k:
        return []
    st, vo, n = k
    probs = []
    tile_s, tile_v = stable_net((flows or {}).get("stablecoins")), ((flows or {}).get("volatile") or {}).get("net_usd")
    if isinstance(tile_s, (int, float)) and abs(tile_s - st) > n + 1:
        probs.append(f"stablecoin tile {tile_s} != by-exchange stablecoin rows {st}")
    if isinstance(tile_v, (int, float)) and abs(tile_v - vo) > n + 1:
        probs.append(f"volatile tile {tile_v} != by-exchange volatile rows {vo}")
    return probs


def _flow_big(v, words=None):
    """D-6: the big number on a flows panel. Same law as the cells: a true zero says so
    in words, a missing reading says the feed carried none, and "$0" is neither.
    `words` is the sign convention (flow_words for volatile assets, stable_flow_words for
    stablecoins)."""
    words = words or flow_words
    if not isinstance(v, (int, float)):
        return '<span class="mut" style="font-size:.5em">no reading in 24h</span>'
    if v == 0:
        return '<span class="mut" style="font-size:.5em">no exchange-size moves in 24h</span>'
    # K-6: signed, so the number says which way before the words do.
    return esc(words(v)[0] or fmt_usd(v))


def _flow_cell(v):
    """D-6: a flows table cell. Whale Watch counts exchange-size moves only, so a true
    zero means none that big moved, which is a fact and reads as "none". A missing
    reading is not a zero and shows nothing at all. "$0" is neither of those things."""
    if not isinstance(v, (int, float)):
        return '<span class="mut">no reading</span>'
    return "none" if v == 0 else esc(fmt_usd(v))


def _flows_asof(flows):
    """D-11: one as-of line per surface, in ET, and it says plainly when the reading is
    not current rather than letting the page imply it is."""
    hrs, when, state = flows_age(flows)
    if state == "gone":
        return ("No reading in the last 24 hours. Whale Alert's feed did not answer; "
                "the numbers below are the last the desk holds.")
    if state == "stale":
        return f"Last reading {esc(when)}. Not a reading of the last 24 hours."
    return f"As of {esc(when)}."


def _ww_rows(flows):
    """C-18: Whale Watch as two rows on a phone. The diverging chart is the reading at
    1440 and 380px of it on a 390 screen, so the phone gets the same two facts as text -
    the assets that actually moved, largest first - and the chart is hidden by CSS. Built
    from the same by_asset the chart draws, so the two cannot disagree."""
    rows = [r for r in ((flows or {}).get("by_asset") or [])
            if isinstance(r.get("net_usd"), (int, float)) and r.get("net_usd")]
    if not rows:
        return ""
    rows.sort(key=lambda r: -abs(r["net_usd"]))
    out = []
    for r in rows[:2]:
        amt, words, cls = flow_words(r["net_usd"])
        out.append(f'<div class="ww-row"><span class="ww-sym">{esc(r.get("symbol") or "")}'
                   f'</span><span class="ww-net {cls}">{esc(amt or "")}</span>'
                   f'<span class="bd-src">{esc(words or "")}</span></div>')
    return f'<div class="ww-rows">{"".join(out)}</div>'


def flows_age(flows):
    """D-11: how old the whale file is, and what the card may therefore say.

    whale_flows.py keeps the committed file when its fetch fails, so on a failed day the
    card would show yesterday's moves under "last 24 hours" and print "none" as a fact
    about today. Returns (hours, as_of_et, state) where state is "fresh", "stale" or
    "gone". A stale zero is not a fact about today, so the "none" arms go with it."""
    import datetime as _dt
    dt = _utc_dt((flows or {}).get("generated_utc") or "")
    if not dt:
        return (None, "", "gone")
    hrs = (_dt.datetime.now(_dt.timezone.utc) - dt).total_seconds() / 3600
    when = f'{fmt_short_date(dt.astimezone(_ET).strftime("%Y-%m-%d"))}, {_et_clock(dt)}'
    if hrs > 24:
        return (hrs, when, "gone")
    if hrs > 6:
        return (hrs, when, "stale")
    return (hrs, _et_clock(dt), "fresh")


def _bd_ww_chart(flows, allow_none=True):
    """Artboard 1 module 6: diverging bars, one row per asset, centre axis.
    Rows come from whatever `by_asset` actually holds. The mockup draws four
    (BTC, ETH, USDT, SOL); the live feed some days carries one. Drawing the
    missing three at zero would be a picture of data we do not have, so the
    chart draws the rows that exist and the caption says how many."""
    if not _flows_have_data(flows):
        return ""
    rows = [r for r in ((flows or {}).get("by_asset") or [])
            if isinstance(r.get("inflow_usd"), (int, float))
            or isinstance(r.get("outflow_usd"), (int, float))]
    if not rows:
        return ""
    rows = sorted(rows, key=lambda r: (r.get("inflow_usd") or 0) + (r.get("outflow_usd") or 0),
                  reverse=True)[:6]
    peak = max(max([v for v in (r.get("inflow_usd"), r.get("outflow_usd"))
                    if isinstance(v, (int, float))] or [0]) for r in rows) or 1
    W, AX, LAB, ARM = 640, 330, 60, 260
    row_h, top = 36, 8
    H = top + row_h * len(rows) + 6
    parts = [f'<line x1="{AX}" y1="4" x2="{AX}" y2="{H - 4}" stroke="var(--line)" '
             f'stroke-width="1"></line>']
    aria = []
    for i, r in enumerate(rows):
        y = top + i * row_h
        cy = y + 9
        sym = str(r.get("symbol") or "?")[:5]
        # D-6 / punch item 4, the standing law. Two different things were both printing
        # "$0". An ABSENT arm became zero through `or 0` and drew a number the feed never
        # reported. A TRUE zero - and Whale Watch has real ones, because it only counts
        # exchange-size moves, so "nothing that big moved off" is a fact - was printed as
        # "$0", which reads as a measurement of nothing rather than as none. An absent arm
        # now draws and says nothing; a true zero says "none", which is what it means.
        inf = r.get("inflow_usd")
        outf = r.get("outflow_usd")
        parts.append(f'<text x="{LAB}" y="{cy + 4}" font-family="var(--mono)" font-size="12" '
                     f'font-weight="700" fill="var(--ink)" text-anchor="end">{esc(sym)}</text>')
        said = []
        if inf == 0 and allow_none:
            parts.append(f'<text x="{AX - 10}" y="{cy + 4}" font-family="var(--mono)" '
                         f'font-size="11.5" fill="var(--muted)" text-anchor="end">none'
                         f'</text>')
        if isinstance(inf, (int, float)) and inf:
            wi = max(2, round(inf / peak * ARM))
            parts.append(f'<rect x="{AX - 2 - wi}" y="{y}" width="{wi}" height="12" rx="4" '
                         f'fill="var(--down)"></rect>')
            parts.append(f'<text x="{AX - 10 - wi}" y="{cy + 4}" font-family="var(--mono)" '
                         f'font-size="11.5" fill="var(--muted)" text-anchor="end">'
                         f'{esc(fmt_usd(inf))}</text>')
            said.append(f"{fmt_usd(inf)} onto exchanges")
        elif inf == 0:
            said.append("none onto exchanges")
        if outf == 0 and allow_none:
            parts.append(f'<text x="{AX + 10}" y="{cy + 4}" font-family="var(--mono)" '
                         f'font-size="11.5" fill="var(--muted)">none</text>')
        if isinstance(outf, (int, float)) and outf:
            wo = max(2, round(outf / peak * ARM))
            parts.append(f'<rect x="{AX + 2}" y="{y}" width="{wo}" height="12" rx="4" '
                         f'fill="var(--up)"></rect>')
            parts.append(f'<text x="{AX + 10 + wo}" y="{cy + 4}" font-family="var(--mono)" '
                         f'font-size="11.5" fill="var(--muted)">{esc(fmt_usd(outf))}</text>')
            said.append(f"{fmt_usd(outf)} off")
        elif outf == 0:
            said.append("none off")
        aria.append(f"{sym}: " + (", ".join(said) if said
                                  else "no exchange-size moves reported"))
    return (f'<div class="bd-scroll"><svg class="bd-chart" width="{W}" height="{H}" '
            f'viewBox="0 0 {W} {H}" role="img" aria-label="Exchange flows over the last 24 '
            f'hours. {esc("; ".join(aria))}.">{"".join(parts)}</svg></div>')


def _bd_since_rows(tiles, deltas, pulse, flows):
    """Module 6 right: the largest moves and band crossings, capped at four.
    Built only from deltas that exist; with nothing to say the card is omitted."""
    d, rows = deltas or {}, []
    fd = d.get("fng") or {}
    if isinstance(fd.get("prev"), (int, float)):
        now_v = ((pulse or {}).get("fng") or {}).get("value")
        a, b = _fng_band(fd["prev"]), _fng_band(now_v)
        pts = fd.get("points") or 0
        if a and b and a != b:
            rows.append((f"Sentiment crossed into {b}", f"{fd['prev']:g} to {now_v:g}",
                         "up" if pts > 0 else "down", abs(pts) + 100))
        elif pts:
            rows.append(("Sentiment " + ("rose" if pts > 0 else "fell"),
                         f"{fd['prev']:g} to {now_v:g}", "up" if pts > 0 else "down", abs(pts)))
    vol = (flows or {}).get("volatile") or {}
    wnet = vol.get("net_usd")
    if isinstance(wnet, (int, float)) and _flows_have_data(flows):
        onto = wnet < 0
        rows.append((f"Exchange balances {'rose' if onto else 'fell'}",
                     f"{'+' if onto else '-'}{fmt_usd(abs(wnet))}",
                     "down" if onto else "up", 60))
    etf = ((pulse or {}).get("etf_flows") or {}).get("btc") or {}
    n, word = _etf_streak(etf.get("recent"), etf.get("latest_net_usd_m"))
    if n:
        inflow = (etf.get("latest_net_usd_m") or 0) > 0
        rows.append((f"ETF streak {'extended' if n > 2 else 'started'}",
                     f"{n} days {'in' if inflow else 'out'}", "up" if inflow else "down", 50))
    for key, name in (("bitcoin", "Bitcoin"), ("market", "Whole market"),
                      ("leverage", "Leverage"), ("stables", "Stablecoin supply")):
        pct = (d.get(key) or {}).get("pct")
        if isinstance(pct, (int, float)) and abs(pct) >= 0.1:
            rows.append((f"{name} {'rose' if pct > 0 else 'fell'}", _bd_pct(pct),
                         "up" if pct > 0 else "down", abs(pct)))
    nd = d.get("network") or {}
    if nd.get("points") == 0:
        fee = ((pulse or {}).get("network") or {}).get("fastest_fee")
        rows.append(("Fees unchanged", f"{fee:g} sat/vB", "flat", 0.05))
    if not rows:
        return ""
    rows.sort(key=lambda r: -r[3])
    html = "".join(f'<div class="bd-kv"><span>{esc(t)}</span>'
                   f'<span class="v {c}">{esc(v)}</span></div>' for t, v, c, _ in rows[:4])
    # C-7: this was its own card carrying one line of content and a sentence about how
    # it was computed (G-9 bans the second). The rows are the thing worth having, so
    # they go inside the brief card, which had 260px of nothing under its text.
    return (f'<div class="bd-since-list">'
            f'<span class="bd-label">Since yesterday, on Markets</span>'
            f'<div class="bd-since-rows">{html}</div></div>')


def board_summary_line(pulse, deltas, flows):
    """C-D: a deterministic one-line read of the day, from the deltas and band
    crossings the Board already computed. NOT written by anything: it is assembled
    from numbers, in a fixed order, so the same inputs always produce the same
    sentence and it can never say something the tiles do not.

    Returns "" when the day has nothing to report rather than reaching for filler."""
    bits = []
    d = deltas or {}
    b = (d.get("bitcoin") or {}).get("pct")
    if isinstance(b, (int, float)):
        bits.append(f"Bitcoin {'up' if b >= 0 else 'down'} {abs(b):.1f}% since yesterday")
    fd = d.get("fng") or {}
    if isinstance(fd.get("prev"), (int, float)):
        now_v = ((pulse or {}).get("fng") or {}).get("value")
        a, c = _fng_band(fd["prev"]), _fng_band(now_v)
        if a and c and a != c:
            bits.append(f"sentiment crossed from {a.lower()} into {c.lower()}")
    etf = ((pulse or {}).get("etf_flows") or {}).get("btc") or {}
    n, word = _etf_streak(etf.get("recent"), etf.get("latest_net_usd_m"))
    if n:
        bits.append(f"ETF flows in their {_ordinal(n)} {word}")
    vol = (flows or {}).get("volatile") or {}
    if _flows_have_data(flows) and isinstance(vol.get("net_usd"), (int, float)):
        # The window is the snapshot's, never a hardcoded "24 hours" over a widened read.
        bits.append(f"{fmt_usd(abs(vol['net_usd']))} "
                    f"{'onto' if vol['net_usd'] < 0 else 'off'} exchanges in "
                    f"{_win_phrase((flows or {}).get('window_hours', 24))}")
    if not bits:
        return ""
    line = bits[0][0].upper() + bits[0][1:]
    if len(bits) > 1:
        line += ", " + ", ".join(bits[1:-1] + [("and " + bits[-1])]) if len(bits) > 2 \
            else ", and " + bits[1]
    return line + "."


def _brief_label(ed):
    """N-5: the brief is "Today's" only when it is dated today.

    Yesterday's 7:31 PM brief ran all day under "Today's Board brief" while its own
    headline said the Senate votes "tomorrow" - a vote that had already happened. The
    card is labelled by its date: today's is "Today's Board brief", yesterday's is
    "Yesterday's Board brief", and anything older is named by its weekday, so the label
    can never outrun the read."""
    import datetime as _dt
    d = _utc_dt(ed.get("published_utc") or ed.get("date") or "")
    if not d:
        return "The Brief"
    day = d.astimezone(_ET).date()
    today = _build_now().astimezone(_ET).date()
    if day == today:
        return "Today\u2019s Brief"
    if day == today - _dt.timedelta(days=1):
        return "Yesterday\u2019s Brief"
    return f"The Brief, {day.strftime('%A')}"


def _bd_brief_card(ed, summary="", since=""):
    """Today's Board brief: the day's edition, rendered as the lead card. Returns ""
    when there is no fresh edition, and the Edition card then spans the row."""
    if not ed:
        return ""
    paras = []
    for src in (ed.get("dek"), ed.get("bottom_line"), ed.get("key_fact")):
        t = (src or "").strip()
        if t and t not in paras:
            paras.append(t)
        if len(paras) == 2:
            break
    if not paras:
        return ""
    # THE HEADLINE IS THE TITLE'S HOOK, not the dek. Artboard 1 draws a two-line
    # serif headline over two body paragraphs; this desk's deks run to 490
    # characters, which rendered as an eight-line wall of 34px serif and buried the
    # two paragraphs under it. The hook after the slot name is the one field written
    # to be read as a headline.
    hl = (ed.get("title") or "").split(":", 1)[-1].strip()
    if not hl:
        hl = (ed.get("dek") or "").strip()
    body = ""
    if summary:
        body += f'<p class="bd-sum">{esc(summary)}</p>'
    body += "".join(f"<p>{esc(p)}</p>" for p in paras[:1])
    return (f'<div class="bd-card bd-brief bd-span2">'
            f'<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">'
            f'<span class="bd-eyebrow">{_brief_label(ed)}</span>'
            f'<span class="bd-stamp">{esc(fmt_when(ed))}</span>'
            f'<span class="bd-badge ok">Verified</span></div>'
            f'<div class="bd-brief-hl">{esc(hl)}</div>{body}{since}'
            f'<div class="bd-brief-foot"><span class="bd-by">GoCheckMyCrypto.</span>'
            f'<a class="bd-more" href="/articles/{esc(ed["slug"])}.html">Read the full brief</a>'
            f'</div></div>')


def _bd_edition_card(items, tiles, ed, flows_for_edition=None, span_full=False):
    """The Evening Edition card. Its list is built from the Edition's own data:
    real tile count, real story count for today, real correction count. A row whose
    number cannot be counted is left out rather than guessed."""
    now = _build_now()
    today = now.date().isoformat()
    live = [i for i in (items or []) if not i.get("example") and not _is_wrap(i)]
    todays = [i for i in live if (i.get("published_utc") or "")[:10] == today]
    rows = [("Markets at the close", f"{len(tiles)} tiles")]
    if todays:
        rows.append(("Checked stories", f"{len(todays)} today"))
    if _flows_have_data(flows_for_edition):
        rows.append(("Whale Watch, 24h", "1 chart"))
    corr = sum(1 for i in live if i.get("corrected"))
    rows.append(("Corrections, if any", f"{corr}" if corr else "none"))
    kv = "".join(f'<div class="bd-kv"><span>{esc(k)}</span>'
                 f'<span class="v">{esc(v)}</span></div>' for k, v in rows)
    cta = (f'<a class="bd-btn" href="/articles/{esc(ed["slug"])}.html">Read tonight\'s Edition</a>'
           if ed else '<a class="bd-btn" href="/bottom-line.html">Past editions</a>')
    tail = ('<a class="bd-more" href="/bottom-line.html">Past editions</a>' if ed else "")
    span = " bd-span2" if span_full else ""
    return (f'<div class="bd-card bd-ed{span}">'
            f'<div style="display:flex;flex-direction:column;gap:10px">'
            f'<span class="bd-eyebrow">The Evening Brief</span>'
            f'<div class="bd-h3" style="font-size:24px">One read a day, at {esc(_et_from_utc_hhmm(EVENING_SLOT_UTC))}</div>'
            f'<p class="bd-read" style="font-size:15px">The day\'s checked stories and the '
            f'closing numbers on Markets in a single newspaper-style page. No hype, no paid '
            f'promotion, no sponsored coins.</p>'
            f'<div class="bd-ed-list"><span class="bd-label">In tonight\'s Brief</span>'
            f'{kv}</div></div>'
            f'<div class="bd-cta">{cta}{tail}</div></div>')


def _bd_outlet(src):
    """Just the outlet: "Reuters", not "Reuters: the whole headline". source_label is
    built for a citation list under an article and returns the article title; a card
    footer needs the masthead name and nothing else."""
    from urllib.parse import urlparse
    url = (src.get("url") if isinstance(src, dict) else src) or ""
    if not isinstance(url, str) or not url.startswith("http"):
        name = (src.get("name") or src.get("outlet") or "") if isinstance(src, dict) else ""
        return name.strip()
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if host in OUTLETS:
        return OUTLETS[host]
    bare = host.removesuffix(".com").removesuffix(".org").removesuffix(".io")
    return bare.rsplit(".", 1)[-1].replace("-", " ").title() if bare else ""


# THE CADENCE, SAID ON THE PAGE (Jack, 4 October 2026), so a quiet day reads as a
# choice and not as downtime. V-13's copy freeze is lifted for these lines only.
CADENCE_LINE = ("One checked story a day, in the evening, Eastern time. "
                "More only when news breaks.")
EDITION_HOLD = os.path.join(SITE, "data", "edition_hold.json")


def _edition_hold():
    """What the last evening Edition decided, written by autopilot.edition_choice."""
    try:
        return json.load(open(EDITION_HOLD, encoding="utf-8"))
    except Exception:
        return {}


# THE NEWS PAGE'S CADENCE LINE (Jack's words, 5 October 2026, program section 9). The home
# page keeps CADENCE_LINE until Sprint 2 builds it; /news states the wire path.
# Jack, 14 October 2026 (Program 8): the Brief runs morning and evening, so the line says so.
NEWS_CADENCE_LINE = "The Brief, every morning and evening."


def cadence_line(text=None):
    return f'<p class="ed-cadence">{esc(text or CADENCE_LINE)}</p>'


WIRE_JSON = os.path.join(SITE, "data", "wire.json")
NARRATIVE_JSON = os.path.join(SITE, "data", "narrative.json")
MORNING_JSON = os.path.join(SITE, "data", "morning.json")


def publish_narrative(w, path=None):
    """THE NARRATIVE LINE (Sprint 1b item 2): published at /data/narrative.json with its
    own stamp and the readings it was written from. Nothing renders it until Sprint 2 draws
    the band; this proves it exists. Returns the line, or "" when there is none."""
    try:
        rec = json.load(open(path or NARRATIVE_JSON, encoding="utf-8"))
    except Exception:
        return ""
    if not str(rec.get("line") or "").strip():
        return ""
    w(os.path.join("data", "narrative.json"), json.dumps(rec, indent=1))
    print(f"narrative: {rec['line']} ({rec.get('by')}, {rec.get('written_et')})")
    return rec["line"]


def _wire_et(utc):
    d = _utc_dt(utc or "")
    return d.astimezone(_ET).strftime("%-I:%M %p ET on %b %-d") if d else ""


def wire_block(wire=None):
    """THE WIRE ON /news (Jack, 5 October 2026; program sections 3 and 7). The day's ranked
    clusters as a numbered list: the desk's one line, the Board reading it touches, the
    source count, the primary-source mark, the link, the badge on the checked item and the
    wire mark on the rest, the source and the stamp on every item, and one line under the
    list saying what a wire line is and is not. No icons, no gradients. "" with no wire."""
    if wire is None:
        try:
            wire = json.load(open(WIRE_JSON, encoding="utf-8"))
        except Exception:
            return ""
    try:
        return _wire_block(wire)
    except Exception as e:
        print(f"::warning::news: the wire did not render ({type(e).__name__}: {e})")
        return ""


def _wire_block(wire):
    items = (wire or {}).get("items") or []
    if not items:
        return ""
    note = (wire or {}).get("checked") or {}
    rows = []
    for w in items:
        links = w.get("links") or []
        lead = links[0] if links else {}
        checked = note and note.get("id") == w.get("id")
        if checked and note.get("source"):
            # the checked item links what its note names (8 October 2026)
            lead = next((l for l in links if l.get("url") == note["source"]),
                        {"url": note["source"], "outlet": note.get("outlet")})
        mark = (f'<span class="badge verified">{esc(note.get("badge"))}</span>' if checked
                else '<span class="wl-mark">Reported</span>')
        reading = (f'<span class="wl-reads">Related data: {esc(__import__('wire').reading_label(w["board_reading"]))}</span>'
                   if w.get("board_reading") else "")
        n = int(w.get("source_count") or 0)
        bits = []
        if lead.get("url"):
            bits.append(f'<a href="{esc(lead["url"])}" rel="noopener">'
                        f'{esc(lead.get("outlet") or "Source")}</a>')
        bits.append(f'{n} source{"" if n == 1 else "s"}')
        if w.get("primary"):
            bits.append('<span class="wl-primary">Primary source</span>')
        stamp = _wire_et(w.get("reported_utc")) or (wire or {}).get("ranked_et") or ""
        if stamp:
            bits.append(f'<span class="bd-stamp">{esc(stamp)}</span>')
        note_html = ""
        if checked:
            note_html = (f'<p class="wl-note">{esc(note.get("says"))} '
                         f'{esc(note.get("unconfirmed"))}</p>')
        rows.append(f'<li class="wl-i"><div class="wl-top">{mark}{reading}</div>'
                    f'<p class="wl-line">{esc(w.get("line"))}</p>{note_html}'
                    f'<p class="wl-meta">{" &middot; ".join(bits)}</p></li>')
    ranked, refreshed = (wire or {}).get("ranked_et"), (wire or {}).get("refreshed_et")
    st = f"Ranked {ranked}" if ranked else ""
    if refreshed and refreshed != ranked:
        st += f"; sources re-counted {refreshed}"
    what = (wire or {}).get("what_a_wire_line_is") or ""
    return (f'<section class="bd-mod wl" aria-label="The day\'s stories, ranked">'
            f'<div class="bd-sec"><div class="bd-sec-l">'
            f'<span class="bd-eyebrow">Ranked by the desk</span>'
            f'<h2 class="bd-h2">The day\'s stories</h2></div>'
            f'<span class="bd-stamp">{esc(st)}</span></div>'
            f'<ol class="wl-list">{"".join(rows)}</ol>'
            f'<p class="wl-what">{esc(what)}</p></section>')


def dark_line(items, hold, now):
    """"Nothing cleared the bar today." with the date, written ONLY once today's Edition
    slot has run (the hold file carries today's Eastern date) and the day published
    nothing. A morning build, or any build before the slot, prints nothing, so it never
    says a day failed that has not happened yet."""
    today = now.astimezone(_ET).date()
    if (hold or {}).get("edition_date") != today.isoformat():
        return ""
    for i in items or []:
        if i.get("example") or _is_wrap(i) or not i.get("verdict"):
            continue
        d = _utc_dt(i.get("published_utc") or "")
        if d and d.astimezone(_ET).date() == today:
            return ""
    return (f'<p class="ed-dark">Nothing cleared the bar today. '
            f'<span class="bd-stamp">{esc(today.strftime("%A, %B %-d, %Y"))}</span></p>')


def _bd_news_cards(items, n=4, max_age_hours=24):
    """Module 7. The newest published stories, each with its sources line.

    N-5, two rules, both about what a reader is looking at on the front page:

    ONE EVENT, ONE CARD. The 3:32 PM and 5:02 PM Senate stories were both on the
    homepage grid at once - the same vote, twice, as if two things had happened. The
    desk's own dedupe.same_event decides; the newer card stays.

    NOTHING OLDER THAN A DAY. A story that has been on the grid since the day before
    last is not news desk, it is archive, and it is how headlines carrying "tomorrow"
    outlive the day the word meant. Age is measured against the newest item rather than
    the wall clock, the same reference current_bottom_line uses, so two builds of one
    commit cannot differ.
    """
    import datetime as _dt
    pool = [i for i in (items or []) if not i.get("example") and not _is_wrap(i)
            and not i.get("superseded_by")]
    newest = None
    for i in pool:
        d = _utc_dt(i.get("published_utc") or "")
        if d and (newest is None or d > newest):
            newest = d
    live, kept = [], []
    for i in pool:
        d = _utc_dt(i.get("published_utc") or "")
        # AN ITEM WITH NO PARSEABLE DATE IS NEVER ON THIS LANE. The age test read
        # "if newest and d and too old: skip", so an item whose date could not be
        # parsed failed the `d` clause and was KEPT: two stories from 12 July sat on
        # the front page under "Checked stories" on 21 September, beside two from this
        # week. The lane is a claim about what is new, and an item this desk cannot
        # date is not a thing it can make that claim about.
        if not d:
            continue
        if newest and (newest - d) > _dt.timedelta(hours=max_age_hours):
            continue
        # same_event takes titles and key facts, not items. The first cut passed the
        # dicts and a bare except swallowed the TypeError, so the dedupe silently never
        # ran and both Senate stories stayed on the grid.
        if any(dedupe.same_event(i.get("title") or "", i.get("key_fact") or "",
                                 k.get("title") or "", k.get("key_fact") or "")
               for k in kept):
            continue
        kept.append(i)
        live.append(i)
        if len(live) >= n:
            break
    if not live:
        return ""
    # K-2: WHEN THE LANE RUNS THIN IT DOES NOT REACH BACK. Fewer than two stories inside
    # 48 hours means the desk has had a quiet day, and a quiet day is a true thing to
    # show; padding the lane with last week's stories is how two 12 July items came to
    # sit under "Checked stories" in September. The Wire's newest lines go underneath
    # instead: they are dated, they are today's, and they say what the desk did.
    thin = ""
    _48 = [i for i in live
           if newest and (newest - _utc_dt(i.get("published_utc") or ""))
           <= _dt.timedelta(hours=48)]
    if len(_48) < 2:
        try:
            _wr = _wire_rows(items)[:3]
        except Exception:
            _wr = []
        if _wr:
            thin = ('<div class="bd-card nx-thin"><span class="bd-label">'
                    'From the wire</span><ul class="nx-wire">' + "".join(
                        f'<li><span class="bd-stamp">'
                        f'{esc(r["t"].astimezone(_ET).strftime("%-I:%M %p"))} ET</span>'
                        f'<a href="{r["href"]}">{esc(r["text"])}</a></li>'
                        for r in _wr) + '</ul></div>')
    cards = []
    for i in live:
        srcs = []
        for src in (i.get("sources") or []):
            lab = _bd_outlet(src)
            if lab and lab not in srcs:
                srcs.append(lab)
            if len(srcs) == 3:
                break
        # C-9: the sources line rendered at 17px, larger than the summary above it.
        src = (f'<span class="bd-src nx-src">Sources: {esc(", ".join(srcs))}</span>'
               if srcs else "")
        read = (i.get("dek") or i.get("key_fact") or "").strip()
        read_html = (f'<span class="bd-read nx-read">{esc(read)}</span>'
                     if read else "")
        cards.append(
            f'<a class="bd-card" href="/articles/{esc(i["slug"])}.html" '
            f'style="text-decoration:none">'
            f'<span class="bd-cardtop">'
            f'{verdict_badge(i.get("verdict"), i)}'
            f'<span class="bd-stamp">{esc(fmt_when(i))}</span></span>'
            f'<span class="bd-h3 nx-h">{esc(i.get("title") or "")}</span>'
            f'{read_html}{src}</a>')
    return f'<div class="bd-cards4">{"".join(cards)}{thin}</div>'


# The Edition's slot. Directive v2 cut the composed Edition from three a day to
# one and kept the evening slot, because it is the one that lands on time: over
# 09-05 to 09-07 it was the only slot inside 45 minutes of its cron. This is the
# cron in crypto-news-brief.yml, and the two must move together.
EVENING_SLOT_UTC = "23:08"        # the schedule, in UTC; rendered on the ET clock


def _learn_read_min(slug):
    """Read time from the explainer's own word count at 220 wpm. Derived from the
    real page, never typed in by hand, so it cannot drift from the copy. Returns
    None when the page has no body function here, and the card then omits the line
    rather than printing a guess."""
    import explainers as _ex
    fn = getattr(_ex, slug.replace("-", "_") + "_body", None)
    if not fn:
        return None
    try:
        words = len(re.sub(r"<[^>]+>", " ", fn()).split())
    except Exception:
        return None
    return max(1, round(words / 220)) if words else None


# Which Board tile each existing explainer teaches. C2 ships eight explainers with
# `board_tile` in their own front matter and replaces this map.
_LEARN_TILE = {"cold-storage": "Custody", "crypto-tax": "Tax",
               "onchain-flows": "Whale flows", "counterfeit-devices": "Custody"}


def _bd_learn_cards(tiles, n=4):
    """Module 8. Four of the eight TILE explainers, in Board order.

    This module's heading is "Every tile has a plain-language explainer", and until
    C2 shipped there were no tile explainers, so it rendered the four standing guides
    instead: cold storage, tax, on-chain flows, counterfeit devices. None of those is
    a Board tile, so the heading and the cards contradicted each other on the live
    page. Now that C2 exists the cards are tile explainers and the two agree. The
    guides still have their own tier on /learn.

    Ordered by the tiles actually on the Board today, so a tile the feed dropped does
    not send a reader to an explainer for a number the page is not showing.
    """
    by_tile = {e.get("board_tile"): e for e in load_explainers()}
    picks = []
    for t in tiles:
        ex = by_tile.get(next((k for k, v in _TILE_KEY.items() if v == t.get("key")), None))
        if ex:
            picks.append((t["label"], ex))
        if len(picks) >= n:
            break
    if not picks:
        return ""
    cards = "".join(
        f'<a class="bd-card" href="/learn/{esc(ex["slug"])}.html" style="text-decoration:none">'
        f'<span class="bd-label">{esc(label)}</span>'
        f'<span class="bd-h3">{esc(ex.get("title") or "")}</span>'
        f'<span class="bd-read">{esc(ex.get("meta_description") or "")}</span>'
        + (f'<span class="bd-stamp">{esc(ex["read_time"])} read</span>'
           if ex.get("read_time") else "") + '</a>'
        for label, ex in picks)
    return f'<div class="bd-cards4">{cards}</div>'


def _ledger_url():
    import explainers as _ex
    return getattr(_ex, "LEDGER_STORE", "/cold-storage.html")


COLD_EYEBROW = "Keep it off the exchange"
COLD_TITLE = "Cold storage, chosen on criteria, not hype"
COLD_INTRO = ("If you hold more than you would be fine losing, the coins should not live on "
              "an exchange. We judge hardware wallets on the things that matter: open-source "
              "firmware, breach history, recovery, and price. We link only to the maker, and "
              "we say so.")
COLD_OPT_LABEL = "Meets the criteria"
COLD_OPT_NAME = "Ledger"
COLD_OPT_TEXT = ("Read the breach history page before you decide. Buy from the maker, never "
                 "a marketplace listing.")
COLD_OPT_CTA = "Buy direct from Ledger"
COLD_DISCLOSURE = ("Disclosure: we earn a commission if you buy through these links. Your "
                   "price does not change. Buy only from the manufacturer, never a "
                   "marketplace listing.")


def _bd_cold_storage():
    """Module 9. C5 ships this properly; C1 renders it with the Ledger option only,
    per the 2026-09-13 ruling that removed the Trezor box. The disclosure line is
    as written in the spec and is not conditional on how many options show."""
    return (
        '<div class="bd-card" style="padding:22px 24px 20px;gap:12px">'
        '<div class="bd-sec-l">'
        f'<span class="bd-eyebrow">{COLD_EYEBROW}</span>'
        f'<span class="bd-h2" style="font-size:20px">{COLD_TITLE}</span></div>'
        '<div class="bd-cold">'
        f'<p class="bd-read" style="font-size:15px">{COLD_INTRO}</p>'
        f'<div class="bd-opt"><span class="bd-label">{COLD_OPT_LABEL}</span>'
        f'<div class="bd-h3">{COLD_OPT_NAME}</div>'
        f'<p class="bd-read">{COLD_OPT_TEXT}</p>'
        f'<a class="bd-pill" href="{esc(_ledger_url())}" rel="sponsored nofollow noopener" '
        f'target="_blank">{COLD_OPT_CTA}</a></div>'
        '</div>'
        f'<p class="bd-disc">{COLD_DISCLOSURE}</p></div>')


def _coin_cold_storage():
    """The coin page's cold-storage card (Program 7, Sprint 6.4): the same copy as the
    Board's, in the new look. The words come from the COLD_* constants above, so the two
    cards cannot drift apart."""
    return (
        '<section class="cn-cold" aria-label="Cold storage">'
        f'<span class="cn-eyebrow">{COLD_EYEBROW}</span>'
        f'<h2 class="cn-h">{COLD_TITLE}</h2>'
        f'<p class="cn-cold-p">{COLD_INTRO}</p>'
        f'<div class="cn-cold-opt"><span class="lab">{COLD_OPT_LABEL}</span>'
        f'<h3 class="cn-cold-n">{COLD_OPT_NAME}</h3>'
        f'<p class="cn-cold-p">{COLD_OPT_TEXT}</p>'
        f'<a class="cn-cold-cta" href="{esc(_ledger_url())}" rel="sponsored nofollow noopener" '
        f'target="_blank">{COLD_OPT_CTA}</a></div>'
        f'<p class="cn-cold-d">{COLD_DISCLOSURE}</p></section>')


# ---- C2: the explainer pages --------------------------------------------------
# Artboard 3. Eight pages at /learn/<slug>, one per Board tile, built from the
# markdown in learn/. THE COPY IS FINAL: this code renders it and never edits it.
# The one exception is on the record: ruling 0.4 changed 04's transfer threshold
# from $1 million to $50 million because whale_flows.FALLBACK_MIN_USD says
# 50_000_000, and that edit is in the markdown itself, not applied here.
#
# The live block reads the SAME pulse.json the Board reads, bound to the tile named
# in the page's own front matter, so an explainer can never quote a number the
# homepage disagrees with: there is one source and one formatter for both.
LEARN_DIR = os.path.join(HERE, "learn")

# front matter board_tile -> the key board_tiles() uses.
_TILE_KEY = {"bitcoin": "bitcoin", "market": "market", "etf_flows": "etf",
             "whale_flows": "whales", "leverage": "leverage",
             "stablecoins": "stables", "sentiment": "fng", "network": "network"}

_LIVE_RX = re.compile(r"^\[LIVE FROM THE BOARD:.*\]\s*$", re.M)
_BACK_RX = re.compile(r"^\[Back to Markets\]\s*$", re.M)


def _md_inline(t):
    """Bold, italic and links only. These files use nothing else, and a general
    markdown engine would be a dependency plus a licence to render whatever a future
    file happens to contain."""
    t = esc(t)
    t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", t)
    return t


def parse_explainer(path):
    """Front matter plus body. Returns None for a file without both."""
    raw = open(path, encoding="utf-8").read()
    parts = raw.split("---", 2)
    if len(parts) < 3:
        return None
    meta = {}
    for line in parts[1].splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    meta["body"] = parts[2]
    meta["file"] = os.path.basename(path)
    slug = (meta.get("slug") or "").strip("/")
    meta["slug"] = slug.split("/")[-1] if slug else ""
    return meta if meta["slug"] and meta.get("title") else None


def reviewed_line(iso):
    """'Last reviewed November 25, 2026' from a page's own record (its front matter, or explainers.EXPLAINERS), or ''
    when the record carries no date. C-DONE point 7 (Jack, 24 November 2026): every explainer says when it was last
    read against the site as it runs. The date is set by hand when the page is read, never by the build."""
    try:
        d = _dtmod.date.fromisoformat(str(iso or "").strip())
    except ValueError:
        return ""
    return f"Last reviewed {d.strftime('%B')} {d.day}, {d.year}"


def _with_reviewed(body, slug):
    """A standalone explainer's body with its 'Last reviewed' line before the page's last section closes."""
    import explainers
    line = reviewed_line(next((e.get("reviewed") for e in explainers.EXPLAINERS if e["slug"] == slug), ""))
    i = body.rfind("</section>")
    if not line or i < 0:
        return body
    return body[:i] + f'<p class="data-stamp lx-reviewed">{esc(line)}</p>' + body[i:]


def load_explainers():
    if not os.path.isdir(LEARN_DIR):
        return []
    out = []
    for f in sorted(os.listdir(LEARN_DIR)):
        if not f.endswith(".md"):
            continue
        m = parse_explainer(os.path.join(LEARN_DIR, f))
        if m:
            out.append(m)
    return out


def _explainer_html(body, tile_live, related_html):
    """Markdown to HTML for exactly the shapes these files use: h1, h2, paragraphs,
    the two bracket slots, and the closing italic note."""
    body = _LIVE_RX.sub("\x00LIVE\x00", body)
    body = _BACK_RX.sub("\x00BACK\x00", body)
    out, buf = [], []

    def flush():
        if buf:
            txt = " ".join(x.strip() for x in buf).strip()
            if txt:
                out.append(f"<p>{_md_inline(txt)}</p>")
            buf.clear()

    in_related = False
    for line in body.splitlines():
        st = line.strip()
        if st == "\x00LIVE\x00":
            flush(); out.append(tile_live); continue
        if st == "\x00BACK\x00":
            flush(); continue                      # the action row is rendered below
        if st.startswith("# "):
            flush(); continue                      # the h1 is rendered from front matter
        if st.startswith("## "):
            flush()
            head = st[3:].strip()
            # "Related on Markets" becomes the bound three-card module, so its own
            # hand-written paragraphs are dropped rather than duplicated beneath it.
            if head.lower().startswith("related on markets"):
                in_related = True
                continue
            in_related = False
            out.append(f'<h2 class="lx-h2">{esc(head)}</h2>')
            continue
        if in_related:
            continue
        if not st:
            flush(); continue
        buf.append(st)
    flush()
    html = "\n".join(out)
    # The closing italic disclaimer is the desk's standing note, rendered as such.
    html = html.replace("<p><em>This page is education, not advice. Do your own research.</em></p>",
                        '<p class="lx-nfa">This page is education, not advice. '
                        'Do your own research.</p>')
    return html + related_html


def _tile_live_block(tile, pulse):
    """Artboard 3's "Live from Markets" card, bound to this page's tile. With no
    tile value there is no card: an explainer still reads correctly without it, and a
    live block with nothing live in it is the placeholder rule 5 forbids."""
    if not tile:
        return ""
    cls = "up" if "up" in (tile.get("delta") or "") else (
        "down" if "down" in (tile.get("delta") or "") else "")
    # C-13: the note reads "Free public market data, computed with standard formulas at
    # build time; sentiment from alternative.me..." - a methods note, which G-9 keeps off
    # the page. The SOURCES in it are worth naming; how they were computed is not.
    # C-DONE point 7: the card names the source of ITS tile and that section's own read (it named three sources on
    # every page and the prices' read whatever the tile)
    _src, _sec = TILE_SOURCES.get(tile.get("key") or "", ("", None))
    _read = ((pulse or {}).get("sections_utc") or {}).get(_sec) if _sec else ""
    asof = f"as of {_snap_stamp_et(_read)}" if _snap_stamp_et(_read or "") else _ticker_built(pulse)
    return (
        f'<div class="bd-card lx-live">'
        f'<div class="bd-cardtop"><span class="lx-live-lab">Live from Markets</span>'
        f'<span class="bd-badge dat">{esc(tile["label"])}</span></div>'
        f'<div class="lx-live-row"><span class="lx-live-v {cls}">{esc(tile["value"])}</span>'
        f'<span class="bd-read" style="font-size:15px">{esc(tile["read"])}</span></div>'
        f'{tile.get("delta") or ""}'
        f'<div class="bd-brief-foot"><span class="bd-stamp lx-live-src">{esc(asof)}'
        + (f', {esc(_src)}' if _src else "") + '</span>'
        f'<a class="bd-more" href="/pulse.html" style="white-space:nowrap">'
        f'See it on Markets</a></div></div>')


def _related_block(meta, tiles_by_key, by_slug):
    """Three tiles that move with this one, from the page's own related_tiles."""
    want = [t.strip() for t in (meta.get("related_tiles") or "").split(";") if t.strip()]
    cards = []
    for name in want[:3]:
        key = _TILE_KEY.get(name)
        tile = tiles_by_key.get(key) if key else None
        ex = by_slug.get(key)
        if not tile and not ex:
            continue
        label = tile["label"] if tile else (ex.get("board_tile") or name)
        title = ex["title"] if ex else f"{label}, explained"
        blurb = (ex.get("meta_description") if ex else (tile or {}).get("read")) or ""
        href = f'/learn/{ex["slug"]}.html' if ex else "/pulse.html"
        rt = (ex.get("read_time") or "") if ex else ""
        cards.append(
            f'<a class="bd-card" href="{esc(href)}" style="text-decoration:none">'
            f'<span class="bd-label">{esc(label)}</span>'
            f'<span class="bd-h3">{esc(title)}</span>'
            f'<span class="bd-read">{esc(blurb)}</span>'
            + (f'<span class="bd-stamp">{esc(rt)} read</span>' if rt else "") + '</a>')
    if not cards:
        return ""
    return (f'<section class="bd-mod lx-related">'
            f'<div class="bd-sec"><div class="bd-sec-l">'
            f'<span class="bd-eyebrow">Related on Markets</span>'
            f'<h2 class="bd-h2" style="font-size:22px">Three tiles that move with this one'
            f'</h2></div></div>'
            f'<div class="bd-cards3">{"".join(cards)}</div></section>')


def render_explainer(meta, pulse, flows, items, dateline, tiles_by_key, by_tilekey):
    tile = tiles_by_key.get(_TILE_KEY.get(meta.get("board_tile") or ""))
    live = _tile_live_block(tile, pulse)
    related = _related_block(meta, tiles_by_key, by_tilekey)
    dek = ""
    m = re.search(r"^\*(.+?)\*$", meta["body"], re.M)
    if m:
        dek = m.group(1).strip()
        meta["body"] = meta["body"].replace(m.group(0), "", 1)
    ed = current_bottom_line(items)
    brief_link = (f'<a class="bd-more" href="/articles/{esc(ed["slug"])}.html">'
                  f'Read today\'s Brief</a>' if ed else "")
    body = f"""<main class="wrap narrow lx"><article class="page">
  <div class="lx-meta"><span class="bd-eyebrow">{esc(task_name("learn"))}</span>
    <span class="bd-stamp">{esc(meta.get("byline") or "")}</span>
    <span class="bd-stamp">{esc((tile or {}).get("label") or meta.get("board_tile") or "")} tile</span>
    <span class="bd-stamp">{esc(meta.get("read_time") or "")}</span>
    {f'<span class="bd-stamp">{esc(reviewed_line(meta.get("last_reviewed")))}</span>' if reviewed_line(meta.get("last_reviewed")) else ""}</div>
  <h1 class="lx-h1">{esc(meta["title"])}</h1>
  {f'<p class="lx-dek">{_md_inline(dek)}</p>' if dek else ""}
  {_explainer_html(meta["body"], live, "")}
  <div class="lx-actions"><a class="bd-btn" href="/pulse.html">Back to Markets</a>
    {brief_link}</div>
</article></main>
<div class="wrap">{related}</div>"""
    return shell(meta["title"], meta.get("meta_description") or "", "Learn", body, dateline,
                 path=f"/learn/{meta['slug']}.html")


# ---- S-F: phone shell, install, share ------------------------------------------
# A sticky bottom tab bar on phones, a manifest that installs properly, and a service
# worker that caches THE SHELL ONLY.
#
# WHAT THE WORKER MUST NEVER CACHE, and why it is worth being explicit in code rather
# than in a comment on a policy page: scores, inactives, weather and the board are the
# whole product, and a stale score served from a cache is worse than no score. The
# worker matches the stylesheet, the fonts and the icons, and nothing else. It never
# touches /site/data, never an HTML page, and never anything that could carry a
# person's own state, because there is no per-person state on this site to carry.

TAB_BAR = [
    # SPRINT 9.5: five tabs, Jack's October 16 names: Why it moved, Markets, Big movers, Whale Watch,
    # Brief (NAMES.md section 6, AUDIT.md 3.4 move 5). News, Charts, Storylines and Learn sit in the
    # footer on a phone. Each tab reads its name from NAMES; the Brief's tab is the short "Brief".
    ("why", "M4 5h12v8H9l-3 3v-3H4zM7 8h6M7 10.5h4"),          # a speech card
    ("markets", "M3 15l4-6 3 4 3-7 4 9"),                     # a series
    ("movers", "M4 16V9M10 16V4M16 16v-5"),                   # bars
    ("flows", "M3 12c3-5 11-5 14 0M6 12v3M10 12v4M14 12v3"),  # flows
    ("brief", "M5 3h10v14H5zM8 7h4M8 10h4M8 13h3"),           # the brief
]
# The tab bar's own labels: the section's name from NAMES, except where five tabs need the short
# form ("The Brief" is "Brief" on a tab).
TAB_LABEL = {"brief": "Brief"}


def tab_bar(active_path=""):
    """The phone tab bar (below 700 px; it replaces the top row there). Hidden above the
    breakpoint in CSS rather than built twice. The current tab is marked by a bar above it,
    a heavier label and aria-current, never by colour alone."""
    here = nav_group(active_path)
    out = []
    for key, d in TAB_BAR:
        task, _brand, href = NAMES[key]
        task = TAB_LABEL.get(key, task)
        on = " on" if key == here else ""
        cur = ' aria-current="page"' if key == here else ""
        out.append(
            f'<a class="tb-item{on}" href="{esc(href)}"{cur}>'
            f'<svg viewBox="0 0 20 20" aria-hidden="true" width="20" height="20">'
            f'<path d="{d}" fill="none" stroke="currentColor" stroke-width="1.6" '
            f'stroke-linecap="round" stroke-linejoin="round"></path></svg>'
            f'<span>{esc(task)}</span></a>')
    return (f'<nav class="tabbar" aria-label="Sections">{"".join(out)}</nav>')


SERVICE_WORKER = """/* GoCheckMyCrypto service worker: the shell, and nothing else.
   The Board, the whale flows and the Edition are the product. A stale price served
   from a cache is worse than no price, so this caches the stylesheet, the fonts and
   the icons, and never an HTML page, never /site/data, never anything else. */
const SHELL = 'gcmc-shell-%(v)s';
const ASSETS = %(assets)s;
self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks =>
    Promise.all(ks.filter(k => k !== SHELL).map(k => caches.delete(k)))
  ).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== self.location.origin) return;
  /* Only the shell. Anything that is or could become data goes to the network. */
  if (!ASSETS.includes(u.pathname)) return;
  e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
});
"""

SW_REGISTER = ("<script>if('serviceWorker' in navigator){window.addEventListener('load',"
               "function(){navigator.serviceWorker.register('/sw.js').catch(function(){});"
               "});}</script>")


# ---- C-A: the Board, v2 ---------------------------------------------------------
# Every tile that has a real series opens to one, with the period net under it.
#
# WHY "vs last week" IS NOT HERE YET, and this is the whole care of the item. The
# series in pulse.json are NOT daily. BTC's 64 points span Jun 18 to Sep 14, which is
# 88 days: about 1.4 days a point. Counting back seven points would name a figure from
# ten days ago and call it last week. The dated snapshots are the honest source for
# week-over-week and there is one of them today, so the comparison ships when there are
# eight, and the series and the period net ship now.
#
# Two tiles have no series at all: whole market and network carry only a current
# reading. They render no chart rather than a flat line through one point.

TILE_SERIES = {
    "bitcoin":  ("assets", "spark", "price"),
    "stables":  ("stables", "spark", "supply"),
    "fng":      ("fng", "history", "index"),
    "etf":      ("etf", "recent", "net flow"),
    "leverage": ("leverage", "funding", "funding"),
    "whales":   ("flows", "history", "net flow"),
}


def _span_label(n_days):
    """A-19: a caption for a daily series the feed labels with no window. Same wording
    as _win_label so two tiles never describe the same span differently."""
    if n_days < 2:
        return ""
    if n_days < 14:
        return f"{n_days} days"
    if n_days < 60:
        return f"{round(n_days / 7)} weeks"
    if n_days < 350:
        return f"{round(n_days / 30)} months"
    return f"{round(n_days / 365)} year" + ("s" if round(n_days / 365) != 1 else "")


def _record_series(pulse, name, min_pts=6):
    """A-19: a tile's series from the daily record D-1 keeps, using the "c" values -
    each day's close. This is what finally gives Whole market, Network and Leverage a
    sparkline, from the desk's own numbers rather than a source that does not publish
    one. Returns (values, window_label) or (None, "").

    Fewer than six points is not a shape, so it draws nothing rather than a line through
    two dots; the record fills in a day at a time."""
    rows = [r for r in (((pulse or {}).get("daily") or {}).get(name) or [])
            if isinstance(r, dict) and isinstance(r.get("c"), (int, float))]
    if len(rows) < min_pts:
        return (None, "")
    rows.sort(key=lambda r: r.get("d") or "")
    lab = _win_label({"start_iso": rows[0].get("d"), "end_iso": rows[-1].get("d")})
    return ([r["c"] for r in rows], lab)


def _series_for(key, pulse, flows):
    """The tile's real history and the window the feed says it covers. Returns
    (values, window_label) or (None, "")."""
    p, f = pulse or {}, flows or {}
    if key == "bitcoin":
        a = _btc(p)
        return (a.get("spark") or None), _win_label(a.get("window"))
    if key == "stables":
        s = p.get("stables") or {}
        return (s.get("spark") or None), _win_label(s.get("window"))
    if key == "fng":
        s = p.get("fng") or {}
        return (s.get("history") or None), _win_label(s.get("window"))
    if key == "etf":
        r = ((p.get("etf_flows") or {}).get("btc") or {}).get("recent") or []
        vals = [x.get("net_usd_m") for x in r if isinstance(x.get("net_usd_m"), (int, float))]
        lab = ""
        if r:
            # same rule as _win_label: a duration, not a date range (C-6e)
            lab = _win_label({"start": r[0].get("date", ""), "end": r[-1].get("date", "")})
        return (vals or None), lab
    if key == "leverage":
        lv = (p.get("leverage") or {}).get("assets") or []
        h = (lv[0] if lv else {}).get("funding_history_pct") or []
        if h:
            return h, ""
        return _record_series(p, "leverage")
    if key == "market":
        return _record_series(p, "market")
    if key == "network":
        return _record_series(p, "network")
    if key == "whales":
        h = f.get("history") or []
        vals = [x.get("net_usd") for x in h if isinstance(x.get("net_usd"), (int, float))]
        return (vals or None), ""
    return None, ""


def _win_date(t):
    """The feeds label windows three different ways: "Jun 19" (no year), "31 Aug 2026",
    and ISO. Parse all three; a year-less label takes the build's year."""
    import datetime as _dt
    t = str(t or "").strip()
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%b %d %Y", "%d %B %Y"):
        try:
            return _dt.datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    for fmt in ("%b %d", "%d %b"):
        try:
            d = _dt.datetime.strptime(t, fmt).date()
            return d.replace(year=_build_now().year)
        except ValueError:
            pass
    return None


def _win_label(w):
    """C-6(e): the period caption beside Explained, as a DURATION ("30 days"), not a
    date range. "31 Aug 2026 to 14 Sep 2026" is 26 characters and wrapped the tile foot
    onto a second line, which pushed the read out of a 214px tile and clipped it. The
    span is the fact worth carrying; the endpoints are on the tile page."""
    if not (isinstance(w, dict) and w.get("start") and w.get("end")):
        return ""
    # D-9: prefer the unambiguous dates. The display labels carry no year, so a
    # year-long window read "Sep 16 to Sep 15" and its span computed as negative - which
    # is why this returned nothing for the stablecoins tile rather than "12 months".
    a = str(w.get("start_iso") or w["start"])
    b = str(w.get("end_iso") or w["end"])
    # The stables window reads "Sep 15 to Sep 14", which is the feed wrapping a year
    # boundary wrong. A label that reads backwards is worse than none.
    if a == b:
        return ""
    da, db = _win_date(a), _win_date(b)
    if da and db:
        n = (db - da).days
        if n < 1:
            return ""
        if n < 14:
            return f"{n} day{'' if n == 1 else 's'}"
        if n < 60:
            return f"{round(n / 7)} weeks"
        if n < 350:
            return f"{round(n / 30)} months"
        return f"{round(n / 365)} year" + ("s" if round(n / 365) != 1 else "")
    return ""


def _series_svg(vals, w=300, h=64, kind=""):
    """The Board's line. Art direction pass, and the direction is a correctness rule.

    COLOUR BY WHERE IT SITS, NOT WHERE IT WALKED. This coloured on pts[-1] >= pts[0] -
    the direction of travel - which is right for a price and wrong for anything signed.
    A whale-flow series can end higher than it started while sitting deep in outflow,
    and the old rule painted that green. On a signed series the fact is which side of
    zero the latest reading is on, so that is what the colour says, and the zero line is
    drawn so the reader can see the crossing rather than take the colour on trust.

    A price or a supply keeps direction-of-travel colouring: there is no zero to cross.
    """
    pts = [v for v in vals if isinstance(v, (int, float))]
    if len(pts) < 6:
        return ""
    signed = kind in ("net flow", "funding")
    lo, hi = min(pts), max(pts)
    if signed:
        lo, hi = min(lo, 0.0), max(hi, 0.0)      # zero is always in frame
    span = (hi - lo) or 1.0
    step = w / (len(pts) - 1)

    def _y(v):
        return h - 4 - ((v - lo) / span) * (h - 12)

    d = " ".join(f"{i*step:.1f},{_y(v):.1f}" for i, v in enumerate(pts))
    # each chart is colored by its own window, first reading to last (Jack, 12 October)
    _sd = _glow.direction(pts)
    up = _sd == "up"
    col = {"up": "var(--up-line)", "down": "var(--down-line)"}.get(_sd, "var(--ink)")
    zero = ""
    if signed and lo < 0 < hi:
        zero = (f'<line x1="0" y1="{_y(0):.1f}" x2="{w}" y2="{_y(0):.1f}" '
                f'stroke="var(--line)" stroke-width="1"></line>')
    # A faint area under the line, so the shape reads at 96px as well as at 300.
    area = (f'<polygon fill="{col}" fill-opacity="0.10" '
            f'points="0,{h-2:.1f} {d} {w:.1f},{h-2:.1f}"></polygon>')
    return (f'<svg class="bd-chart tile-series" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" role="img" aria-label="Series of {len(pts)} '
            f'readings, low {lo:.4g}, high {hi:.4g}, latest {pts[-1]:.4g}'
            f'{", crossing zero" if zero else ""}.">'
            f'{area}{zero}'
            f'{_glow.line(d, _sd, width=2.5)}'
            f'{_glow.marks(_glow.parse(d), pts, _sd, scale=0.8)}</svg>')


def _period_net(vals, kind):
    pts = [v for v in vals if isinstance(v, (int, float))]
    if len(pts) < 2:
        return ""
    a, b = pts[0], pts[-1]
    if kind in ("index",):
        return f"{b - a:+.0f} over the period"
    if a == 0:
        return ""
    return f"{((b - a) / abs(a)) * 100:+.1f}% over the period"


def tile_series_block(key, pulse, flows):
    """The series under a tile. Omitted entirely when the tile has no real history."""
    vals, win = _series_for(key, pulse, flows)
    if not vals:
        return ""
    svg = _series_svg(vals, kind=(TILE_SERIES.get(key) or ("", "", ""))[2])
    if not svg:
        return ""
    # C-6(b): the meta line is gone everywhere, not only on the homepage tiles.
    # "N readings" describes the dataset (G-8 bans it outright) and the period percent
    # was a percent change of a signed series wherever the series crosses zero. The
    # window the feed actually covers survives; it is a fact about the reading.
    return (f'<div class="tile-ser">{svg}'
            + (f'<span class="bd-stamp">{esc(win)}</span>' if win else "")
            + '</div>')


# ---- C-B: your coins, on this device only --------------------------------------
# A pinned-coins row at the top of the Board. The choice lives in this browser's
# localStorage and NOWHERE else: no account, no cookie sent to a server, no sync, and
# nothing logged. That is not a nicety, it is the family's no-PII law, and the row says
# so in its own words so a reader does not have to take it on trust.
#
# If storage is unavailable, the row hides itself rather than degrading into a
# server-side feature.

WATCHLIST_JS = """<script>(function(){
  var KEY='gcmc_coins', row=document.querySelector('[data-watchlist]');
  if(!row) return;
  var store=null;
  try{ localStorage.setItem('__t','1'); localStorage.removeItem('__t'); store=localStorage; }
  catch(e){ row.hidden=true; return; }          /* no storage, no row */
  function get(){ try{ return JSON.parse(store.getItem(KEY)||'[]'); }catch(e){ return []; } }
  function set(v){ try{ store.setItem(KEY, JSON.stringify(v.slice(0,8))); }catch(e){} }
  function paint(){
    var picked=get();
    /* C-3: the pin marks the coin in the ticker. Nothing is duplicated and nothing
       extra renders when the list is empty - the ticker is the ticker either way. */
    document.querySelectorAll('.markets .tick[data-sym]').forEach(function(t){
      t.classList.toggle('pinned', picked.indexOf(t.getAttribute('data-sym'))>-1);
    });
    row.querySelectorAll('[data-pick]').forEach(function(b){
      var on = picked.indexOf(b.getAttribute('data-pick'))>-1;
      b.setAttribute('aria-pressed', String(on));
    });
  }
  /* CR-1: the filter. A hundred buttons need one; it hides, never reorders, so a
     coin does not move under the finger reaching for it. */
  var filt = row.querySelector('.wl-filter');
  if (filt) {
    filt.addEventListener('input', function(){
      var q = (filt.value || '').trim().toLowerCase();
      row.querySelectorAll('[data-pick]').forEach(function(b){
        var sym = (b.getAttribute('data-pick') || '').toLowerCase();
        var nm = b.getAttribute('data-name') || '';
        b.hidden = !!q && sym.indexOf(q) < 0 && nm.indexOf(q) < 0;
      });
    });
  }
  row.addEventListener('click', function(e){
    var b=e.target.closest('[data-pick]'); if(!b) return;
    var s=b.getAttribute('data-pick'), v=get(), i=v.indexOf(s);
    if(i>-1){ v.splice(i,1); } else { v.push(s); }
    set(v); paint();
  });
  paint();
})();</script>"""


def watchlist_row(pulse):
    """C-3: retired as a section. It rendered all seven coins a second time, under the
    ticker that had just shown them, plus a 17px privacy sentence - which is how the
    homepage came to print the Bitcoin price three times before the first story. The
    pinning itself was worth keeping and moved into the ticker; see pin_control()."""
    return ""


def motion_button():
    """C-16: the motion pause control, at the right end of the ticker as a small icon
    button rather than a labelled pill in the masthead. Same data-motion hook, so the
    existing script and the reader's remembered choice are untouched."""
    return ('<button type="button" class="motion-btn" data-motion '
            'aria-pressed="false" aria-label="Pause motion" title="Pause motion">'
            '<span class="mt-ico" aria-hidden="true"></span></button>')


def pin_control(pulse):
    """C-3, and CR-1: "Pin your coins", from the Top 100 rather than the seven majors.

    It offered BTC, ETH and SOL, which are the coins the Board tracks, and a reader who
    holds anything else could not pin it. The universe is the Top 100 now, with a filter
    above it, because a hundred buttons without one is not a picker.

    Still a details/summary, so it needs no JavaScript to open and keeps its keyboard
    behaviour, and the privacy sentence stays where it is: the choice is this browser's
    and goes nowhere."""
    coins = ((pulse or {}).get("movers") or {}).get("top100") or []
    picks = [c for c in coins if c.get("symbol")][:100]
    if len(picks) < 3:
        # Before the Top 100 exists, the majors are better than nothing.
        picks = [{"symbol": a.get("symbol"), "name": a.get("name") or a.get("symbol")}
                 for a in ((pulse or {}).get("assets") or []) if a.get("symbol")]
    if len(picks) < 3:
        return ""
    btns = "".join(
        f'<button type="button" class="wl-pick" data-pick="{esc(str(c["symbol"]))}" '
        f'data-name="{esc((c.get("name") or "").lower())}" '
        f'aria-pressed="false">{esc(str(c["symbol"]))}</button>' for c in picks)
    return (f'<details class="pinbox" data-watchlist><summary>Pin your coins</summary>'
            f'<div class="pinbox-sheet">'
            f'<input class="wl-filter" type="search" inputmode="search" '
            f'placeholder="Filter {len(picks)} coins" aria-label="Filter coins">'
            f'<div class="wl-picks">{btns}</div>'
            f'<p class="pin-note">Saved on this device only. No account, no cookie, '
            f'nothing logged.</p></div></details>')


# ---- C-C: living tables as Record features -------------------------------------
# Three pages, each the featured piece of its Record lane, each with a dated stamp and
# a source line. A table whose source did not resolve is not built and its lane link is
# not rendered, so the Record never points at a page that is not there.

CC_TABLES = [
    {"key": "stables_by_issuer", "slug": "stablecoin-supply-by-issuer",
     "lane": "stablecoins", "title": "Stablecoin supply, by issuer",
     "h1": "Which issuers hold the stablecoin supply",
     "dek": "Circulating supply by issuer, and each one's share of the total. The same "
            "source the Stablecoin supply tile on Markets reads.",
     "desc": "Stablecoin circulating supply by issuer, with each one's share of the "
             "total and its change over the past week."},
    {"key": "whales_by_week", "slug": "whale-flows-by-week",
     "lane": "network-and-mining", "title": "Whale flows, by week",
     "h1": "Exchange flows, week by week",
     "dek": "Net movement onto or off exchanges, one row per week, from the same feed "
            "Whale Watch reads.",
     "desc": "Weekly net exchange flows from the Whale Alert feed: how much moved onto "
             "or off exchanges each week, and how many transfers made it up."},
    {"key": "etf_by_issuer", "slug": "etf-flows-by-issuer",
     "lane": "etfs-and-institutions", "title": "Spot ETF flows, by issuer",
     "h1": "Which funds are taking the money",
     "dek": "Daily net flow per fund, from the same holdings table the ETF flows tile on Markets "
            "reads.",
     "desc": "Daily spot Bitcoin ETF flows broken out by issuer, from the filings the "
             "ETF flows tile on Markets aggregates."},
]


def _cc_stables_table(t):
    rows = "".join(
        f'<tr><td class="lt-prop">{esc(r.get("symbol") or "")}</td>'
        f'<td class="lt-what">{esc(r.get("name") or "")}</td>'
        f'<td class="lt-when"><span class="bd-stamp">{esc(fmt_usd(r["circulating_usd"]))}'
        f'</span></td>'
        f'<td class="lt-when"><span class="bd-stamp">'
        f'{r["share_pct"]:.1f}%</span></td>'
        f'<td class="lt-when">'
        + (f'<span class="bd-stamp {"up" if r["chg_7d_pct"] >= 0 else "down"}">'
           f'{r["chg_7d_pct"]:+.1f}%</span>' if isinstance(r.get("chg_7d_pct"), (int, float))
           else '<span class="bd-src">not stated</span>')
        + '</td></tr>' for r in t["rows"])
    return (f'<thead><tr><th>Symbol</th><th>Issuer</th><th>Circulating</th>'
            f'<th>Share</th><th>7 days</th></tr></thead><tbody>{rows}</tbody>')


def _cc_whales_table(t):
    rows = "".join(
        f'<tr><td class="lt-prop">{esc(w.get("week_ending") or "")}{" (week to date)" if w is t["weeks"][-1] else ""}</td>'
        f'<td class="lt-what">{"onto exchanges" if (w.get("net_usd") or 0) < 0 else "off exchanges"}</td>'
        f'<td class="lt-when"><span class="bd-stamp {"down" if (w.get("net_usd") or 0) < 0 else "up"}">'
        f'{esc(fmt_usd(abs(w.get("net_usd") or 0)))}</span></td>'
        f'<td class="lt-when"><span class="bd-stamp">{w.get("moves", "")}</span></td></tr>'
        for w in reversed(t["weeks"]))
    return (f'<thead><tr><th>Week ending</th><th>Direction</th><th>Net</th>'
            f'<th>Transfers</th></tr></thead><tbody>{rows}</tbody>')


def _cc_etf_table(t):
    issuers = t["issuers"]
    head = "".join(f"<th>{esc(i)}</th>" for i in issuers)
    rows = ""
    for d in reversed(t["days"]):
        cells = ""
        for i in issuers:
            v = (d.get("funds") or {}).get(i)
            cls = "" if v is None else ("up" if v >= 0 else "down")
            cells += (f'<td class="lt-when"><span class="bd-stamp {cls}">'
                      f'{v:+.1f}</span></td>' if v is not None
                      else '<td class="lt-when"><span class="bd-src">-</span></td>')
        rows += (f'<tr><td class="lt-prop">{esc(d.get("date") or "")}</td>{cells}'
                 f'<td class="lt-when"><span class="bd-stamp">'
                 f'{d.get("total_usd_m", 0):+.1f}</span></td></tr>')
    return (f'<thead><tr><th>Date</th>{head}<th>Total</th></tr></thead>'
            f'<tbody>{rows}</tbody>')


_CC_RENDER = {"stables_by_issuer": _cc_stables_table,
              "whales_by_week": _cc_whales_table,
              "etf_by_issuer": _cc_etf_table}


def _cc_stamp(iso):
    """The table's as-of time on the reader's clock (C-19). See _et_clock for why this
    is no longer UTC."""
    dt = _utc_dt(iso)
    # US ORDER. The audience is American and reads month first: "Sep 21, 2026", not
    # "21 Sep 2026". Seen live on the Board's own stamp on 21 September.
    return f'{_et_clock(dt)}, {dt.astimezone(_ET).strftime("%b %-d, %Y")}' if dt else ""


def render_living_table_page(spec, data, dateline):
    """Always a page (hotfix 9.6h): the fresh table, the last stored table marked stale with
    its own as-of date, or 'Not read yet' when the source has never been read. A page that
    is in the sitemap never answers 404 because its source refused the build."""
    t = (data.get("tables") or {}).get(spec["key"])
    url = f'/tables/{spec["slug"]}.html'
    head = f"""<main class="wrap"><section class="page">
  <p class="bd-stamp"><a href="/record.html">{esc(task_name("record"))}</a> / {esc(spec["title"])}</p>
  <h1 class="lx-h1" style="margin-bottom:6px">{esc(spec["h1"])}</h1>
  <p class="lx-dek">{esc(spec["dek"])}</p>"""
    if not t:
        body = head + f"""
  <div class="bd-cardtop"><span class="bd-badge dat">Tracker</span>
    <span class="bd-stamp">Not read yet</span>
  </div>
  <p class="lx-dek">Not read yet. The source for this table has not answered this desk's build,
     and nothing has been stored from an earlier read, so no row is shown. The table appears
     here when the source is read.</p>
</section></main>"""
        return url, shell(f'{spec["title"]} - {NAME}', spec["desc"], "", body, dateline,
                          path=url)
    body_rows = _CC_RENDER[spec["key"]](t)
    n = len(t.get("rows") or t.get("weeks") or t.get("days") or [])
    as_of = _cc_stamp((data.get("fetched") or {}).get(spec["key"]) or data.get("fetched_at") or "")
    is_stale = spec["key"] in (data.get("stale") or ())
    if is_stale:
        stamp = (f'<span class="data-stamp stale"><b>Stale data.</b> The source did not answer this build. '
                 f'These {n} rows are from the last good read, as of {esc(as_of)}.</span>')
        foot = ("Source: " + esc(t.get("source") or "") + ". This is the last table read; "
                "it is replaced the next time the source answers.")
    else:
        stamp = f'<span class="bd-stamp">{n} rows, as of {esc(as_of)}</span>'
        foot = ("Source: " + esc(t.get("source") or "") + ". Rebuilt at every site build; "
                "a row appears when the source publishes it and never before.")
    body = head + f"""
  <div class="bd-cardtop"><span class="bd-badge dat">Tracker</span>
    {stamp}
  </div>
  <div class="lt-wrap"><table class="lt">{body_rows}</table></div>
  <p class="bd-src" style="margin-top:14px">{foot}</p>
</section></main>"""
    return url, shell(f'{spec["title"]} - {NAME}', spec["desc"], "", body, dateline,
                      path=url)


# ---- C8: The Record -----------------------------------------------------------
# Addendum of 2026-09-13. What the desk has published that stays true after the news
# moves on, grouped into lanes, each lane led by its strongest piece. This replaces
# the "Stories worth keeping" list, which was 25 bare links doing nothing to say what
# any of them was. The name changes everywhere; no URL changes.
#
# LANES ARE TAGS, not a new taxonomy. Each lane names tags this desk already applies,
# so a lane's inventory is whatever the desk actually published into it and there is
# no second classification to keep in sync. Counts today: regulation 186, legal 71,
# stablecoins 109, exchanges 107, security 89, etfs-funds 58, protocols 55.
#
# HOMEPAGE SHOWS THREE, the Record page shows all five. A lane with no featured piece
# is omitted rather than rendered empty (addendum item 5).
RECORD_LANES = [
    ("regulation-and-policy", "Regulation and policy", ("regulation", "legal"), True),
    ("etfs-and-institutions", "ETFs and institutions", ("etfs-funds",), True),
    ("exchanges-and-security", "Exchanges and security", ("exchanges", "security"), True),
    ("stablecoins", "Stablecoins", ("stablecoins",), False),
    ("network-and-mining", "Network and mining", ("protocols", "bitcoin"), False),
    # Added for C4 under the one-taxonomy rule: /news storylines and the Record use
    # the SAME lanes with the same names. Both clear the five-story floor on tags the
    # desk already applies, measured on live content: defi 10, markets plus macro 18,
    # counting only stories no earlier lane claimed.
    ("defi", "DeFi", ("defi",), False),
    ("markets-and-macro", "Markets and macro", ("markets", "macro"), False),
]

# Slugs whose pages are standing explainers rather than dated reporting. Used only for
# the one-word type line on a read-further row.
_RECORD_EXPLAINER_SLUGS = {"cold-storage", "crypto-tax", "onchain-flows",
                           "counterfeit-devices"}


def _record_type(item, hub_slugs):
    if (item.get("slug") or "") in _RECORD_EXPLAINER_SLUGS:
        return "Explainer"
    if (item.get("slug") or "") in hub_slugs:
        return "Tracker"
    if item.get("continued_by") or item.get("update_of"):
        return "Ongoing story"
    return "Checked story"


# THE QUIET LANE (Jack, 24 November 2026, replacing Sprint A's 21 days and its "Quiet lane" card). A story lane with
# nothing new in the last 14 days comes off the home and off the lists that lead to lanes (the Storylines page, the
# news page's chips and sections); its own page prints one line with the date of its last item, and the news page
# names each quiet lane once with that date, so every story is still one click from a list.
LANE_QUIET_DAYS = 14
RECORD_QUIET_DAYS = LANE_QUIET_DAYS      # the older name, kept for readers that use it

_PASSED_FUTURE = re.compile(r"\b(will|would|is set to|are set to|set for|scheduled|expected to|targets?|ahead of|due on|"
                            r"closes in|opens on|upcoming|next week|next month)\b", re.I)
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")
_MDATE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.? (\d{1,2})\b", re.I)


def drop_passed_future(text, now=None):
    """Sprint A, A6: a stored sentence that looks forward to a date already behind the build ("The markup scheduled for
    September 16 will determine...") is dropped; every other sentence stands as stored. A sentence with no date, or a date
    still ahead, is kept."""
    if not text:
        return text
    today = (now or _build_now()).astimezone(_ET).date()
    keep = []
    for sent in re.split(r"(?<=[.!?])\s+", str(text)):
        stale = False
        if _PASSED_FUTURE.search(sent):
            for mon, day in _MDATE.findall(sent):
                m = next((k + 1 for k, n in enumerate(_MONTHS) if n.startswith(mon.lower()[:3])), None)
                try:
                    if m and _dtmod.date(today.year, m, int(day)) < today:
                        stale = True
                except ValueError:
                    pass
        if not stale:
            keep.append(sent)
    return " ".join(keep).strip()


def lane_quiet(lane_items, now=None):
    """True when the lane's newest live story is more than LANE_QUIET_DAYS old (or it has none)."""
    newest = max(((i.get("published_utc") or "") for i in (lane_items or [])), default="")
    d = _utc_dt(newest)
    if not d:
        return True
    return ((now or _build_now()) - d).days > LANE_QUIET_DAYS


def lane_last(lane_items):
    """'October 6, 2026': the Eastern date of the lane's newest item, or ''."""
    d = _utc_dt(max(((i.get("published_utc") or "") for i in (lane_items or [])), default=""))
    if not d:
        return ""
    e = d.astimezone(_ET)
    return f"{e.strftime('%B')} {e.day}, {e.year}"


def lane_quiet_line(lane_items):
    """The one honest line a quiet lane's page prints."""
    last = lane_last(lane_items)
    return f"Nothing new in this storyline since {last}." if last else "Nothing in this storyline yet."


def _record_inventory(items):
    """Sprint A, A6: every lane's live stories, NEWEST FIRST, read from the content at build time (the same lane index
    /news uses), so a lane's feature is its newest story; one story is in one lane only (the first lane in RECORD_LANES
    order that claims it). The evergreen picks stay the pool a short lane borrows its read-further rows from."""
    picks = evergreen_picks(items, n=60)
    lanes, _rest, _live = _news_lane_index(items)
    now = _build_now()

    def _passed_week(i):
        # a Week Ahead piece is a schedule: once its week is behind the build it is not a lane's newest work. The week is
        # its own Monday to Sunday (15 December 2026: seven days from its evening publish kept it a day into the next week)
        m = re.search(r"week-ahead-(\d{4}-\d{2}-\d{2})", str(i.get("slug") or ""))
        return bool(m) and (now.astimezone(_ET).date() - _dtmod.date.fromisoformat(m.group(1))).days > 6
    return {L["slug"]: [i for i in L["items"] if not _passed_week(i)] for L in lanes}, picks


def _record_bars(lane_items, w=440, h=54, months=6):
    """The lane's own publishing cadence: pieces per month over the last six months.
    This is the "small data element built from the lane's own content" the addendum
    asks for, and it is the one such element this desk can build without inventing a
    status model it does not have. A lane with nothing to count draws nothing."""
    import datetime as _dt
    now = _build_now()
    buckets, labels = [], []
    for k in range(months - 1, -1, -1):
        y, m = now.year, now.month - k
        while m <= 0:
            m += 12
            y -= 1
        buckets.append(sum(1 for i in lane_items
                           if (i.get("published_utc") or "")[:7] == f"{y:04d}-{m:02d}"))
        labels.append(_dt.date(y, m, 1).strftime("%b"))
    if not any(buckets):
        return ""
    peak = max(buckets) or 1
    bw, gap = 46, 12
    base, top = h - 16, 6
    parts = []
    for i, (n, lab) in enumerate(zip(buckets, labels)):
        x = i * (bw + gap)
        bh = max(2, round((n / peak) * (base - top)))
        parts.append(f'<rect x="{x}" y="{base - bh}" width="{bw}" height="{bh}" rx="2" '
                     f'fill="var(--rule)" opacity="{0.35 + 0.65 * (n / peak):.2f}"></rect>')
        parts.append(f'<text x="{x + bw / 2:.0f}" y="{h - 4}" font-family="var(--mono)" '
                     f'font-size="10.5" fill="var(--muted)" text-anchor="middle">{lab}</text>')
    total = (bw + gap) * len(buckets) - gap
    aria = ", ".join(f"{l} {n}" for l, n in zip(labels, buckets))
    return (f'<svg class="bd-chart" width="{total}" height="{h}" viewBox="0 0 {total} {h}" '
            f'role="img" aria-label="Pieces published in this lane by month: {esc(aria)}.">'
            f'{"".join(parts)}</svg>')


def _record_lane(slug, name, lane_items, hub_slugs, page=False, pool=None):
    """One lane: the featured piece on the left, three more on the right (C-10)."""
    if not lane_items:
        return ""
    if lane_quiet(lane_items):
        # a quiet lane is not drawn on the Storylines page or the home (LANE_QUIET_DAYS); the news page names it
        return ""
    feat = lane_items[0]
    # UX-11 (C-6): one appearance per story per page. The lanes were deduped against
    # each other by _record_inventory, but a short lane borrows from the Record's own
    # pool to fill its read-further column and that borrow only checked its own lane,
    # so a story could be one lane's feature and another lane's row. The page keeps the
    # tally now: whatever a lane shows, it claims, and later lanes skip it.
    _claim(feat.get("slug"))
    rest = [i for i in lane_items[1:6] if _claim(i.get("slug"))][:3]
    newest = max((i.get("published_utc") or "") for i in lane_items)[:10]
    # was "1 pieces in the Record"; no noun, so no plural to get wrong (C-20)
    status = (f"{len(lane_items)} in Storylines · newest {esc(fmt_short_date(newest))}"
              if newest else f"{len(lane_items)} in Storylines")
    srcs = []
    for i in lane_items[:6]:
        for s in (i.get("sources") or []):
            lab = _bd_outlet(s)
            if lab and lab not in srcs:
                srcs.append(lab)
    receipts = (f'Sources: {esc(", ".join(srcs[:4]))}' if srcs
                else "Sources: every source linked on the piece")
    # C-10: the v3 card leads with the Bottom Line, not the dek.
    dek = drop_passed_future(dek_for({"dek": feat.get("bottom_line"), "key_fact": feat.get("key_fact"),
                                      "bottom_line": feat.get("dek"), "body": feat.get("body")}, 300))
    left = (
        f'<div class="bd-card bd-rec-feat">'
        f'<div class="bd-cardtop"><span class="bd-eyebrow">{esc(name)}</span>'
        f'{verdict_badge(feat.get("verdict"), feat)}'
        f'<span class="bd-stamp">{status}</span></div>'
        f'<a class="bd-rec-hl" href="/articles/{esc(feat["slug"])}.html">'
        f'{esc(feat.get("title") or "")}</a>'
        + (f'<p class="bd-read" style="font-size:15px">{esc(dek)}</p>' if dek else "")
        + f'<div class="bd-brief-foot"><span class="bd-src">{receipts}</span>'
          f'<a class="bd-more" href="/articles/{esc(feat["slug"])}.html">Read the piece</a>'
          f'</div></div>')
    rows = "".join(
        f'<div class="bd-rec-row"><a class="bd-rec-t" href="/articles/{esc(i["slug"])}.html">'
        f'{esc(i.get("title") or "")}</a>'
        f'<span class="bd-src">{esc(_record_type(i, hub_slugs))}</span></div>'
        for i in rest)
    # C-10: a lane with one story still gets a read-further column. Borrowing from the
    # Record's own next items beats rendering half a row of nothing, which is what
    # ETFs and institutions did. Never the lane's own feature, never a repeat.
    if len(rest) < 3 and pool:
        for i in pool:
            if len(rest) >= 3:
                break
            if i.get("slug") and _claim(i["slug"]):
                rest.append(i)
        rows = "".join(
            f'<div class="bd-rec-row"><a class="bd-rec-t" href="/articles/{esc(i["slug"])}.html">'
            f'{esc(i.get("title") or "")}</a>'
            f'<span class="bd-src">{esc(_record_type(i, hub_slugs))}</span></div>'
            for i in rest)
    all_href = f"#{esc(slug)}" if page else f"/record.html#{esc(slug)}"
    # C-C: a lane with a living table leads its read-further list with it, and only
    # when that table actually built this run.
    _cc = next((t for t in CC_TABLES
                if t.get("lane") == slug and t["key"] in CC_BUILT), None)
    if _cc:
        rows = (f'<div class="bd-rec-row">'
                f'<a class="bd-rec-t" href="/tables/{esc(_cc["slug"])}.html">'
                f'{esc(_cc["title"])}</a>'
                f'<span class="bd-src">Tracker</span></div>') + rows
    right = ""
    if rows:
        right = (f'<div class="bd-card bd-rec-more">'
                 f'<span class="bd-label">Read further in {esc(name.lower())}</span>'
                 f'<div class="bd-rec-rows">{rows}</div>'
                 f'<a class="bd-more" href="{all_href}">All {esc(name.lower())}</a></div>')
    return f'<section class="bd-rec-lane" id="{esc(slug)}">{left}{right}</section>'


REC_MORE_JS = """
<script>(function(){
  /* C-18: ships expanded so the page is complete without JavaScript; collapsed on a
     phone, where five lanes are a quarter of the homepage. Desktop untouched. */
  try{
    if (window.matchMedia && window.matchMedia('(max-width:640px)').matches){
      document.querySelectorAll('details.rec-more').forEach(function(d){ d.open = false; });
    }
  }catch(e){}
})();</script>"""


def record_sections(items, home=True):
    """The Record: header plus one lane section per lane. Three lanes on the homepage,
    every lane on /record.html."""
    by_lane, _picks = _record_inventory(items)
    hub_slugs = {sl for sl, _n, _s in coverage_hubs(items)}
    # UX-11 (C-6): every lane's feature is reserved before any lane renders. A lane
    # that borrows from the Record's pool to fill its read-further column was able to
    # take a story that a later lane then featured, which put one piece on the page
    # twice with the second appearance looking like the more important one.
    for _sl, _n, _t, _oh in RECORD_LANES:
        _li = by_lane.get(_sl) or []
        if _li and (_oh or not home) and not lane_quiet(_li):
            _claim(_li[0].get("slug"))
    lanes = "".join(
        _record_lane(slug, name, by_lane.get(slug) or [], hub_slugs, page=not home,
                     pool=_picks)
        for slug, name, _tags, on_home in RECORD_LANES
        if (on_home or not home))
    if not lanes.strip():
        return ""
    # The Record's double heading, fixed (Sprint 6.3): on /record.html the page's own
    # eyebrow, H1 and dek say this once, so the section head is the home page's alone.
    head = ((f'<div class="bd-sec"><div class="bd-sec-l">'
             f'<span class="bd-eyebrow">{esc(task_name("record"))}</span>'
             f'<h2 class="bd-h2">What stays true after the news moves on</h2></div>'
             f'<a class="bd-more" href="/record.html">{esc(task_name("record"))}, in full</a>'
             '</div>') if home else "")
    # C-18: on a phone the Record is 2,940px. The first lane stays; the rest go inside
    # a details the phone closes. It ships OPEN, so a reader without JavaScript sees
    # every lane as before - the script only closes it where the height is the problem.
    parts = re.findall(r'<section class="bd-rec-lane".*?</section>', lanes, re.S)
    if home and len(parts) > 1:
        lanes = (parts[0]
                 + f'<details class="rec-more" open><summary>Show all '
                   f'{len(parts)} lanes</summary>{"".join(parts[1:])}</details>')
    return (f'<section class="bd-mod" aria-labelledby="bd-rec">{head}{lanes}</section>'
            + (REC_MORE_JS if home else ""))


def record_full_index(items, shown=12):
    """Addendum item 4. The remaining evergreen titles as plain links in three columns,
    so the internal-link count the priority sitemap relies on survives the change from a
    wall of links to a set of lane sections. This replaces the wall, it does not delete
    the links."""
    picks = evergreen_picks(items, n=40)
    rest = picks[shown:]
    if len(rest) < 6:
        return ""
    links = "".join(f'<a href="/articles/{esc(i["slug"])}.html">{esc(i.get("title") or "")}</a>'
                    for i in rest)
    return (f'<section class="bd-mod bd-rec-index">'
            f'<div class="bd-cardtop"><span class="bd-label">Storylines, full index</span>'
            f'<a class="bd-more" href="/record.html">Open Storylines</a></div>'
            f'<div class="bd-rec-cols">{links}</div></section>')


def render_record(items, dateline):
    """/record.html: every lane, same shape as the homepage sections."""
    _page_reset()          # UX-11: a page starts with nothing claimed
    body = f"""<main class="wrap"><section class="page">
  <h1 class="lx-h1" style="margin-bottom:4px">{esc(task_name("record"))}</h1>
  <p class="lx-dek">What stays true after the news moves on.</p>
  {record_sections(items, home=False)}
  {record_full_index(items, shown=0)}
</section></main>"""
    return shell(f"{name_title('record')} - {NAME}",
                 "The desk's standing work, by lane: what each piece establishes and the "
                 "receipts behind it.", "Record", body, dateline,
                 path="/record.html")


# ---- C4: the news hub ---------------------------------------------------------
# /news.html was a flat dump of every live story. It is now the Record tier, then
# one section per storyline, then a month archive, with a paginated page per
# storyline behind it.
#
# ONE TAXONOMY. The storylines here are RECORD_LANES: the same lanes, the same
# names, the same tag rules the Record uses. There is no second Tracking-only
# classification to drift out of sync with the first.
#
# REACHABILITY, which is the whole point of the rebuild. Every live story is
# reachable at a click depth of three or less from the front page:
#   home -> /news -> /news/<lane> -> /news/<lane>/page/N   (a lane's stories)
#   home -> /news -> /news/archive/YYYY-MM                 (anything unclaimed)
# and no page renders with fewer than NEWS_MIN_STORIES entries.
NEWS_PER_SECTION = 6      # stories shown inline per storyline on the hub
NEWS_PER_PAGE = 24        # stories per paginated storyline page
NEWS_MIN_STORIES = 5      # a lane below this is not given a page (no thin pages)
NEWS_RECENT_DAYS = 60     # a lane whose newest story is older than this is "past"


def _news_lane_index(items):
    """Every live story bucketed into its lane, newest first. First lane in
    RECORD_LANES order claims a story, so nothing is double counted."""
    live = [i for i in (items or [])
            if not i.get("example") and not _is_wrap(i) and not i.get("superseded_by")]
    live.sort(key=lambda i: i.get("published_utc") or "", reverse=True)
    claimed, lanes = set(), []
    for slug, name, tags, _home in RECORD_LANES:
        want = set(tags)
        got = []
        for i in live:
            if i.get("slug") in claimed:
                continue
            if want & set(tags_for(i)):
                got.append(i)
                claimed.add(i.get("slug"))
        lanes.append({"slug": slug, "name": name, "items": got})
    rest = [i for i in live if i.get("slug") not in claimed]
    # Newest first: the hub is ordered by which storyline moved most recently.
    lanes.sort(key=lambda L: (L["items"][0].get("published_utc") or "") if L["items"] else "",
               reverse=True)
    return lanes, rest, live


def _news_row(i):
    tags = tags_for(i)
    return (f'<div class="nh-row"><a class="nh-t" href="/articles/{esc(i["slug"])}.html">'
            f'{esc(i.get("title") or "")}</a>'
            f'<span class="nh-m">{verdict_badge(i.get("verdict"), i)}'
            f'<span class="bd-stamp">{esc(fmt_when(i))}</span>'
            + (f'<span class="bd-stamp">{esc(tags[0])}</span>' if tags else "")
            + '</span></div>')


def _news_month_archive(live):
    """Month buckets, newest first. Every story has a month, so this is the floor
    under reachability: a story its lane never showed is still one click from here."""
    by = {}
    for i in live:
        m = (i.get("published_utc") or "")[:7]
        if len(m) == 7:
            by.setdefault(m, []).append(i)
    return dict(sorted(by.items(), reverse=True))


def _news_month_label(m):
    """"September 2026" from "2026-09". fmt_date returns a full day stamp, and
    slicing three characters off it produced "September 1, 2"."""
    import datetime as _dt
    try:
        return _dt.date(int(m[:4]), int(m[5:7]), 1).strftime("%B %Y")
    except Exception:
        return m


def _news_jsonld(url, name, desc, rows, crumbs):
    """CollectionPage + ItemList + BreadcrumbList, as specified."""
    items = [{"@type": "ListItem", "position": n,
              "url": f"{ORIGIN}/articles/{i['slug']}.html",
              "name": (i.get("title") or "")[:110]}
             for n, i in enumerate(rows[:30], start=1)]
    crumb = [{"@type": "ListItem", "position": n, "name": nm,
              "item": f"{ORIGIN}{href}"} for n, (nm, href) in enumerate(crumbs, start=1)]
    # shell() injects schema_extra into the head verbatim, so it carries its own
    # script tag; returning bare JSON put nothing on the page at all.
    return '\n<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "CollectionPage",
        "url": f"{ORIGIN}{url}", "name": name, "description": desc,
        "isPartOf": {"@type": "WebSite", "name": FAMILY, "url": ORIGIN},
        "breadcrumb": {"@type": "BreadcrumbList", "itemListElement": crumb},
        "mainEntity": {"@type": "ItemList", "numberOfItems": len(rows),
                       "itemListElement": items},
    }, separators=(",", ":")) + "</script>"


def _news_section(lane, past=False):
    rows = lane["items"]
    if not rows:
        return ""
    shown = rows[:NEWS_PER_SECTION]
    more = ""
    if len(rows) >= NEWS_MIN_STORIES and len(rows) > len(shown):
        more = (f'<a class="bd-more" href="/news/{esc(lane["slug"])}.html">'
                f'All {len(rows)} in {esc(lane["name"].lower())}</a>')
    newest = fmt_when(rows[0]) if rows else ""
    return (f'<section class="bd-mod" id="{esc(lane["slug"])}">'
            f'<div class="bd-sec"><div class="bd-sec-l">'
            f'<span class="bd-eyebrow">{esc(lane["name"])}</span>'
            f'<span class="bd-stamp">{len(rows)} stories'
            f'{", newest " + esc(newest) if newest and not past else ""}</span>'
            f'</div>{more}</div>'
            f'<div class="nh-rows">{"".join(_news_row(i) for i in shown)}</div></section>')


def _news_latest(items, n=40):
    """K-1: THE NEWS FRONT LEADS WITH WHAT IS NEWEST, whatever kind it is.

    The page was a storyline library, which is the right second half and a strange first
    one: a reader arriving at "News" wants to know what has happened, and was shown a
    taxonomy. The top half is now every kind the desk publishes, newest first, grouped
    by day, each one stamped: a story, a Board reading, an Edition.

    It reuses the Wire's own gatherer, so the two pages cannot disagree about what
    happened or when, and the Wire stays the full log at the foot.
    """
    # FORTY DEEP, not forty-eight hours deep. The Wire is a log of the last two days
    # and is right to be; a news front is the desk's recent work and a quiet week must
    # not empty it. It takes the newest forty, whatever they are and however far back
    # they reach, and every one carries its own date so nothing reads as today.
    rows = _wire_rows(items, None, hours=24 * 30)[:n]
    if not rows:
        return ""
    out, day = [], None
    for r in rows:
        et = r["t"].astimezone(_ET)
        d = et.strftime("%A, %B %-d")
        if d != day:
            if day is not None:
                out.append("</ol>")
            out.append(f'<h3 class="nh-day">{esc(d)}</h3><ol class="nh-l">')
            day = d
        out.append(
            f'<li class="nh-r"><span class="nh-t">{esc(et.strftime("%-I:%M %p"))} ET'
            f'</span><span class="nh-k nh-k-{esc(r["kind"].lower())}">{esc(KIND_LABEL.get(r["kind"], r["kind"]))}'
            f'</span><a class="nh-x" href="{r["href"]}">{esc(r["text"])}</a></li>')
    out.append("</ol>")
    return ('<div class="bd-sec"><div class="bd-sec-l">'
            '<span class="bd-eyebrow">Newest first</span>'
            '<h2 class="bd-h2">What has happened</h2></div></div>'
            + "".join(out)
            + '<p class="bd-src nh-wire">The full log, including every Markets reading: '
              '<a href="/wire.html">the Wire</a>.</p>')


def render_news_hub(items, dateline, pulse=None):
    """/news.html (C4)."""
    lanes, rest, live = _news_lane_index(items)
    import datetime as _dt
    current = [L for L in lanes if L["items"] and not lane_quiet(L["items"])]
    past = [L for L in lanes if L["items"] and L not in current]

    # Jump chips, in the same order the sections render.
    jump = "".join(
        f'<a class="nh-chip" href="#{esc(L["slug"])}">{esc(L["name"])}'
        f'<span class="nh-chip-n">{len(L["items"])}</span></a>' for L in current)

    # C-12: /news opened with the entire Record block - five lane sections - before a
    # single piece of news. On the news desk the Record is a pointer, not the page.
    rec = ('<p class="lx-dek" style="margin-top:10px">'
           '<a href="/record.html">Storylines: what stays true after the news moves on '
           '&rarr;</a></p>')
    months = _news_month_archive(live)
    marc = "".join(
        f'<a class="nh-mo" href="/news/archive/{esc(m)}.html">'
        f'<span class="nh-mo-m">{esc(_news_month_label(m))}</span>'
        f'<span class="bd-stamp">{len(v)} stories</span></a>'
        for m, v in months.items())
    arch = (f'<section class="bd-mod"><div class="bd-sec"><div class="bd-sec-l">'
            f'<span class="bd-eyebrow">Archive</span>'
            f'<h2 class="bd-h2">Every story by month</h2></div>'
            f'<a class="bd-more" href="/archive.html">Full archive</a></div>'
            f'<div class="nh-months">{marc}</div></section>') if marc else ""

    past_html = ""
    if past:
        # each quiet lane once: its name, the date of its last item, the door to its own page
        rows_q = "".join(
            f'<div class="nh-row"><a class="nh-t" href="/news/{esc(L["slug"])}.html">{esc(L["name"])}</a>'
            f'<span class="nh-m"><span class="bd-stamp">{len(L["items"])} stories, nothing new since '
            f'{esc(lane_last(L["items"]))}</span></span></div>' for L in past)
        past_html = (f'<section class="bd-mod"><div class="bd-sec"><div class="bd-sec-l">'
                     f'<span class="bd-eyebrow">Quiet storylines</span>'
                     f'</div></div><div class="nh-rows">{rows_q}</div></section>')

    body = f"""<main class="wrap"><section class="page">
  <h1 class="lx-h1" style="margin-bottom:6px">{esc(task_name("news"))}</h1>
  {cadence_line(NEWS_CADENCE_LINE)}
  {dark_line(items, _edition_hold(), _build_now())}
  {wire_block()}
  <p class="lx-dek">Everything this desk has published, newest first, then the same work
     grouped by the storyline it belongs to. Every source linked, every figure tied to a
     Markets number.</p>
  {_news_latest(items)}
  {rec}
  <div class="bd-sec" style="margin-top:26px"><div class="bd-sec-l">
    <span class="bd-eyebrow">Storylines</span>
    <h2 class="bd-h2">By storyline</h2></div></div>
  <nav class="nh-jump" aria-label="Jump to a storyline">{jump}</nav>
  {"".join(_news_section(L) for L in current)}
  {past_html}
  {arch}
</section></main>"""
    return shell(f"{name_title('news')} - {NAME}",
                 "Every checked story on the desk, grouped by storyline: regulation, "
                 "ETFs, exchanges and security, stablecoins, network, DeFi and markets.",
                 "News", body, dateline, path="/news.html",
                 schema_extra=_news_jsonld("/news.html", "News",
                                           "Checked crypto stories by storyline", live,
                                           [("Home", "/"), ("News", "/news.html")]))


def render_news_lane(lane, page, pages, dateline):
    """/news/<slug>.html and /news/<slug>/page/N.html."""
    rows = lane["items"][(page - 1) * NEWS_PER_PAGE: page * NEWS_PER_PAGE]
    base = f"/news/{lane['slug']}.html"
    nav = []
    if page > 1:
        prev = base if page == 2 else f"/news/{lane['slug']}/page/{page-1}.html"
        nav.append(f'<a class="bd-more" href="{esc(prev)}">&larr; Newer</a>')
    if page < pages:
        nav.append(f'<a class="bd-more" href="/news/{esc(lane["slug"])}/page/{page+1}.html">'
                   f'Older &rarr;</a>')
    url = base if page == 1 else f"/news/{lane['slug']}/page/{page}.html"
    # C-DONE point 5: a later page of a lane says which page it is (three lanes' pages shared one title)
    title = f"{lane['name']} - crypto news by storyline" + (f", page {page}" if page > 1 else "")
    body = f"""<main class="wrap"><section class="page">
  <p class="bd-stamp"><a href="/news.html">News</a> / {esc(lane["name"])}</p>
  <h1 class="lx-h1" style="margin-bottom:6px">{esc(lane["name"])}</h1>
  <p class="lx-dek">{len(lane["items"])} checked stories in this storyline.
     {f"Page {page} of {pages}." if pages > 1 else ""}</p>
  {f'<p class="data-stamp">{esc(lane_quiet_line(lane["items"]))}</p>' if page == 1 and lane_quiet(lane["items"]) else ""}
  <div class="nh-rows">{"".join(_news_row(i) for i in rows)}</div>
  <div class="lx-actions">{"".join(nav)}</div>
</section></main>"""
    return shell(f"{title} - {NAME}",
                 f"Every checked story the desk has published on {lane['name'].lower()}.",
                 "News", body, dateline, path=url,
                 schema_extra=_news_jsonld(url, lane["name"],
                                           f"Crypto stories on {lane['name'].lower()}", rows,
                                           [("Home", "/"), ("News", "/news.html"),
                                            (lane["name"], base)]),
                 noindex=False)


def render_news_month(month, rows, dateline):
    """/news/archive/YYYY-MM.html."""
    url = f"/news/archive/{month}.html"
    label = _news_month_label(month)
    body = f"""<main class="wrap"><section class="page">
  <p class="bd-stamp"><a href="/news.html">News</a> / Archive / {esc(label)}</p>
  <h1 class="lx-h1" style="margin-bottom:6px">{esc(label)}</h1>
  <p class="lx-dek">{len(rows)} checked stories published this month.</p>
  <div class="nh-rows">{"".join(_news_row(i) for i in rows)}</div>
</section></main>"""
    return shell(f"Crypto news, {label} - {NAME}",
                 f"Every checked story the desk published in {label}.",
                 "News", body, dateline, path=url,
                 schema_extra=_news_jsonld(url, label, f"Crypto stories from {label}", rows,
                                           [("Home", "/"), ("News", "/news.html"),
                                            (label, url)]))


def _data_lead(snap, deltas):
    """Sprint A, A2: the Why it moved block's data lead (morning_line.lead) for this build, or None. Fails open."""
    try:
        import morning_line
        return morning_line.lead(snap, deltas, _build_now())
    except Exception as e:
        print(f"::warning::lead: the data lead was not drawn ({type(e).__name__}: {e})")
        return None


def home_calendar():
    """The calendar the home prints: the file the evening run wrote, with the agencies' own dates it lacks and the last
    readings of what they published (15 December 2026). Fails open to the file as it stands."""
    import home as _home
    cal = _home.load_json(os.path.join(SITE, "data", "calendar.json"))
    try:
        import desk_calendar
        import macro
        cal = desk_calendar.with_schedules(cal, _build_now().astimezone(desk_calendar.ET).date().isoformat())
        cal["macro"] = cal.get("macro") or macro.previous()
    except Exception as e:                                                   # noqa: BLE001
        print(f"::warning::home: the calendar is drawn as the last run wrote it ({type(e).__name__}: {e})")
    return cal


def render_home(items, flows, pulse, cm, dateline):
    """The home page: the five-minute read (Program 5, sections 2 and 3; Sprint 2).

    Above the fold, the tape and the nine blocks of section 2 in order (home.above_fold);
    below it, the Board as eight tiles on the one tile, the whale chart, the Brief and the
    Record's lanes with one piece each (home.below_fold). Nothing else: the old Board hero,
    the news cards, the Learn cards, the cold-storage card and the Record's full index are
    off this page, each still where it lives on its own page.

    WHAT IS HONEST HERE, unchanged: every figure is the snapshot's, a block with no data
    says what it is waiting for, and nothing is a placeholder number.
    """
    pulse = pulse or {}
    # Punch item 1: the dated board file "since yesterday" is measured against.
    snapshot_pulse(pulse)
    deltas = board_deltas(pulse)
    _page_reset()
    import home as _home
    import snapshot as _snapshot
    snap = SNAP or _snapshot.load()
    # The day's edition, freshness-gated: current_bottom_line is what keeps a stale brief
    # off the front page.
    edition_item = current_bottom_line(items)
    above = _home.above_fold(
        snap, pulse, flows, deltas, _home.load_json(WIRE_JSON),
        _home.load_json(NARRATIVE_JSON), home_calendar(), NEWS_CADENCE_LINE,
        now=_build_now(), ed=edition_item,
        morning=_home.load_json(MORNING_JSON), verdict=_current_verdict(pulse),
        lead=_data_lead(snap, deltas))
    below = _home.below_fold(snap, pulse, flows, deltas, items, edition_item)
    body = f"""<main class="wrap h-page"><section class="page">
  <h1 class="sr-only">{esc(FAMILY)}: what is going on in crypto, in five minutes</h1>
  {above}
  {below}
</section></main>"""
    return shell(HOME_TITLE, FAMILY_DESC, "The Board",
                 body + _home.HOME_JS, dateline, body_class="h-home", path="/",
                 schema_extra=home_schema(), system_css=True, third_party=False)

def flow_teaser():
    flows = load_flows()
    if not flows or not flows.get("by_asset"):
        summ = "Track where whales are moving large amounts on net: onto exchanges or off into self-custody."
    else:
        v = flows.get("volatile", {})
        s = flows.get("stablecoins", {})
        pre = "Example: " if flows.get("example") else ""
        summ = (f"{pre}Volatile whales net {fmt_usd(abs(v.get('net_usd',0)))} {v.get('direction','')} over "
                f"{_win_phrase(flows.get('window_hours', 24))}; net stablecoins "
                f"{fmt_usd(abs(stable_net(s) or 0))} "
                f"{stable_flow_words(stable_net(s))[1] or 'with no reading'}.")
    return (f'<section class="sec"><div class="wrap">'
            f'<a class="flow-teaser" href="/flows.html">'
            f'<div><div class="t">Whale Watch &middot; follow the money</div>'
            f'<div class="d">{esc(summ)}</div></div>'
            f'<span style="font-family:var(--mono);font-size:11px;letter-spacing:.06em;'
            f'text-transform:uppercase;white-space:nowrap">Open the board &rarr;</span></a>'
            f'</div></section>')


def _midsentence(name, all_items):
    """The narrative name as it reads inside a sentence: 'Crypto failures' is a chip
    label, 'crypto failures' is English, and 'Fed policy' has to keep its capital. The
    corpus test entities_of uses decides proper-nounness, so no hand-kept list."""
    words = (name or "").split()
    first = words[0] if words else ""
    if len(first) < 2 or not first[0].isupper() or any(c.isupper() for c in first[1:]):
        return name   # acronyms (CBDC, BIP) and already-lowercase names pass through
    cap, low = _entity_stats(all_items)
    c, l = cap.get(first.lower(), 0), low.get(first.lower(), 0)
    if c + l >= 3 and c / (c + l) >= 0.65:
        return name
    return " ".join([first[0].lower() + first[1:]] + words[1:])


def render_coverage_hub(slug, name, stories, items, dateline):
    """One Full coverage hub: every published chapter of a tracked storyline, newest
    first, on a page whose URL never changes. The evergreen layer the sitemap keeps in
    the priority tier while the individual chapters age out of it."""
    intro = (f"Every story the desk has published on {_midsentence(name, items)}, "
             f"newest first. This page updates with each new development.")
    body = f"""<main class="wrap"><section class="page">
    <div class="sec-head"><h1>{esc(name)}</h1><span class="bar"></span></div>
    <p class="lede">{esc(intro)}</p>
    <div class="grid">{"".join(card(i) for i in stories)}</div>
  </section></main>"""
    return shell(f"Full coverage: {name} - {NAME}",
                 f"Every story the desk has published on {name}, newest first.",
                 "Full coverage", body, dateline,
                 path=f"/coverage/{slug}.html", brand="cronkite")


def render_archive(items, dateline):
    live = [i for i in items if not i.get("example")]
    if live:
        # group by day, newest first (items are already sorted): a researcher scans by date
        days = []
        for i in live:
            if not days or days[-1][0] != i.get("date"):
                days.append((i.get("date"), []))
            days[-1][1].append(i)
        inner = "".join(
            f'<div class="sec-head" style="margin-top:22px"><h2>{esc(fmt_date(d))}</h2>'
            f'<span class="bar"></span></div><div class="grid">'
            + "".join(card(i) for i in group) + "</div>"
            for d, group in days)
    else:
        inner = ('<div class="empty"><span class="k">Archive is empty</span>'
                 '<p style="margin:.6em 0 0">No stories have been approved and published yet.</p></div>')
    # The Full coverage rail sits above the day listing: a researcher who wants one
    # storyline whole should not have to scan the whole archive by date.
    hubs = coverage_hubs(items)
    hub_html = ""
    if hubs:
        lis = "".join(
            f'<li><a href="/coverage/{esc(sl)}.html">{esc(nm)}</a>'
            f'<span class="mut"> &middot; {len(st)} stories</span></li>'
            for sl, nm, st in hubs)
        hub_html = (f'<div class="sec-head"><h2>Full coverage</h2><span class="bar"></span></div>'
                    f'<p class="pc-note" style="margin:0 0 10px">The storylines the desk is '
                    f'following, each collected on one page, newest chapter first.</p>'
                    f'<ul class="link-list">{lis}</ul>')
    # SPRINT A, A6: the header carries the build's date, and the listing runs through it
    _bd = _build_now().astimezone(_ET).date()
    body = f"""<main class="wrap"><section class="sec">
    <div class="sec-head"><h1>Archive</h1><span class="bar"></span></div>
    <p class="lx-dek arch-asof">Every published story through {esc(_bd.strftime("%A, %B"))} {_bd.day}, {_bd.year}.</p>
    {hub_html}
    {inner}
  </section></main>"""
    return shell(f"Archive - {NAME}", "Every published GoCheckMyCrypto story.", "Archive", body, dateline,
                 path="/archive.html", brand="cronkite")


# ---- static editorial pages --------------------------------------------------

EDITOR = "Crypto Cronkite"          # the desk's editor (Jack, 16 October 2026, ruling 4): no personal name anywhere


def render_method(items, dateline):
    """HOW WE CHECK (Sprint 9.5; NAMES.md section 4: one page, method and standards merged, at the URL
    /method.html, which never changes). It describes the process as it runs: automated source, number and
    timing checks, reviewed by the editor. It does not claim a person wrote or hand-checked anything, and
    it does not say how the text is drafted (Jack, 16 October 2026, ruling 4)."""
    import verdict as _vd
    grades = "".join(f"<li><b>{esc(g)}.</b> {esc(_vd.DEFINITIONS[g])}</li>"
                     for g in ("Confirmed", "Likely", "Disputed", "Unclear"))
    body = f"""<main class="wrap narrow"><section class="page">
  <h1>How we check</h1>
  <p class="lede">What is checked before anything here is published, how, and what you can hold us to.</p>

  <h2>Sourcing</h2>
  <p>Stories link the sources they draw on. Official and primary sources, such as regulators,
     exchange and protocol notices, company filings, court records and the blockchain itself,
     carry more weight than commentary about them, and a claim resting on a
     single weak source is labeled as unconfirmed or left out. The same news carried by many outlets is one story, so a
     loud story does not look like ten of them.</p>
  <p>Every checked story carries one of three labels. <b>Verified</b> means it was checked against
     two or more independent sources. <b>Verified, primary source</b> means it rests on one source
     that is the record itself, listed first. <b>Unconfirmed, one report</b> means only one outlet
     has reported it so far; it never carries the word Verified and is never the day's top story.
     A line marked Reported on the wire is a one-line summary of what outlets reported, with its
     sources counted and linked. It is not a story the desk wrote or checked.</p>

  <h2>The checks</h2>
  <ul>
    <li><b>Source check.</b> Automated. A figure or a cause that a line or a sentence states and that
        its linked sources do not carry is cut from it. If nothing worth keeping is left, the line does
        not run.</li>
    <li><b>Number check.</b> Automated. Every price, change, flow and direction the desk prints is
        compared with the market data read at the same moment. A sentence that disagrees with the data
        is dropped, and the drop is logged.</li>
    <li><b>Timing check.</b> Automated. For a large move in Bitcoin, Ether or a coin on Big movers, the
        desk lists what was reported in the 24 hours and tests each event against the price: an event
        reported after much of the move had already happened does not line up with it, and one reported
        before the move, with the move following within the hour, may. Of the scheduled data releases,
        only the major ones can be named as a cause: the Fed, inflation, jobs and GDP. The times, the
        readings and the events are shown beside the verdict.</li>
    <li><b>Review.</b> {esc(EDITOR)} is the desk's editor. The editor sets the rules the checks run by,
        reviews what they produce, and can hold or remove anything.</li>
  </ul>

  <h2>Why it moved: the four grades</h2>
  <p>Every graded move on <a href="/today/">Why it moved</a> and on a coin's page carries one of four
     grades, with the evidence it rests on. The word because appears only on a Confirmed verdict.</p>
  <ul>{grades}</ul>
  <p>A move that is too small to count as a move gets no grade at all, and a move the desk could not
     check that day says so.</p>
  <p>How the grades held up afterwards, whether a later primary source confirmed a Likely verdict or a later read
     reversed it, is kept on <a href="/why/record/">the verdict record</a>.</p>

  <h2>What we do not do</h2>
  <ul>
    <li>We do not tell you to buy or sell anything.</li>
    <li>We do not run paid coverage as news.</li>
    <li>We do not put an opinion in a voice that did not hold it.</li>
    <li>We do not attach a commercial link to coverage of a failure or a loss. How this site
        earns money is set out on <a href="/how-we-make-money.html">how we make money</a>.</li>
  </ul>

  <h2>Not financial advice</h2>
  <p>We report events and explain what they may mean. We never advise buying or selling any asset.
     Nothing on this site is financial, investment, legal, or tax advice.</p>

  <h2>Corrections</h2>
  <p>When we get something wrong, we fix it on the story, say so there, and list it on
     <a href="/corrections.html">corrections</a>. A published address is never changed. If you spot
     an error, write to <a href="mailto:desk@gocheckmycrypto.com">desk@gocheckmycrypto.com</a> and
     we will check it against the source. A correction is a feature of an honest desk, not a
     failure.</p>

  <p class="nfa">{esc(NFA)}</p>
</section></main>"""
    return shell(f"How we check - {NAME}", "How GoCheckMyCrypto checks its sources, its numbers and its timing "
                 "before anything runs, who reviews it, and how corrections work.",
                 "How we check", body, dateline, path="/method.html")


def _correction_day(v):
    """A correction's own date as ISO, from either way the desk records one (2026-08-31, or October 16, 2026); "" for none."""
    import datetime as _d
    v = str(v or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", v):
        return v
    for f in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return _d.datetime.strptime(v, f).date().isoformat()
        except ValueError:
            pass
    return ""


def corrections_log(items, verdict_dir=None, today_dir=None):
    """EVERY CORRECTION THE DESK HAS MADE, newest first, from the data and nowhere else (Sprint 9.5):
    the `corrected` note on a story, the corrections on a graded verdict, and the corrections on a daily
    answer. [{when, sort, what, text, href}]. `when` is the correction's own date when its text carries
    one (a leading YYYY-MM-DD) and "" otherwise; the log never supplies a date the record does not."""
    import datetime as _d
    rows = []
    for i in items:
        c = (i.get("corrected") or "").strip()
        if not c or i.get("example"):
            continue
        m = re.match(r"^(\d{4}-\d{2}-\d{2}):\s*(.*)$", c, re.S)
        when, text = (m.group(1), m.group(2).strip()) if m else ("", c)
        rows.append({"when": when, "sort": when or str(i.get("date") or ""), "what": destyle(i.get("title") or ""),
                     "story_date": str(i.get("date") or "")[:10], "text": destyle(text),
                     "href": f"/articles/{i.get('slug')}.html"})
    try:
        import verdict as _vd
        names = _vd._names(verdict_dir)
        for n in names:
            rec = _vd.load(n[:10], n[11:-5], verdict_dir)
            for sym, v in (((rec or {}).get("coins") or {})).items():
                for c in v.get("corrections") or []:
                    t = str((c or {}).get("text") or "").strip()
                    if t:
                        when = _correction_day(c.get("date"))
                        rows.append({"when": when, "sort": when or n[:10], "what": f"Why {v.get('name') or sym} moved, {fmt_date(n[:10])}",
                                     "story_date": n[:10], "text": destyle(t), "href": (v.get("url") or "/today/")})
    except Exception as e:                       # fail open: the story corrections stand
        print(f"::warning::corrections log: the verdict corrections were not read ({type(e).__name__}: {e})")
    seen_today = set()
    try:
        import today as _td
        for rec in _td.load_records(today_dir):
            for c in rec.get("corrections") or []:
                t = str((c or {}).get("text") or "").strip()
                key = (str(rec.get("date_et") or ""), t)
                if t and key not in seen_today:           # a day has a morning and an evening record; a correction is listed once
                    seen_today.add(key)
                    when = _correction_day(c.get("date"))
                    rows.append({"when": when, "sort": when or str(rec.get("date_et") or ""),
                                 "what": f"The daily answer for {fmt_date(str(rec.get('date_et') or ''))}",
                                 "story_date": str(rec.get("date_et") or ""),
                                 "text": destyle(t), "href": f"/today/{rec.get('date_et')}"})
    except Exception as e:                       # fail open
        print(f"::warning::corrections log: the daily answers' corrections were not read ({type(e).__name__}: {e})")
    rows.sort(key=lambda r: (r["sort"], r["what"]), reverse=True)
    return rows


def render_corrections(items, dateline, rows=None):
    """/corrections.html: the corrections log (Sprint 9.5). The policy in two sentences, then every
    correction the desk has made with the story it belongs to; with none, it says so."""
    rows = corrections_log(items) if rows is None else rows
    lis = []
    for r in rows:
        when = (f"Corrected {esc(fmt_date(r['when']))}" if re.match(r"^\d{4}-\d{2}-\d{2}$", r["when"] or "")
                else "Correction date not recorded")
        lis.append(f'<li class="co-r"><p class="co-w">{when}. <a href="{esc(r["href"])}">{esc(r["what"])}</a>'
                   f'{(" (published " + esc(fmt_date(r["story_date"])) + ")") if r["story_date"] else ""}</p>'
                   f'<p class="co-t">{esc(r["text"])}</p></li>')
    listing = (f'<ol class="co-l">{"".join(lis)}</ol>' if lis else
               '<p class="lede">The desk has not published a correction yet. When it does, it is listed here '
               'with the story it belongs to.</p>')
    body = f"""<main class="wrap narrow"><section class="page">
  <h1>Corrections</h1>
  <p class="lede">When we get something wrong we fix it on the story, say so there, and list it here. A
     published address is never changed. How the desk checks its work is on
     <a href="/method.html">how we check</a>.</p>
  {listing}
  <p>To report an error, write to <a href="mailto:desk@gocheckmycrypto.com">desk@gocheckmycrypto.com</a>.</p>
  <p class="nfa">{esc(NFA)}</p>
</section></main>"""
    return shell(f"Corrections - {NAME}", "Every correction GoCheckMyCrypto has made, newest first, with the "
                 "story it belongs to.", "Corrections", body, dateline, path="/corrections.html")


def render_about(dateline):
    """ABOUT (Jack, 24 November 2026): what the site is, who operates it, how to reach it. Nothing about method: how the
    desk checks is its own page, and this page does not describe it or point to it."""
    body = f"""<main class="wrap narrow"><section class="page">
  <span class="kicker">About</span>
  <h1>About GoCheckMyCrypto</h1>
  <p class="lede">What is going on in the crypto market, in the first five minutes of any day: why it moved,
     the big movers, and the dates that matter. No hype.</p>

  <p>Much crypto "news" is paid promotion: price predictions with nothing behind them,
     "partnerships" that are self-issued press releases, and lists of coins to buy that are
     affiliate bait. We report the real news, strip the shill, and never tell you what to do
     with your money.</p>

  <p>Alongside the news, <b>Whale Watch</b> follows the large exchange flows most coverage
     ignores, and <b>Markets</b> shows the market's readings with their sources and stamps.
     This is market data, clearly labeled, never dressed up as news.</p>

  <p>Stories run under the editor's byline, {esc(EDITOR)}.</p>

  <h2>Our bias</h2>
  <p>We are biased toward the reader and against the shill, and we would rather publish nothing on a
     given day than publish something we cannot stand behind.</p>

  <h2>What we are not</h2>
  <p>We are not your financial advisor, and this is not investment advice. We report what
     happened and, carefully, what it may mean. What you do with that is yours.</p>

  <h2>Contact the desk</h2>
  <p>Tips, corrections, and questions: <a href="mailto:desk@gocheckmycrypto.com">desk@gocheckmycrypto.com</a>.</p>
  <p>Sponsorship inquiries: <a href="mailto:desk@gocheckmycrypto.com">desk@gocheckmycrypto.com</a>.
     Sponsorship never buys coverage.</p>
  <p>This website is operated by Go Check My Brands LLC, a South Carolina limited liability company.
     Contact: <a href="mailto:hello@gocheckmycrypto.com">hello@gocheckmycrypto.com</a>.</p>

  <div class="callout"><b>Read next:</b> <a href="/corrections.html">our corrections</a>.</div>
  <p class="nfa">{esc(NFA)}</p>
</section></main>"""
    return shell(f"About - {NAME}", "About GoCheckMyCrypto: why crypto moved today, the big movers and the dates ahead. "
                 "Operated by Go Check My Brands LLC.",
                 "About", body, dateline, path="/about.html")


def render_how_we_make_money(dateline):
    """The published commercial policy. Renders from explainers.PARTNERS, so a new
    relationship is disclosed by adding it there and nowhere else."""
    import explainers
    return shell(f"How we make money - {NAME}",
                 "The complete list of what this desk earns affiliate commission from, "
                 "and the rules about where those links may and may not appear.",
                 "", explainers.how_we_make_money_body(), dateline,
                 path="/how-we-make-money.html")


def render_crypto_tax(dateline):
    """Evergreen tax explainer. Every factual claim is tied to IRS primary material; see
    explainers.TAX_SOURCES. Review each January when filing season opens."""
    import explainers
    return shell(f"Crypto and tax, explained - {NAME}",
                 "What the IRS treats as a taxable event, what it does not, and why cost "
                 "basis is the hard part. United States federal tax only.",
                 "", _with_reviewed(explainers.crypto_tax_body(), "crypto-tax"), dateline, path="/crypto-tax.html")


def render_onchain_flows(dateline):
    """Learn-tier explainer with NO commercial layer; the copy lives in learn_pages.py so
    explainers.py stays exactly the money path. This page documents our own Whale Watch
    methodology, so it must be revisited whenever whale_flows.py changes."""
    import learn_pages
    return shell(f"How to read on-chain flow data - {NAME}",
                 "What an exchange transfer indicates, what it does not, and how the "
                 "Whale Watch board classifies and nets large on-chain moves.",
                 "", _with_reviewed(learn_pages.onchain_flows_body(), "onchain-flows"), dateline,
                 path="/onchain-flows.html")


def render_counterfeit_devices(dateline):
    """Evergreen device-verification explainer. Copy and affiliate config live in
    explainers.py. Every claim about tampering signs and verification is sourced to
    manufacturer documentation; see explainers.COUNTERFEIT_SOURCES and the note there
    about which conclusion is ours rather than theirs."""
    import explainers
    return shell(f"Counterfeit hardware wallets - {NAME}",
                 "How tampered devices and pre-filled recovery cards reach buyers, what a "
                 "prepared device looks like, and how to verify the one you received.",
                 "", _with_reviewed(explainers.counterfeit_devices_body(), "counterfeit-devices"), dateline,
                 path="/counterfeit-devices.html")


def _learn_card(label, title, blurb, href, read=""):
    return (f'<a class="bd-card" href="{esc(href)}" style="text-decoration:none">'
            f'<span class="bd-label">{esc(label)}</span>'
            f'<span class="bd-h3">{esc(title)}</span>'
            f'<span class="bd-read">{esc(blurb)}</span>'
            + (f'<span class="bd-stamp">{esc(read)}</span>' if read else "") + '</a>')


# THE ANCHORS (Sprint 2 item 0): every reading a tile can show has one on /learn, and a
# tile's "what this means" opens it. The reading's long explainer, where there is one.
_READING_EXPLAINER = {"bitcoin": "bitcoin", "total-cap": "market", "etf-net": "etf_flows",
                      "whale-net": "whale_flows", "stablecoin-float": "stablecoins",
                      "funding": "leverage", "open-interest": "leverage",
                      "fear-greed": "sentiment", "network-fee": "network"}


def _learn_readings(by_tile):
    import tile as _tile

    def href(key):
        e = by_tile.get(_READING_EXPLAINER.get(key))
        return f'/learn/{e["slug"]}.html' if e else ""
    return _tile.learn_readings(href)


def render_learn(dateline):
    """/learn (C3): the explainer hub, mirroring the Board.

    The old page was four headings over thirteen bare links. This is three carded
    tiers: the eight Board explainers in Board order, then the Chart Master's
    practice surfaces, then the custody and tax education. Every card carries a
    label, a title, a blurb and, where the length can be measured from the page
    itself, a read time. Where it cannot be measured the line is omitted rather
    than guessed, which is the same rule the tiles follow.
    """
    exps = load_explainers()
    order = [k for k in ("bitcoin", "market", "etf_flows", "whale_flows", "leverage",
                         "stablecoins", "sentiment", "network")]
    by_tile = {e.get("board_tile"): e for e in exps}
    tile_names = {"bitcoin": "Bitcoin", "market": "Whole market",
                  "etf_flows": "ETF flows", "whale_flows": "Whale flows",
                  "leverage": "Leverage", "stablecoins": "Stablecoin supply",
                  "sentiment": "Crowd sentiment", "network": "Network"}
    board_cards = "".join(
        _learn_card(tile_names.get(t, t), by_tile[t]["title"],
                    by_tile[t].get("meta_description") or "",
                    f'/learn/{by_tile[t]["slug"]}.html',
                    (by_tile[t].get("read_time") or "") and f'{by_tile[t]["read_time"]} read')
        for t in order if t in by_tile)

    # The Chart Master's surfaces are interactive, not articles: a read time would be
    # a fiction. Each card says what the thing is instead.
    cm_cards = "".join([
        _learn_card("Daily read", "The chart read",
                    "One plain-language pass over what the numbers are doing today, and "
                    "what would change the read.", "/chartmaster.html"),
        # UX-8: the two cards that pointed at #oracle and #exam are gone with the
        # blocks they linked to. A card whose anchor no longer exists is a link into
        # the middle of a page with nothing there.
        _learn_card("Reference", "Terms, in plain words",
                    "The terms this desk's reporting uses, defined once, in the order a "
                    "beginner meets them.", "/chartmaster.html#rsi101"),
    ])

    import explainers as _ex
    guide_cards = "".join(
        _learn_card(_LEARN_TILE.get(e.get("slug"), "Guide"), e.get("title") or "",
                    e.get("blurb") or "", f'/{e.get("slug")}.html',
                    (lambda m: f"{m} min read" if m else "")(
                        _learn_read_min(e.get("slug") or "")))
        for e in (_ex.EXPLAINERS or []) if e.get("status") == "published")

    def sec(eye, h2, cards, more=""):
        if not cards:
            return ""
        return (f'<section class="bd-mod"><div class="bd-sec"><div class="bd-sec-l">'
                f'<span class="bd-eyebrow">{esc(eye)}</span>'
                f'<h2 class="bd-h2">{esc(h2)}</h2></div>{more}</div>'
                f'<div class="bd-cards4">{cards}</div></section>')

    body = f"""<main class="wrap"><section class="page">
  <h1 class="lx-h1" style="margin-bottom:6px">{esc(task_name("learn"))}</h1>
  <p class="lx-dek">Every number this desk publishes has a page explaining what it
     measures, why it moves, and what it does not tell you. No jargon left undefined.</p>
  {sec("The eight tiles", "One explainer for every number on Markets", board_cards,
       '<a class="bd-more" href="/pulse.html">Open Markets</a>')}
  {_learn_readings(by_tile)}
  {sec(task_name("charts"), "Learn the charts by reading them", cm_cards,
       '<a class="bd-more" href="/chartmaster.html">Open Charts</a>')}
  {sec("Owning it safely", "Custody, counterfeits, and tax", guide_cards)}
</section></main>"""
    return shell(f"{name_title('learn')} - {NAME}",
                 "Plain-language explainers for every number on Markets: ETF flows, "
                 "whale flows, leverage, stablecoin supply, sentiment, Bitcoin fees and more.",
                 "Learn", body, dateline, path="/learn.html", system_css=True)


def render_cold_storage(dateline):
    """Evergreen custody explainer. The copy and the affiliate config live in
    explainers.py so the entire commercial surface of the site is one auditable file."""
    import explainers
    return shell(f"Cold storage, explained - {NAME}",
                 "Exchange, hot wallet, or cold storage: who holds the keys in each, what "
                 "each is for, and when a hardware wallet is worth buying.",
                 "", _with_reviewed(explainers.cold_storage_body(), "cold-storage"), dateline,
                 path="/cold-storage.html")


def render_standards(dateline):
    """/standards.html kept resolving (no URL changes). Method and standards were one page said twice;
    "How we check" at /method.html is the one page now (NAMES.md section 4), so this address carries the
    pointer and names that page as its canonical."""
    body = f"""<main class="wrap narrow"><section class="page">
  <h1>Standards and corrections</h1>
  <p class="lede">This page moved. Our standards are now on <a href="/method.html">how we check</a>, and
     every correction is listed on <a href="/corrections.html">corrections</a>.</p>
  <p class="nfa">{esc(NFA)}</p>
</section></main>"""
    return shell(f"Standards and corrections - {NAME}", "GoCheckMyCrypto's standards are on how we check; "
                 "corrections are listed on the corrections page.", "Standards", body, dateline,
                 path="/standards.html", canonical_path="/method.html")


def render_accessibility(dateline):
    """Accessibility conformance statement.

    MAINTENANCE, and this matters more than most pages: every factual claim below is a
    claim about testing that was actually run. TESTED_ON, the page counts, the widths, the
    themes and the axe version are the record of one specific sweep. If you change what is
    tested, change this page in the same commit. If a claim here stops being true, the page
    is worse than no page at all. Never add the words certified or compliant, and never
    imply a third party checked any of this.
    """
    body = f"""<main class="wrap narrow"><section class="page">
  <span class="kicker">Accessibility</span>
  <h1>Accessibility statement</h1>
  <p class="lede">What we test, how we test it, what we have not tested, and how to tell us
     when something is in your way.</p>

  <h2>Where we stand</h2>
  <p>We aim to meet <strong>WCAG 2.1 Level AA</strong>. This is a
     <strong>self-assessment</strong>. We ran the testing described below ourselves and are
     reporting what it found. No outside party has audited or verified this site, and
     nothing on this page is a certification or a claim of legal compliance.</p>

  <h2>What was tested, and when</h2>
  <p>Last full review: <strong>{ACCESSIBILITY_TESTED_ON}</strong>.</p>
  <p>The review covered <strong>{ACCESSIBILITY_PAGE_COUNT} pages</strong>: every standalone
     page on the site, including the home page, News, Whale Watch, Markets and each
     of its eight boards, Charts, the Learn explainers, Archive, and the trust and
     policy pages. Articles are generated from a single shared template, so two article
     pages were tested as samples of it rather than all {ACCESSIBILITY_ARTICLE_COUNT} of
     them. Each page was tested in <strong>both the light and dark themes</strong>, at
     <strong>1280px and 375px wide</strong>.</p>
  <p>That is the whole scope. Pages, themes and widths outside that list were not part of
     this review.</p>

  <h2>How it was tested</h2>
  <p>Automated testing used <strong>axe-core {ACCESSIBILITY_AXE_VERSION}</strong> against
     the rendered pages in a real browser, running the WCAG 2.0 A/AA, WCAG 2.1 A/AA and
     best-practice rule sets. That automated pass currently reports
     <strong>no violations</strong> across the pages, themes and widths listed above.</p>
  <p>Automated tools catch a minority of accessibility problems, so the following checks
     were also performed by hand:</p>
  <ul class="rule-list">
    <li><strong>Keyboard.</strong> Every control reached and operated by keyboard alone,
        with a visible focus indicator, a working skip-to-content link, and no traps.</li>
    <li><strong>Contrast.</strong> Text and interface colors measured against AA ratios in
        all three theme scopes, including the dark data boards.</li>
    <li><strong>Structure.</strong> Heading order, one h1 per page, landmark regions, list
        semantics, and scoped table headers.</li>
    <li><strong>Forms and controls.</strong> Labels, grouping, and error handling on every
        input on the site.</li>
    <li><strong>Motion and media.</strong> A pause control for moving content, and the
        browser's reduced-motion setting honored independently of it.</li>
    <li><strong>Dynamic content.</strong> Live regions and focus movement where the page
        updates without a reload.</li>
    <li><strong>Reflow and zoom.</strong> Readable and operable at 320px and at 200% zoom,
        with wide data tables scrolling inside their own containers.</li>
    <li><strong>Target size.</strong> Interactive controls checked for adequate hit area.</li>
  </ul>

  <h2>What we have not tested</h2>
  <p><strong>We have not tested this site with a screen reader or any other assistive
     technology.</strong> No testing with NVDA, JAWS, VoiceOver, TalkBack, voice control,
     or switch access has been performed. Passing automated checks and our manual checks
     is not the same as being usable with those tools, and we are not going to imply
     otherwise. This is the largest known gap in the review.</p>
  <p>We have also not conducted usability testing with disabled users, which is the only
     method that reliably finds the problems the rest of this page misses.</p>

  <h2>Known limitations</h2>
  <p><strong>This site publishes new content automatically, on a schedule, without a human
     reviewing each page before it goes out.</strong> Stories are generated and published
     several times a day. A new story can introduce an accessibility problem that did not
     exist at the last review, and it can be live for hours or days before anyone notices.
     The statement above describes the state of the site at the review date. It is not a
     guarantee about a page published after it.</p>
  <p>The same applies to the data boards, which redraw charts and tables from live market
     feeds on every build.</p>
  <p>Some content is outside our control: embedded material from third parties, and source
     documents we link to on other organizations' sites, are not covered by this review.</p>

  <h2>Tell us if something is in your way</h2>
  <p>If any part of this site is difficult or impossible for you to use, please tell us. You
     do not need to know why it is broken or what the standard says. Describing what you
     were trying to do and what happened is enough, and telling us which browser or
     assistive technology you were using helps us reproduce it.</p>
  <p><strong>Email <a href="mailto:desk@gocheckmycrypto.com">desk@gocheckmycrypto.com</a>.</strong>
     We read every message and aim to reply within five business days. If we can fix the
     problem we will, and if we cannot fix it quickly we will tell you where it stands and
     what the alternative is in the meantime.</p>
  <p>Reports of specific barriers are the most useful accessibility information we get,
     more useful than any scan, and they are why this page has an address on it.</p>

  <p class="nfa">This statement was last reviewed on {ACCESSIBILITY_TESTED_ON} and is
     updated when the site is retested.</p>
</section></main>"""
    return shell(f"Accessibility statement - {NAME}",
                 "Our WCAG 2.1 AA self-assessment: what was tested, how, what has not been "
                 "tested, known limitations, and how to report a barrier.",
                 "Accessibility", body, dateline, path="/accessibility.html")


def render_privacy(dateline):
    body = f"""<main class="wrap narrow"><section class="page">
  <span class="kicker">Privacy</span>
  <h1>Privacy policy</h1>
  <p class="lede">What this site actually collects, which is very little, and where the little
     goes. No accounts, no ads, no cookies set by us.</p>

  <h2>Email addresses</h2>
  <p>This site has no sign-up form and sends no newsletter. It asks you for nothing. An earlier form
     closed in September 2026, before any newsletter was sent; if you used it and want your address
     deleted, write to the desk at the address below.</p>

  <h2>Analytics</h2>
  <p>Every page, the home page included, loads one Cloudflare Web Analytics beacon. It sets no cookies:
     it counts page views and referrers in aggregate and does not build profiles or track you across
     other sites. Cloudflare processes those requests under its own privacy policy.</p>

  <h2>Hosting and server logs</h2>
  <p>The site is served by Netlify. Like any web host, Netlify's infrastructure sees standard
     request data (your IP address and browser user agent) and keeps its own server logs under
     its own privacy policy. We do not receive or store that data ourselves.</p>

  <h2>Live prices</h2>
  <p>The home page asks our own server (api.gocheckmy.com, also hosted by Netlify) for its live
     prices. That server reads CoinMarketCap or CoinGecko once for every reader, so neither of them
     sees your IP address. If it does not answer, and for the charts on coin pages, your browser asks
     CoinGecko's public API (api.coingecko.com) directly. That request comes from you, so CoinGecko
     sees your IP address, governed by its own privacy policy. No identifier from this site is
     attached.</p>

  <h2>Fonts</h2>
  <p>Typefaces are served from this site. Your browser makes no request to Google, or to any
     other font host, when a page loads.</p>

  <h2>Links out</h2>
  <p>Stories link their sources, and dashboards link the services behind their data. Once you
     leave this site, the site you land on operates under its own privacy policy.</p>

  <h2>Contact</h2>
  <p>This website is operated by Go Check My Brands LLC, a South Carolina limited liability company.
     Contact: <a href="mailto:hello@gocheckmycrypto.com">hello@gocheckmycrypto.com</a>.</p>
  <p>Questions about this policy or your data:
     <a href="mailto:desk@gocheckmycrypto.com">desk@gocheckmycrypto.com</a>. A human reads it.</p>

  <h2>Changes</h2>
  <p>This policy changes only when the site's behavior changes, and the date below moves when it
     does. Last updated December 21, 2026.</p>
</section></main>"""
    return shell(f"Privacy - {NAME}",
                 "What GoCheckMyCrypto collects and where it goes: cookieless Cloudflare analytics, "
                 "and nothing else. No accounts, no sign-up form, no ads.",
                 "Privacy", body, dateline, path="/privacy.html")


def render_terms(dateline):
    body = f"""<main class="wrap narrow"><section class="page">
  <span class="kicker">Terms</span>
  <h1>Terms of use</h1>
  <p>This website is operated by Go Check My Brands LLC, a South Carolina limited liability company.
     Contact: <a href="mailto:hello@gocheckmycrypto.com">hello@gocheckmycrypto.com</a>.</p>

  <h2>Not financial advice</h2>
  <p>GoCheckMyCrypto publishes market news, on-chain data, and plain-language analysis for
     education and information only. Nothing on this site is financial, investment, legal, or tax
     advice, and nothing here is a recommendation to buy, sell, or hold any asset. Crypto assets
     are volatile and you can lose money. Decisions about your money are yours alone; if you need
     advice, get it from a licensed professional who knows your situation.</p>

  <h2>Informational purposes only</h2>
  <p>Stories, dashboards, and commentary are assembled from public third-party sources (exchanges,
     public APIs, news outlets, on-chain data). Data can be delayed, revised, or wrong at the
     source. Verify anything that matters against primary sources before you act on it.</p>

  <h2>No warranty</h2>
  <p>The site and its data are provided "as is" and "as available," without warranties of any
     kind, express or implied, to the maximum extent permitted by law. We do not warrant that the
     site is accurate, complete, current, or uninterrupted.</p>

  <h2>Limitation of liability</h2>
  <p>To the fullest extent permitted by law, GoCheckMyCrypto and its operators are not liable for
     any loss or damage arising from your use of this site or reliance on its content, including
     trading losses and indirect, incidental, or consequential damages.</p>

  <h2>Governing law</h2>
  <p>These terms are governed by the laws of the State of South Carolina, without regard to
     conflict-of-law rules. If you do not agree with these terms, please do not use the site.</p>

  <p class="nfa">Last updated July 14, 2026.</p>
</section></main>"""
    return shell(f"Terms of Use - {NAME}",
                 "What GoCheckMyCrypto is and is not: market news and data for education, "
                 "not financial advice, with no warranty.",
                 "Terms", body, dateline, path="/terms.html")


def flows_chart_svg(by_asset, narrow=False):
    """Diverging horizontal bar chart of net whale exchange flow per volatile asset. Inline SVG,
    offline, theme-aware (fills use the site's CSS variables). Polarity is encoded three ways so
    it never relies on red/green alone: side of the zero line, the sign in the label, and color.
    Left/red = net onto exchanges (sell pressure); right/green = net off exchanges (accumulation)."""
    if not by_asset:
        return '<div class="empty"><span class="k">No exchange-relevant whale moves in window</span></div>'
    # C-8: four columns, so a label can never land on another label. The value used to
    # float at the end of its own bar (x = cx - length - 8, anchored end), which walks
    # left as the bar grows; on the longest bar it reached the symbol sitting at a fixed
    # x=8 and printed "$62.6M" over "BTC" as "$62BTC". Both labels have their own column
    # now and the bars get what is left.
    W, row_h, bar_h = 720, 46, 20
    SYM_W, VAL_W, GAP = 64, 118, 10
    if narrow:      # Sprint 9.5: the phone geometry (NARROW_FS-unit labels in a NARROW_W box)
        W, row_h, bar_h = NARROW_W, 40, 18
        SYM_W, VAL_W, GAP = 42, 98, 8     # 98 units hold "+$296.0M off"; at 60 the longest bar ran under it
    bar_l, bar_r = SYM_W, W - VAL_W
    cx = (bar_l + bar_r) / 2
    half = (bar_r - bar_l) / 2 - GAP
    top = 44
    H = top + len(by_asset) * row_h + 16
    max_abs = max((abs(a.get("net_usd", 0)) for a in by_asset), default=1) or 1
    _fcls = ' class="flows-n"' if narrow else ""
    parts = [f'<svg{_fcls} viewBox="0 0 {W} {H}" width="100%" role="img" '
             f'aria-label="Net whale exchange flow by asset: left of the line onto exchanges, which can precede selling; right of it off exchanges, which suggests accumulation" '
             f'style="max-width:100%;height:auto">']
    # axis labels + zero line
    if narrow:
        parts.append(f'<text x="{cx-8:.0f}" y="20" text-anchor="end" class="ax">&#8592; onto</text>')
        parts.append(f'<text x="{cx+8:.0f}" y="20" text-anchor="start" class="ax">off &#8594;</text>')
    else:
        parts.append(f'<text x="{cx-12:.0f}" y="20" text-anchor="end" class="ax">&#8592; onto exchanges (sell pressure)</text>')
        parts.append(f'<text x="{cx+12:.0f}" y="20" text-anchor="start" class="ax">off exchanges (accumulation) &#8594;</text>')
    parts.append(f'<line x1="{cx}" y1="30" x2="{cx}" y2="{H-8}" class="zero"/>')
    for i, a in enumerate(by_asset):
        y = top + i * row_h
        net = a.get("net_usd", 0)
        length = (abs(net) / max_abs) * half
        cy = y + row_h / 2
        by = cy - bar_h / 2
        parts.append(f'<text x="0" y="{cy+5:.0f}" class="sym">{esc(a.get("symbol",""))}</text>')
        if net < 0:  # onto exchanges, extend left, red
            parts.append(f'<rect x="{cx-length:.1f}" y="{by:.0f}" width="{length:.1f}" height="{bar_h}" '
                         f'rx="4" fill="var(--down)"/>')
            parts.append(f'<text x="{W:.0f}" y="{cy+5:.0f}" text-anchor="end" class="val">'
                         f'{esc(flow_tag(net))}</text>')
        else:  # off exchanges, extend right, green
            parts.append(f'<rect x="{cx:.1f}" y="{by:.0f}" width="{length:.1f}" height="{bar_h}" '
                         f'rx="4" fill="var(--up)"/>')
            parts.append(f'<text x="{W:.0f}" y="{cy+5:.0f}" text-anchor="end" class="val">'
                         f'{esc(flow_tag(net))}</text>')
    parts.append("</svg>")
    return "\n".join(parts)   # B6: the two axis labels were joined with nothing between them


def ww_hero():
    """C-2: retired. This rendered a full-width poster strip with a 3MB loop behind it
    (pulse-loop 3.0MB on /pulse, whale-loop 3.4MB on /flows, the wizard on
    /chartmaster). The audit's ruling: data pages are tables and charts, never posters.
    The page opens with its own content now; the hero the reader gets is the Board band
    (C-21), which is one dark surface on the site rather than three."""
    return ""



def _win_phrase(hours):
    """Human window label: '24 hours', '48 hours', '7 days'."""
    hours = int(hours or 24)
    if hours >= 48 and hours % 24 == 0:
        return f"{hours // 24} days"
    return f"{hours} hour" if hours == 1 else f"{hours} hours"


WHALE_FLOOR_USD = 50_000_000  # whale_flows' floor, so "$50M or more" stays true


def whale_window(flows):
    """ONE QUERY, TWO OUTPUTS (4 October 2026). /flows said "No exchange-size whale moves
    hit the public feed in the last 24 hours" above a table of sixteen $50M transfers:
    the sentence spoke about one window and the table listed another. Both now come from
    here: one window (the file's own), one threshold, and the sentence states the count,
    the window and the net of exactly the rows the tables list."""
    win = _win_phrase((flows or {}).get("window_hours", 24))
    ins = [m for m in (flows or {}).get("top_inflows") or [] if (m.get("usd") or 0) >= WHALE_FLOOR_USD]
    outs = [m for m in (flows or {}).get("top_outflows") or [] if (m.get("usd") or 0) >= WHALE_FLOOR_USD]
    n = len(ins) + len(outs)
    net = ((flows or {}).get("volatile") or {}).get("net_usd")
    if not n:
        sentence = f"No transfers of $50M or more touched an exchange in the last {win}."
    else:
        sentence = (f"{n} transfer{'' if n == 1 else 's'} of $50M or more touched an "
                    f"exchange in the last {win}")
        amt, words, _c = flow_words(net)
        sentence += (f"; volatile coins net {amt} {words}." if amt else ".")
    wid = (flows or {}).get("window_widened_from")
    if wid and n:
        sentence = (f"None in the last {_win_phrase(wid)}, so this board reads a wider "
                    f"window. " + sentence)
    return {"inflows": ins, "outflows": outs, "moves": ins + outs, "count": n,
            "window": win, "net": net, "sentence": sentence}


def left_out_words(history):
    """What the weekly bars leave out, in words, from the file's own weeks; "" for a file written before it recorded them."""
    weeks = [w for w in history or [] if isinstance(w.get("set_apart_usd"), (int, float))]
    if not weeks:
        return ""
    top = max(weeks, key=lambda w: w["set_apart_usd"])
    said = " An exchange moving coins between its own wallets is not counted."
    if top["set_apart_usd"] > 0:
        said += (f" Nor are coins moved between an exchange's cold storage and a wallet with no name on it: "
                 f"{fmt_usd(top['set_apart_usd'])} in the week ending {top.get('week_ending')}, the most of these weeks.")
    return said


def render_flows(flows, dateline):
    if not flows or (not flows.get("by_asset") and not flows.get("top_inflows")):
        body = ww_hero() + f"""<main class="wrap"><section class="page">
  <h1>{esc(task_name("flows"))}</h1>
  <p class="lede">Where the whales are moving. Large transfers onto exchanges (can precede selling) against off into
     self-custody (accumulation). Off exchanges is positive and green; onto exchanges is
     negative and red.</p>
  <div class="empty"><span class="k">A quiet stretch</span>
    <p style="margin:.6em 0 0">Whale Alert's public feed only carries the very largest
    transfers (roughly $50M and up), and none touched an exchange recently. The board
    refreshes with every site build; check back soon.</p></div>
</section></main>"""
        return shell(f"{name_title('flows')} - {NAME}", "Follow the money: whale exchange flows.",
                     "Flows", body, dateline, path="/flows.html")

    v = flows.get("volatile", {})
    s = flows.get("stablecoins", {})
    # an absent volatile reading arrives as None from the snapshot's view (8 October 2026)
    net = v.get("net_usd")
    if not isinstance(net, (int, float)) or not _flows_have_data(flows):
        net = None
    # SPRINT B, B1: the tiles and the By exchange table are one fact. The assertion runs on every build; on a mismatch the
    # build warns and the tiles draw the ROWS' sums, so a tile can never disagree with the table under it.
    stable_tile = stable_net(s)
    _probs = flows_assert(flows)
    if _probs:
        print("::warning::flows: " + "; ".join(_probs) + " (the tiles draw the table's sums)")
        _ks = flow_kind_sums(flows)
        stable_tile = _ks[0]
        if net is not None:
            net = _ks[1]
    dir_word = ("off exchanges" if (net or 0) >= 0 else "onto exchanges") if net is not None else v.get("direction", "")
    dir_cls = "up" if (net or 0) >= 0 else "down"
    ribbon = ""
    if flows.get("example"):
        ribbon = ('<div class="callout"><b>Example board.</b> These are illustrative figures from '
                  'sample data, shown so you can see the format. Live flows arrive with the next site build.</div>')
    ww = whale_window(flows)
    # the "what it cannot tell you" explainer names the source that actually produced this
    # snapshot (whale_flows falls back to Blockscout when Whale Alert's feed is down)
    src_line = ('Only the very largest Ethereum ERC-20 transfers visible on the '
                '<a href="https://eth.blockscout.com/" rel="nofollow">Blockscout</a> public '
                'explorer ($50M and up) appear here'
                if flows.get("source") == "blockscout" else
                'Only moves large enough for <a href="https://whale-alert.io/" '
                'rel="nofollow">Whale Alert</a> to post publicly (roughly $50M and up) '
                'appear here')
    # deterministic 'now' anchor for move ages: the newest transfer in the window
    # Ages are measured from the reading's own instant. They were measured from the
    # newest move, so a transfer 28 hours old read "4h ago" under a sentence saying
    # nothing had moved in 24 hours.
    _g = _utc_dt(flows.get("generated_utc") or "")
    now_ts = _g.timestamp() if _g else max((m.get("ts") or 0 for m in ww["moves"]), default=0)

    def _move_rows(moves):
        rows = ""
        for m in moves:
            usd = fmt_usd(m.get("usd", 0))
            # the receipt: the transfer itself, on the source that actually saw it (a move
            # from the Blockscout fallback carries its own explorer url; Whale Alert moves
            # keep the classic link)
            url = m.get("url") or (
                f'https://whale-alert.io/transaction/{m["blockchain"]}/{m["hash"]}'
                if m.get("hash") and m.get("blockchain") else "")
            usd_html = f'<a href="{esc(url)}" rel="nofollow">{esc(usd)}</a>' if url else esc(usd)
            age = ""
            if m.get("ts") and now_ts:
                h = max(0, round((now_ts - m["ts"]) / 3600))
                # STALE STATE (Sprint 9.1): the age is true at the reading's instant; asof.js
                # recomputes it from data-ago (the move's epoch seconds) when the page is READ, and
                # dims a move that has outrun the 24-hour window the page claims
                age = (f'<span class="mut" data-ago="{int(m["ts"])}"> &middot; {h}h ago</span>' if h else
                       f'<span class="mut" data-ago="{int(m["ts"])}"> &middot; latest</span>')
            rows += (f'<tr><td class="sym2">{esc(m.get("symbol",""))}{" &middot; stable" if m.get("stable") else ""}</td>'
                     f'<td class="num">{usd_html}</td>'
                     f'<td style="white-space:normal">&rarr; {esc(venue_name(m.get("to")))}{age}'
                     f'<br><span class="mut">from {esc(venue_name(m.get("from")))}</span></td></tr>')
        return rows

    move_rows = _move_rows(ww["inflows"])
    out_rows = _move_rows(ww["outflows"])
    apart_rows = _move_rows((flows.get("set_apart") or {}).get("moves") or [])
    _kind_rows = flows.get("by_exchange_kind")
    if _kind_rows:
        # SPRINT B, B1: one row per exchange and class, so the stablecoin and volatile tiles are sums of rows on this table
        ex_rows = "".join(
            f'<tr><td class="sym2" style="text-transform:none">{esc(venue_name(e.get("exchange")))}, '
            f'{"stablecoins" if e.get("kind") == "stablecoins" else "volatile assets"}</td>'
            f'<td class="pnum xs-x" style="color:var(--down)">{_flow_cell(e.get("inflow_usd"))}</td>'
            f'<td class="pnum xs-x" style="color:var(--up)">{_flow_cell(e.get("outflow_usd"))}</td>'
            f'<td class="pnum">{esc(flow_tag(e.get("net_usd", 0)))}</td></tr>' for e in _kind_rows)
    else:
        ex_rows = "".join(
            f'<tr><td class="sym2" style="text-transform:none">{esc(venue_name(e.get("exchange")))}</td>'
            f'<td class="pnum xs-x" style="color:var(--down)">{_flow_cell(e.get("inflow_usd"))}</td>'
            f'<td class="pnum xs-x" style="color:var(--up)">{_flow_cell(e.get("outflow_usd"))}</td>'
            f'<td class="pnum">{esc(flow_tag(e.get("net_usd", 0)))}</td></tr>'
            for e in flows.get("by_exchange", []))
    winp = _win_phrase(flows.get("window_hours", 24))
    # pace vs the last quarter: |net| in this window against the median week's |net|,
    # scaled to the window length, so the headline number arrives with a judgment
    pace_html = ""
    med = flows.get("weekly_median_abs_usd") or 0
    win_h = flows.get("window_hours", 24) or 24
    if med and net is not None:
        pace = abs(net) / (med * win_h / 168)
        pace_html = f' &middot; about {pace:.1f}x the 13-week median week&rsquo;s pace'
    biggest = max(ww["moves"], key=lambda m: m.get("usd", 0), default=None)
    big_html = ""
    if biggest:
        big_html = f"""<div class="stat">
      <span class="lab">Biggest single move</span>
      <span class="big">{esc(fmt_usd(biggest.get("usd", 0)))}</span>
      <span class="sub">{esc(biggest.get("symbol", ""))} &rarr; {esc(venue_name(biggest.get("to", "")))}</span>
    </div>"""
    # NO "$0" FROM AN ABSENT READING (8 October 2026): the stat says what it is waiting for.
    if net is None:
        vol_stat = ('<span class="big"><span class="mut" style="font-size:.5em">no reading'
                    f'</span></span><span class="sub">{esc(WHALE_WAITING)}</span>')
    else:
        vol_stat = (f'<span class="big {dir_cls}">{esc(flow_words(net)[0] if net else "none")}</span>'
                    f'<span class="sub">net {esc(dir_word)} &middot; gross '
                    f'{_flow_cell(v.get("inflow_usd", 0))} onto / '
                    f'{_flow_cell(v.get("outflow_usd", 0))} off{pace_html}</span>')
    body = ww_hero() + f"""<main class="wrap"><section class="page">
  <h1>{esc(task_name("flows"))}</h1>
  <p class="lede">Where the whales are moving. Large transfers onto exchanges (can precede selling) against off into
     self-custody (accumulation), last {winp}. Off exchanges is positive and green; onto
     exchanges is negative and red.</p>
  <p class="bd-src"{_asof_attr_ts(flows.get("generated_utc") or "")}>{_flows_asof(flows)}</p>
  {ribbon}
  <p class="ww-sentence"><b>{esc(ww["sentence"])}</b></p>

  <div class="stats">
    <div class="stat">
      <span class="lab">Volatile assets, net ({esc(winp)})</span>
      {vol_stat}
    </div>
    <div class="stat">
      <span class="lab">Stablecoins, net</span>
      <span class="big">{_flow_big(stable_tile, stable_flow_words)}</span>
      <span class="sub">net stablecoins {esc(stable_flow_words(stable_tile)[1] or "")}</span>
    </div>
    {big_html}
    <div class="stat">
      <span class="lab">Exchange-size moves</span>
      <span class="big">{ww["count"]}</span>
      <span class="sub">$50M+ transfers in {esc(winp)}</span>
    </div>
  </div>

  <div class="board-grid">
    <div>
      <div class="sec-head"><h2>Net flow by asset</h2><span class="bar"></span></div>
      <div class="chartcard">{both_geometries(flows_chart_svg, flows.get("by_asset", []))}</div>
      {f'''<div class="sec-head" style="margin-top:18px"><h2>The 13-week trend</h2><span class="bar"></span></div>
      <div class="chartcard">{flow_ledger(
          [(w.get("week_ending", ""), w.get("net_usd", 0),
            f'{w.get("moves", 0)} exchange-size moves') for w in flows.get("history", [])],
          aria="Weekly net exchange flow, last 13 weeks", compact=True, fmt=flow_tag, partial_last=True)}</div>
      <p class="pc-note" style="margin-top:8px">Weekly net flow for volatile assets, calendar weeks ending Saturday (Eastern),
      newest first. The newest bar, drawn hatched, is the week to date: it is still filling in and will change.{esc(left_out_words(flows.get("history")))}</p>''' if flows.get("history") else ""}
      {f'''<div class="sec-head" style="margin-top:18px"><h2>By exchange</h2><span class="bar"></span></div>
      {fit_toggle("fit-ex")}<div class="movetable fit-tbl" tabindex="0" role="region" aria-label="Net flow by exchange (scrollable)"><table>
        <thead><tr><th><span class="sr-only">Exchange</span></th><th class="xs-x">Onto exchange</th><th class="xs-x">Off exchange</th><th>Net</th></tr></thead>
        <tbody>{ex_rows}</tbody></table></div>
      <p class="pc-note" style="margin-top:6px">Window totals per named exchange and class; net + = more
      left than arrived (off exchanges), net - = more arrived (onto exchanges). Amounts in the move tables link to the transfer itself on Whale Alert.</p>''' if ex_rows else ""}
    </div>
    <div class="stack">
      <div class="sec-head"><h2>Biggest moves onto exchanges</h2><span class="bar"></span></div>
      <div class="movetable" tabindex="0" role="region" aria-label="Biggest moves onto exchanges (scrollable)"><table><tbody>{move_rows or '<tr><td class=mut>None in window.</td></tr>'}</tbody></table></div>
      <div class="sec-head"><h2>Biggest moves off exchanges</h2><span class="bar"></span></div>
      <div class="movetable" tabindex="0" role="region" aria-label="Biggest moves off exchanges (scrollable)"><table><tbody>{out_rows or '<tr><td class=mut>None in window.</td></tr>'}</tbody></table></div>
      {f'''<div class="sec-head"><h2>Listed, not counted</h2><span class="bar"></span></div>
      <div class="movetable" tabindex="0" role="region" aria-label="Moves between an exchange's cold storage and a wallet with no name (scrollable)"><table><tbody>{apart_rows}</tbody></table></div>
      <p class="pc-note" style="margin-top:6px">Coins moved between an exchange&rsquo;s cold storage and a wallet with no name on it. Cold storage is the
      exchange&rsquo;s own, so these are in none of the totals here.</p>''' if apart_rows else ""}
    </div>
  </div>

  <div class="sec-head" style="margin-top:30px"><h2>Whale watching 101</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab sell">Onto exchanges</span>
      <p>To sell a large amount of crypto, a whale usually has to move it onto an exchange first.
      So when BTC or ETH flows heavily <b>onto</b> exchanges on net, it can mean big holders are
      getting into position to sell. That is the sell-pressure side of the chart. For how this
      board classifies a transfer, and what a net figure can and cannot support, see
      <a href="/onchain-flows.html">how to read on-chain flow data</a>.</p></div>
    <div class="learn"><span class="lab buy">Off exchanges</span>
      <p>Coins withdrawn from an exchange usually head to self-custody: wallets the holder
      controls directly, often cold storage. Money tends to go there to sit, so net
      <b>outflow</b> historically reads as accumulation. That is the other side.
      If you want the mechanics of how that custody actually works, we explain it in
      <a href="/cold-storage.html">cold storage, explained</a>.</p></div>
    <div class="learn"><span class="lab">Stablecoins flip the logic</span>
      <p>Stablecoins like USDT and USDC are what traders call crypto's dry powder. When they flood <b>onto</b>
      exchanges, buyers may be staging money for purchases; when they leave, that money
      is stepping out of the arena. That is why we score them separately from volatile assets.</p></div>
    <div class="learn"><span class="lab">What it cannot tell you</span>
      <p>Whales move money for many reasons: custody rotations, transfers between their own
      wallets, over-the-counter deals. {src_line}, and exchanges are identified by name.
      Treat this board as context for the news above it, never as a trade signal on its
      own.</p></div>
  </div>
  {data_stamp(flows, what="This whale board")}
</section></main>"""
    return shell(f"{name_title('flows')} - {NAME}", "Follow the money: net whale exchange flows by asset.",
                 "Flows", body, dateline, path="/flows.html")


# ---- market pulse -------------------------------------------------------------

def spark_svg(values, w=230, h=44, cls="spark"):
    """Tiny inline sparkline; server-rendered, no JS."""
    vals = [float(v) for v in (values or []) if v is not None]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1.0
    pts = []
    for i, v in enumerate(vals):
        x = 3 + i * (w - 6) / (len(vals) - 1)
        y = 3 + (h - 6) * (1 - (v - lo) / rng)
        pts.append(f"{x:.1f},{y:.1f}")
    _d = _glow.direction(vals)
    return (f'<svg class="{cls}" viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" '
            f'preserveAspectRatio="none" role="img" aria-hidden="true" style="overflow:visible">'
            f'{_glow.line(" ".join(pts), _d, stretched=True, width=2)}'
            f'{_glow.marks(_glow.parse(" ".join(pts)), vals, _d, stretched=True)}</svg>')


FNG_BANDS = [(0, 25, "#C0392B", "Extreme fear"), (25, 45, "#D9822B", "Fear"),
             (45, 55, "#9AA0A6", "Neutral"), (55, 75, "#6FA26B", "Greed"),
             (75, 100, "#2E7D4F", "Extreme greed")]

# chart data colors: the main series is always direction-coded on the market scale
# (green ended higher than it started, red ended lower); overlays are neutral references.
C_UP = "var(--up-line)"      # Program 7: chart lines take the line shades of the tokens
C_DOWN = "var(--down-line)"
C_SMA50 = "#8F6BD6"   # violet, the 50-day average overlay
C_SMA200 = "#8A93A0"  # slate, the 200-day average overlay


def trend_color(series):
    """The market color for a series: green if it ended at or above where it started."""
    vals = [float(v) for v in (series or []) if v is not None]
    return C_UP if len(vals) < 2 or vals[-1] >= vals[0] else C_DOWN



def spark_widget(values, period, dollars=True):
    """A spark that MEASURES: colored by its period direction (green ended higher, red
    ended lower), end dot, and the period + high/low range printed beneath - a mini chart
    with scale, not a decorative squiggle."""
    vals = [float(v) for v in (values or []) if v is not None]
    if len(vals) < 2:
        return ""
    color = "var(--up)" if vals[-1] >= vals[0] else "var(--down)"
    lo, hi = fmt_tick(min(vals), dollars), fmt_tick(max(vals), dollars)
    return (f'<span style="color:{color}">{spark_svg(vals)}</span>'
            f'<span class="w-range">{esc(period)} range {lo} &ndash; {hi}</span>')

def fmt_tick(n, dollars=True):
    """Compact axis label: $82K / $310B / 45. Whole numbers below 1000."""
    n = float(n)
    sign = "-" if n < 0 else ""
    a = abs(n)
    p = "$" if dollars else ""
    if a >= 1e12:
        return f"{sign}{p}{a/1e12:.4g}T"
    if a >= 1e9:
        return f"{sign}{p}{a/1e9:.4g}B"
    if a >= 1e6:
        return f"{sign}{p}{a/1e6:.4g}M"
    if a >= 1e3:
        return f"{sign}{p}{a/1e3:.4g}K"
    return f"{sign}{p}{a:.4g}"


def _nice_step(rough):
    """Round a rough step up to a 'nice' 1/2/2.5/5 x 10^n value."""
    import math
    mag = 10 ** math.floor(math.log10(rough)) if rough > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if rough <= m * mag:
            return m * mag
    return 10 * mag


def _ticks(lo, hi, target=4):
    if hi <= lo:
        hi = lo + 1
    step = _nice_step((hi - lo) / target)
    import math
    t = math.ceil(lo / step) * step
    out = []
    while t <= hi + step * 1e-9:
        out.append(round(t, 10))
        t += step
    return out or [lo, hi]


def line_chart_svg(series, *, w=680, h=260, dollars=True, x_labels=None, overlays=None,
                   bands=None, color=None, area=True, y_min=None, y_max=None,
                   value_label=None, aria="", pill_attr="", narrow=False):
    """A real chart: gridlines, labeled y-axis, dated x-axis, area fill, current-value pill,
    optional dashed overlay series and tinted horizontal bands. Pure server-rendered SVG.
    color=None direction-codes the main line on the market scale (green up, red down)."""
    vals = [float(v) for v in (series or []) if v is not None]
    if len(vals) < 2:
        return ""
    if color is None:
        color = C_UP if vals[-1] >= vals[0] else C_DOWN
    all_vals = list(vals)
    for ov in (overlays or []):
        all_vals += [float(v) for v in ov.get("series", []) if v is not None]
    lo = y_min if y_min is not None else min(all_vals)
    hi = y_max if y_max is not None else max(all_vals)
    pad = (hi - lo) * 0.06 or abs(hi) * 0.02 or 1
    if y_min is None:
        lo -= pad
    if y_max is None:
        hi += pad
    ml, mr, mt, mb = 62, 20, 12, 26  # margins: left labels, right, top, bottom dates
    if narrow:      # Sprint 9.5: the phone geometry, labels NARROW_FS units in a box NARROW_W wide
        w, h = NARROW_W, 250
        ml, mr, mt, mb = 52, 14, 14, 30
    pw, ph = w - ml - mr, h - mt - mb

    def X(i, n):
        return ml + i * pw / (n - 1)

    def Y(v):
        return mt + ph * (1 - (float(v) - lo) / (hi - lo))

    # A stable digest, not hash(). Python salts hash() of a str per process
    # (PYTHONHASHSEED), so this id changed on every build and four pulse pages differed run
    # to run, which quietly defeated the rebuild-identical gate on this repo.
    uid = "g" + hashlib.sha1(
        f"{round(lo, 2)}|{round(hi, 2)}|{len(vals)}|{color}|{'n' if narrow else 'w'}".encode()).hexdigest()[:8]
    parts = [f'<svg class="chart{" chart-n" if narrow else ""}" viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" '
             f'role="img" aria-label="{esc(aria)}" preserveAspectRatio="xMidYMid meet">']
    # tinted horizontal bands (e.g. fear/greed zones)
    for b in (bands or []):
        y1, y0 = Y(b["from"]), Y(b["to"])
        parts.append(f'<rect x="{ml}" y="{min(y0, y1):.1f}" width="{pw}" '
                     f'height="{abs(y1 - y0):.1f}" fill="{b["color"]}" opacity="0.10"/>')
        if b.get("label"):
            parts.append(f'<text x="{ml + pw - 6}" y="{(y0 + y1) / 2 + 3:.1f}" text-anchor="end" '
                         f'class="band-lab" fill="var(--muted)">{esc(b["label"])}</text>')
    # y gridlines + labels
    for t in _ticks(lo, hi):
        y = Y(t)
        if y < mt - 1 or y > mt + ph + 1:
            continue
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml + pw}" y2="{y:.1f}" '
                     f'stroke="var(--line)" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 8}" y="{y + 3.5:.1f}" text-anchor="end" class="ctick">'
                     f'{esc(fmt_tick(t, dollars))}</text>')
    # x labels: start / middle / end
    if x_labels:
        n = len(x_labels)
        for j, lab in enumerate(x_labels):
            xx = ml if j == 0 else (ml + pw if j == n - 1 else ml + pw * j / (n - 1))
            anchor = "start" if j == 0 else ("end" if j == n - 1 else "middle")
            parts.append(f'<text x="{xx:.1f}" y="{h - 8}" text-anchor="{anchor}" class="ctick">'
                         f'{esc(lab)}</text>')
    # area fill under the main line
    n = len(vals)
    pts = " ".join(f"{X(i, n):.1f},{Y(v):.1f}" for i, v in enumerate(vals))
    if area:
        parts.append(f'<defs><linearGradient id="{uid}" x1="0" y1="0" x2="0" y2="1">'
                     f'<stop offset="0%" stop-color="{color}" stop-opacity="0.22"/>'
                     f'<stop offset="100%" stop-color="{color}" stop-opacity="0"/>'
                     f'</linearGradient></defs>')
        parts.append(f'<polygon points="{ml},{mt + ph} {pts} {ml + pw},{mt + ph}" '
                     f'fill="url(#{uid})"/>')
    # overlay series (dashed)
    for ov in (overlays or []):
        ovals = [float(v) for v in ov.get("series", []) if v is not None]
        if len(ovals) < 2:
            continue
        on = len(ovals)
        opts = " ".join(f"{X(i, on):.1f},{Y(v):.1f}" for i, v in enumerate(ovals))
        parts.append(f'<polyline points="{opts}" fill="none" stroke="{ov["color"]}" '
                     f'stroke-width="1.6" stroke-dasharray="5 4"/>')
    # main line + end dot + value pill
    # Program 7: the one line style (glow.py). A market-scale line takes its direction's
    # color; a line given its own color keeps it, with the same glow and marks.
    _d = "up" if color == C_UP else "down" if color == C_DOWN else "flat"
    _ln = _glow.line(pts, _d)
    if _d == "flat":
        _ln = _ln.replace("/>", f' style="stroke:{color}"/>', 1)
    parts.append(_ln)
    parts.append(_glow.marks(_glow.parse(pts), vals, _d, scale=1.4))
    ex, ey = X(n - 1, n), Y(vals[-1])
    if value_label:
        tw = (NARROW_FS * 0.62 if narrow else 8.2) * len(value_label) + 14
        py = max(mt + 2, min(ey - 11, mt + ph - 24))
        px = ex - tw - 8 if ex + 6 + tw > w else ex + 6
        parts.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{tw:.1f}" height="21" rx="10.5" '
                     f'fill="var(--card)" stroke="{color}" stroke-width="1"/>')
        pill_extra = f' {pill_attr}' if pill_attr else ""
        parts.append(f'<text x="{px + tw / 2:.1f}" y="{py + 14.5:.1f}" text-anchor="middle" '
                     f'class="cpill" fill="var(--ink)"{pill_extra}>{esc(value_label)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def chart_legend(entries):
    items = "".join(f'<span class="lgd"><span class="lgd-swatch" style="background:{c}'
                    f'{";height:2px" if dash else ""}"></span>{esc(t)}</span>'
                    for t, c, dash in entries)
    return f'<div class="chart-legend">{items}</div>'


def fng_gauge_svg(value):
    """Semicircular sentiment gauge, 0 (extreme fear) to 100 (extreme greed)."""
    import math
    cx, cy, r = 130, 122, 96

    def pt(v, radius):
        theta = math.pi * (1 - v / 100.0)
        return cx + radius * math.cos(theta), cy - radius * math.sin(theta)

    parts = [f'<svg class="gauge" viewBox="0 0 260 150" xmlns="http://www.w3.org/2000/svg" '
             f'role="img" aria-label="Fear and greed gauge reading {value}">']
    for a, b, color, _ in FNG_BANDS:
        x0, y0 = pt(a + 0.6, r)
        x1, y1 = pt(b - 0.6, r)
        parts.append(f'<path d="M {x0:.1f} {y0:.1f} A {r} {r} 0 0 1 {x1:.1f} {y1:.1f}" '
                     f'fill="none" stroke="{color}" stroke-width="15" stroke-linecap="butt"/>')
    nx, ny = pt(max(2, min(98, value)), r - 22)
    parts.append(f'<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" '
                 f'stroke="currentColor" stroke-width="3" stroke-linecap="round"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="5.5" fill="currentColor"/>')
    parts.append(f'<text x="{cx}" y="{cy - 26}" text-anchor="middle" class="gauge-num">{value}</text>')
    parts.append("</svg>")
    return "".join(parts)


def flow_ledger(rows, aria="", compact=False, fmt=None, partial_last=False):
    """Signed flows as LEDGER ROWS instead of a bar chart: date, a horizontal bar diverging
    from a center line (green right = in/accumulation, red left = out/sell side), and the
    dollar value at full text size. SVG bar charts scale their labels below legibility on
    phones; HTML rows never shrink, and the exact numbers are the point.
    rows: [(label, value_usd, tooltip_or_None), ...] oldest->newest (rendered newest first)."""
    if not rows:
        return ""
    max_abs = max((abs(v) for _, v, _ in rows), default=0) or 1
    # SPRINT B, B5: the newest row is a week still in progress: drawn hatched and lighter, labeled "week to date" on the row,
    # in the title and in the chart's accessible label (the caption says it too, where the caller prints one)
    if partial_last:
        aria = f"{aria}. The newest bar is the week to date, still in progress"
    out = [f'<div class="ledger{" compact" if compact else ""}" role="img" aria-label="{esc(aria)}">']
    for _i, (label, val, tip) in enumerate(reversed(rows)):
        part = partial_last and _i == 0
        lab = esc(label)
        if part:
            lab += ' <span class="ld-part">(week to date)</span>'     # on its own line: beside the date it ran under the bar
            tip = f"{tip}, week to date" if tip else "week to date"
        pct = abs(val) / max_abs * 50
        side = "pos" if val >= 0 else "neg"
        style = (f"left:50%;width:{pct:.1f}%" if val >= 0 else
                 f"right:50%;width:{pct:.1f}%")
        tip_attr = f' title="{esc(tip)}"' if tip else ""
        out.append(
            f'<div class="lrow"{tip_attr}><span class="ldate">{lab}</span>'
            f'<span class="ltrack"><span class="lbar {side}{" partial" if part else ""}" style="{style}"></span></span>'
            f'<span class="lval {"up" if val >= 0 else "down"}">'
            f'{esc(fmt(val) if fmt else ("+" if val >= 0 else "") + fmt_usd(val))}</span></div>')
    out.append("</div>")
    return "".join(out)


def _chip(text, cls="", learn=""):
    """A posture chip; pass learn="#anchor" to make it a tap-link to its 101 lesson."""
    if learn:
        return f'<a class="chip {cls}" href="{learn}" title="tap for the plain-language explanation">{esc(text)}</a>'
    return f'<span class="chip {cls}">{esc(text)}</span>'


def sma_pair(a):
    """SPRINT B, B3: a coin's (50-day, 200-day) averages, or (None, None) when they are identical to four decimals, which
    is a feed fault (DOGE printed $0.0900 for both), not a market. The cell reads "n/a"; the module stays up."""
    s50, s200 = (a or {}).get("sma50"), (a or {}).get("sma200")
    ok = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if ok(s50) and ok(s200) and round(s50, 4) == round(s200, 4):
        print(f"::warning::posture: {(a or {}).get('symbol')} 50-day and 200-day averages are identical to four decimals; "
              f"both cells read n/a")
        return (None, None)
    return (s50 if ok(s50) else None, s200 if ok(s200) else None)


def _posture_card(a, pulse=None):
    win = a.get("window") or {}
    thru = _series_stamp(a, pulse)
    sym = a.get("symbol", "")
    overlays = []
    if a.get("spark_sma50"):
        overlays.append({"series": a["spark_sma50"], "color": C_SMA50})
    if a.get("spark_sma200"):
        overlays.append({"series": a["spark_sma200"], "color": C_SMA200})
    chart = both_geometries(
        line_chart_svg, a.get("spark"), overlays=overlays,
        x_labels=[win.get("start", ""), win.get("end", "")],
        value_label=_price_fmt(a.get("price")),
        aria=f"{sym} price over 90 days with 50 and 200 day averages, "
             f"currently {_price_fmt(a.get('price'))}",
        pill_attr=f'data-live="pill:{sym}"')
    legend = chart_legend([("price", trend_color(a.get("spark")), False),
                           ("50-day avg", C_SMA50, True),
                           ("200-day avg", C_SMA200, True)])
    rsi = a.get("rsi14")
    if rsi is None:
        rsi_chip = ""
    elif rsi >= 70:
        rsi_chip = _chip(f"RSI {rsi:.0f} hot", "chip-down", learn="#rsi101")
    elif rsi <= 30:
        rsi_chip = _chip(f"RSI {rsi:.0f} cold", "chip-cool", learn="#rsi101")
    else:
        rsi_chip = _chip(f"RSI {rsi:.0f} neutral", learn="#rsi101")
    mom = (_chip("Momentum building", "chip-up", learn="#momentum101") if a.get("macd_above_signal")
           else _chip("Momentum fading", "chip-down", learn="#momentum101"))
    trend = (_chip("Above 200-day", "chip-up", learn="#trend101") if a.get("above_sma200")
             else _chip("Below 200-day", "chip-down", learn="#trend101"))
    cross = (_chip("Golden cross", "chip-up", learn="#trend101") if a.get("golden_cross")
             else _chip("Death cross", "chip-down", learn="#trend101"))
    chg = a.get("chg_24h_pct")
    chg_html = ""
    if chg is not None:
        chg_html = (f'<span class="pc-chg {"up" if chg >= 0 else "down"}" '
                    f'data-live="chg:{esc(sym)}">{chg:+.2f}% (24h)</span>')
    _a50, _a200 = sma_pair(a)
    stats = "".join(
        f'<div><dt>{esc(lab)}</dt><dd>{esc(val if isinstance(val, str) else _price_fmt(val))}</dd></div>'
        for lab, val in (("50-day avg", _a50 if _a50 is not None else "n/a"),
                         ("200-day avg", _a200 if _a200 is not None else "n/a"),
                         ("90-day high", a.get("spark_high")), ("90-day low", a.get("spark_low"))))
    return f"""<div class="pulse-card">
  <div class="pc-head"><span class="pc-sym">{esc(sym)}<span class="live-dot"></span></span>
    <span class="pc-quote"><span class="pc-price" data-live="price:{esc(sym)}"{_price_aria(a.get("price"))}>{esc(_price_fmt(a.get("price")))}</span>{chg_html}</span></div>
  {chart}
  {legend}
  <dl class="pc-stats">{stats}</dl>
  <div class="pc-chips">{rsi_chip}{mom}{trend}{cross}
    {_chip(f'{a.get("pct_from_high_12m", 0):+.0f}% vs 12-mo high', learn="#chips101")}
    {_chip(f'volatility {a.get("vol30_pct", 0):.0f}%/yr', learn="#chips101")}</div>
  {f'<p class="series-thru">{thru}</p>' if thru else ""}
</div>"""


def _fng_band_color(value):
    return next((c for a, b, c, _ in FNG_BANDS
                 if a <= value < b or (b == 100 and value == 100)), "#9AA0A6")


PULSE_DESKS = [
    ("sentiment", "Crowd sentiment", "The Fear & Greed gauge: what the crowd is feeling and how to read it."),
    ("posture", "Price posture", "RSI, momentum, and trend for the majors, in plain language."),
    ("stablecoins", "Stablecoin supply", "The market's fuel gauge: dollars staged inside crypto."),
    ("network", "Bitcoin network", "Fees and mining difficulty: how busy and how confident the chain is."),
]


def _dash_crumb():
    return (f'<span class="kicker"><a href="/pulse.html">{esc(task_name("markets"))}</a></span>')


# DATA-AGE TRIPWIRE (audit 2026-07-28). A board is only as fresh as the deploy that built
# it, and the desk publishes market data as "live". If a refresh is missed, old numbers keep
# rendering under a live label: the exact dishonesty this desk exists to avoid. So every
# board states the instant its snapshot was generated, and when that instant is older than
# the refresh promise the board says so in its own voice instead of presenting stale numbers
# as current. Age is measured at BUILD time (the moment of publication), which is also when
# the generators run, so a healthy deploy stamps an age of roughly zero.
BOARD_FRESH_HOURS = 12  # kept for readers that name it; data_stamp's window is the schedule's (home.fresh_window_hours)


SNAPSHOT_DIR = os.path.join(HERE, "site", "data", "snapshots")


def snapshot_pulse(pulse):
    """Keep one DATED snapshot of the Board per calendar day (ruling, 2026-09-13).

    Written at the first build after 00:00 UTC and never overwritten, so the file named
    for a date holds that day's opening state. A rolling "previous build" was rejected on
    purpose: this desk builds several times a day, so "since the last build" would mean
    four hours in the afternoon and eighteen overnight, and the phrase on the page says
    "since yesterday". A dated file makes that phrase true at every build of the day.

    Snapshots are retained. They cost a few KB a day and become the 30-day series later.
    """
    ts = (pulse or {}).get("generated_utc") or ""
    if not ts:
        return
    import datetime as _dt
    today = _dt.datetime.now(_dt.timezone.utc).date().isoformat()
    path = os.path.join(SNAPSHOT_DIR, f"pulse-{today}.json")
    if os.path.exists(path):
        return
    os.makedirs(SNAPSHOT_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(pulse, fh)
    print(f"board: wrote opening snapshot {os.path.basename(path)}")


def prior_snapshot():
    """Yesterday's dated snapshot, or None. Calendar yesterday, not the last build."""
    import datetime as _dt
    y = (_dt.datetime.now(_dt.timezone.utc).date() - _dt.timedelta(days=1)).isoformat()
    path = os.path.join(SNAPSHOT_DIR, f"pulse-{y}.json")
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return None


def _pct(now_v, then_v):
    try:
        now_v, then_v = float(now_v), float(then_v)
    except (TypeError, ValueError):
        return None
    if not then_v:
        return None
    return (now_v - then_v) / abs(then_v) * 100.0


def _btc(pulse):
    for a in (pulse or {}).get("assets") or []:
        if a.get("symbol") == "BTC":
            return a
    return {}


def _series_stamp(a, pulse, html=True):
    """THE STORED SERIES' STAMP (Jack, 6 October 2026). A figure computed from the daily
    closes (the 200-day, RSI, the 12-month drawdown, the line) carries the series' through
    date, "closes through Oct 5", and the stale mark once that date is 48 hours or more
    behind the run that wrote the file. It never sets the page's stamp."""
    import history as _h
    th = (a or {}).get("through")
    if not th:
        return ""
    lab = _h.through_label(th)
    run = _utc_dt((pulse or {}).get("written_utc") or "") or None
    if not _h.is_stale(th, run):
        return esc(lab) if html else lab
    return f'<span class="stale">{esc(lab)}, stale</span>' if html else f"{lab}, stale"


def leverage_figure(pulse):
    """K-5: ONE Leverage number, on the home tile and on the Board, from one place.

    The home tile printed the sum of five coins' open interest on OKX, $5.01B, under the
    label "Leverage". The Board printed Bitcoin's eight-hour funding rate under the same
    label and the same source, with $2.68B of open interest in its sub-line. A reader
    clicking from one to the other watched the number halve with no explanation, and
    neither page said which of the two things "Leverage" meant.

    It means what it costs to hold the bet, so the number is BITCOIN'S FUNDING RATE,
    ANNUALIZED, which is also the form K-4's belt requires of the prose. The eight-hour
    figure and the open interest sit in the sub-line, with the venue named, because one
    exchange's book is not the market's.

    THE FIVE-COIN SUM IS NOT PRINTED ANYWHERE as a bare figure. It is a number with no
    name: not the market's open interest, not any one asset's, and not comparable to
    anything else on the page.

    Returns (value, sub, btc) or (None, None, None).
    """
    assets = ((pulse or {}).get("leverage") or {}).get("assets") or []
    btc = next((a for a in assets
                if str(a.get("symbol") or "").upper() == "BTC"), None)
    if not btc:
        return (None, None, None)
    ann = btc.get("funding_annual_pct")
    eight = btc.get("funding_8h_pct")
    oi = btc.get("open_interest_usd")
    venue = (btc.get("venue") or "").strip()
    if ann is None:
        return (None, None, None)
    import snapshot as _snf
    value = _snf.fmt_funding(ann)
    bits = []
    if eight is not None:
        bits.append(f"{_snf.fmt_funding(eight)} per 8h")
    if oi:
        bits.append(f"{fmt_usd(oi)} open" + (f" on {venue}" if venue else ""))
    sub = " &middot; ".join(bits)
    return (value, sub, btc)


def _oi_total(pulse):
    tot = 0
    for a in ((pulse or {}).get("leverage") or {}).get("assets") or []:
        tot += a.get("open_interest_usd") or 0
    return tot or None


def _yesterday_close(pulse, name):
    """D-2b: yesterday's close for one section - literally yesterday's "c" record.

    "c" is the last fresh reading market_pulse saw on that UTC day, so on any day the
    desk ran at all it is that day's closing number. No timing guard is needed and the
    phrase on the band is exact on every build."""
    import datetime as _dt
    y = (_dt.datetime.now(_dt.timezone.utc).date() - _dt.timedelta(days=1)).isoformat()
    for r in reversed(((pulse or {}).get("daily") or {}).get(name) or []):
        if isinstance(r, dict) and r.get("d") == y:
            v = r.get("c")
            return v if isinstance(v, (int, float)) else None
    return None


def _series_prev(pulse, name):
    """The feed's own daily series, second-to-last point: a true previous close, used
    only for a section the record does not cover."""
    p = pulse or {}
    if name == "bitcoin":
        sp = _btc(p).get("spark") or []
    elif name == "stables":
        sp = (p.get("stables") or {}).get("spark") or []
    elif name == "fng":
        sp = (p.get("fng") or {}).get("history") or []
    else:
        return None
    return sp[-2] if len(sp) >= 2 and isinstance(sp[-2], (int, float)) else None


def _prev_reading(pulse):
    """D-2b: the reference, merged PER SECTION. The record where it exists, the feed's
    series where it does not, nothing where neither does - and a section with nothing
    renders no delta row.

    The first cut chose one dict for all tiles with `record or series`, so a section the
    record happened to miss lost its series too."""
    out = {}
    v = _yesterday_close(pulse, "bitcoin")
    if v is None:
        v = _series_prev(pulse, "bitcoin")
    if isinstance(v, (int, float)):
        out["assets"] = [{"symbol": "BTC", "price": v}]
    for name, (key, field) in (("market", ("market", "total_mcap_usd")),
                               ("stables", ("stables", "total_usd")),
                               ("network", ("network", "fastest_fee")),
                               ("fng", ("fng", "value"))):
        v = _yesterday_close(pulse, name)
        if v is None:
            v = _series_prev(pulse, name)
        if isinstance(v, (int, float)):
            out[key] = {field: v}
    v = _yesterday_close(pulse, "leverage")
    if isinstance(v, (int, float)):
        out["leverage"] = {"assets": [{"open_interest_usd": v}]}
    return out or None


def board_deltas(pulse, prev=None):
    """Per-tile change since calendar yesterday. Absent keys mean NO delta row.

    Two rules the page depends on, both from the 2026-09-13 ruling:
      - No prior value for a tile -> the tile renders without its delta row. Never a
        placeholder, never a zero standing in for "unknown".
      - A tile whose section was CARRIED FORWARD on either side shows no delta. A delta
        measured against a carried-forward value is a delta against nothing: the number
        did not hold steady, it simply was not re-fetched. This desk carries a section on
        roughly a third of builds, so this is the common case, not the edge.
    """
    # D-2: the reference is TODAY'S 00:00 UTC record, which is yesterday's close. The
    # old path read prior_snapshot() - yesterday's OPENING, the first build after 00:00
    # UTC yesterday, which is the close of the day before. At 6 PM ET a tile then said
    # "since yesterday's close" over a 46-hour change. The daily record D-1 keeps is the
    # right reference and the header is true under it.
    prev = prev if prev is not None else _prev_reading(pulse)
    if not prev:
        return {}
    carried = set((pulse or {}).get("carried_forward") or []) \
        | set((prev or {}).get("carried_forward") or [])
    out = {}

    if "assets" not in carried:
        d = _pct(_btc(pulse).get("price"), _btc(prev).get("price"))
        if d is not None:
            out["bitcoin"] = {"pct": d}
    if "market" not in carried:
        d = _pct(((pulse or {}).get("market") or {}).get("total_mcap_usd"),
                 ((prev or {}).get("market") or {}).get("total_mcap_usd"))
        if d is not None:
            out["market"] = {"pct": d}
    if "leverage" not in carried:
        d = _pct(_oi_total(pulse), _oi_total(prev))
        _pb = next((a.get("open_interest_usd") for a in (((prev or {}).get("leverage") or {}).get("assets") or [])
                    if str(a.get("symbol") or "").upper() == "BTC"), None)
        if d is not None:
            out["leverage"] = {"pct": d, "btc_prev_usd": _pb}
    if "stables" not in carried:
        d = _pct(((pulse or {}).get("stables") or {}).get("total_usd"),
                 ((prev or {}).get("stables") or {}).get("total_usd"))
        if d is not None:
            out["stables"] = {"pct": d}
    if "fng" not in carried:
        a = ((pulse or {}).get("fng") or {}).get("value")
        b = ((prev or {}).get("fng") or {}).get("value")
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            out["fng"] = {"points": a - b, "prev": b}
    if "network" not in carried:
        a = ((pulse or {}).get("network") or {}).get("fastest_fee")
        b = ((prev or {}).get("network") or {}).get("fastest_fee")
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            out["network"] = {"points": a - b, "prev": b}
    return out


BOARD_ALARM_HOURS = 24     # see _board_age_alarm; deliberately above routine carry-forward


def _board_age_alarm(pulse):
    """Tell the desk, loudly, when the Board has stopped refreshing. See the call site."""
    import datetime as _dt
    ts = ((pulse or {}).get("generated_utc") or "").strip()
    if not ts:
        print("::error::board: pulse.json carries no generated_utc, so its age cannot be "
              "checked at all. The Board may be showing anything.")
        return
    try:
        gen = _dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
    except ValueError:
        print(f"::error::board: pulse.json generated_utc is unparseable ({ts!r}); the "
              f"Board's age cannot be checked.")
        return
    age = (_dt.datetime.now(_dt.timezone.utc) - gen).total_seconds() / 3600
    carried = (pulse or {}).get("carried_forward") or []
    if age > BOARD_ALARM_HOURS:
        print(f"::error::board: the Board is {age:.0f}h old (generated {ts}), past the "
              f"{BOARD_ALARM_HOURS}h alarm. Routine CoinGecko rate-limiting carries a "
              f"section forward for hours, not a day, so this means a source has stopped "
              f"answering. Sections carried: {carried or 'none'}. The page is already "
              f"showing its stale banner to readers.")
    elif carried:
        print(f"board: {age:.1f}h old, section(s) carried forward: {carried} "
              f"(normal; alarm at {BOARD_ALARM_HOURS}h)")
    else:
        print(f"board: fresh, {age:.1f}h old")


def _asof_attr_ts(ts):
    import snapshot as _snapshot
    return _snapshot.asof_attr(ts)


def data_stamp(data, promise_hours=None, what="This board", section=None, now=None):
    """Visible provenance line for a data board: when it was read and, when it has outrun the schedule, an explicit
    stale label.

    C-DONE point 1 (Jack, 24 November 2026). The Board's stamp is its FRESH read (`fresh_utc`, snapshot.fresh_of), and
    the sections read earlier are named beside it with their own time, so one refused source never puts the banner
    over the whole Board. A section's own page passes `section` and is stamped with that section's read. The banner's
    window is the schedule's longest gap (home.fresh_window_hours) and its cadence is read from the same schedule
    (home.cadence): the hand-typed "several times a day" was false from 12 October."""
    import datetime as _dt
    import home as _home
    d = data or {}
    now = now or _build_now()
    if promise_hours is None:
        promise_hours = _home.fresh_window_hours(now)
    # each older read is its own line with its own instant, so the browser's age lands beside the time it measures
    import snapshot as _snapshot
    older = "" if section else "".join(
        f'<p class="data-stamp ds-older"{_asof_attr_ts(read)}>{esc(names)} as of {esc(st)}.</p>'
        for names, st, read in _snapshot.older_groups(d.get("older")))
    ts = ((((d.get("sections_utc") or {}).get(section) or "") if section else (d.get("fresh_utc") or ""))
          or d.get("generated_utc") or "").strip()
    if not ts:
        dated = (d.get("generated") or "").strip()
        when = f" The snapshot is dated {esc(dated)}." if dated else ""
        return (f'<p class="data-stamp stale"><b>{esc(what)} may be out of date.</b> '
                f'It carries no generation timestamp, so its age cannot be verified.{when}</p>')
    try:
        gen = _dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
    except ValueError:
        return f'<p class="data-stamp">Data as of {esc(ts)}.</p>'
    # US ORDER, month first: "Sep 21, 2026", not "21 Sep 2026". The audience is
    # American and this stamp is the most-read line on the Board.
    stamp = (f'{_et_clock(gen)} on '
             f'{gen.astimezone(_ET).strftime("%b %d, %Y").replace(" 0", " ")}')
    age_h = (now - gen).total_seconds() / 3600
    if age_h > promise_hours:
        hrs = int(age_h)
        ago = f"{hrs} hours" if hrs < 48 else f"{hrs // 24} days"
        return (f'<p class="data-stamp stale"{_asof_attr_ts(ts)}><b>Stale data.</b> {esc(what)} last refreshed '
                f'at {stamp}, about {ago} ago. The desk refreshes it at {esc(_home.cadence(now))}. '
                f'Read these numbers as history, not as the current market.</p>{older}')
    # C-5: was "Data as of 22:17 UTC on 14 Sep 2026. Refreshed at every site build." -
    # a clock the reader does not keep and a note about how the page was made (G-9).
    return f'<p class="data-stamp"{_asof_attr_ts(ts)}>As of {stamp}.</p>{older}'


_TILE_FOR_SLUG = {"prices": "bitcoin", "posture": "bitcoin", "sentiment": "fng",
                  "stablecoins": "stables", "etf": "etf", "leverage": "leverage",
                  "network": "network", "movers": "bitcoin"}


def _week_ago_line(slug, data):
    """C-15: "This time last week", from the tile's own series, and only when the series
    actually reaches back a week - five daily points cannot answer the question, so the
    line is omitted rather than answered from the nearest point it has.

    THE UNIT FOLLOWS THE SERIES, and this is the same trap C-6 cleared off the tiles. A
    percent change of a SIGNED series is meaningless: the first cut of this line printed
    "ETF flows: up 58.2%" for a net-flow series that crosses zero, which is exactly the
    "-1703.2% over the period" the audit had just removed. Flow and funding series get a
    direction and a magnitude in their own unit; an index gets points; only a price or a
    supply gets a percent."""
    key = _TILE_FOR_SLUG.get(slug)
    if not key:
        return ""
    vals, _win = _series_for(key, data, None)
    pts = [v for v in (vals or []) if isinstance(v, (int, float))]
    if len(pts) < 8:
        return ""
    now, then = pts[-1], pts[-8]
    kind = (TILE_SERIES.get(key) or ("", "", ""))[2]
    if kind in ("net flow", "funding"):
        # A signed series: say which side of zero it sat on, in that series' own words.
        # Funding is a RATE, not a flow - "an inflow" would be the wrong noun for it.
        if kind == "funding":
            word = {1: "positive", -1: "negative", 0: "flat"}
        else:
            word = {1: "an inflow", -1: "an outflow", 0: "flat"}
        sgn = lambda v: 1 if v > 0 else (-1 if v < 0 else 0)
        was, isnow = word[sgn(then)], word[sgn(now)]
        if was == isnow:
            return f'<p class="tile-week">This time last week: also {esc(was)}.</p>'
        return (f'<p class="tile-week">This time last week: {esc(was)}, '
                f'against {esc(isnow)} now.</p>')
    if kind == "index":
        d = now - then
        if abs(d) < 0.5:
            return '<p class="tile-week">This time last week: effectively unchanged.</p>'
        return (f'<p class="tile-week">This time last week: '
                f'{abs(d):.0f} points {"higher" if d < 0 else "lower"} than now.</p>')
    if then == 0:
        return ""
    pct = ((now - then) / abs(then)) * 100
    if abs(pct) < 0.05:
        return '<p class="tile-week">This time last week: effectively unchanged.</p>'
    return (f'<p class="tile-week">This time last week: '
            f'{"up" if pct > 0 else "down"} {abs(pct):.1f}% since.</p>')


def _dash_shell(slug, title, desc, body_inner, dateline, live=False, data=None,
                path=None, full_title=None, schema_extra="", week_line=True, sources=None):
    # C-DONE point 1: a section's own page is stamped with that section's own read
    _sec = (TILE_SOURCES.get(_TILE_FOR_SLUG.get(slug) or "") or (None, None))[1]
    stamp = data_stamp(data, section=_sec) if data is not None else ""
    week = _week_ago_line(slug, data) if (data is not None and week_line) else ""
    # C-15: a sources line, not a methods note (G-9, same rule as C-13).
    srcs = (f'<p class="bd-src tile-src">{esc(sources)}</p>' if sources else
            '<p class="bd-src tile-src">Sources: public market data, alternative.me, '
            'mempool.space.</p>')
    body = (f'<main class="wrap"><section class="page">\n{body_inner}\n'
            f'{week}{stamp}{srcs}\n</section></main>')
    return shell(full_title or f"{title} - {task_name('markets')} - {NAME}", desc, "Markets", body,
                 dateline, path=path or f"/pulse/{slug}.html", live_js=live,
                 schema_extra=schema_extra)


def _no_data(cmd="python3 market_pulse.py"):
    return (f'<div class="empty"><span class="k">No data yet</span>'
            f'<p style="margin:.6em 0 0">This dashboard refreshes from free public data at each '
            f'site build. Generate it locally with <code>{esc(cmd)}</code>.</p></div>')


def cm_board_card(cm, pulse, flows, deltas=None, now=None):
    """PROGRAM 6, 6.1 (11 October 2026): the Chart Master's read on the Board, under its own
    date, as "Chart Master's read, <date>". It gives way to the Board's own line when the
    read is more than one day old: the read was three days old on top of today's Board after
    two refusals to publish. A read dated today or yesterday shows; anything older does not,
    and the Board's own deterministic line (board_summary_line) takes its place, or nothing
    does when the day has nothing to report."""
    import datetime as _dt
    cm = cm or {}
    read = "" if cm.get("data_only") else (cm.get("headline") or "").strip()
    if not read and not cm.get("data_only"):
        ps = cm.get("paragraphs") or []
        read = (ps[0] if ps else "").strip()
    day = str(cm.get("date") or "")[:10]
    today = (now or _build_now()).astimezone(_ET).date()
    try:
        age = (today - _dt.date.fromisoformat(day)).days
    except ValueError:
        age = None
    if read and age is not None and age <= 1:
        return (f'<section class="cm-card" aria-label="The chart read">'
                f'<h2 class="cm-card-h">The chart read, {esc(fmt_short_date(day))}</h2>'
                f'<p class="cm-card-p">{esc(clamp_sentences(destyle(read), 260))}</p>'
                f'<p class="cm-card-f"><a href="/chartmaster.html">Every read</a></p></section>')
    own = board_summary_line(pulse, deltas if deltas is not None else board_deltas(pulse), flows)
    if own:
        return (f'<section class="cm-card" aria-label="Markets today">'
                f'<h2 class="cm-card-h">Markets today</h2>'
                f'<p class="cm-card-p">{esc(own)}</p></section>')
    return ""


# the deep boards, each one link: the tile law gives a tile one link ("what this means"), so
# the way into a board is a plain list under the tiles, not a link wrapped round a tile
BOARD_LINKS_LIST = [("Price posture", "/pulse/posture.html"), ("The Top 100", "/pulse/prices.html"),
                    ("ETF flows", "/pulse/etf.html"), ("Whale Watch", "/flows.html"),
                    ("Leverage", "/pulse/leverage.html"),
                    ("Stablecoin supply", "/pulse/stablecoins.html"),
                    ("Big movers", "/pulse/movers.html"), ("Sentiment", "/pulse/sentiment.html"),
                    ("Bitcoin network", "/pulse/network.html")]


def render_pulse_hub(pulse, flows, cm, dateline):
    """THE BOARD (Program 6, 6.1): the same eight tiles the home page carries, drawn by the
    one tile (tile.render) from the data contract's snapshot, then the day's movers as a plain
    table and a list of the deep boards. No photo band, no wash, and no tile with more than
    its label, figure, window, since-yesterday line and source with stamp."""
    import home as _home
    import tile as _tile
    import snapshot as _snapshot
    desc = ("Markets: price, ETF and whale flows, leverage, sentiment and the Bitcoin "
            "network, each reading with its source and stamp. Market data, not advice.")
    pulse = pulse or {}
    snap = SNAP or _snapshot.build(pulse, flows)
    deltas = board_deltas(pulse)
    tiles = [_home.t_bitcoin(snap, pulse, deltas), _home.t_cap(snap, deltas),
             _home.t_etf(snap, pulse), _home.t_whale(snap, flows),
             _home.t_leverage(snap, pulse), _home.t_float(snap, deltas),
             _home.t_fng(snap, deltas), _home.t_fee(snap, deltas)]
    whale_wait = ""
    if flows and flows.get("volatile") and not _flows_have_data(flows):
        # NO "$0" FROM AN ABSENT READING (8 October 2026): the page says what it is waiting
        # for instead of printing a zero nothing measured.
        whale_wait = f'<p class="bd-wait">Whale flows: {esc(WHALE_WAITING)}.</p>'
    grid = _tile.grid(tiles, "tl-4") if any(tiles) else '<p class="bd-wait">Waiting for the snapshot.</p>'
    movers = pulse.get("movers") or {}

    def mrows(rows):
        return "".join(f'<tr><td>{esc(x.get("symbol", ""))}</td><td class="num {"up" if (x.get("chg_24h_pct") or 0) >= 0 else "down"}">'
                       f'{x.get("chg_24h_pct", 0):+.1f}%</td></tr>' for x in rows[:5])
    movers_html = ""
    if movers.get("gainers"):
        movers_html = (f'<section class="bd-movers"><h2>Gainers and losers, 24 hours</h2>'
                       f'<div class="bd-mv2"><table class="mv"><caption>Gainers</caption>{mrows(movers["gainers"])}</table>'
                       f'<table class="mv"><caption>Losers</caption>{mrows(movers.get("losers") or [])}</table></div>'
                       f'<p class="bd-src">CoinGecko, large-cap coins &middot; '
                       f'{esc((snap or {}).get("stamp_et") or "")}</p></section>')
    links = "".join(f'<li><a href="{esc(h)}">{esc(l)}</a></li>' for l, h in BOARD_LINKS_LIST)
    body = f'''<main class="wrap"><section class="page">
  <h1>{esc(task_name("markets"))}</h1>
  {data_stamp(pulse, what="Markets")}
  {cm_board_card(cm, pulse, flows, deltas)}
  {coins_mini_board()}
  {grid}
  {whale_wait}
  {movers_html}
  <h2 class="bd-h2">The boards</h2>
  <ul class="bd-links">{links}</ul>
  <p class="pc-note">These are readings, not advice, and not a forecast.
     <a href="/learn.html">How to read Markets</a>.</p>
</section></main>'''
    return shell(f"{name_title('markets')} - {NAME}", desc, "Markets", body, dateline,
                 path="/pulse.html", live_js=True)


def render_pulse_sentiment(pulse, dateline):
    desc = ("The crypto Fear & Greed Index explained: what feeds the gauge, what extremes "
            "have historically meant, and why it measures mood, not value.")
    fng = (pulse or {}).get("fng") or {}
    if not fng:
        inner = f"{_dash_crumb()}\n  <h1>Crowd sentiment</h1>\n  {_no_data()}"
        return _dash_shell("sentiment", "Crowd sentiment", desc, inner, dateline, data=pulse)
    v = fng.get("value", 50)
    win = fng.get("window") or {}
    hist = fng.get("history") or []
    zone_bands = [{"from": a, "to": b, "color": c, "label": lab.lower()}
                  for a, b, c, lab in FNG_BANDS]
    chart = both_geometries(
        line_chart_svg, hist, dollars=False, y_min=0, y_max=100, bands=zone_bands,
        x_labels=[win.get("start", ""), win.get("end", "")],
        value_label=f"{v} today",
        aria=f"Fear and greed index over the last 90 days, currently {v}")
    inner = f"""{_dash_crumb()}
  <h1>Crowd sentiment</h1>
  <p class="lede">One number for the market's mood, from 0 (extreme fear) to 100 (extreme
     greed). Today: {v}, {esc(fng.get("label", "").lower())}.</p>
  <div class="pulse-grid2">
    <div class="pulse-card center">{fng_gauge_svg(v)}
      <div class="gauge-label" style="color:{_fng_band_color(v)}">{esc(fng.get("label",""))}</div>
      <p class="pc-note">Fear &amp; Greed Index, via alternative.me</p></div>
    <div class="pulse-card"><span class="lab">How to read it</span>
      <p class="pc-note" style="font-size:14.5px">Reading the trend matters more than any
      single day: a mood that has been dark for weeks tells you more than one nervous
      afternoon. The zones on the chart below are the same ones the gauge uses, so you can
      see exactly how long the crowd has been sitting in fear or greed.</p></div>
  </div>

  <div class="sec-head" style="margin-top:26px"><h2>90 days of crowd mood</h2><span class="bar"></span></div>
  <div class="chartcard">{chart}</div>

  <div class="sec-head" style="margin-top:30px"><h2>Sentiment 101</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab">What feeds it</span>
      <p>The index blends measurable proxies for emotion: price volatility, trading volume,
      social media chatter, and Bitcoin dominance. When those run hot the score climbs toward
      greed; when they freeze up it sinks toward fear.</p></div>
    <div class="learn"><span class="lab">What extremes have meant</span>
      <p>Historically, <b>extreme fear</b> has often appeared near local bottoms and
      <b>extreme greed</b> near local tops, because crowds overreact in both directions. That
      is a tendency, not a law: fear can stay extreme for months in a real bear market.</p></div>
    <div class="learn"><span class="lab">Mood, not value</span>
      <p>The gauge says nothing about what anything is worth. It measures how people feel
      about prices, which is exactly why it is useful and exactly why it should never be a
      buy or sell signal on its own.</p></div>
  </div>
"""
    return _dash_shell("sentiment", "Crowd sentiment", desc, inner, dateline, data=pulse)


def render_pulse_posture(pulse, dateline):
    desc = ("Major-asset price posture: RSI, MACD momentum, 50/200-day trend, distance "
            "from the 12-month high, and volatility, each explained in plain language.")
    assets = (pulse or {}).get("assets") or []
    if not assets:
        inner = f"{_dash_crumb()}\n  <h1>Price posture</h1>\n  {_no_data()}"
        return _dash_shell("posture", "Price posture", desc, inner, dateline, live=True, data=pulse)
    cards = "".join(_posture_card(a, pulse) for a in assets)
    inner = f"""{_dash_crumb()}
  <h1>Price posture</h1>
  <p class="lede">Where the majors stand, measured with fixed, standard formulas on daily
     closes: RSI-14, MACD 12/26/9, the 50- and 200-day averages, distance from the 12-month
     high, and 30-day realized volatility.</p>
  <p class="live-stamp">{esc(_snap_asof(pulse))}</p>
  <div class="pulse-stack">{cards}</div>
  <p class="pc-note" style="margin-top:8px">Solid line is price over 90 days; the dashed
  lines are the 50- and 200-day averages the trend chips refer to. Every chip is defined
  below; we publish the formulas, never a recommendation.</p>

  <div class="sec-head" style="margin-top:30px"><h2>Posture 101</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn" id="rsi101"><span class="lab">RSI</span>
      <p>The Relative Strength Index compares recent gains to recent losses on a 0-100 scale.
      Above 70 reads as <b>hot</b> (overbought), below 30 as <b>cold</b> (oversold). Extremes
      often cool off, but a strong trend can stay hot for weeks.</p></div>
    <div class="learn" id="momentum101"><span class="lab">Momentum (MACD)</span>
      <p>MACD compares a fast moving average to a slow one. When the fast line sits above its
      signal line, momentum is <b>building</b>; below it, momentum is <b>fading</b>. It shows
      which way the wind is blowing, not how long it will blow.</p></div>
    <div class="learn" id="trend101"><span class="lab">Trend (moving averages)</span>
      <p>The 200-day average is the classic bull/bear line: price above it reads as an uptrend.
      When the 50-day crosses above the 200-day, that is a <b>golden cross</b> and trend
      followers take notice. Crossing below is the bearish twin, the <b>death cross</b>.</p></div>
    <div class="learn" id="chips101"><span class="lab">The other two chips</span>
      <p>Distance from the <b>12-month high</b> says how deep the drawdown is; annualized
      <b>volatility</b> says how violently price has been moving lately. High volatility cuts
      both ways: bigger rallies, bigger drops, worse sleep.</p></div>
    <div class="learn"><span class="lab">Reading them together</span>
      <p>No single chip is a verdict. Fear plus a death cross plus building momentum, for
      example, is a market arguing with itself. The honest read is the full picture, which is
      why every card shows all of it.</p></div>
    <div class="learn"><span class="lab">What this page is not</span>
      <p>Indicators describe the recent past; none of them predict. We publish them with fixed,
      standard formulas so you can learn to read them yourself, and we will never turn them
      into a buy or sell call. That is the deal.</p></div>
  </div>
"""
    return _dash_shell("posture", "Price posture", desc, inner, dateline, live=True, data=pulse)


def render_pulse_stables(pulse, dateline):
    desc = ("Total stablecoin supply explained: why the dollars parked in USDT, USDC and "
            "friends are the market's fuel gauge, with a one-year trend.")
    stables = (pulse or {}).get("stables") or {}
    if not stables:
        inner = f"{_dash_crumb()}\n  <h1>Stablecoin supply</h1>\n  {_no_data()}"
        return _dash_shell("stablecoins", "Stablecoin supply", desc, inner, dateline, data=pulse)
    chg = stables.get("change_30d_pct", 0)
    chg_chip = _chip(f"{pct_text(chg)} in 30 days", pct_class(chg))
    win = stables.get("window") or {}
    chart = both_geometries(
        line_chart_svg, stables.get("spark"), x_labels=[win.get("start", ""), win.get("end", "")],
        value_label=fmt_tick(stables.get("total_usd", 0)),
        aria=f"Total stablecoin supply over one year, currently "
             f"{fmt_usd(stables.get('total_usd', 0))}")
    inner = f"""{_dash_crumb()}
  <h1>Stablecoin supply</h1>
  <p class="lede">Stablecoins are dollars that already made the jump into crypto. The size of
     that supply is the market's fuel gauge: money staged to buy, or money heading for the exit.</p>
  <div class="pulse-grid2">
    <div class="pulse-card"><span class="lab">Total USD-pegged supply</span>
      <span class="pc-big">{esc(fmt_usd(stables.get("total_usd", 0)))}</span>
      <div class="pc-chips">{chg_chip}</div>
      <p class="pc-note">All dollars parked in stablecoins across chains, per DefiLlama.</p></div>
    <div class="pulse-card"><span class="lab">How to read it</span>
      <p class="pc-note" style="font-size:14.5px">The direction of the line is the story:
      a growing supply means money is staying in the arena, staged to buy; a shrinking supply
      means money is leaving crypto entirely. The 30-day change chip gives you the recent
      lean at a glance.</p></div>
  </div>

  <div class="sec-head" style="margin-top:26px"><h2>One-year supply</h2><span class="bar"></span></div>
  <div class="chartcard">{chart}</div>

  <div class="sec-head" style="margin-top:30px"><h2>Stablecoin supply 101</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab">Why it matters</span>
      <p>Before anyone can buy crypto at scale, dollars have to enter the system, and they
      usually arrive as stablecoins. A growing supply is potential demand parked at the door.
      It does not say when, or whether, that money will actually buy.</p></div>
    <div class="learn"><span class="lab">Mints and burns</span>
      <p>Issuers create (mint) stablecoins when money comes in and destroy (burn) them when it
      leaves. The biggest mints and burns show up as news in our daily brief, because a
      billion-dollar mint is a story, not just a statistic.</p></div>
    <div class="learn"><span class="lab">Read it with Whale Watch</span>
      <p>This page shows the SIZE of the supply; <a href="/flows.html">Whale Watch</a> shows
      where big chunks of it are MOVING, onto or off exchanges. Size is the fuel level, flows
      are the throttle.</p></div>
  </div>
"""
    return _dash_shell("stablecoins", "Stablecoin supply", desc, inner, dateline, data=pulse)


def _mover_rows(movers):
    """Rows of the movers list. THE 24-HOUR FIGURE IS THE FIRST COLUMN AFTER THE COIN
    (Sprint 9.1, AUDIT.md 1.2): at 375 the table hid it off the right edge and clipped the
    price to "$0.". Rank, coin, 24h, price; the market cap shows from 640 px up only."""
    rows = []
    for m in movers:
        chg = m.get("chg_24h_pct", 0)
        chip = _chip(pct_text(chg), pct_class(chg))
        price = m.get("price")
        if not price:
            price_s = "?"
        elif price >= 100:
            price_s = f"${price:,.0f}"
        elif price >= 1:
            price_s = f"${price:,.2f}"
        else:
            price_s = "$" + f"{price:.6f}".rstrip("0").rstrip(".")
        rows.append(
            f'<tr><td class="mut">#{m.get("rank", "?")}</td>'
            f'<td class="sym2">{esc(m.get("symbol", ""))}<span class="mut c-wide"> &middot; '
            f'{esc((m.get("name") or "")[:14])}</span></td>'
            f'<td>{chip}</td>'
            f'<td class="pnum">{esc(price_s)}</td>'
            f'<td class="mut c-wide">{esc(fmt_usd(m.get("mcap_usd", 0)))} cap</td></tr>')
    return "".join(rows)


# NAMES.md section 3.2: the label is Big movers, and "top gainers and losers" stays in the title for search
MOVERS_TITLE = f"Big movers: crypto top gainers and losers today, with why they moved - {NAME}"

# SPRINT 9.7, THE SEARCH PASS (AUDIT.md 1.7): the home's title was the brand alone and the Top 100's was "Top 100 - Markets";
# people type "crypto prices today" and "top 100 crypto prices". Titles only: no URL, no description and no heading moves.
# C-DONE point 9 (Jack, 24 November 2026): the title and the description say what the site is in a searcher's words
HOME_TITLE = f"Why crypto moved today: prices and big movers - {NAME}"

# THE LIVE-PRICE ROUTE (Jack's ruling 7 of October 16; his words of December 16, 2026: "whatever the best feed is, get
# this data in there"). It is the family's own API (gocheckmy-api, /v1/crypto-prices): one read for every reader, from
# CoinMarketCap's official feed when its key is set there and CoinGecko when it is not. Sprint 9.7 wrote it for the
# gcm-newsroom Worker, which only Jack can deploy, and it waited from October 21; the API deploys from its own repository.
# The home tries it first, and any failure, stale or malformed answer falls back to CoinGecko from the reader's browser,
# as before. GCM_LIVE_PRICE_URL overrides it; set to an empty string, no page names a route.
LIVE_PRICE_URL = os.environ.get("GCM_LIVE_PRICE_URL", "https://api.gocheckmy.com/v1/crypto-prices").strip()
if not LIVE_PRICE_URL.startswith("https://"):
    LIVE_PRICE_URL = ""


def _live_meta():
    return f'<meta name="gcm-live-prices" content="{esc(LIVE_PRICE_URL)}">\n' if LIVE_PRICE_URL else ""
TOP100_TITLE = f"Top 100 crypto prices today by market cap - {NAME}"


def _movers_board_html(snap, items):
    """SPRINT A, A4: THE MOVERS BOARD, from the same snapshot the home's Moving today block reads (morning_line.movers_board):
    the top 20 by market cap in order of the size of their 24-hour move, then every top 100 coin past 5% either way, by
    magnitude. Each row links its coin page and carries the coin's newest checked story with its date, or says there is none.
    "" when the snapshot holds no coins."""
    import morning_line
    import today as _td
    import movers as _mv
    top20, beyond = morning_line.movers_board(snap)
    if not top20 and not beyond:
        return ""
    stories = [i for i in (items or []) if not _is_wrap(i)]
    # SPRINT B, B0c: a coin's checked story shows only when it is 7 days old or newer, counted from the snapshot's ET day
    # (the build clock when the snapshot has none); older reads "No checked story yet."
    try:
        _ref = _dtmod.datetime.strptime(str((snap or {}).get("stamp_utc") or ""), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=_dtmod.timezone.utc).astimezone(_ET).date()
    except ValueError:
        _ref = _dtmod.datetime.now(_ET).date()

    def _recent(i):
        try:
            return 0 <= (_ref - _dtmod.date.fromisoformat(str(i.get("date") or "")[:10])).days <= 7
        except ValueError:
            return False

    def row(r):
        href = _mv.coin_href(r["symbol"], r["name"]) or f'/coins/{esc(str(r["symbol"]).lower())}.html'
        st = _coin_stories({"name": r["name"], "symbol": r["symbol"]}, [i for i in stories if _recent(i)], n=1)
        line = (f'<a href="/articles/{esc(st[0]["slug"])}.html">{esc(st[0].get("title") or "")}</a>, '
                f'{esc(fmt_date(st[0].get("date")) if st[0].get("date") else "")}' if st else "")
        # C-DONE (25 November 2026): a coin with no checked story prints no story line (twenty rows said "No checked
        # story yet."); B0c's rule stands, a story older than seven days is not shown
        return (f'<li class="td-row"><span class="td-n"><a href="{esc(href)}">{esc(r["name"])}</a> '
                f'<span class="td-w">{esc(r["symbol"])} &middot; #{esc(r["rank"])}</span></span>'
                f'{_td._chg(r["chg_24h_pct"])}<span class="td-w">24 hours</span>'
                + (f'<span class="td-w" style="flex-basis:100%">{line}</span>' if line else "") + '</li>')
    stamp = (snap or {}).get("stamp_et") or ""
    out = ('<section class="mb" aria-label="Moving today"><div class="sec-head"><h2>Moving today, top 20</h2>'
           '<span class="bar"></span></div>'
           f'<p class="pc-note">The 20 largest coins by market cap, ordered by the size of their 24-hour move, '
           f'as of {esc(stamp)}. Stablecoins are left out.</p>'
           f'<ol class="td-list">{"".join(row(r) for r in top20)}</ol>')
    out += ('<div class="sec-head" style="margin-top:22px"><h2>Top 100 beyond 5%</h2><span class="bar"></span></div>'
            + (f'<ol class="td-list">{"".join(row(r) for r in beyond)}</ol>' if beyond else
               '<p class="pc-note">No top 100 coin moved more than 5% either way over 24 hours.</p>'))
    return out + '</section>'


def render_pulse_movers(pulse, dateline, movers_rec=None, items=None):
    desc = ("Big movers: every top-100 coin past the desk's line over 24 hours, with its move beyond Bitcoin's and "
            "the desk's check of why it moved, plus plain-language guidance on how to read big moves.")
    movers = (pulse or {}).get("movers") or {}
    if not movers:
        inner = f"{_dash_crumb()}\n  <h1>Big movers</h1>\n  {_no_data()}"
        return _dash_shell("movers", "Big movers", desc, inner, dateline, live=True, data=pulse, full_title=MOVERS_TITLE)
    # PROGRAM 9, SPRINT 9.4: ONE LIST (AUDIT.md 3.2, "Surfacing"): Big movers replaces the top 5 and bottom 5. It
    # comes from the newest movers record while it is current, and says so when there is none. No page links to
    # the old lists' anchors; the URL is unchanged.
    big = ""
    try:
        import movers as _mv
        # SPRINT A, A4: the checked list shows only while the desk holds a current reading; it never stands empty saying so
        _rec = _movers_rec(movers_rec)
        if _mv.current(_rec, (pulse or {}).get("generated_utc") or ""):
            big = _mv.list_html(_rec, (pulse or {}).get("generated_utc") or "")
    except Exception as e:                       # fail open: the section says nothing rather than something wrong
        print(f"::warning::movers page: the Big movers list was not drawn ({type(e).__name__}: {e})")
    board = ""
    try:
        import snapshot as _snapshot
        board = _movers_board_html(SNAP or _snapshot.load(), items if items is not None else load_content())
    except Exception as e:                       # fail open
        print(f"::warning::movers page: the movers board was not drawn ({type(e).__name__}: {e})")
    inner = f"""{_dash_crumb()}
  <h1>Big movers</h1>
  {board}
  {big}

  <div class="sec-head" style="margin-top:30px"><h2>How to read Big movers</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab">Why coins move this much</span>
      <p>Double-digit daily moves usually have a cause: a listing, a protocol launch, an
      unlock, a hack, or a big holder buying or selling into thin liquidity. Smaller coins
      move more: less money is needed to push them.</p></div>
    <div class="learn"><span class="lab">Why top-100 only</span>
      <p>Outside the biggest names, "top gainer" lists get taken over by micro-cap coins that
      pump 300% on a few thousand dollars of volume, exactly the shill we exist to strip out.
      Limiting to the top 100 keeps every mover here a coin with real money behind it.</p></div>
    <div class="learn"><span class="lab">Check the news before you believe it</span>
      <p>A big move WITH a verified story behind it is
      information. Each coin in Big movers links to its own page, where the desk's check of the
      move sits with its evidence and its grade, or says that no reported event lines up.</p></div>
    <div class="learn"><span class="lab">What this page is not</span>
      <p>Yesterday's winner is not a prediction about tomorrow, and chasing a move that
      already happened is how crowds get hurt. This board is a snapshot of where the action
      was, never a list of things to buy.</p></div>
  </div>
"""
    # SPRINT A, A4: no unanchored "This time last week" line, and the sources line names only what this page shows
    return _dash_shell("movers", "Big movers", desc, inner, dateline, live=True, data=pulse, full_title=MOVERS_TITLE,
                       week_line=False, sources="Source: CoinGecko, the Top 100 by market cap.")


COMPRESS_BELOW = 0.0001
_SUBS = "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089"


def _compressed(price):
    """True when the price prints compressed. Judged on the rounded figure, so 0.000099996
    (which rounds to 0.0001000) prints in full."""
    return bool(price) and float(f"{price:.3e}") < COMPRESS_BELOW


def _price_parts(price):
    """(zeros, digits) for a price under COMPRESS_BELOW: the zeros after the decimal point and
    the four significant digits that follow them (Sprint 8.1: $0.0000003682 is 6 and "3682")."""
    mant, _, exp = f"{price:.3e}".partition("e")
    return -int(exp) - 1, mant.replace(".", "")


def _price_fmt(price):
    # CoinMarketCap's convention (owner ruling 2026-08-31): dollars and cents from $1 up
    # (SOL is $103.50, not $104), four significant digits below $1, always fixed notation.
    # SPRINT 8.1 (14 October 2026): under $0.0001 the run of zeros is compressed at normal
    # size, $0.0000003682 as $0.0\u20863682 (the subscript is the count of zeros after the
    # decimal point); _price_label says the full number for a screen reader.
    if not price:
        return "?"
    if price >= 1:
        # cents from the price as it is written (its shortest form), half up: the browser's own rule, so the build and
        # a live read write it alike. December 21, 2026: RENDER at $1.025 was $1.02 here and $1.03 live, and the
        # canary every run makes went red on it.
        from decimal import Decimal, ROUND_HALF_UP
        return f"${Decimal(repr(float(price))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,}"
    import math
    if _compressed(price):
        z, d = _price_parts(price)
        return f"$0.0{_SUBS[z] if z < 10 else ''.join(_SUBS[int(c)] for c in str(z))}{d}"
    return f"${price:.{3 - math.floor(math.log10(float(f'{price:.3e}')))}f}"


def _price_label(price):
    """The accessible label of a compressed price ("0.0000003682 dollars"); "" when the price
    prints in full and needs none."""
    if not _compressed(price):
        return ""
    z, d = _price_parts(price)
    return f"0.{'0' * z}{d} dollars"


def _src_rank_title(src, pos):
    """C-5: the source's rank, kept where it can be read but out of the way. Nothing is
    claimed when the two agree, and nothing is invented when the source had none."""
    if not src or src == pos:
        return ""
    return f' title="Ranked {src} by market cap before screening"'


def _name_words(name):
    """Sprint 6.5. A coin name wraps only at a space, and a word the column cannot hold ends
    in an ellipsis on its own line (its box clips and says so); it is never broken inside.
    Each word is its own box so the browser has no other place to break. The full name is on
    the row's link as its title and its accessible label."""
    return " ".join(f'<span class="t1-w">{esc(w)}</span>' for w in (name or "").split())


def _price_aria(price):
    lab = _price_label(price)
    return f' aria-label="{esc(lab)}"' if lab else ""


def _price_class(price_str):
    """Sprint 6.5. The price steps down once, at 11 or more characters (pn-long, 11 px). Sprint
    8.1 removed the 10 px tier: a micro-cap prints compressed ($0.0\u20863682), so no price
    needs it."""
    return " pn-long" if len(price_str or "") >= 11 else ""


def _top100_rows(coins):
    """UX-16 (C-5). The list is numbered 1 to 100 as it is shown. It used to carry the
    source's rank, so screening a coin out left #8 then #10, #12, #14, and a list with
    holes in it reads as an error rather than as a screen. The source's own rank is
    still there, on the row, for the reader who hovers and for anyone reading the
    markup; what the eye follows is a list that counts.

    PROGRAM 7, SPRINT 6.4 (13 October 2026). The whole row is the link: the coin's name
    carries the anchor and its ::after covers the row (a real link, so it keeps its
    keyboard focus, its context menu and its crawl path). The columns at 375 are rank,
    coin, price, 24 hours and the seven-day line; market cap and volume are in the markup
    for 768 and up and hidden below it by the stylesheet. The line is coinpage.row_spark:
    a plain polyline colored by its own seven days, no glow at this size. The old
    tap-for-market-cap script went with the cap column's return."""
    import coinpage as _cp
    rows = []
    for pos, c in enumerate(coins, 1):
        chg = c.get("chg_24h_pct")
        chg_html = (f'<span class="chip {pct_class(chg)}">{pct_text(chg)}</span>'
                    if chg is not None else '<span class="chip">?</span>')
        sym, nm = c.get("symbol", ""), c.get("name") or ""
        rows.append(
            f'<tr data-sym="{esc(sym)}" data-q="{esc((sym + " " + nm).lower())}">'
            f'<td class="mut" data-cell="rank" data-val="{pos}"'
            f'{_src_rank_title(c.get("rank"), pos)}>#{pos}</td>'
            f'<td class="sym2"><a class="t1-a" href="/coins/{esc(_coin_slug(c))}" '
            f'title="{esc(nm)}" aria-label="{esc(nm)} ({esc(sym)})">'
            f'{esc(sym)}<span class="mut"><span class="t1-dot"> &middot; </span>'
            f'<span class="t1-name">{_name_words(nm)}</span></span></a></td>'
            f'<td class="pnum{_price_class(_price_fmt(c.get("price")))}" '
            f'data-cell="price" data-val="{c.get("price") or 0}"{_price_aria(c.get("price"))}>'
            f'{esc(_price_fmt(c.get("price")))}</td>'
            f'<td data-cell="chg" data-val="{chg if chg is not None else 0}">{chg_html}</td>'
            f'<td class="c-spark">{_cp.row_spark(c.get("spark7d"))}</td>'
            f'<td class="mut c-wide" data-cell="mcap" data-val="{c.get("mcap_usd") or 0}">{esc(fmt_usd(c.get("mcap_usd", 0)))}</td>'
            f'<td class="mut c-wide" data-cell="vol" data-val="{c.get("volume_24h") or 0}">'
            f'{esc(fmt_usd(c["volume_24h"])) if c.get("volume_24h") else "?"}</td></tr>')
    return "".join(rows)


TOP100_JS = """
<script>(function(){
  /* Program 7, Sprint 6.4. Search and sort for the Top 100, over the rows already on the
     page: no network call, no storage. Search matches the name or the ticker, as you type;
     an empty result says so and offers a clear button. Sort turns the header buttons the
     page has always carried into working ones. */
  var t = document.querySelector('.prices-table');
  var q = document.querySelector('[data-coin-search]');
  if (!t || !q) return;
  var body = t.querySelector('tbody');
  var rows = Array.prototype.slice.call(body.querySelectorAll('tr'));
  var empty = document.querySelector('[data-coin-empty]');
  var count = document.querySelector('[data-coin-count]');
  var clear = document.querySelectorAll('[data-coin-clear]');
  function run(){
    var v = q.value.trim().toLowerCase(), n = 0;
    rows.forEach(function(r){
      var hit = !v || (r.getAttribute('data-q') || '').indexOf(v) > -1;
      r.hidden = !hit; if (hit) n++;
    });
    if (empty) empty.hidden = n > 0;
    t.hidden = n === 0;
    if (count) count.textContent = v ? (n ? n + ' of ' + rows.length + ' coins' : '') : '';
    clear.forEach(function(b){ if (b.closest('[data-coin-empty]') === null) b.hidden = !v; });
  }
  q.addEventListener('input', run);
  q.addEventListener('keydown', function(e){ if (e.key === 'Escape'){ q.value = ''; run(); } });
  clear.forEach(function(b){ b.addEventListener('click', function(){ q.value = ''; run(); q.focus(); }); });
  var heads = t.querySelectorAll('th[data-sort]'), cur = 'rank', asc = true;
  heads.forEach(function(h){
    h.querySelector('.th-sort').addEventListener('click', function(){
      var k = h.getAttribute('data-sort');
      asc = (k === cur) ? !asc : (k === 'rank');
      cur = k;
      rows.sort(function(a, b){
        var x = parseFloat(a.querySelector('[data-cell=' + k + ']').getAttribute('data-val')),
            y = parseFloat(b.querySelector('[data-cell=' + k + ']').getAttribute('data-val'));
        return asc ? x - y : y - x;
      });
      rows.forEach(function(r){ body.appendChild(r); });
      heads.forEach(function(o){
        var on = o === h;
        o.setAttribute('aria-sort', on ? (asc ? 'ascending' : 'descending') : 'none');
        o.classList.toggle('sorted-asc', on && asc); o.classList.toggle('sorted-desc', on && !asc);
      });
    });
  });
  run();
})();</script>
"""


# ---- SPRINT 9.7: the watchlist on the Top 100 ------------------------------------------------------------------
# THE WATCHLIST IS THE PINS (AUDIT.md 3.5 item 3: "kept in the browser as a convenience, the existing Pin is the start"). One list,
# the one key each coin page's Pin button writes (gcmc_coins, at most eight coins). THE SAME FACT PRINTS ONCE: the page does not
# reprint a saved coin's price or change anywhere; it MARKS the coin's own row in the table (a star with the words "Saved" as its
# accessible text, and the card tone behind the row) and offers "Show only saved", which leaves just those rows. No request, no
# account, no cookie; nothing is drawn for a reader with no saved coin, and nothing if storage is unavailable.
#
# IT CANNOT MOVE THE PAGE. (1) A tiny script in the HEAD, before any stylesheet link (so it never waits on CSS), reads the saved
# list, keeps the coins that are on the table, and injects one style whose rules mark those rows and filter to them: the rows are
# marked when they are first laid out. (2) The panel is one fixed box, 127px (its heading, note and button row are fixed boxes),
# displayed from the same head script. (3) The script after the table only wires the two buttons. (A script before the table made
# the table's own cells shift on 14 loads in 100; one after it, filling a variable-height panel, shifted the table by 0.1.) The
# styles are inline, tokens only, so site.css and system.css stay as Sprint 9.5 left them; the class names are its own (wp-).
WATCHLIST_PANEL_STYLE = """<style>
body:not(.h-home) .page .wp-panel{display:none;box-sizing:border-box;overflow:hidden;border:1px solid var(--line);border-radius:14px;background:var(--card);padding:12px 16px;margin:0 0 18px}
html[data-wl-n] body:not(.h-home) .page .wp-panel{display:block;height:127px}
body:not(.h-home) .page .wp-panel .wp-h{box-sizing:border-box;height:24px;overflow:hidden;white-space:nowrap;font:600 18px/24px var(--serif);letter-spacing:0;margin:0;color:var(--ink)}
body:not(.h-home) .page .wp-panel .wp-note{height:33px;overflow:hidden;font:11px/16.5px var(--mono);color:var(--muted);margin:0 0 8px;max-width:none}
body:not(.h-home) .page .wp-panel .wp-bar{display:flex;gap:8px;height:36px;overflow:hidden}
body:not(.h-home) .page .wp-panel .wp-btn{box-sizing:border-box;height:36px;font:600 13px/1 var(--sans);background:none;border:1px solid var(--line);border-radius:999px;color:var(--ink);padding:0 14px;cursor:pointer}
body:not(.h-home) .page .wp-panel .wp-btn[aria-pressed="true"]{border-color:var(--link);color:var(--link)}
</style>"""

WATCHLIST_PANEL_HTML = (
    '<section class="wp-panel" data-wl-panel aria-label="Your watchlist">'
    '<h2 class="wp-h">Your watchlist</h2>'
    '<p class="wp-note">Saved on this device only. No account, no cookie, nothing logged.</p>'
    '<div class="wp-bar"><button type="button" class="wp-btn" data-wl-only-btn aria-pressed="false">Show only saved</button>'
    '<button type="button" class="wp-btn" data-wl-clear>Clear</button></div>'
    '</section>')

# the head script: the saved coins that are on the table, marked in the table by an injected style, before the table exists
WATCHLIST_HEAD_JS = """<script>(function(){try{var v=JSON.parse(localStorage.getItem('gcmc_coins')||'[]'),S=__SYMS__,n=0,i,s,seen=Object.create(null),css='',T='tbody[data-live="top100"] ';
if(Array.isArray(v)){v=v.slice(0,8);for(i=0;i<v.length;i++){s=v[i];if(typeof s==='string'&&S.indexOf(','+s+',')>-1&&!seen[s]){seen[s]=1;n++;
css+=T+'tr[data-sym="'+s+'"]{background:var(--card)}'+T+'tr[data-sym="'+s+'"] td.sym2::after{content:"\\\\2605" / "Saved";color:var(--link);margin-left:6px}html[data-wl-only] '+T+'tr[data-sym="'+s+'"]:not([hidden]){display:table-row}';}}}
if(n){var h=document.documentElement,st=document.createElement('style');st.id='wp-marks';st.textContent=css+'html[data-wl-only] '+T+'tr{display:none}';document.head.appendChild(st);h.setAttribute('data-wl-n',n);}}catch(e){}})();</script>"""

# the wiring script, after the table: the two buttons
WATCHLIST_PANEL_JS = """<script>(function(){
  var KEY='gcmc_coins', root=document.documentElement, panel=document.querySelector('[data-wl-panel]');
  if(!panel) return;
  var store=null;
  try{ localStorage.setItem('__t','1'); localStorage.removeItem('__t'); store=localStorage; }
  catch(e){ root.removeAttribute('data-wl-n'); return; }
  var only=panel.querySelector('[data-wl-only-btn]'), clr=panel.querySelector('[data-wl-clear]');
  function show(on){
    if(on) root.setAttribute('data-wl-only',''); else root.removeAttribute('data-wl-only');
    only.setAttribute('aria-pressed', String(on)); only.textContent=on?'Show all':'Show only saved';
  }
  only.addEventListener('click', function(){ show(!root.hasAttribute('data-wl-only')); });
  clr.addEventListener('click', function(){
    try{ store.setItem(KEY,'[]'); }catch(e){}
    var m=document.getElementById('wp-marks'); if(m) m.remove();
    show(false); root.removeAttribute('data-wl-n');
    document.querySelectorAll('[data-pick]').forEach(function(b){ b.setAttribute('aria-pressed','false'); });
  });
})();</script>"""


def _wl_symbols(coins):
    """The table's symbols, in order, each once, that are safe in an attribute selector."""
    out = []
    for c in coins:
        sym = c.get("symbol")
        if sym and sym not in out and re.fullmatch(r"[A-Za-z0-9._-]+", sym):
            out.append(sym)
    return out


def watchlist_head(coins):
    """The head script of the Top 100 page: the saved coins that are on the table, marked before the table is parsed."""
    syms = "," + ",".join(_wl_symbols(coins)) + ","
    return WATCHLIST_HEAD_JS.replace("__SYMS__", json.dumps(syms, ensure_ascii=False).replace("</", "<\\/"))


def watchlist_panel(coins):
    """The panel's style and markup, drawn before the table (a fixed box, not displayed until the head script has counted a saved coin)."""
    return WATCHLIST_PANEL_STYLE + WATCHLIST_PANEL_HTML


def watchlist_script(coins):
    """The script that wires the panel's two buttons, after the table."""
    return WATCHLIST_PANEL_JS


# SPRINT 9.7, THE SEARCH PASS: the coin page has an h1 (it had none: its name sat in an h2). The look is the h2's, to the
# pixel: the same size, weight, line height and margin the heading had, so no page changes except in its outline.
COIN_TITLE_STYLE = """<style>
body:not(.h-home) .sec-head h1.cn-title{font-family:var(--serif);font-weight:700;font-size:23px;line-height:1.2;
  letter-spacing:-.005em;margin:1.4em 0 .4em;color:var(--ink)}
</style>"""


# ---- C-L1: coin pages ------------------------------------------------------------
# The audit's first crypto lead item: the most searched page type in crypto is a coin
# page, and the site had none. It is the twin of the sports desk's game page, built on
# data the desk already holds: the Top 100 row for the numbers, the Board's own read
# where the coin is one of its majors, and the desk's stories about the coin.
#
# WHAT IS NOT ON IT. A figure the source did not send is absent, not zero. A coin with
# no maximum supply has no maximum supply; a coin the Board does not track has no Board
# read and no placeholder where one would go. That is the same law the tiles follow and
# the reason a coin page can be trusted at all.

COIN_PAGE_MIN_RANK = 100          # the Top 100 is the universe; the page set is its size
_ZONE_IN = re.compile(r"\b(ET|UTC)\b")


def _coin_slug(c):
    """The URL is the symbol, lower-cased, which is what a reader types and what every
    other crypto site uses. The gecko id is the join key inside the desk, never the URL:
    ids change hands, and a URL never changes.

    The symbol goes through slugify because a symbol is not always a URL. The Top 100
    carried a coin whose symbol is four Chinese characters, and taking it literally
    wrote a file named 币安人生.html. Where the symbol slugifies to nothing the name is
    tried, and a coin that yields neither has no page, because a URL nobody can type
    is not a page anyone can reach."""
    return slugify(c.get("symbol") or "") or slugify(c.get("name") or "")


def _coin_pct(v, dp=1):
    if v is None:
        return ""
    return (f'<span class="chip {pct_class(v, dp)}">{pct_text(v, dp)}</span>')


def _coin_supply_rows(c):
    """Supply, only where the source sent it. The percentage of max is arithmetic on
    two figures the source did send, and it is shown only when both are present."""
    rows = []
    sup, mx = c.get("supply"), c.get("supply_max")
    if sup:
        extra = ""
        if mx:
            extra = f' <span class="mut">of {fmt_num(mx)} max</span>'
        rows.append(("Circulating supply", f"{fmt_num(sup)} {esc(c.get('symbol') or '')}{extra}"))
    tot = c.get("supply_total")
    if tot and tot != sup:
        rows.append(("Total supply", f"{fmt_num(tot)} {esc(c.get('symbol') or '')}"))
    if c.get("volume_24h"):
        rows.append(("24-hour volume", esc(fmt_usd(c["volume_24h"]))))
    if c.get("ath"):
        when = ""
        d = _utc_dt(str(c.get("ath_date") or ""))
        if d:
            when = f' <span class="mut">{esc(fmt_short_date(d.strftime("%Y-%m-%d")))}</span>'
        rows.append(("All-time high", f'{esc(_price_fmt(c["ath"]))}{when}'))
    return rows


def _coin_board_read(sym, pulse):
    """The Board's own read on this coin, where the Board tracks it. Seven majors are
    tracked; the other ninety-three get no read and no empty card where one would be."""
    for a in ((pulse or {}).get("assets") or []):
        if (a.get("symbol") or "").upper() != sym.upper():
            continue
        bits = []
        if a.get("rsi14") is not None:
            bits.append(("RSI (14)", f'{a["rsi14"]:.0f}'))
        if a.get("above_sma200") is not None:
            bits.append(("200-day", "Above" if a["above_sma200"] else "Below"))
        if a.get("golden_cross") is not None:
            bits.append(("50/200", "Golden cross" if a["golden_cross"] else "Death cross"))
        if a.get("macd_above_signal") is not None:
            bits.append(("Momentum", "Rising" if a["macd_above_signal"] else "Fading"))
        if a.get("pct_from_high_12m") is not None:
            bits.append(("From 12-month high", pct_text(a["pct_from_high_12m"])))
        if bits and a.get("through"):
            bits.append(("Daily closes", _series_stamp(a, pulse, html=False)
                         .replace("closes through", "through")))
        return bits, a
    return [], None


def _coin_stories(c, items, n=6):
    """The desk's stories about this coin.

    A SYMBOL IS A SHALLOW KEY, and a short one is the worst kind. "ETH" inside a word,
    "SOL" in "sold", "OP" in "open": a bare symbol match would put half the desk on
    every page. The coin's NAME is the identity and is required in the headline or the
    dek; the symbol qualifies only as a standalone word in the headline, which is how a
    crypto desk actually writes about a ticker.
    """
    name, sym = (c.get("name") or "").strip(), (c.get("symbol") or "").strip()
    if not name:
        return []
    rx = re.compile(r"(?<![A-Za-z0-9])" + re.escape(sym) + r"(?![A-Za-z0-9])") if sym else None
    out = []
    for i in (items or []):
        if i.get("example") or i.get("superseded_by"):
            continue
        title = i.get("title") or ""
        claim = " ".join([title, i.get("dek") or ""])
        if name in claim or (rx and rx.search(title)):
            out.append(i)
    out.sort(key=lambda i: i.get("published_utc") or "", reverse=True)
    return [i for i in out if _claim(i.get("slug"))][:n]


COIN_CHART_SRC = '<script src="/assets/coinchart.js" defer></script>'
COIN_CHART_FILE = os.path.join(HERE, "site", "assets", "coinchart.js")
# Program 7, Sprint 6.4 (13 October 2026). The chart's code is ONE file, /assets/coinchart.js,
# fetched once per visitor and cached by its content hash, not a script copied into a hundred
# pages. The page carries the tabs, the build's seven-day line as the fallback, and the
# caption; the file draws the rest (windows, volume, averages, crosshair). K-7's reason stands:
# the browser reads the history from the same place it reads the price, so the line, its high,
# its low and the price are one series.


def _coin_wire():
    try:
        return json.load(open(WIRE_JSON, encoding="utf-8"))
    except Exception:
        return None


def _coin_cm():
    try:
        return json.load(open(os.path.join(SITE, "data", "chartmaster.json"), encoding="utf-8"))
    except Exception:
        return None


def render_coin_chart(c, name, cid, spark):
    """The chart block: tabs for the script to wake, the build's line as the fallback, the
    readout the script fills, and the caption. The fallback is colored by ITS OWN seven days
    and prints that change, so before the script answers the color and the number already
    agree."""
    import coinpage as _cp
    up = _cp.window_dir(spark)
    chg = _cp.window_pct(spark)
    # ONE SEVEN-DAY FIGURE PER PAGE (Sprint 9.1, AUDIT.md 1.3 item 3). The readings tile
    # prints /coins/markets' rolling 7 days; the chart used to print its own series' first
    # to last (-1.05% beside the tile's +0.08%, and a different figure on each load). On the
    # 7-day window the chart's header IS the tile's figure; the other windows print their own
    # series and say which window it is.
    _c7 = c.get("chg_7d_pct")
    if isinstance(_c7, (int, float)):
        chg = float(_c7)
        up = "flat" if round(chg, 2) == 0 else ("up" if chg > 0 else "down")
    tabs = "".join(
        f'<button type="button" role="tab" class="cc-tab" data-range="{k}" '
        f'aria-selected="{"true" if k == "7d" else "false"}">{lab}</button>'
        for k, lab, _ in _cp.WINDOWS)
    fallback = ""
    note = "Seven days, as Markets reads it."
    # ONE FIGURE, ONE SOURCE (Jack, 5 October; 13 October 2026). The 7D high and low are the
    # snapshot's pair (the seven stored daily closes), the same pair the home tape prints; the
    # 24-hour pair is the snapshot's own 24h field. The chart script prints these two and no
    # series of its own on 1D and 7D; a window with no snapshot figure prints none.
    import snapshot as _sn
    _sym = c.get("symbol") or ""
    _w7 = _sn.week_pair(SNAP, _sym) if SNAP else None
    _d24 = _sn.day_pair(SNAP, _sym) if SNAP else None
    _figs = ""
    if _w7:
        _figs += f' data-lo7="{_w7[0]:.2f}" data-hi7="{_w7[1]:.2f}"'
    if _d24:
        _figs += f' data-lo24="{_d24[0]:.2f}" data-hi24="{_d24[1]:.2f}"'
    if spark:
        fallback = spark_svg(spark, w=980, h=150)
        if _w7:
            note += (f' 7D high close {esc(_price_fmt(_w7[1]))}, 7D low close {esc(_price_fmt(_w7[0]))}. ')
        # SPRINT A, A3: the fallback line names the reading it is, by its stamp, never "the last build"
        note += f'<span class="cn-stamp">as of {esc((SNAP or {}).get("stamp_et") or "the latest reading")}</span>'
    chg_html = (f'<p class="cc-chg" data-dir="{up}">{esc(_cp.signed_pct(chg))} over the last 7 days</p>'
                if chg is not None else '<p class="cc-chg" data-dir="flat"></p>')
    if isinstance(_c7, (int, float)):
        _figs += f' data-chg7="{float(_c7):.2f}"'
    return (f'<section class="cc" data-coin-chart data-coin-id="{esc(cid)}" data-range="7d"{_figs} '
            f'aria-label="{esc(name)} price chart">'
            f'<div class="cc-head"><div class="cc-tabs" role="tablist" aria-label="Chart window" hidden>'
            f'{tabs}</div>{chg_html}</div>'
            f'<div class="cc-box" tabindex="0" role="group" aria-label="{esc(name)} price chart. '
            f'Use the left and right arrow keys to step through points.">'
            f'<div class="cc-stage" data-fallback style="color:var(--{"up" if up != "down" else "down"}-line)">'
            f'{fallback}</div><div class="cc-readout" hidden aria-live="polite"></div></div>'
            f'<p class="cc-start" data-coin-ma-start hidden></p>'
            f'<p class="pc-note cc-cap" data-coin-cap>{note}</p></section>')


def _coin_evidence(sym, pulse, evidence=None, graded=None, marks=(), vrec=None, named=False):
    """PROGRAM 9, SPRINT 9.2: (section html, wire source URLs it prints) for Bitcoin and Ether,
    from the newest stored evidence record (why_evidence.py) when its window ends within 3 hours
    of the Board reading this page carries. ('', set()) otherwise: the page as it was."""
    if sym not in ("BTC", "ETH"):
        return "", set()
    try:
        import why_evidence as _we
        rec = evidence if evidence is not None else _we.latest()
        if not _we.from_snapshot_coin(rec, sym, (pulse or {}).get("generated_utc") or ""):
            return "", set()
        if named:
            # SPRINT 9.9.1: the list reads the window the grade was made on (the record's 24 hours), named beside every figure,
            # and the page says which window a graded card beside it reads
            import verdict as _vd
            html = _we.section_html(rec, sym, live=True, graded=graded, marks=marks, window="rolling_24h",
                                    note=_vd.list_note(vrec, rec, sym) or None)
            return (html, _we.wire_urls_shown(rec)) if html else ("", set())
        html = _we.section_html(rec, sym, live=True, graded=graded, marks=marks)
        return (html, _we.wire_urls_shown(rec)) if html else ("", set())
    except Exception as e:                       # fail open
        print(f"::warning::coin page: the evidence for {sym} was not drawn ({type(e).__name__}: {e})")
        return "", set()


def _current_verdict(pulse, verdict=None):
    """PROGRAM 9, SPRINT 9.3: the verdict record a live page shows (verdict.py): the one handed in,
    else the newest stored, when its window ended within 18 hours of the Board reading the page
    carries. None otherwise, so an old verdict is never shown as the current one."""
    try:
        import verdict as _vd
        rec = verdict if verdict is not None else _vd.latest()
        return _vd.current(rec, (pulse or {}).get("generated_utc") or "")
    except Exception as e:                       # fail open
        print(f"::warning::verdict: none read ({type(e).__name__}: {e})")
        return None


def _coin_view(sym, pulse, vrec, evidence=None):
    """SPRINT 9.9.1 (round 4): the verdict record as this coin's page may show it beside its evidence section (verdict.list_view): the
    Ether line in the list's window when the stored prices say so, else the record as stored. Nothing graded is changed."""
    try:
        import verdict as _vd
        import why_evidence as _we
        rec = evidence if evidence is not None else _we.latest()
        if not vrec or not _we.from_snapshot_coin(rec, sym, (pulse or {}).get("generated_utc") or ""):
            return vrec
        return _vd.list_view(vrec, rec, sym)
    except Exception as e:                       # fail open: the record as stored
        print(f"::warning::coin page: the verdict view for {sym} was not made ({type(e).__name__}: {e})")
        return vrec


def _coin_verdict(sym, pulse, verdict=None, with_section=False, evidence=None, read_clock=None):
    """The verdict card for Bitcoin and Ether, or '' (the page as it was). Beside the evidence section
    the card takes its section-page form; a card for another window than the section's is left off,
    so the two never describe different 24 hours on one page."""
    if sym not in ("BTC", "ETH"):
        return ""
    try:
        import verdict as _vd
        rec = _current_verdict(pulse, verdict)
        if sym in ("BTC", "ETH") and read_clock is not None and not _vd.is_today(rec, read_clock):
            # SPRINT 9.9.1: no read has run on this ET day: the notice says so and when the next read is, as the home's does.
            # Only a page the build hands its clock judges it (the build does; a caller that hands none gets the 9.3 page).
            # Review 2 (failure 6): the rule is the Ether page's too, so the two coin pages agree and a stored line of
            # yesterday's ("Ether moved with Bitcoin since midnight ET") never stands as today's.
            return _vd.no_read_html(read_clock, sym)
        if rec and with_section:
            import why_evidence as _we
            ev = evidence if evidence is not None else _we.latest()
            if ((ev or {}).get("window") or {}).get("end_utc") != (rec.get("window") or {}).get("end_utc"):
                return ""
        return _vd.card_html(rec, sym, where="coin", live=True, with_section=with_section, now=read_clock) if rec else ""
    except Exception as e:                       # fail open
        print(f"::warning::coin page: the verdict for {sym} was not drawn ({type(e).__name__}: {e})")
        return ""


_MOVERS_MEMO = {}


def _movers_rec(movers=None):
    """PROGRAM 9, SPRINT 9.4: the newest stored Big movers record (movers.py), read once per set of files;
    None when there is none or it cannot be read (the pages as they were)."""
    if movers is not None:
        return movers
    try:
        import movers as _mv
        names = tuple(_mv.names())
        if names not in _MOVERS_MEMO:
            _MOVERS_MEMO.clear()
            _MOVERS_MEMO[names] = _mv.latest()
        return _MOVERS_MEMO[names]
    except Exception as e:                       # fail open
        print(f"::warning::movers: no record read ({type(e).__name__}: {e})")
        return None


def _past_mover_line(c, sym, pulse, movers_rec, is_mover=False):
    """True when the coin moved past the mover line on the Board this page carries: it is on the current Big movers
    record (movers.listed: passed, over the cap or left out), a mover whose page the build drew with a
    card, or its own 24-hour move is at or past the gate's first leg (movers.GATE move_min_pct)."""
    if is_mover:
        return True
    try:
        import movers as _mv
        if sym in _mv.listed(_movers_rec(movers_rec), (pulse or {}).get("generated_utc") or ""):
            return True
        chg = c.get("chg_24h_pct")
        return isinstance(chg, (int, float)) and abs(chg) >= _mv.GATE["move_min_pct"]
    except Exception:                            # fail open to the page as it was: the card is drawn
        return False


COIN_FACTS = {}          # {symbol: {grade, url}} as the last build's coin pages decided (api_feeds reads it)


def render_coin_page(c, pos, pulse, items, dateline, wire=None, cm=None, today=None, gate=None,
                     evidence=None, verdict=None, movers=None, read_clock=None):
    """PROGRAM 7, SPRINT 6.4 (13 October 2026). Under the chart, in this order: the
    readings grid (tile law), the Chart Master's card for the coin (dated), the coin's
    stories (the wire items that name it, newest first, with their sources), the
    cold-storage card, and the unlock line where the vesting file has one. Supply and
    trade, which the page has always carried, follows as reference. A figure the source did
    not send is absent, not zero."""
    import coinpage as _cp
    sym = c.get("symbol") or ""
    cid = (c.get("gecko_id") or "").strip()
    name = c.get("name") or sym
    spark = c.get("spark7d") or []
    wire = wire if wire is not None else _coin_wire()
    cm = cm if cm is not None else _coin_cm()
    today = today or _build_now().astimezone(_ET).date()
    stamp = _snap_stamp_et((pulse or {}).get("generated_utc") or "") or "ET"
    if not _ZONE_IN.search(stamp):
        stamp += " ET"

    chart = render_coin_chart(c, name, cid, spark) if (spark or cid) else ""

    _board, asset = _coin_board_read(sym, pulse)
    tiles = _cp.reading_tiles(c, pos, asset, stamp)
    tiles_html = (f'<h2 class="cn-h cn-h-first">Readings</h2>{tiles}'
                  f'<p class="pc-note">These are readings, not advice, and not a forecast. '
                  f'<a href="/learn.html">How to read Markets</a>.</p>') if tiles else ""

    _gen = _utc_dt((pulse or {}).get("generated_utc") or "")
    cm_html = _cp.chartmaster_card(
        c, cm, asset, today, esc, fmt_short_date, destyle=destyle, price_fmt=_price_fmt,
        board_day=_gen.astimezone(_ET).strftime("%Y-%m-%d") if _gen else "")

    # PROGRAM 9, SPRINT 9.2: "What lined up with the move" for Bitcoin and Ether. A wire item it
    # lists is not listed again in the blocks below it (one fact, printed once).
    # PROGRAM 9, SPRINT 9.3: the verdict card above the evidence, for Bitcoin and Ether; when it carries a
    # grade, the evidence's note says so instead of denying a cause.
    _vrec = _current_verdict(pulse, verdict) if sym in ("BTC", "ETH") else None
    if _vrec:
        _vrec = _coin_view(sym, pulse, _vrec, evidence)          # round 4: the Ether line in the list's window
    _graded = (((_vrec or {}).get("coins") or {}).get(sym) or {}).get("grade")
    try:
        import verdict as _vd
        _marks = _vd.marks(_vrec, sym) if _vrec else []
    except Exception:                            # fail open
        _marks = []
    ev_html, ev_urls = _coin_evidence(sym, pulse, evidence, graded=_graded, marks=_marks, vrec=_vrec, named=True)
    vd_html = _coin_verdict(sym, pulse, _vrec if _vrec else verdict, with_section=bool(ev_html), evidence=evidence,
                            read_clock=read_clock)
    # PROGRAM 9, SPRINT 9.4: a Big mover's verdict card at the top of its page, above the readings (AUDIT.md
    # 3.2), and its evidence where Bitcoin's sits; the card names its event with a pointer to the one listed
    # item, and the wire items the section lists are not listed again below it
    mv_card, _mover = "", False
    if sym not in ("BTC", "ETH"):
        try:
            import movers as _mv
            _mrec = _movers_rec(movers)
            mv_card, ev_html = _mv.coin_parts(_mrec, sym, (pulse or {}).get("generated_utc") or "")
            if mv_card or ev_html:
                _mover = True
                _graded = (((((_mrec or {}).get("coins") or {}).get(sym) or {}).get("verdict") or {})
                           .get("coins", {}).get(sym, {}).get("grade")) if mv_card else None
                ev_urls = _mv.wire_urls(_mrec, sym) if ev_html else set()
        except Exception as e:                   # fail open: the page as it was
            print(f"::warning::coin page: the Big mover parts for {sym} were not drawn ({type(e).__name__}: {e})")
            mv_card, ev_html = "", ""
    if _graded and not vd_html and not _mover:
        # the card was left off (its window is not the evidence's): no grade on the page, so the section
        # and the wire note speak as 9.2 wrote them
        _graded = None
        if ev_html:
            ev_html, ev_urls = _coin_evidence(sym, pulse, evidence, vrec=None, named=True)
    if ev_urls and wire:
        wire = dict(wire, items=[w for w in (wire.get("items") or [])
                                 if not ({l.get("url") for l in (w.get("links") or [])} & ev_urls)])

    # PROGRAM 8, SPRINT 8.2: the top 20 answer "why did <coin> move today" with the wire items
    # that name it, each with its sources and time, and nothing when none does. The items shown
    # there are not listed a second time under "Stories about".
    if gate is None:
        gate = _coin_gate()
    why_html, why_hits = _cp.why_block(
        c, pos, wire, (pulse or {}).get("generated_utc") or "", esc, _wire_et,
        move=_coin_move(c, name, stamp), gate=gate, graded=_graded, mover=_mover)
    hits = _cp.vet([w for w in _cp.wire_stories(c, wire) if w.get("id") not in {x.get("id") for x in why_hits}],
                   gate, name, "stories")
    wire_html = _cp.stories_html(hits, esc, _wire_et)
    stories = _coin_stories(c, items)
    news_html = ""
    if stories:
        news_html = ('<h3 class="cn-h3">Checked by the desk</h3><div class="cn-news">'
                     + "".join(f'<a class="cn-n" href="/articles/{esc(i["slug"])}.html">'
                               f'{esc(i.get("title") or "")}</a>' for i in stories) + '</div>')
    stories_html = ""
    if wire_html or news_html:
        stories_html = (f'<section class="cn-stories" aria-label="Stories about {esc(name)}">'
                        f'<h2 class="cn-h">Stories about {esc(name)}</h2>{wire_html}{news_html}'
                        + ('<p class="pc-note">Wire lines are the desk\'s one-line summaries of '
                           'what outlets reported, with the sources counted and linked; they '
                           'are not stories the desk wrote or checked.</p>' if wire_html else '')
                        + '</section>')

    unlock_html = _cp.unlock_line(c, today, esc, fmt_short_date)
    # the card's slot is emitted only with a card in it: a page with no card is the page 9.2 built
    vd_slot = f"  {vd_html}\n" if vd_html else ""
    mv_slot = f"  {mv_card}\n" if mv_card else ""

    # SPRINT 9.5 (AUDIT.md 3.4 move 7): the Ledger card moves below the coin's news and the reference rows, to the
    # foot of the page, and is not drawn at all on a page whose coin moved past the mover line that day: a
    # shopping card must not sit under a coin that moved 10% or more (a Big mover, or any coin whose own
    # 24-hour change is at or past the gate's first leg).
    ledger_html = "" if _past_mover_line(c, sym, pulse, movers, _mover) else _coin_cold_storage()

    # SPRINT 9.7: what this page decided about its verdict card, kept for the coin's feed (api_feeds), so the feed says a grade
    # exactly when the page shows one, and links the verdict page the card links
    _vurl = None
    try:
        if _graded and _mover:
            _vurl = ((((_movers_rec(movers) or {}).get("coins") or {}).get(sym) or {}).get("verdict") or {}) \
                .get("coins", {}).get(sym, {}).get("url")
        elif _graded:
            _vurl = (((_vrec or {}).get("coins") or {}).get(sym) or {}).get("url")
    except Exception:                                    # fail open: no address in the feed
        _vurl = None
    COIN_FACTS[sym] = {"grade": _graded or None, "url": _vurl}

    supply = _coin_supply_rows(c)
    supply_html = ""
    if supply:
        supply_html = (
            '<h2 class="cn-h">Supply and trade</h2><div class="cn-rows">'
            + "".join(f'<div class="cn-row"><span class="lab">{esc(k)}</span>'
                      f'<span class="cn-rv">{v}</span></div>' for k, v in supply)
            + '</div>')

    inner = f"""{_dash_crumb()}
  {COIN_TITLE_STYLE}
  <div class="sec-head cn-head"><h1 class="cn-title">{esc(name)}<span class="cn-sym">{esc(sym)}</span></h1>
    <span class="bar"></span>{_coin_pin(sym)}</div>
  {chart}
{mv_slot}  {tiles_html}
{vd_slot}  {ev_html}
  {why_html}
  {cm_html}
  {stories_html}
  {unlock_html}
  {supply_html}
  {ledger_html}
  <nav class="st-nav" aria-label="Related">
    <a class="st-nav-a" href="/pulse/prices">The Top 100</a>
    <a class="st-nav-a" href="/pulse.html">Markets</a>
    <a class="st-nav-a" href="/learn.html">Learn</a></nav>""" + (COIN_CHART_SRC if chart else "")
    return _dash_shell(f"coin-{_coin_slug(c)}", f"{name} ({sym})",
                       coin_description(c, stamp),
                       inner, dateline, data=pulse,
                       path=f"/coins/{_coin_slug(c)}.html",
                       full_title=coin_title(c),
                       schema_extra=coin_breadcrumb(c))


def coin_title(c):
    """What people type (Program 8, 8.2): '<Coin> price today and why it moved'."""
    return f"{c.get('name') or c.get('symbol') or ''} price today and why it moved - {NAME}"


def _coin_move(c, name, stamp):
    """The Board's own 24-hour line for a coin, worded with its sign and window, or ''."""
    import phrases as _ph
    ch = _ph.change(c.get("chg_24h_pct"), "24h")
    return f"{name} is {ch}, per Markets as of {stamp}." if ch else ""


def coin_description(c, stamp):
    """Under 155 characters, from the day's own numbers: the price, the signed 24-hour change in
    words, the Board's stamp. The second sentence is dropped before the first is cut."""
    import phrases as _ph
    name, sym = c.get("name") or c.get("symbol") or "", c.get("symbol") or ""
    ch = _ph.change(c.get("chg_24h_pct"), "24h")
    if not isinstance(c.get("price"), (int, float)):
        return f"{name} ({sym}): the chart, the readings and the wire items that name it, with sources."[:154]
    first = f"{name} ({sym}) is {_price_fmt(c['price'])}" + (f", {ch}" if ch else "") + f", as of {stamp}."
    full = first + " What the wire reported, with sources."
    out = full if len(full) < 155 else first
    return out if len(out) < 155 else out[:151].rstrip(" ,.") + "..."


def coin_breadcrumb(c):
    """BreadcrumbList for a coin page: Home, Markets, the coin (Program 8, 8.2)."""
    name = c.get("name") or c.get("symbol") or ""
    crumbs = [("Home", ORIGIN + "/"), ("Markets", ORIGIN + "/pulse"),
              (name, ORIGIN + f"/coins/{_coin_slug(c)}")]
    blk = {"@context": "https://schema.org", "@type": "BreadcrumbList",
           "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": u}
                               for i, (n, u) in enumerate(crumbs, 1)]}
    return f'\n<script type="application/ld+json">{json.dumps(blk, ensure_ascii=False)}</script>'


_COIN_GATE = None


def _coin_gate():
    """One twins gate for the build's coin pages, on the snapshot of this build's own reads. Its
    drops print; its log is the Edition's file and is not appended to by a page build."""
    global _COIN_GATE
    if _COIN_GATE is None:
        import twins_gate as _tg
        _COIN_GATE = _tg.Gate(_tg.current_snapshot(), log_path="", quiet=True)
    return _COIN_GATE


# ---- C-L4: the pinned-coin mini-board --------------------------------------------
# Pinned coins as a small board at the top of the homepage, with sparklines, fed by the
# Top 100. The pins are the ones the ticker and the coin pages already write, so a coin
# pinned anywhere shows up here.
#
# IT COSTS NOTHING UNTIL IT IS USED. The data for a hundred coins with their seven-day
# series is 13KB gzipped, and most readers have pinned nothing. Putting that on every
# homepage load to serve the few who have is the wrong trade on a desk with an LCP
# budget, so it is a separate file that the script fetches only after it finds pins.
# A reader with no pins pays for one localStorage read.

def coins_mini_payload(pulse):
    """The file the mini-board reads. Twelve points is all a 64px sparkline can show, so
    the series is thinned to twelve rather than carrying the twenty-eight the Top 100
    table draws with."""
    out = []
    for c in ((pulse or {}).get("movers") or {}).get("top100") or []:
        sym = c.get("symbol")
        if not sym:
            continue
        k = c.get("spark7d") or []
        if len(k) > 12:
            step = (len(k) - 1) / 11.0
            k = [k[int(round(i * step))] for i in range(12)]
        out.append({"s": sym, "n": c.get("name") or sym, "u": _coin_slug(c),
                    "p": c.get("price"), "c": c.get("chg_24h_pct"),
                    "k": [round(float(x), 6) for x in k]})
    return out


COINS_MINI_JS = """<script>(function(){
  var KEY='gcmc_coins', host=document.querySelector('.cb-mini');
  if(!host) return;
  var picks=[];
  try{ picks=JSON.parse(localStorage.getItem(KEY)||'[]'); }catch(e){ return; }
  if(!picks.length) return;                    /* no pins, no request, no board */
  fetch('/data/coins-mini.json').then(function(r){ return r.ok?r.json():null; })
   .then(function(all){
    if(!all) return;
    var by={}; all.forEach(function(c){ by[c.s]=c; });
    var rows=picks.map(function(s){ return by[s]; }).filter(Boolean);
    if(!rows.length) return;
    host.innerHTML = '<div class="cb-mini-in">' + rows.map(function(c){
      var up = c.c===null||c.c===undefined ? null : c.c>=0;
      var k=c.k||[], path='';
      if(k.length>1){
        var lo=Math.min.apply(null,k), hi=Math.max.apply(null,k), rg=(hi-lo)||1;
        path = k.map(function(v,i){
          return (i?'L':'M')+(i*(64/(k.length-1))).toFixed(1)+' '+(20-((v-lo)/rg)*20).toFixed(1);
        }).join(' ');
      }
      var cls = up===null ? 'cm-flat' : (up?'cm-up':'cm-dn');
      var pct = (c.c===null||c.c===undefined) ? '' :
        '<span class="cm-c '+cls+'">'+(c.c>0?'+':'')+c.c.toFixed(1)+'%</span>';
      var px = (c.p===null||c.p===undefined) ? '' :
        '<span class="cm-p">$'+Number(c.p).toLocaleString(undefined,
          Number(c.p)>=1 ? {minimumFractionDigits:2, maximumFractionDigits:2}
                         : {maximumFractionDigits:6})+'</span>';
      return '<a class="cm-row" href="/coins/'+c.u+'"><span class="cm-s">'+c.s+'</span>'
        + px + pct
        + (path?'<svg class="cm-k '+cls+'" viewBox="0 0 64 20" width="64" height="20" '
          + 'aria-hidden="true" style="overflow:visible"><path d="'+path+'" fill="none" stroke="currentColor" '
          + 'stroke-width="1.5" filter="url(#gl)"/></svg>':'')
        + '</a>';
    }).join('') + '<a class="cm-all" href="/pulse/prices">The Top 100</a></div>';
    host.hidden = false;
  }).catch(function(){});
})();</script>"""


def coins_mini_board():
    """The empty shell. It renders hidden and stays hidden for a reader with no pins,
    so the page is the same page it has always been until someone pins something."""
    return ('<section class="cb-mini" aria-label="Your pinned coins" hidden></section>')


def render_pulse_prices(pulse, dateline):
    # SPRINT 9.1 (AUDIT.md 1.3 item 5): the page makes no fetch. Its prices are the Board's last
    # read, stamped on the page, so the description does not say "live" or "updated in your
    # browser" for numbers that are neither.
    desc = ("Price, 24-hour change, 7-day line and market cap for the top 100 "
            "cryptocurrencies by market cap, as of the last Markets read. Sortable.")
    movers = (pulse or {}).get("movers") or {}
    coins = movers.get("top100") or []
    if not coins:
        inner = f"{_dash_crumb()}\n  <h1>Top 100</h1>\n  {_no_data()}"
        return _dash_shell("prices", "Top 100", desc, inner, dateline, data=pulse, full_title=TOP100_TITLE)
    total_mcap = sum(c.get("mcap_usd") or 0 for c in coins)
    # Name what the screen removed. A filtered board that does not say it filtered is just
    # a board with a secret. See coin_screen.py for the tests behind each reason.
    out = (movers or {}).get("screened_out") or []
    if out:
        WHY = {"captive": "traded almost entirely on the venue that issues it",
               "untraded": "no reported trading",
               "supply": "cap rests on unconfirmed supply"}
        bits = ", ".join(f'{esc(o["symbol"])} ({esc(WHY.get(o["reason"], o["reason"]))})'
                         for o in out)
        screened = (f'\n  <p class="screen-note">Screened out of this board today: {bits}. '
                    f'Places filled from below.</p>')
    else:
        screened = ""
    inner = f"""{_dash_crumb()}
  <h1>Top 100</h1>
  <p class="lede">Every coin in the top 100 by market cap: price, 24-hour change and the
     seven-day line. {esc(fmt_usd(total_mcap))} of market tracked. Type to find a coin;
     click a column header to sort.</p>
  <p class="live-stamp"{_asof_of(pulse)}>{esc(_snap_asof(pulse))}</p>
  {watchlist_panel(coins)}
  <div class="coin-search" role="search">
    <label class="sr-only" for="coin-q">Search the Top 100 by name or ticker</label>
    <input id="coin-q" type="search" data-coin-search placeholder="Search name or ticker"
      autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="search">
    <button type="button" class="coin-clear" data-coin-clear hidden>Clear</button>
  </div>
  <p class="coin-count" data-coin-count aria-live="polite"></p>
  <div class="coin-empty" data-coin-empty hidden>
    <p>No coin matches</p>
    <button type="button" class="coin-clear" data-coin-clear>Clear the search</button>
  </div>
  <div class="movetable prices-table"><table>
    <thead><tr>
      <th scope="col" data-sort="rank" aria-sort="ascending"><button type="button" class="th-sort">#</button></th>
      <th scope="col">Coin</th>
      <th scope="col" data-sort="price" aria-sort="none"><button type="button" class="th-sort">Price</button></th>
      <th scope="col" data-sort="chg" aria-sort="none"><button type="button" class="th-sort">24h</button></th>
      <th scope="col">7d</th>
      <th scope="col" class="c-wide" data-sort="mcap" aria-sort="none"><button type="button" class="th-sort">Market cap</button></th>
      <th scope="col" class="c-wide" data-sort="vol" aria-sort="none"><button type="button" class="th-sort">Volume</button></th>
    </tr></thead>
    <tbody data-live="top100">{_top100_rows(coins)}</tbody>
  </table></div>

  <div class="sec-head" style="margin-top:30px"><h2>Prices 101</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab">What market cap means</span>
      <p>Price times circulating supply. It is the market's total bet on a coin, and the only
      fair way to compare a $60,000 coin to a $0.60 one. Rank is just market cap in order.</p></div>
    <div class="learn"><span class="lab">Why ranks shift</span>
      <p>A coin climbing the table means money is flowing in faster than into its neighbors.
      Watching WHO is climbing over weeks tells you more than any single day's prices.</p></div>
    <div class="learn"><span class="lab">Not a menu</span>
      <p>Being big is not being good: rank measures size, not quality, and plenty of coins
      have ridden this table down as well as up. This is a reference page, never a buy list.</p></div>
    <div class="learn"><span class="lab">What we leave out</span>
      <p>A market cap is only real if the price came from a market. We drop coins whose
      volume is almost entirely on the venue that issues them, coins with no reported
      trading at all, and coins whose cap rests on more supply than their own listing
      confirms. Freed places are filled from further down, so this is still a full
      hundred.</p></div>
  </div>{screened}
""" + TOP100_JS + watchlist_script(coins)
    return _dash_shell("prices", "Top 100", desc, inner, dateline, live=True, data=pulse, full_title=TOP100_TITLE,
                       schema_extra=watchlist_head(coins))


def render_pulse_leverage(pulse, dateline):
    desc = ("The derivatives tape for the majors: funding, open interest trend, the "
            "long/short ratio, and recent liquidations, in plain language.")
    lev = (pulse or {}).get("leverage") or {}
    assets = lev.get("assets") or []
    if not assets:
        inner = f"{_dash_crumb()}\n  <h1>Leverage</h1>\n  {_no_data()}"
        return _dash_shell("leverage", "Leverage", desc, inner, dateline, data=pulse)
    import snapshot as _snf
    rows = ""
    for a in assets:
        f8 = a.get("funding_8h_pct", 0)
        cls = "chip-down" if f8 > 0.01 else ("chip-cool" if f8 < 0 else "")
        ls = a.get("long_short_ratio")
        ls_html = (f'<span class="chip {"chip-down" if ls >= 1.5 else ""}">{ls:.2f} L/S</span>'
                   if ls is not None else '<span class="mut">&mdash;</span>')
        rows += (f'<tr><td class="sym2">{esc(a.get("symbol",""))}</td>'
                 f'<td class="pnum"><span class="chip {cls}">{_snf.fmt_funding(f8)} / 8h</span></td>'
                 f'<td class="pnum xs-x">{_snf.fmt_funding(a.get("funding_annual_pct", 0))} /yr</td>'
                 f'<td class="pnum">{esc(fmt_usd(a.get("open_interest_usd", 0)))}</td>'
                 f'<td class="pnum xs-x">{ls_html}</td>'
                 f'<td class="mut xs-x">{esc(venue_name(a.get("venue")))}</td></tr>')
    # liquidations: forced closes by side, per asset (recent window, single venue)
    liq_rows = ""
    for a in assets:
        q = a.get("liquidations") or {}
        if not q.get("count"):
            continue
        liq_rows += (f'<tr><td class="sym2">{esc(a.get("symbol",""))}</td>'
                     f'<td class="pnum xs-x">{q["count"]}</td>'
                     f'<td class="pnum" style="color:var(--down)">{_flow_cell(q.get("longs_usd"))}</td>'
                     f'<td class="pnum" style="color:var(--up)">{_flow_cell(q.get("shorts_usd"))}</td>'
                     f'<td class="mut xs-x">last {q.get("window_hours", "?")}h</td></tr>')
    liq_html = ""
    if liq_rows:
        liq_html = f"""<div class="sec-head" style="margin-top:26px"><h2>Recent liquidations</h2><span class="bar"></span></div>
  {fit_toggle("fit-liq")}<div class="movetable fit-tbl" tabindex="0" role="region" aria-label="Recent liquidations (scrollable)"><table>
    <thead><tr><th><span class="sr-only">Asset</span></th><th class="xs-x">Forced closes</th><th>Longs liquidated</th><th>Shorts liquidated</th><th class="xs-x">Window</th></tr></thead>
    <tbody>{liq_rows}</tbody></table></div>
  <p class="pc-note" style="margin-top:8px">Forced position closes on one venue's public feed,
  by which side got caught. Lopsided liquidations show which crowd was leaning wrong.</p>"""
    # trend charts for the deepest market: funding history + OI trend
    charts_html = ""
    btc = assets[0]
    if btc.get("funding_history_pct") and len(btc["funding_history_pct"]) > 2:
        fh = btc["funding_history_pct"]
        chart = both_geometries(line_chart_svg, fh, dollars=False, x_labels=["21 funding intervals ago", "now"],
                               value_label=_snf.fmt_funding(fh[-1]),
                               aria=f"{btc.get('symbol','BTC')} funding rate history")
        charts_html += (f'<div class="sec-head" style="margin-top:26px"><h2>BTC funding, last 21 intervals</h2>'
                        f'<span class="bar"></span></div><div class="chartcard">{chart}</div>'
                        f'<p class="pc-note" style="margin-top:8px">Each point is one 8-hour funding interval (%). '
                        f'Above zero, longs pay shorts; the further from zero, the more crowded the trade.</p>')
    if btc.get("oi_history_usd") and len(btc["oi_history_usd"]) > 2:
        oi = btc["oi_history_usd"]
        chart = both_geometries(line_chart_svg, oi, x_labels=["30 days ago", "now"],
                               value_label=fmt_tick(oi[-1]),
                               aria=f"{btc.get('symbol','BTC')} open interest, 30 days")
        charts_html += (f'<div class="sec-head" style="margin-top:26px"><h2>BTC open interest, 30 days</h2>'
                        f'<span class="bar"></span></div><div class="chartcard">{chart}</div>'
                        f'<p class="pc-note" style="margin-top:8px">Total money in open contracts on the venue. '
                        f'Rising OI with rising price is new money chasing; falling OI into a move is positions closing out.</p>')
    inner = f"""{_dash_crumb()}
  <h1>Leverage</h1>
  <p class="lede">The derivatives tape: what leveraged traders are paying to hold their bets
     (funding), how much money is in those bets (open interest), which way the crowd leans
     (long/short), and who just got carried out (liquidations). This is where crowding
     shows up before it shows up in price.</p>
  {fit_toggle("fit-lev")}<div class="movetable fit-tbl" tabindex="0" role="region" aria-label="Funding and open interest (scrollable)"><table>
    <thead><tr><th><span class="sr-only">Asset</span></th><th>Funding</th><th class="xs-x">Annualized</th><th>Open interest</th><th class="xs-x">Long/short</th><th class="xs-x">Venue</th></tr></thead>
    <tbody>{rows}</tbody></table></div>
  <p class="pc-note" style="margin-top:8px">Single-venue snapshots from public exchange data,
  refreshed with each site build; they move with the market but are not market-wide totals.</p>
  {charts_html}
  {liq_html}

  <div class="sec-head" style="margin-top:30px"><h2>Leverage 101</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab">Funding is the cost of conviction</span>
      <p>A perpetual swap has no expiry, so exchanges keep its price pinned to the real market
      with funding: every eight hours, one side pays the other. <b>Positive funding means longs
      are paying shorts</b>, the crowd is leaning bullish and paying for the privilege. Negative
      funding means shorts are paying, the crowd leans bearish.</p></div>
    <div class="learn"><span class="lab">Extremes are the tell</span>
      <p>Near-zero funding is a calm market. Persistently rich funding (think tenths of a
      percent every 8 hours, double-digit annualized) means a crowded, expensive trade that
      often unwinds violently when price stops cooperating. It is a crowd gauge, not a
      direction signal.</p></div>
    <div class="learn"><span class="lab">Open interest is the fuel</span>
      <p>Open interest is the total money sitting in open contracts. Rising OI with rising
      price = new money chasing the move. High OI is also fuel for liquidation cascades:
      when price moves fast against the crowd, forced closes accelerate it.</p></div>
    <div class="learn"><span class="lab">Long/short is the lean</span>
      <p>The long/short ratio counts accounts positioned each way. At 1.00 the crowd is
      balanced; well above it, longs are crowded. A heavily crowded side is the side that
      gets squeezed hardest when price goes the other way.</p></div>
    <div class="learn"><span class="lab">Liquidations are the receipts</span>
      <p>A liquidation is a leveraged position the exchange force-closed because the margin
      ran out. Lopsided liquidations tell you which crowd was wrong today, and clusters of
      them can accelerate the very move that caused them.</p></div>
    <div class="learn"><span class="lab">What it cannot tell you</span>
      <p>These are snapshots from one venue's public data, not the whole market, and funding
      flips fast. Treat this as context for how stretched the boat is, never as a trade
      signal on its own.</p></div>
  </div>
  <p class="pc-note">{esc(lev.get("note", ""))}</p>"""
    return _dash_shell("leverage", "Leverage", desc, inner, dateline, data=pulse)


def render_pulse_etf(pulse, dateline):
    desc = ("Daily US spot Bitcoin and Ethereum ETF net flows: the traditional-finance "
            "bid, in plain language. Market data, not advice.")
    etf = (pulse or {}).get("etf_flows") or {}
    if not etf.get("btc") and not etf.get("eth"):
        inner = f"{_dash_crumb()}\n  <h1>ETF flows</h1>\n  {_no_data()}"
        return _dash_shell("etf", "ETF flows", desc, inner, dateline, data=pulse)
    boards = ""
    for key, name in (("btc", "Bitcoin"), ("eth", "Ethereum")):
        b = etf.get(key)
        if not b:
            continue
        latest = b.get("latest_net_usd_m") or 0
        cls = "up" if latest >= 0 else "down"
        word = "into" if latest >= 0 else "out of"
        cum = b.get("cumulative_usd_m")
        cum_html = (f'<span class="sub">{esc(fmt_usd(cum * 1e6))} cumulative since launch</span>'
                    if cum is not None else "")
        boards += f"""<div class="sec-head" style="margin-top:26px"><h2>{esc(name)} spot ETFs</h2><span class="bar"></span></div>
  <div class="stats"><div class="stat">
    <span class="lab">Latest day ({esc(us_date(b.get("latest_date", "")))})</span>
    <span class="big {cls}">{esc(fmt_usd(latest * 1e6))}</span>
    <span class="sub">net {word} the funds</span>
  </div><div class="stat">
    <span class="lab">Since launch</span>
    <span class="big">{esc(fmt_usd(cum * 1e6)) if cum is not None else "&mdash;"}</span>
    <span class="sub">cumulative net flow</span>
  </div></div>
  <div class="chartcard" style="margin-top:14px">{flow_ledger(
      [(d.get("date", "")[:6], (d.get("net_usd_m") or 0) * 1e6, None) for d in b.get("recent", [])],
      aria=f"{name} ETF daily net flows")}</div>"""
    inner = f"""{_dash_crumb()}
  <h1>ETF flows</h1>
  <p class="lede">The traditional-finance bid: how much money moved into or out of the US
     spot ETFs each trading day. This is the regulated world's demand for crypto, measured
     in actual dollars, published by the funds themselves.</p>
  {boards}
  <div class="sec-head" style="margin-top:30px"><h2>ETF flows 101</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab">What a flow is</span>
      <p>When investors buy more ETF shares than they sell, the fund must go buy the real
      asset to back them: a <b>net creation</b>, money into crypto. Selling pressure works
      in reverse (a redemption). Flows are the cleanest window into institutional and
      retirement-account demand.</p></div>
    <div class="learn"><span class="lab">Why it moves markets</span>
      <p>ETF buying is spot buying: the fund takes real coins off the market, every trading
      day, at any price. A long streak of inflows or outflows is a supply/demand story that
      compounds, which is why desks watch the streak more than any single day.</p></div>
    <div class="learn"><span class="lab">The rhythm</span>
      <p>Flows publish once per trading day, a day behind, and pause on weekends and market
      holidays, so this board moves slower than the rest of the pulse. That is not staleness;
      that is the market it measures.</p></div>
    <div class="learn"><span class="lab">What it cannot tell you</span>
      <p>Flows say what regulated funds did, not why, and not what tomorrow brings. One fund
      family's quirks (fees, conversions) can dominate a quiet day. Context for the news,
      never a trade signal.</p></div>
  </div>
  <p class="pc-note">{esc(etf.get("note", ""))}</p>"""
    return _dash_shell("etf", "ETF flows", desc, inner, dateline, data=pulse)


def render_pulse_network(pulse, dateline):
    desc = ("Bitcoin network vitals explained: what transaction fees and mining difficulty "
            "say about demand for the chain and miner confidence.")
    network = (pulse or {}).get("network") or {}
    if not network:
        inner = f"{_dash_crumb()}\n  <h1>Bitcoin network</h1>\n  {_no_data()}"
        return _dash_shell("network", "Bitcoin network", desc, inner, dateline, live=True, data=pulse)
    diff = network.get("difficulty_change_pct", 0)
    inner = f"""{_dash_crumb()}
  <h1>Bitcoin network</h1>
  <p class="lede">The chain's own vital signs: what it costs to transact right now, and
     whether miners are adding or removing machines.</p>
  <div class="pulse-card"><div class="pc-chips" style="margin-top:2px">
    <span class="chip" data-live="fee:fastest" data-prefix="next-block fee " data-suffix=" sat/vB">next-block fee {network.get("fastest_fee", "?")} sat/vB</span>
    <span class="chip" data-live="fee:hour" data-prefix="1-hour fee " data-suffix=" sat/vB">1-hour fee {network.get("hour_fee", "?")} sat/vB</span>
    {_chip(f'difficulty est. {pct_text(diff)}', pct_class(diff))}
    {_chip(f'{network.get("retarget_blocks", "?")} blocks to retarget')}</div>
  <p class="pc-note">Fees from mempool.space, difficulty with each build.
  {esc(_snap_asof(pulse))}</p></div>

  <div class="sec-head" style="margin-top:30px"><h2>Network 101</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab">Fees are demand</span>
      <p>Every Bitcoin transaction bids for limited block space. High fees mean the chain is
      crowded with activity; fees of a few sat/vB mean it is quiet. Quiet is not automatically
      bearish, but it does mean nobody is rushing.</p></div>
    <div class="learn"><span class="lab">Difficulty is confidence</span>
      <p>Mining difficulty adjusts about every two weeks so blocks keep arriving on schedule.
      Rising difficulty means miners are plugging in more machines, a long-term bet with real
      electricity bills behind it. Falling difficulty means some are switching off.</p></div>
    <div class="learn"><span class="lab">Slow signals</span>
      <p>Network vitals move slowly and that is their value: they are hard to fake and hard to
      spin. They tell you about the health of the system, not tomorrow's price.</p></div>
  </div>
"""
    return _dash_shell("network", "Bitcoin network", desc, inner, dateline, live=True, data=pulse)




def cm_hero():
    """C-2: retired. This rendered a full-width poster strip with a 3MB loop behind it
    (pulse-loop 3.0MB on /pulse, whale-loop 3.4MB on /flows, the wizard on
    /chartmaster). The audit's ruling: data pages are tables and charts, never posters.
    The page opens with its own content now; the hero the reader gets is the Board band
    (C-21), which is one dark surface on the site rather than three."""
    return ""



CM_SECTIONS = [
    ("Regime", r"^\s*(start with the regime|the regime\b|regime\b)"),
    ("Momentum", r"^\s*momentum\b"),
    ("Positioning", r"^\s*positioning\b"),
    ("Flows", r"^\s*flows\b"),
    ("Sentiment", r"^\s*sentiment\b"),
    ("What to watch", r"^\s*what to watch\b"),
]


def _cm_sectioned(paras):
    """UX-8: the read's own paragraphs, under the subheads they already imply.

    The Chart Master writes six paragraphs that open with the words Regime, Momentum,
    Positioning, Flows, Sentiment and What to watch. The page printed them as a wall of
    seven. The subheads are READ OFF the paragraphs rather than assigned by position, so
    a read that comes back in a different order, or with a section missing, is labelled
    correctly or not at all instead of mislabelled.
    """
    out = []
    for para in paras:
        text = destyle(para)
        label = ""
        for name, rx in CM_SECTIONS:
            if re.match(rx, text, re.I):
                label = name
                break
        if label:
            out.append((label, text))
        else:
            out.append(("", text))
    return out


def _cm_at_a_glance(sectioned):
    """UX-8: five lines under the title, each the first sentence of a section.

    THE DESK'S OWN WORDS, NOT A SUMMARY. A-18's rule is that a read is authored and
    never generated, and that holds here: this extracts the sentence the Chart Master
    already wrote to open each section. Nothing is composed, nothing is shortened into
    a new claim. A section the read did not carry contributes no line.
    """
    want = ["Regime", "Momentum", "Positioning", "Flows", "Sentiment"]
    by = {lab: txt for lab, txt in sectioned if lab}
    rows = []
    for name in want:
        txt = by.get(name)
        if not txt:
            continue
        first = re.split(r"(?<=[.!?])\s+", txt.strip())[0].strip()
        if first:
            rows.append(f'<li><span class="cm-g-k">{esc(name)}</span>'
                        f'<span class="cm-g-v">{esc(first)}</span></li>')
    if not rows:
        return ""
    return (f'<div class="cm-glance"><span class="bd-label">At a glance</span>'
            f'<ul>{"".join(rows)}</ul></div>')


def render_chartmaster(read, dateline, pulse=None, now=None):
    # UX-8 (C-4): THE ORACLE CHALLENGE AND THE WIZARD'S EXAM ARE GONE. The first asked
    # the reader to call Bitcoin higher or lower by tomorrow, on a page whose own first
    # line is "describe the tape, never predict it" and under a footer that says the
    # site never advises. That is not a contradiction a reader has to reconcile; it is
    # the site breaking its own rule for entertainment. The second was the retired
    # wizard under another name. chart-master.js went with them: all 180 lines existed
    # to drive those two blocks.
    #
    # (The first cut of this note was an HTML comment and shipped to the page. A build
    # note belongs in the source.)
    desc = ("The chart read: a plain-language account of sentiment, "
            "whale flows, and price posture. Never financial advice.")
    read = read or {}
    # UX-8: the read under the subheads it already implies, with five glance lines
    # above it. The page printed seven undifferentiated paragraphs.
    _sec = _cm_sectioned(read.get("paragraphs", []))
    _glance = _cm_at_a_glance(_sec)
    paras = "".join(
        (f'<h3 class="cm-sub">{esc(lab)}</h3>' if lab else "") + f"<p>{esc(txt)}</p>"
        for lab, txt in _sec)
    paras = _glance + paras
    # K-3: THE CHARTS, above the prose. The page had zero images and zero SVGs on a
    # subject that is entirely charts: the read described a golden cross in words on a
    # page that would not draw one.
    _btc = next((x for x in ((pulse or {}).get("assets") or [])
                 if str(x.get("symbol") or "").upper() == "BTC"), None)
    _charts = ""
    if _btc:
        _charts = (cm_price_chart(_btc) + cm_rsi_chart(_btc)
                   + cm_leverage_chart((pulse or {}).get("leverage")))
    if _charts:
        _charts = ('<div class="bd-sec"><div class="bd-sec-l">'
                   f'<span class="bd-eyebrow">{esc(task_name("charts"))}</span>'
                   '<h2 class="bd-h2">What the numbers look like</h2></div></div>'
                   + f'<div class="cm-charts">{_charts}</div>')
    # K-4: A CORRECTION IS PART OF THE READ, not a note in a file. This read went out
    # saying Bitcoin funding stood at "0.96% per eight hours, annualized to 10.5%", and
    # the feed's figure is 0.0096% per eight hours: a hundred times out, contradicting
    # the annual number in its own sentence. The desk corrected the sentence in place
    # and the page says so, above the prose, where a reader meets it before the text it
    # is about.
    if read.get("correction"):
        paras = (f'<p class="pc-note cm-corr"><b>Correction.</b> '
                 f'{esc(read["correction"])}</p>') + paras
    # A read older than the current dateline quotes numbers the live boards have moved past;
    # say so rather than let it read as today's.
    # K-3: A READ MORE THAN 36 HOURS OLD SAYS SO, ABOVE ITSELF. The cadence is daily;
    # anything past a day and a half means a run did not produce one, and a reader
    # should meet that before the prose rather than infer it from a date further down.
    # THE LIVE LAYER (5 October 2026): the boards lead and the read follows, dated in its
    # own headline, "Chart Master's read, September 21". A read older than the
    # Board's snapshot carries ONE line under that headline saying the boards are newer.
    # It replaces the two notes this page carried, one of which said "the boards below"
    # about boards that sit above it.
    _rday = str(read.get("date") or "")[:10]
    _bday = ""
    _gen = _utc_dt((pulse or {}).get("generated_utc") or "")
    if _gen:
        _bday = _gen.astimezone(_ET).strftime("%Y-%m-%d")
    _md = fmt_short_date(_rday) if _rday else ""
    # SPRINT A, A5: no read older than 14 days is shown, the current one included
    _today_et = (now or _build_now()).astimezone(_ET).date()
    _cm_floor = (_today_et - _dtmod.timedelta(days=14)).isoformat()
    _today_et = _today_et.isoformat()
    if _rday and _rday < _cm_floor:
        read = {}
    read_title = f"The chart read, {_md}" if _md else "The chart read"
    _bst = _snap_stamp_et((pulse or {}).get("generated_utc") or "")
    newer_note = (f'<p class="pc-note cm-newer">The boards above are newer than this read; '
                  f'they are as of {esc(_bst)}.</p>'
                  if _rday and _bday and _rday < _bday else "")
    # The read is a clean text card: the wizard lives in the page-top panel (cm_hero)
    # and appears nowhere else on the page. The describe-not-predict disclaimer stays
    # in its usual spot below the prose, unobscured.
    head_html = (
        '<div class="ey">'
        f'<span class="dateline">{esc(fmt_date(read.get("date")))}</span></div>'
        f'<h3 class="cm-headline">{esc(destyle(read.get("headline", "")))}</h3>')
    read_html = (f"""
  <div class="sec-head" style="margin-top:8px"><h2 class="cm-read-h">{esc(read_title)}</h2><span class="bar"></span></div>
  {newer_note}
  <article class="pulse-card cm-read">
    {head_html}
    <div class="prose">{paras}</div>
    <p class="pc-note">Read from the day's <a href="/pulse.html">Markets</a> and
    <a href="/flows.html">Whale Watch</a>. Describe, never predict.</p>
  </article>""" if read.get("paragraphs") else "")
    if read.get("data_only") and read.get("levels"):
        # 12 October 2026: the last path when a read cannot be published. Levels, the 50-day
        # and 200-day lines and RSI, no prose, and it says why there is no prose.
        def _n(v):
            return "" if v is None else (f"{v:,.2f}" if abs(v) >= 1 else f"{v:,.4f}")

        def _d(v):
            return "n/a" if v is None else "$" + _n(v)
        _rows = "".join(
            f'<tr><th scope="row">{esc(str(lv.get("symbol")))}</th><td>${_n(lv.get("price"))}</td>'
            f'<td class="xs-x">{_d(sma_pair(lv)[0])}</td><td>{_d(sma_pair(lv)[1])}</td>'
            f'<td class="xs-x">{esc(str(lv.get("rsi14") if lv.get("rsi14") is not None else ""))}</td></tr>'
            for lv in read["levels"])
        read_html = (f"""
  <div class="sec-head" style="margin-top:8px"><h2 class="cm-read-h">{esc(read_title)}</h2><span class="bar"></span></div>
  <article class="pulse-card cm-read cm-datacard">
    <div class="ey"><span class="tag">the data card</span><span class="dateline">{esc(fmt_date(read.get("date")))}</span></div>
    <p class="pc-note">{"Numbers only today" if _rday and _rday == _today_et else "Numbers only"}</p>
    {fit_toggle("fit-cm")}<div class="movetable fit-tbl" tabindex="0" role="region" aria-label="Chart data card (scrollable)"><table><thead><tr><th scope="col">Asset</th><th scope="col">Price</th>
    <th scope="col" class="xs-x">50-day</th><th scope="col">200-day</th><th scope="col" class="xs-x">RSI-14</th></tr></thead>
    <tbody>{_rows}</tbody></table></div>
    <p class="pc-note">Read from the day's <a href="/pulse.html">Markets</a>. Describe, never predict.</p>
  </article>""")

    # C-14: the page becomes a dated archive of reads. Today's is the first entry; the
    # rest come from the dated files load_chartmaster keeps from this build onward. A
    # day the desk does not hold is simply not listed - the archive shows what exists.
    # SPRINT A, A5: the ledger lists the last 14 days of reads and nothing older
    past = [r for r in load_cm_archive() if str(r.get("date")) != str(read.get("date"))
            and str(r.get("date") or "")[:10] >= _cm_floor]
    archive_html = ""
    if past:
        # A data card's stored headline is the code fallback's, never a written read, and is not printed: the row says
        # what it is in the renderer's own words (Chart data card). A written read keeps its stored headline.
        rows = "".join(
            f'<article class="bd-card cm-entry" data-date="{esc(str(r.get("date") or "")[:10])}">'
            f'<div class="bd-cardtop"><span class="bd-eyebrow">'
            f'{"Chart data card" if r.get("data_only") else "The chart read"}</span>'
            f'<span class="bd-stamp">{esc(fmt_date(r.get("date")))}</span></div>'
            + ('<p class="cm-entry-h">Levels, 50-day and 200-day lines, RSI</p>' if r.get("data_only") else
               f'<p class="cm-entry-h">{esc(destyle(r.get("headline") or ""))}</p>')
            + '</article>' for r in past[:30])
        archive_html = (
            '<div class="bd-sec" style="margin-top:30px"><div class="bd-sec-l">'
            '<span class="bd-eyebrow">The ledger</span>'
            '<h2 class="bd-h2">Earlier reads</h2></div></div>'
            f'<div class="cm-archive">{rows}</div>')

    body = cm_hero() + f"""<main class="wrap"><section class="page">
  <h1 style="margin-top:6px">{esc(task_name("charts"))}</h1>
  <p class="lede">What the charts show, in plain language, with the receipts linked.
     Describe, never predict.</p>
  {_charts}
  {read_html}
  {archive_html}

  <div class="sec-head" style="margin-top:30px"><h2>Terms, in plain words</h2><span class="bar"></span></div>
  <div class="learn-grid">
    <div class="learn"><span class="lab">Golden cross / death cross</span>
      <p>The 50-day average crossing above the 200-day is a <b>golden cross</b> (trend
      turning up); crossing below is a <b>death cross</b>. See them drawn live on
      <a href="/pulse/posture.html">Price posture</a>.</p></div>
    <div class="learn"><span class="lab">Stablecoin supply</span>
      <p>Stablecoins are dollars staged inside crypto, ready to buy. The
      <a href="/pulse/stablecoins.html">supply</a> is the market's fuel gauge.</p></div>
    <div class="learn"><span class="lab">Whale flows</span>
      <p>Coins moving onto exchanges can precede selling; coins withdrawn to cold storage
      read as accumulation. <a href="/flows.html">Follow the money.</a></p></div>
    <div class="learn"><span class="lab">Fear &amp; Greed</span>
      <p>A 0-100 crowd-mood gauge. Extremes mark crowded emotions, not value.
      <a href="/pulse/sentiment.html">Today's reading.</a></p></div>
    <div class="learn" id="rsi101"><span class="lab">RSI</span>
      <p>Momentum on a 0-100 scale: above 70 runs hot, below 30 runs cold, and strong trends
      can stay hot for weeks. <a href="/pulse/posture.html">Current readings.</a></p></div>
    <div class="learn"><span class="lab">Exit liquidity</span>
      <p>What you become when you chase a pump with no story behind it. The
      <a href="/pulse/movers.html">movers board</a> exists so you check before you chase.</p></div>
  </div>
  <p class="pc-note">Nothing on this page is a recommendation of any kind.</p>
</section></main>
"""
    return shell(f"{name_title('charts')} - {NAME}", desc, "Charts", body, dateline,
                 path="/chartmaster.html")




def render_404(dateline):
    body = """<main class="wrap narrow"><section class="page" style="text-align:center;padding-top:60px">
  <span class="kicker">404</span>
  <h1>That page moved on.</h1>
  <p class="lede" style="margin-left:auto;margin-right:auto">The story you were looking for is not
     here. Try the <a href="/index.html">front page</a> or the <a href="/archive.html">archive</a>.</p>
</section></main>"""
    return shell(f"Not found - {NAME}", "Page not found.", None, body, dateline,
                 path="/404.html", noindex=True)


def render_thanks(dateline):
    body = """<main class="wrap narrow"><section class="page" style="text-align:center;padding-top:60px">
  <span class="kicker">Subscribed</span>
  <h1>You are on the list.</h1>
  <p class="lede" style="margin-left:auto;margin-right:auto">Thanks for subscribing to the brief.
     We will not sell your email, and you can unsubscribe anytime. Back to the
     <a href="/index.html">front page</a>.</p>
</section></main>"""
    return shell(f"Subscribed - {NAME}", "Thanks for subscribing.", None, body, dateline,
                 path="/thanks.html", noindex=True)


# ---- ingest approved payloads -----------------------------------------------

DEDUPE_WINDOW_H = 24  # the owner's spec: entity + event-date overlap inside 24 hours


def same_event_on_disk(item, window_h=DEDUPE_WINDOW_H, content=None):
    """(path, story, mode) of an already-published story covering this same event, or
    (None, None, None). mode is "merge" (fold the newcomer into the published URL) or
    "chain" (publish it, but as a declared update_of lineage).

    THE LAST GATE, and it exists because the one before it can be raced. autopilot's guard
    reads the corpus committed on disk, which is correct until two runs overlap: the 18:41
    run had not pushed when the 18:47 run checked out, so the second run's disk did not
    contain the first run's story and the guard had nothing to match against. Two Tether
    earnings stories published thirteen minutes apart carrying the SAME cluster id, which is
    only possible across runs, because within one run the id is a dict key.

    Ingest is the right place for the backstop. It is the moment content actually enters the
    site, it runs after publish.py in the same job, and by then the day's other stories are
    on disk whatever route they arrived by. A guard here also catches content that reaches
    site/content without passing autopilot at all.

    Matching is dedupe.same_event (entity and signature overlap), bounded to a window,
    because two unrelated stories about one company weeks apart are not one event."""
    from datetime import timedelta
    import dedupe
    when = _parse_utc(item)
    if not when:
        return None, None, None
    for path in sorted(glob.glob(os.path.join(content or CONTENT, "*.json"))):
        if os.path.basename(path).startswith("_"):
            continue
        try:
            other = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        if other.get("example"):
            continue
        # An edition summarises the day; it is not a duplicate of the stories in it.
        if _is_wrap(other) or _is_wrap(item):
            continue
        if other.get("slug") == item.get("slug"):
            # Skip-self applies ONLY to the item's own dated file, seen again on re-ingest.
            # Content files are named {date}-{slug}.json but articles render to
            # /articles/{slug}.html, so the SAME slug in a DIFFERENT dated file is two
            # stories colliding at one URL: the strongest duplicate signal there is, not a
            # reason to look away. The old blanket slug skip let a retelling that minted
            # the identical title bypass this whole gate (three live collisions on the
            # news desk, family audit 2026-08-31).
            if os.path.basename(path) == f"{item.get('date')}-{item.get('slug')}.json":
                continue
            return path, other, "merge"
        other_when = _parse_utc(other)
        if not other_when or abs((when - other_when).total_seconds()) > window_h * 3600:
            continue
        if not dedupe.same_event(other.get("title", ""), other.get("key_fact", ""),
                                 item.get("title", ""), item.get("key_fact", "")):
            continue
        # same_event is the CANDIDATE filter, never the verdict, and merging on it alone is
        # destructive in a way the publish gate's version is not: holding a story loses a
        # duplicate, merging the wrong pair loses a real one. Tested against live content it
        # matched a Kalshi gambling lawsuit to a Tether earnings report.
        #
        # So the same second test the gate applies: how much did the newcomer actually add,
        # measured against everything the published story already covered. Below the gate's
        # own NOVELTY_MIN means it said nothing new, which is the definition of a duplicate
        # this desk already enforces at publish time.
        # BETTER SOURCING OUTRANKS NOVELTY (owner-approved, 2026-08-13 audit). The novelty
        # test asks "did this add anything?", and a corroborated retelling usually adds
        # plenty: new outlets, sharper numbers, a corrected framing. That is exactly why it
        # sailed past this gate and published alongside the weaker original. The desk ran a
        # single-source piece saying Solana came "within minutes of full freeze" and, three
        # hours later, a three-source piece putting it 4.5 points from a halt. Two live
        # articles, one of them overstated, and nothing reconciling them.
        #
        # So a same-event story with STRICTLY more sources is a merge candidate whatever its
        # novelty score, and merge_into_existing replaces the prose for that case alone.
        # SAME EVENT IS NOT ENOUGH TO TOUCH A PUBLISHED STORY (owner report 2026-08-28).
        # The comment above says same_event is a candidate filter and then both branches
        # below treat it as the verdict anyway. It cost exactly what was predicted: a
        # BankChain alliance story and a Roman Storm retrial story matched (they share
        # little beyond the year 2027), the retrial had more sources, and it overwrote the
        # BankChain article in place. The published page then carried a Roman Storm body
        # under a BankChain URL with both stories' citations beneath a SOURCES VERIFIED
        # badge. So the candidate must now also be the same STORYLINE, by the same test
        # the Update callout uses: real content overlap on a shared subject. The two
        # stories above fail it outright.
        #
        # This is _same_storyline ALONE. entities_of was tried alongside it and dropped:
        # it scores a token by how often the CORPUS lowercases it, and a two-document
        # comparison has no corpus, so it reported "no shared subject" for a genuine
        # Solana-halt upgrade exactly as readily as for the false pair. The storyline
        # test separates both correctly by itself.
        if not _same_storyline(item, other, 0.22):
            continue
        # THREE TIERS AND AN ESCAPE, the full decision the 2026-08-30 fix gave the sports
        # and news desks while this desk kept its two-tier August gate (family audit
        # 2026-08-31). fwd = what the newcomer adds over the published story; rev = what
        # the published story says that the newcomer does NOT cover.
        #   fwd < NOVELTY_MIN: the newcomer adds nothing -> merge; the published prose
        #     stands and its sources join.
        #   rev < NOVELTY_MIN: the published story is fully covered by the newcomer, a
        #     superset retelling -> merge. This is the tier the August guard lacked, and
        #     the one the Deribit pair walked through: fwd 2, rev 0, equal sources, and
        #     it minted a second URL for one custody story.
        #   more sources: a corroborated reframing merges even when rev > 0, because the
        #     overstated claims it corrects are exactly the ones it does not repeat.
        #     (the Solana-halt correction class, owner-approved 2026-08-13)
        #   both add things the other lacks -> two genuine developments of one storyline
        #     -> NOT merged; the caller chains update_of instead, so the pair renders as
        #     a lineage rather than as two orphan pages.
        _sig_item = dedupe._claim_signature(item) - dedupe._OUTLETS
        _sig_other = dedupe._claim_signature(other) - dedupe._OUTLETS
        fwd = len(_sig_item - dedupe._covered_signature(other))
        rev = len(_sig_other - dedupe._covered_signature(item))
        # NO SIGNATURE, NO VERDICT (dedupe's own 2026-08-21 rule): an empty claim
        # signature makes its novelty count zero VACUOUSLY, so a story whose distinctive
        # tokens are all stopworded away would read as "adds nothing" and merge into the
        # wrong pair. A tier only speaks when its signature actually exists.
        # A RETELLING KEEPS THE HEADLINE'S SUBJECT; A REACTION SHIFTS IT (2026-08-30).
        # A reaction story can fully cover the event it reacts to, so the coverage tiers
        # alone would read it as a superset retelling and replace the original. Every
        # verified August leak was a near-same-headline pair (overlap 0.45 to 1.0), so
        # merge additionally requires the headlines to agree; a pair that shares the
        # event but not the headline is a lineage and chains instead.
        _hov = dedupe._headline_overlap(item.get("title") or "", other.get("title") or "")
        _mode = "merge" if _hov >= 0.45 else "chain"
        if _sig_item and fwd < dedupe.NOVELTY_MIN:
            return path, other, _mode
        if _sig_other and rev < dedupe.NOVELTY_MIN:
            return path, other, _mode
        if len(item.get("sources") or []) > len(other.get("sources") or []):
            return path, other, _mode
        return path, other, "chain"
    return None, None, None


def merge_into_existing(path, prior, incoming):
    """Fold a duplicate into the story already published, and keep the published URL.

    UPDATES rather than replaces, deliberately. The existing story owns a URL that may
    already be indexed and linked, so its slug, title and body stand. What the second copy
    genuinely adds is sourcing, so its sources are unioned in, and the fact that an update
    landed is stamped so the page can say when it was last touched.

    The prose is NOT rewritten from the incoming copy. A later retelling of the same event is
    usually not better reporting, it is the same reporting again, and silently swapping the
    body of a published story is a bigger risk than the duplicate it would fix. Anything the
    second copy really adds is a job for a human, and merged_from records what to look at."""
    # THE ONE CASE THE PROSE IS REPLACED (owner-approved, 2026-08-13). The rule above
    # holds for equal or weaker retellings and is right: the same reporting again is not
    # better reporting. But when the newcomer carries strictly more sources it IS better
    # reporting, and leaving the thinner telling standing is how an overstatement outlived
    # its own correction for a day. The URL, slug and original publication time survive;
    # the words and the sourcing become the better ones, and the page says so.
    upgraded = len(incoming.get("sources") or []) > len(prior.get("sources") or [])
    if upgraded:
        old_title = prior.get("title", "")
        for f in ("title", "dek", "key_fact", "body", "bottom_line", "boundary",
                  "also_reported_by", "developing"):
            if f in incoming:
                prior[f] = incoming[f]
        prior["consolidated"] = (
            "This story was updated in place with a better-sourced account of the same "
            "event, carrying "
            f"{len(incoming.get('sources') or [])} sources against the original "
            f"{len(prior.get('sources') or [])}. The earlier version was headlined "
            f"\u201c{old_title}\u201d. The URL and publication time are unchanged.")
    if upgraded:
        # CITATIONS BELONG TO THE PROSE THEY SUPPORT (owner report 2026-08-28). Unioning
        # was right while the body always stood: two tellings of one event, both sets of
        # sources genuinely underwrite it. It is wrong on this branch, the one that swaps
        # the words, because the previous story's citations were verified against text
        # that no longer exists on the page. The desk shipped a Roman Storm retrial
        # article citing BankChain coverage under a SOURCES VERIFIED badge. On an upgrade
        # the incoming sources REPLACE; the displaced ones stay in merged_from as the
        # record of what was there.
        prior["superseded_sources"] = prior.get("sources") or []
        prior["sources"] = incoming.get("sources") or []
    else:
        seen = {(s.get("url") or "").strip() for s in (prior.get("sources") or [])}
        for s in (incoming.get("sources") or []):
            u = (s.get("url") or "").strip()
            if u and u not in seen:
                prior.setdefault("sources", []).append(s)
                seen.add(u)
    prior["updated_utc"] = incoming.get("published_utc") or prior.get("published_utc")
    prior.setdefault("merged_from", []).append({
        "id": incoming.get("id"), "title": incoming.get("title"),
        "published_utc": incoming.get("published_utc")})
    json.dump(prior, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)



def _board_snapshot_for(published_utc):
    """A compact, honest snapshot of the desk's boards, or None if it would lie."""
    try:
        pulse = json.load(open(os.path.join(HERE, "site", "data", "pulse.json"),
                               encoding="utf-8"))
        flows = json.load(open(os.path.join(HERE, "site", "data", "flows.json"),
                               encoding="utf-8"))
        if pulse.get("example") or flows.get("example"):
            return None
        # The data contract: a story's panel quotes the snapshot's figures, not raw files.
        import snapshot as _snapshot
        pulse, flows = _snapshot.views(_snapshot.build(pulse, flows), pulse, flows)
        as_of = pulse.get("generated_utc") or ""
        # staleness guard: boards older than 6 hours are the previous session's market
        if published_utc and as_of:
            from datetime import datetime, timezone
            fmt = "%Y-%m-%dT%H:%M:%SZ"
            try:
                age = (datetime.strptime(published_utc[:19] + "Z", fmt)
                       - datetime.strptime(as_of[:19] + "Z", fmt)).total_seconds()
                if age > 6 * 3600 or age < -3600:
                    return None
            except ValueError:
                return None
        want = {"BTC", "ETH"}
        assets = [{"symbol": a["symbol"], "price": a.get("price"),
                   "chg_24h_pct": a.get("chg_24h_pct")}
                  for a in (pulse.get("assets") or [])
                  if isinstance(a, dict) and a.get("symbol") in want]
        fng = pulse.get("fng") or {}
        lev = {}
        for a in ((pulse.get("leverage") or {}).get("assets") or []):
            if isinstance(a, dict) and a.get("symbol") == "BTC":
                lev = {"funding_annual_pct": a.get("funding_annual_pct"),
                       "open_interest_usd": a.get("open_interest_usd")}
                break
        vol = flows.get("volatile") or {}
        snap = {"as_of": as_of, "assets": assets,
                "fng": {"value": fng.get("value"), "label": fng.get("label")},
                "leverage": lev,
                "flows": {"window_hours": flows.get("window_hours"),
                          "net_usd": vol.get("net_usd"),
                          "direction": vol.get("direction")}}
        return snap if assets else None
    except Exception:
        return None


def render_board_panel(item):
    """The market, as this desk measured it, when this story published.

    Renders only from the snapshot stamped at ingest, never from live data: showing
    today's prices on last month's story would be a lie in the desk's own voice. Only
    market-facing beats get the panel; a court ruling does not need a BTC price."""
    snap = item.get("board_snapshot")
    if not snap or not snap.get("assets"):
        return ""
    # MARKET-FACING = NAMES AN ASSET AND A MOVEMENT, the same test the verifier's
    # board-check uses to decide a story makes a market claim. The beat classifier is
    # the wrong gate here: it routes "Bitcoin slides as leverage unwinds" to Protocol
    # because the word Bitcoin outweighs the price verbs (measured 2026-08-25).
    try:
        import verifier as _v
        txt = f"{item.get('title') or ''} {item.get('key_fact') or ''}"
        if not (_v._BOARD_ASSET.search(txt) and _v._BOARD_MOVE.search(txt)):
            return ""
    except Exception:
        return ""
    rows = ""
    for a in snap["assets"]:
        try:
            chg = float(a.get("chg_24h_pct") or 0)
            cls = "up" if chg >= 0 else "down"
            rows += (f'<div class="bp-row"><span class="bp-k">{esc(a["symbol"])}</span>'
                     f'<span class="bp-v">${a["price"]:,.0f}</span>'
                     f'<span class="bp-d {cls}">{chg:+.1f}% 24h</span></div>')
        except (TypeError, ValueError, KeyError):
            continue
    fng = snap.get("fng") or {}
    if fng.get("value") is not None:
        rows += (f'<div class="bp-row"><span class="bp-k">Fear &amp; Greed</span>'
                 f'<span class="bp-v">{esc(str(fng["value"]))}</span>'
                 f'<span class="bp-d">{esc(str(fng.get("label") or ""))}</span></div>')
    fl = snap.get("flows") or {}
    if fl.get("net_usd") is not None:
        try:
            rows += (f'<div class="bp-row"><span class="bp-k">Whale flow '
                     f'{int(fl.get("window_hours") or 24)}h</span>'
                     f'<span class="bp-v">${abs(float(fl["net_usd"]))/1e6:,.0f}M</span>'
                     f'<span class="bp-d">{esc(str(fl.get("direction") or ""))}</span></div>')
        except (TypeError, ValueError):
            pass
    lev = snap.get("leverage") or {}
    if lev.get("funding_annual_pct") is not None:
        rows += (f'<div class="bp-row"><span class="bp-k">BTC funding</span>'
                 f'<span class="bp-v">{__import__("snapshot").fmt_funding(float(lev["funding_annual_pct"]))} /yr</span>'
                 f'<span class="bp-d">perp lean</span></div>')
    if not rows:
        return ""
    when = esc(_et_clock(_utc_dt((snap.get("as_of") or "")[:17] + "Z")) or "")
    return (f'<aside class="board-panel"><h2>The market when this story published</h2>'
            f'<p class="mut">Measured by this desk\'s own boards at {when}, the run '
            f'this story shipped in. Not live numbers: the '
            f'<a href="/">front page</a> has those.</p>'
            f'<div class="bp-grid">{rows}</div></aside>')

def ingest():
    """Promote approved payloads (out/published/*.json from publish.py) into committed content."""
    if not os.path.isdir(PUBLISHED):
        print("ingest: no out/published/ (nothing approved yet); building from committed content only.")
        return 0
    # date/time from the run, not a wall clock, so builds stay reproducible
    date, published_utc = "undated", ""
    try:
        published_utc = json.load(open(os.path.join(HERE, "out", "items.json"),
                                       encoding="utf-8"))["_meta"]["generated"]
        date = published_utc[:10]
    except Exception:
        pass
    os.makedirs(CONTENT, exist_ok=True)
    # editor rank (1 = lead) so the day's page keeps the desk's editorial order
    rank_map = {}
    try:
        ranked = json.load(open(os.path.join(HERE, "out", "editor.json"), encoding="utf-8"))["ranked"]
        rank_map = {r["id"]: i + 1 for i, r in enumerate(ranked)}
    except Exception:
        pass
    # autopilot flags developments of an earlier story (out/updates.json: id -> origin slug);
    # carry that onto the published item so the article renders the "Update" callout.
    updates_map = {}
    try:
        updates_map = json.load(open(os.path.join(HERE, "out", "updates.json"), encoding="utf-8"))
    except Exception:
        pass
    n, merged = 0, 0
    for fn in sorted(os.listdir(PUBLISHED)):
        if not fn.endswith(".json"):
            continue
        rec = json.load(open(os.path.join(PUBLISHED, fn), encoding="utf-8"))
        payload = rec.get("payload", {})
        art = payload.get("article", {})
        title = art.get("title") or "Untitled"
        slug = slugify(title)
        body = art.get("body", "")
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()] or [body]
        # A story resting on a primary source shows that source first (4 October 2026).
        srcs = standing.primary_first([{"title": u, "url": u} for u in art.get("sources", [])])
        title = destyle(title)
        # the writer model sometimes slips a process note about the review status into the
        # copy ("Note: flagged for human review."); the article is the finished story only,
        # so any such sentence is stripped from every published field at the door
        # THE READER GETS THE NEWS, NEVER THE NEWSROOM'S NOTES (quality audit
        # 2026-08-30: on the crypto desk roughly half the sampled stories narrated
        # their own research gaps in the body, "Decrypt does not specify...",
        # "remains unreported in available coverage", and the sports desk shipped a
        # literal empty clause, "Awful Announcing reports that ." left behind by a
        # sentence repair). Both classes are process residue, mechanical to detect,
        # and cutting a whole sentence cannot invent anything.
        note = re.compile(r"(?:Note:\s*)?[^.!?]*(?:flagged for|pending)\s+human\s+review[^.!?]*[.!?]?\s*"
                          r"|[^.!?]*human review before publication[^.!?]*[.!?]?\s*"
                          r"|[^.!?]*(?:do(?:es)? not (?:specify|state|say|disclose|name)"
                          r"|not (?:specified|disclosed|named|stated) in"
                          r"|remains? unreported|unavailable in (?:the )?available"
                          r"|available (?:coverage|reporting) does not"
                          r"|could not be independently)[^.!?]*[.!?]?\s*", re.I)
        dangling = re.compile(r"[^.!?]*\b(?:reports?|said|says|stated|writes?|notes?)"
                              r"\s+that\s*[.!?](?=\s|$)", re.I)
        def scrub(text):
            return dangling.sub("", note.sub("", destyle(text))).strip()
        paras = [scrub(p) for p in paras]
        paras = [p for p in paras if p]
        item = {
            "id": rec.get("id"), "slug": slug, "kind": "brief",
            "title": title, "dek": scrub((payload.get("script", {}) or {}).get("summary", "")),
            "date": date, "published_utc": published_utc,
            "category": "news", "verdict": rec.get("verdict"),
            "rank": rank_map.get(rec.get("id")),
            "author": NAME,
            "key_fact": scrub((payload.get("script", {}) or {}).get("key_fact", "")),
            "bottom_line": scrub(art.get("bottom_line", "")),
            "human_take": destyle(art.get("human_take", "")), "body": paras, "sources": srcs,
        }
        if updates_map.get(rec.get("id")):
            item["update_of"] = updates_map[rec.get("id")]
        # THE DESK'S OWN MEASUREMENTS, AT THE MOMENT OF PUBLISH (owner directive
        # 2026-08-25: every article should carry something no source article has). The
        # boards are refreshed earlier in the same workflow run, so at ingest they are
        # the desk's measurement of the market this story shipped into. Stamped once,
        # never updated: an old story showing TODAY'S prices would be dishonest, which
        # is also why the guard refuses a stamp when the board data is stale or the
        # fixture. Old items simply lack the field and render no panel.
        snap = _board_snapshot_for(published_utc)
        if snap:
            item["board_snapshot"] = snap
        # The boundary block passes through UNSCRUBBED and UNDESTYLED, alone among the
        # fields here. Every other value is the desk's own prose and gets house style; these
        # four are the vendor's words, checked character-for-character against the advisory
        # upstream (boundary.check_against_sources) and labeled on the page as quoted. Running
        # destyle over a quotation would edit a version range the desk promised not to touch,
        # for a house-style rule that has never applied to quoted material anyway.
        if boundary.is_complete(art.get("boundary")):
            item["boundary"] = {f: str(art["boundary"][f]) for f in boundary.FIELDS}
        # SINGLE SOURCE IS A DISCLOSURE, NOT A DETAIL. The homepage sells verification
        # "against outlets deliberately spread across the political spectrum", and a story
        # resting on one outlet cannot deliver that whatever its verdict says. 76% of
        # published stories carried one source while their clusters averaged 17 corroborating
        # outlets, so most of this is now fixed upstream (editor.attach_corroboration). What
        # genuinely has one outlet gets labelled rather than quietly presented as verified.
        item["also_reported_by"] = [str(x) for x in (art.get("also_reported_by") or []) if x]
        # Corroborated by other outlets is not "developing", whatever the citation count:
        # the badge exists to disclose a story resting on one outlet's word, and this one is
        # resting on several. Sources stay honest (what the desk actually drew on) and the
        # corroboration renders as its own labelled line.
        item["developing"] = len(srcs) < 2 and not item["also_reported_by"]
        # A breaking run's story says so, so its badge can never be read as the Edition's.
        if os.environ.get("BREAKING") == "1":
            item["breaking"] = True
        prior_path, prior, mode = same_event_on_disk(item)
        if prior_path and mode == "merge":
            merge_into_existing(prior_path, prior, item)
            print(f"  MERGED {rec.get('id')} into {os.path.basename(prior_path)} "
                  f"(same event within {DEDUPE_WINDOW_H}h; no second story created)")
            merged += 1
            continue
        if prior_path and mode == "chain" and not item.get("update_of"):
            # two genuine developments of one storyline: publish, but as a LINEAGE. The
            # editor is supposed to declare this and usually does not, so ingest declares
            # it deterministically from what is actually on disk.
            item["update_of"] = prior.get("slug")
            print(f"  CHAINED {rec.get('id')} as update of {prior.get('slug')[:56]} "
                  f"(same storyline, distinct development)")
        out = os.path.join(CONTENT, f"{date}-{slug}.json")
        json.dump(item, open(out, "w", encoding="utf-8"), indent=2)
        print(f"  ingested {rec.get('id')} -> {os.path.relpath(out)}")
        n += 1
    print(f"ingest: promoted {n} approved item(s) into site content"
          + (f", merged {merged} duplicate(s) into an existing story." if merged else "."))
    return n


# ---- build -------------------------------------------------------------------

def squeeze_js(src):
    """Strip block comments and indentation from a script, and the spaces around operators,
    nothing else. coinchart.js is written to be read, with its reasons in comments; the page
    weight rule counts bytes, and the comments are a third of them. No token changes: newlines
    stay except where none can matter (after "{", ",", "(" and ";", and before "}"); spaces go
    only around the punctuation that never needs one, and around "+", "-", "*" and "/" unless a
    neighbouring "+" or "-" would fuse into "++" or "--"; strings and regex literals are left
    exactly as written. The file has no comment markers inside strings or regexes
    (scripts/coin_pages_test.py parses the result)."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    out = ""
    for l in (x.strip() for x in src.split("\n")):
        if not l:
            continue
        glue = out == "" or out.endswith(("{", ",", "(", ";")) or l.startswith("}")
        out += l if glue else "\n" + l
    # split into code and literals (strings, regexes), squeeze only the code
    parts, i, n, last = [], 0, len(out), ""
    code = ""
    while i < n:
        c = out[i]
        lit_end = None
        if c in "'\"":
            j = i + 1
            while j < n and out[j] != c:
                j += 2 if out[j] == "\\" else 1
            lit_end = j + 1
        elif c == "/" and last in ("", "(", ",", "=", ":", "[", "!", "&", "|", "?", "{", "}", ";"):
            j = i + 1
            while j < n and out[j] != "/":
                j += 2 if out[j] == "\\" else 1
            j += 1
            while j < n and out[j].isalpha():
                j += 1
            lit_end = j
        if lit_end is not None:
            parts.append((code, out[i:lit_end]))
            code, i, last = "", lit_end, "x"
            continue
        code += c
        if not c.isspace():
            last = c
        i += 1
    parts.append((code, ""))
    sq = []
    for code, lit in parts:
        code = re.sub(r"[ \t]*([{}()\[\],;:=?&|<>*])[ \t]*", r"\1", code)
        code = re.sub(r"(?<![+\-])[ \t]*([+\-/])[ \t]*(?![+\-])", r"\1", code)
        sq.append(code + lit)
    return "".join(sq)


def _squeeze_asset(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            body = squeeze_js(f.read())
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)


def strip_css_comments(src):
    """Sprint 6.5. Remove /* ... */ comments from a stylesheet at publish, nothing else: the
    source keeps every comment (they carry the reasons), the published copy is the bytes a
    reader needs. A comment marker inside a string or a url() is not a comment and stays.
    Lines left empty by a removed comment go with it; no rule, selector or value changes."""
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c in "\"'":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            out.append(src[i:j + 1])
            i = j + 1
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif src.startswith("url(", i):
            j = src.find(")", i)
            j = n - 1 if j < 0 else j
            out.append(src[i:j + 1])
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "\n".join(l.rstrip() for l in "".join(out).split("\n") if l.strip()) + "\n"


def _strip_css_asset(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            body = strip_css_comments(f.read())
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)


def _copytree(src, dst):
    os.makedirs(dst, exist_ok=True)
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(target, exist_ok=True)
        for f in files:
            data = open(os.path.join(root, f), "rb").read()
            open(os.path.join(target, f), "wb").write(data)


def _render_og_card(item):
    """Render this article's OG card into PUBLISH/og/<slug>.png at build time. FAIL-OPEN:
    any problem (Pillow missing, font issue, bad headline) is swallowed so the card simply
    does not exist and the article falls back to the site-wide og-image. A card is a
    nice-to-have; it must never break the site build."""
    try:
        import sys as _sys
        _sys.path.insert(0, os.path.join(HERE, "scripts"))
        import og_render
        cat = (item.get("category") or "").strip().lower()
        kicker = ("Crypto News" if cat in ("", "news")
                  else "Daily Edition" if cat == "daily edition" else item["category"].title())
        og_render.render_card(item.get("title", ""), kicker,
                              os.path.join(PUBLISH, "og", f"{item['slug']}.png"))
        return True
    except Exception as e:
        print(f"::warning::og card skipped for {item.get('slug','?')}: {e}")
        return False


def _write_today(w, items, pulse, dateline):
    """The daily answer's pages (today.py): [(sitemap path, lastmod)]. It fails open: a page
    that cannot be built is a warning and no page, never a failed build, and the pages already
    stored stand."""
    try:
        import home as _home
        import today as _today
        import twins_gate as _tg
        gate = _tg.Gate(SNAP)
        built = _today.build_pages(SNAP, pulse, _home.load_json(WIRE_JSON),
                                   current_bottom_line(items), _home.load_json(MORNING_JSON),
                                   _build_now(), gate, dateline=dateline,
                                   lead=_data_lead(SNAP, board_deltas(pulse)))
        gate.save()
        for rel, html, _path, _mod in built:
            w(rel, html)
        print(f"today: {len(built)} page(s) built ({gate.report()})")
        return [(path, mod) for _rel, _h, path, mod in built]
    except Exception as e:
        print(f"::warning::today: the daily answer was not built ({type(e).__name__}: {e})")
        return []


def _write_verdicts(w, dateline):
    """The graded verdicts' pages (verdict.py): [{path, lastmod, published_utc, title}]. Fails open:
    a page that cannot be built is a warning and no page, never a failed build."""
    try:
        import verdict as _vd
        import share_cards
        # PROGRAM 9, SPRINT 9.6: each graded verdict's page names its own square image in its Open Graph and Twitter
        # tags, drawn here into og/why/<slug>.png; a card that cannot be drawn leaves its page on the site card.
        _share = share_cards.Ctx(directory=os.path.join(PUBLISH, "og", "why"), today=share_cards.et_today(_build_now()))
        built = _vd.build_pages(dateline=dateline, share=_share)
        # PROGRAM 9, SPRINT 9.4: the Big movers' graded verdicts, /why/<date>-<coin id>, the same kind of page
        # in the same sitemaps. A movers page that cannot be built costs only itself.
        try:
            import movers as _mv
            taken = {b["path"] for b in built}
            built += [b for b in _mv.build_pages(dateline=dateline, share=_share) if b["path"] not in taken]
        except Exception as e:
            print(f"::warning::movers: the movers' verdict pages were not built ({type(e).__name__}: {e})")
        for b in built:
            w(b["rel"], b["html"])
        print(f"verdict: {len(built)} page(s) built")
        # and a square card per day (a day with no graded verdict gets the card that says so), for the queue
        try:
            if not share_cards.pillow_ok():
                _days = []
                print("share cards: Pillow is not installed; no day card is drawn")
            else:
                _days = [d for d in share_cards.day_specs(today=_share.today) if share_cards.draw(d, _share.directory)]
            print(f"share cards: {len([s for s in _share.specs if s.get('rendered')])} verdict card(s) and {len(_days)} day card(s) drawn")
        except Exception as e:
            print(f"::warning::share cards: the day cards were not drawn ({type(e).__name__}: {e})")
        return built
    except Exception as e:
        print(f"::warning::verdict: the verdict pages were not built ({type(e).__name__}: {e})")
        return []


def _write_verdict_record(w, dateline, built=None, vdir=None, mdir=None, wdir=None, store=None):
    """PROGRAM 9, SPRINT 9.8: the verdict record (verdict_record.py) at /why/record/. ALWAYS WRITTEN (docs/JACK.md J-13: a page
    left out of the build on empty took the desk dark for four days): with no stored verdict it says so, and when the record
    cannot be drawn it is written as the page that says the record could not be read. Reads only; writes no data file.
    Returns the record's view, or None when it could not be drawn."""
    import verdict_record as _vr
    v = None
    try:
        v = _vr.view(_build_now(), vdir=vdir, mdir=mdir, wdir=wdir, store=store, built=built)
        html = _vr.render(v, dateline)
        print(f"verdict record: {v['graded']} graded verdict(s), {v['counts']['likely']} Likely "
              f"({v['counts']['likely_confirmed_later']} confirmed later, {v['counts']['likely_reversed']} reversed, "
              f"{v['counts']['likely_awaiting']} awaiting)")
    except Exception as e:                                   # noqa: BLE001
        print(f"::warning::verdict record: the record was not drawn ({type(e).__name__}: {e}); the page says so")
        v = None
        try:
            html = _vr.render_unreadable(dateline)
        except Exception as e2:                              # noqa: BLE001
            print(f"::warning::verdict record: the fallback page failed too ({type(e2).__name__}: {e2})")
            html = shell(f"The verdict record - {NAME}", "How GoCheckMyCrypto's graded verdicts held up.", "Today",
                         '<main class="wrap narrow"><section class="page"><h1>The verdict record</h1><p class="lede">The '
                         'record could not be read on this build.</p></section></main>', dateline, path=_vr.URL)
    w(_vr.REL, html)
    return v


def _write_api_feeds(w, items, pulse, flows, board_tiles, coin_tiles):
    """PROGRAM 9, SPRINT 9.7: write /api/v1/ (api_feeds.py). Fails open: a feed that cannot be built is a warning and no file,
    and the pages never wait on one. The dated verdict backfill reports what it made of every stored day."""
    try:
        import api_feeds as _af
        import home as _home
        ed = current_bottom_line(items)
        feeds = _af.build_all({"now": _build_now(), "snap": SNAP, "pulse": pulse, "flows": flows, "items": items,
                               "wire": _home.load_json(WIRE_JSON), "ed": ed, "morning": _home.load_json(MORNING_JSON), "movers_rec": _movers_rec(),
                               "board_tiles": board_tiles, "coin_tiles": coin_tiles})
        for rel, obj in feeds.items():
            try:
                text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
            except ValueError as e:                          # a NaN is not JSON; that feed is withheld, the others stand
                print(f"::warning::api feeds: {rel} was not written ({e})")
                continue
            w(os.path.join("api", "v1", rel), text)
        bf = _af.backfill_all()
        refused = [f"{d['day']} ({d['why']})" for d in bf["days"] if not d["ok"]]
        print(f"api feeds: {len(feeds)} file(s) under /api/v1/; backfill: {len(bf['days'])} stored day(s), "
              f"{len(bf['pages'])} dated verdict page(s)" + (f", none for: {', '.join(refused[:6])}" if refused else ""))
    except Exception as e:                                   # noqa: BLE001
        print(f"::warning::api feeds: the feeds were not written ({type(e).__name__}: {e})")


def build():
    items = load_content()
    # dateline reflects the newest content (or a neutral standing line), never a wall clock
    newest = next((i.get("date") for i in items if not i.get("example") and i.get("date")), None)
    dateline = fmt_date(newest).upper() if newest else "AN HONEST CRYPTO NEWS DESK"
    # SAY IT WHEN THE NEWSROOM HAS NOT PUBLISHED TODAY (owner audit 2026-08-29). On 29 Aug
    # the pipeline failed closed on a truncated researcher response, so the news layer
    # froze at 28 Aug while the data desks, which refresh at DEPLOY time and never touch
    # the pipeline, kept serving live 29 Aug prices. The page then read AUGUST 28 above a
    # market that was plainly today's, and a reader had no way to tell which half was
    # wrong. The audit asked for a build failure on that mismatch; that would be the wrong
    # trade, because it takes the whole site down over a missed slot and punishes the
    # reader for the desk's gap. Saying so is better than hiding it or dying: the masthead
    # carries the real age of the newest story, the boards stay live and labelled, and the
    # two no longer silently contradict each other.
    _stale_note = ""
    if newest:
        try:
            import datetime as _dt
            _age_h = ((_dt.datetime.now(_dt.timezone.utc).date()
                       - _dt.date.fromisoformat(newest)).days) * 24
            if _age_h >= 24:
                _days = _age_h // 24
                _stale_note = (f"NEWEST STORY {_days} DAY{'S' if _days > 1 else ''} OLD - "
                               f"THE MARKET BOARDS BELOW ARE LIVE")
        except ValueError:
            pass
    if _stale_note:
        dateline = f"{dateline} - {_stale_note}"

    import shutil
    if os.path.isdir(PUBLISH):
        shutil.rmtree(PUBLISH)
    os.makedirs(os.path.join(PUBLISH, "articles"), exist_ok=True)
    _copytree(ASSETS, os.path.join(PUBLISH, "assets"))
    _squeeze_asset(os.path.join(PUBLISH, "assets", "coinchart.js"))
    for _css in ("site.css", "system.css"):
        _strip_css_asset(os.path.join(PUBLISH, "assets", _css))
    # R-4: the PIL faces are for share_cards and og_render, which draw text into PNGs
    # at build time. No page requests them, and at 728 KB they are the largest thing in
    # assets. They stay in the repo, where the renderers read them; they do not ship.
    for _stale in glob.glob(os.path.join(PUBLISH, "assets", "fonts", "*.ttf")):
        try:
            os.remove(_stale)
        except OSError:
            pass

    def w(rel, html):
        path = os.path.join(PUBLISH, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(html)

    flows = load_flows()
    pulse = load_pulse()
    # THE DATA CONTRACT (5 October 2026, Jack's word). One snapshot, written here into
    # site/data and published at /data/snapshot.json, and every surface below reads it:
    # the renderers are handed VIEWS whose contract figures are the snapshot's, never the
    # raw files, so the Board and a coin page cannot print two endpoints under one stamp.
    global SNAP
    import snapshot as _snapshot
    SNAP = _snapshot.build(pulse, flows)
    _snapshot.write(SNAP)
    # compact: a runtime request on the home page in Sprint 2, budget 60 KB (6 October 2026)
    w(os.path.join("data", "snapshot.json"), json.dumps(SNAP, separators=(",", ":")))
    # THE CALENDAR (6 October 2026): built in the Edition run, where the FRED key lives,
    # and committed; the build publishes it as it stands and never re-reads its sources.
    _cal = os.path.join(HERE, "site", "data", "calendar.json")
    if os.path.exists(_cal):
        w(os.path.join("data", "calendar.json"), open(_cal, encoding="utf-8").read())
    # THE WIRE (7 October 2026): written by the Edition run, re-counted by the build's
    # `wire.py --refresh` step before this, published as it stands.
    _wire = os.path.join(HERE, "site", "data", "wire.json")
    if os.path.exists(_wire):
        w(os.path.join("data", "wire.json"), open(_wire, encoding="utf-8").read())
    publish_narrative(w)
    pulse, flows = _snapshot.views(SNAP, pulse, flows)
    print(f"snapshot: {len(SNAP['fields'])} field(s), stamp {SNAP['stamp_et'] or 'none'}, "
          f"{len(json.dumps(SNAP, separators=(',', ':')).encode())} bytes")
    # THE BOARD IS ON THE FAIL-LOUD BELT (directive v2, 2026-09-12). data_stamp already
    # tells the READER when the board is old, and it does that honestly: an explicit
    # "Stale data" banner with the real age. What was missing was telling the DESK, so a
    # board could sit stale for days with only the page admitting it.
    #
    # 24 hours, not 12. Measured across Aug 28 to Sep 12: CoinGecko rate-limits the assets
    # section on roughly a third of builds, the section carries forward, and the board
    # legitimately ships data 5 to 18 hours old with an honest stamp. A 12-hour alarm would
    # fire on normal operation and be ignored inside a week; 24 hours cannot be reached by
    # routine carry-forward and means something is actually stuck.
    #
    # An ::error:: annotation, not a build failure. A dead price feed must not stop the
    # desk publishing journalism, and the board already degrades visibly on its own.
    _board_age_alarm(pulse)
    cm = load_chartmaster()
    w("index.html", render_home(items, flows, pulse, cm, dateline))
    # PROGRAM 8, SPRINT 8.1 (14 October 2026): the daily answer, /today/ and a dated page a day.
    _today_map = _write_today(w, items, pulse, dateline)
    # PROGRAM 9, SPRINT 9.3: a page per graded verdict, /why/<date>-<coin>.
    _verdicts = _write_verdicts(w, dateline)
    # PROGRAM 9, SPRINT 9.8: the verdict record, /why/record/, always written (an honest page on empty or on a failure)
    _record_view = _write_verdict_record(w, dateline, built={b["path"] for b in _verdicts})

    # C-L4: the file the mini-board fetches, and only after it has found pins.
    _cm_payload = coins_mini_payload(pulse)
    # HOTFIX 9.6w: always written (an empty list when the Top 100 is empty; the mini-board shows nothing for it).
    w(os.path.join("data", "coins-mini.json"),
      json.dumps(_cm_payload, separators=(",", ":")))
    print(f"coins mini-board: {len(_cm_payload)} coin(s) available to pin")
    w("news.html", render_news_hub(items, dateline, pulse=pulse))
    # C4: a page per storyline, paginated, plus a page per month. Together these are
    # what makes every live story reachable within three clicks of the front page.
    _nh_lanes, _nh_rest, _nh_live = _news_lane_index(items)
    _nh_urls = []
    for _L in _nh_lanes:
        if len(_L["items"]) < NEWS_MIN_STORIES:
            continue                       # no thin pages
        _pages = max(1, -(-len(_L["items"]) // NEWS_PER_PAGE))
        for _pg in range(1, _pages + 1):
            _rel = (f'news/{_L["slug"]}.html' if _pg == 1
                    else f'news/{_L["slug"]}/page/{_pg}.html')
            w(_rel, render_news_lane(_L, _pg, _pages, dateline))
            _nh_urls.append("/" + _rel)
    for _m, _rows in _news_month_archive(_nh_live).items():
        _rel = f"news/archive/{_m}.html"
        w(_rel, render_news_month(_m, _rows, dateline))
        _nh_urls.append("/" + _rel)
    print(f"news hub: {len(_nh_lanes)} storyline(s), {len(_nh_urls)} hub page(s)")
    w("flows.html", render_flows(flows, dateline))
    import tile as _tile
    _board_tiles = []
    _old_sink = _tile.record(_board_tiles)
    try:
        w("pulse.html", render_pulse_hub(pulse, flows, cm, dateline))
    finally:
        _tile.record(_old_sink)

    # E-2 / C-L2: the Wire. A failure here costs one page and nothing after it.
    # HOTFIX 9.6w: always written; with nothing in the window it is the honest empty page (render_wire).
    _wire = render_wire(items, dateline)
    w("wire.html", _wire)
    print(f"wire: {len(_wire_rows(items))} entr(ies)")
    w("chartmaster.html", render_chartmaster(cm, dateline, pulse))
    w(os.path.join("pulse", "sentiment.html"), render_pulse_sentiment(pulse, dateline))
    w(os.path.join("pulse", "posture.html"), render_pulse_posture(pulse, dateline))
    w(os.path.join("pulse", "movers.html"), render_pulse_movers(pulse, dateline, items=items))
    w(os.path.join("pulse", "prices.html"), render_pulse_prices(pulse, dateline))

    # C-L1: one page per coin on the Board's own universe. Each page claims its own
    # stories, so _page_reset runs per page and one story can serve two coins.
    _coins = ((pulse or {}).get("movers") or {}).get("top100") or []
    _coin_tiles = {}
    _cn = 0
    _seen_coin = set()
    for _pos, _c in enumerate(_coins, 1):
        _slug = _coin_slug(_c)
        # A collision is not resolved by writing over the first page: the second coin
        # is skipped and said so, because a URL is a promise and silently repointing
        # one is the worst outcome available here.
        if not _slug:
            print(f"::warning::coin pages: {(_c.get('name') or '?')[:40]} has no "
                  f"usable slug; no page")
            continue
        if _slug in _seen_coin:
            print(f"::warning::coin pages: {(_c.get('name') or '?')[:40]} would reuse "
                  f"/coins/{_slug}.html; skipped")
            continue
        _seen_coin.add(_slug)
        _page_reset()
        _sink = []
        _old_sink = _tile.record(_sink)
        try:
            _coin_html = render_coin_page(_c, _pos, pulse, items, dateline, read_clock=_build_now())
        finally:
            _tile.record(_old_sink)
        w(os.path.join("coins", f"{_slug}.html"), _coin_html)
        _coin_tiles[_slug] = (_c, _pos, _sink, dict(COIN_FACTS.get(_c.get("symbol") or "") or {}))
        _cn += 1
    if _cn:
        print(f"coin pages: {_cn}")
    # PROGRAM 9, SPRINT 9.7: the app-ready feeds, /api/v1/, from the records the pages above were drawn from
    _write_api_feeds(w, items, pulse, flows, _board_tiles, _coin_tiles)
    w(os.path.join("pulse", "stablecoins.html"), render_pulse_stables(pulse, dateline))
    w(os.path.join("pulse", "leverage.html"), render_pulse_leverage(pulse, dateline))
    w(os.path.join("pulse", "etf.html"), render_pulse_etf(pulse, dateline))
    w(os.path.join("pulse", "network.html"), render_pulse_network(pulse, dateline))
    w("archive.html", render_archive(items, dateline))
    w("method.html", render_method(items, dateline))
    w("about.html", render_about(dateline))
    w("standards.html", render_standards(dateline))
    w("corrections.html", render_corrections(items, dateline))
    w("learn.html", render_learn(dateline))
    # C-C: the living tables. Each is independent. 9.6h: a table whose source did not
    # resolve is built from its last stored copy, marked stale, or says Not read yet; no
    # page leaves the tree because a source refused the build, and the lane always links it.
    global CC_DATA, CC_BUILT
    CC_DATA, CC_BUILT = None, set()
    try:
        import living_tables as _lt
        try:
            _lt.refresh()
        except Exception as _e:
            print(f"::warning::living_tables: refresh failed ({type(_e).__name__}); stored tables kept")
        CC_DATA = _lt.load()
    except Exception as _e:
        print(f"::warning::living_tables: unavailable ({type(_e).__name__}); pages built as Not read yet")
    if CC_DATA is None:
        CC_DATA = {"tables": {}, "fetched": {}, "stale": []}
    if CC_DATA is not None:
        for _spec in CC_TABLES:
            try:
                _got = render_living_table_page(_spec, CC_DATA, dateline)
            except Exception as _e:
                print(f"::warning::living table {_spec['key']}: stored table did not render "
                      f"({type(_e).__name__}); page built as Not read yet")
                _got = render_living_table_page(_spec, {"tables": {}}, dateline)
            if _got:
                _u, _html = _got
                w(_u.lstrip("/"), _html)
                CC_BUILT.add(_spec["key"])
        print(f"living tables: {len(CC_BUILT)} page(s) -> /tables/")

    w("record.html", render_record(items, dateline))
    # C2: /learn/<slug>.html, one per Board tile. Same pulse.json and same tile
    # builder the homepage uses, so an explainer cannot quote a number the Board
    # disagrees with.
    _lx_deltas = board_deltas(pulse)
    _lx_tiles = {t["key"]: t for t in board_tiles(pulse, flows, _lx_deltas)}
    _lx_all = load_explainers()
    _lx_by_tile = {_TILE_KEY.get(e.get("board_tile") or ""): e for e in _lx_all}
    for _ex in _lx_all:
        w(os.path.join("learn", f"{_ex['slug']}.html"),
          render_explainer(_ex, pulse, flows, items, dateline, _lx_tiles, _lx_by_tile))
    print(f"learn: {len(_lx_all)} explainer page(s) -> /learn/")
    w("how-we-make-money.html", render_how_we_make_money(dateline))
    w("cold-storage.html", render_cold_storage(dateline))
    w("crypto-tax.html", render_crypto_tax(dateline))
    w("counterfeit-devices.html", render_counterfeit_devices(dateline))
    w("onchain-flows.html", render_onchain_flows(dateline))
    w("accessibility.html", render_accessibility(dateline))
    w("privacy.html", render_privacy(dateline))
    w("terms.html", render_terms(dateline))
    w("404.html", render_404(dateline))
    w("thanks.html", render_thanks(dateline))
    for it in items:
        _render_og_card(it)  # build-time per-article share card (fail-open) -> PUBLISH/og/
        w(os.path.join("articles", f"{it['slug']}.html"), render_article(it, all_items=items))
    w("bottom-line.html", render_bottom_line_history(items, dateline))
    _brief_month_paths = []
    for _rel, _html, _path in render_bottom_line_months(items, dateline):
        w(_rel, _html)
        _brief_month_paths.append(_path)
    # Full coverage hubs (consolidation program, 2026-09-01): one evergreen page per
    # tracked storyline with three or more published chapters. See coverage_hubs().
    hubs = coverage_hubs(items)
    for _hs, _hn, _hst in hubs:
        w(os.path.join("coverage", f"{_hs}.html"),
          render_coverage_hub(_hs, _hn, _hst, items, dateline))
    if hubs:
        print(f"site: {len(hubs)} Full coverage hub(s) -> /coverage/")
    w("feed.xml", render_feed(items))

    # The site card and the home-screen icon are GENERATED here, not copied from assets.
    # They used to be copied, and all three desks shipped the same committed file: News and
    # Sports were serving the Crypto card, so the one surface a stranger sees carried the
    # wrong brand. Generating removes the class of bug rather than the instance.
    # Fail-open, and fall back to the committed asset, because a missing og:image is worse
    # than a stale one.
    _share_generated = False
    try:
        import sys as _sys
        _sys.path.insert(0, os.path.join(HERE, "scripts"))
        import og_render
        og_render.render_site_card(os.path.join(PUBLISH, "og-image.png"))
        og_render.render_icon(os.path.join(PUBLISH, "apple-touch-icon.png"), 180)
        _share_generated = True
    except Exception as e:
        print(f"::warning::share surfaces not generated, falling back to committed: {e}")
    if not _share_generated:
        for _name in ("apple-touch-icon.png", "og-image.png"):
            _src = os.path.join(ASSETS, _name)
            if os.path.exists(_src):
                open(os.path.join(PUBLISH, _name), "wb").write(open(_src, "rb").read())
    # A web app manifest, so saving to a home screen picks up the desk's own name and colour
    # instead of the page title and a browser default.
    # C-E: the shell worker. Same rule as Sports: the Board is the product, and a
    # stale price from a cache is worse than no price.
    _sw_assets = ["/assets/site.css", "/assets/system.css", "/assets/icon-192.png", "/assets/icon-512.png",
                  "/assets/favicon.svg", "/apple-touch-icon.png"]
    _ff = os.path.join(PUBLISH, "assets", "fonts")
    for _f in (sorted(os.listdir(_ff)) if os.path.isdir(_ff) else []):
        if _f.endswith((".woff2", ".woff")):
            _sw_assets.append(f"/assets/fonts/{_f}")
    _sw_assets = [a for a in _sw_assets
                  if os.path.exists(os.path.join(PUBLISH, a.lstrip("/")))]
    with open(os.path.join(PUBLISH, "sw.js"), "w", encoding="utf-8") as _swf:
        _swf.write(SERVICE_WORKER % {"v": _build_now().strftime("%Y%m%d%H%M"),
                                     "assets": json.dumps(_sw_assets)})
    print(f"service worker: {len(_sw_assets)} shell asset(s), no data cached")

    with open(os.path.join(PUBLISH, "site.webmanifest"), "w", encoding="utf-8") as _mf:
        # FAMILY, not NAME. NAME was the byline persona on this desk, and
        # a home-screen label is a brand surface: the wordmark is the hero there too.
        json.dump({"name": FAMILY, "short_name": SHORT_NAME, "start_url": "/",
                   "display": "standalone", "background_color": "#FBFAF6",
                   "theme_color": THEME_COLOR,
                   "icons": [{"src": "/assets/icon-192.png", "sizes": "192x192",
                              "type": "image/png"},
                             {"src": "/assets/icon-512.png", "sizes": "512x512",
                              "type": "image/png"},
                             {"src": "/assets/icon-maskable-512.png", "sizes": "512x512",
                              "type": "image/png", "purpose": "maskable"},
                             {"src": "/apple-touch-icon.png", "sizes": "180x180",
                              "type": "image/png"}]}, _mf, ensure_ascii=False, indent=1)
    # the square publisher logo at the site root (schema publisher.logo, Publisher Center):
    # 512px+ square, referenced by NewsArticle JSON-LD and available to aggregators
    for lg in ("publisher-logo-512.png", "publisher-logo-1024.png"):
        src = os.path.join(ASSETS, lg)
        if os.path.exists(src):
            open(os.path.join(PUBLISH, lg), "wb").write(open(src, "rb").read())

    # sitemap (indexable pages only; 404/thanks are noindex), robots, netlify 404 redirect
    locs = ["/", "/news.html", "/flows.html", "/pulse.html", "/chartmaster.html",
            "/pulse/sentiment.html", "/pulse/posture.html",
            "/pulse/movers.html", "/pulse/prices.html", "/pulse/stablecoins.html",
            "/pulse/leverage.html", "/pulse/etf.html", "/pulse/network.html",
            "/archive.html", "/bottom-line.html", "/record.html",
            "/method.html", "/about.html", "/corrections.html", "/why/record/",
            "/learn.html", "/cold-storage.html", "/crypto-tax.html", "/counterfeit-devices.html",
            "/onchain-flows.html",
            "/how-we-make-money.html",
            "/accessibility.html", "/privacy.html", "/terms.html"]
    # SPLIT SITEMAP (2026-08-25 on the sibling desks, ported here 2026-09-01). Search
    # Console showed Google declining the article long tail: a new domain gets a small
    # crawl budget and a single flat sitemap spends it uniformly, so a story from six
    # weeks ago competes with this morning's. A sitemapindex points at two children,
    # and the priority file is small enough to be crawled whole. For a news desk
    # RECENCY is the honest priority signal: the desk has no quality score, and
    # inventing one to rank its own work would be a worse lie than a flat sitemap.
    # AGING (2026-09-01): the archive child carries only the last 60 days of the build
    # clock. Older stories stay live, linked and redirect-protected; they are just no
    # longer advertised for crawl, so the budget goes to pages that can still earn it.
    # The evergreen /coverage/ hubs ride in the priority tier: they are the SEO asset
    # the aged-out chapters consolidate into. No lastmod, matching the sports
    # implementation this ports.
    import datetime as _dt
    arts = [it for it in items if not it.get("example")]
    n_superseded = sum(1 for i in arts if i.get("superseded_by"))
    arts = [i for i in arts if not i.get("superseded_by")]
    arts_sorted = sorted(arts, key=lambda i: i.get("published_utc") or i.get("date") or "",
                         reverse=True)
    PRIORITY_N = 30
    _map_now = _build_now()

    def _within_days(it, days):
        raw = (it.get("published_utc") or (it.get("date") or "") + "T00:00:00Z")
        try:
            when = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return False
        if when.tzinfo is None:
            when = when.replace(tzinfo=_dt.timezone.utc)
        return (_map_now - when).total_seconds() <= days * 86400

    def _clean(p):
        return ORIGIN + (p[:-5] if p.endswith(".html") else p)

    def _urlset(paths):
        # an entry is a path, or (path, lastmod) when the page has a real change time
        def _u(p):
            p, mod = p if isinstance(p, tuple) else (p, "")
            lm = f"<lastmod>{esc(_w3c_dt(mod))}</lastmod>" if mod else ""
            return f"  <url><loc>{esc(_clean(p))}</loc>{lm}</url>"
        body = "\n".join(_u(p) for p in paths)
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                + body + "\n</urlset>\n")

    # priority: the pages a reader starts from (boards, learn, editorial), the
    # evergreen coverage hubs, then the newest N stories
    hub_locs = [f"/coverage/{sl}.html" for sl, _nm, _st in hubs]
    # Best, not newest: the same evergreen ranking the homepage links, so the file Google
    # is asked to read whole and the front door agree on what matters. This desk was pruned
    # from 419 pages to 194 and still shows 47 crawled-not-indexed; pushing the newest 30
    # at it was refilling the queue the prune was meant to clear.
    _ev = {i.get("slug") for i in evergreen_picks(arts_sorted, PRIORITY_N)}
    _prio_arts = [i for i in arts_sorted if i.get("slug") in _ev]
    # C2: the explainers ride in the priority tier. They are the evergreen half of
    # this desk's search surface and they do not age out the way a story does.
    learn_locs = [f"/learn/{e['slug']}.html" for e in load_explainers()]
    # C4: the storyline hubs are the desk's own topic pages and the crawl path to
    # every story. First pages only; page 2 onward is reachable from page 1 and does
    # not need its own priority entry.
    _c4_lanes, _c4_rest, _c4_live = _news_lane_index(arts_sorted)
    learn_locs += [f"/news/{L['slug']}.html" for L in _c4_lanes
                   if len(L["items"]) >= NEWS_MIN_STORIES]
    _c4_months = [f"/news/archive/{m}.html" for m in _news_month_archive(_c4_live)]
    # C-L1: a coin page is the most searched page type on a crypto site and the crawl
    # path from a ticker to the desk's reporting. Only the pages that were actually
    # written are listed, by the same slug rule that wrote them.
    # PROGRAM 8, SPRINT 8.2, item 4: every lastmod is the page's real change time (lastmod.py),
    # never the build's. A coin page changes when its Board read or a wire item on it does.
    import coinpage as _cpm
    import lastmod as _lm
    _board_utc = (pulse or {}).get("generated_utc") or ""
    _wire_sm = _coin_wire()
    _coin_locs, _cseen = [], set()
    for _c in ((pulse or {}).get("movers") or {}).get("top100") or []:
        _sl = _coin_slug(_c)
        if _sl and _sl not in _cseen:
            _cseen.add(_sl)
            _coin_locs.append((f"/coins/{_sl}.html",
                               _lm.coin(_board_utc, _cpm.wire_stories(_c, _wire_sm))))
    # THE DAILY ANSWER (Sprint 8.1): /today/ rides the priority tier with its real lastmod, each
    # dated page the archive tier with its own.
    _today_live = [(p, m) for p, m in _today_map if p == "/today/"]
    _today_dated = [(p, m) for p, m in _today_map if p != "/today/"]
    _newest_art = max([_lm.article(i) for i in arts_sorted] or [""])
    _board_pages = {"/pulse.html", "/pulse/sentiment.html", "/pulse/posture.html", "/pulse/movers.html",
                    "/pulse/prices.html", "/pulse/stablecoins.html", "/pulse/leverage.html",
                    "/pulse/etf.html", "/pulse/network.html"}
    _loc_mods = {p: (_board_utc if p in _board_pages else
                     max(_board_utc, _newest_art) if p == "/" else _newest_art if p == "/news.html" else "")
                 for p in locs}
    # the verdict record changes when a read is stored: its lastmod is the newest read it counts
    _loc_mods["/why/record/"] = ((_record_view or {}).get("through_utc") or "")
    prio = ([(p, _loc_mods[p]) for p in locs] + _today_live + learn_locs + hub_locs + _coin_locs
            + [(f"/articles/{i['slug']}.html", _lm.article(i)) for i in _prio_arts])
    older = [i for i in arts_sorted if i.get("slug") not in _ev]
    archive_arts = [i for i in older if _within_days(i, 60)]
    n_aged = len(older) - len(archive_arts)
    # Month archive pages ride the archive tier with the stories they index; /news
    # and the storyline pages stay in priority.
    # P-2: the Edition pages and the living tables are real pages a reader can land on
    # and were in no tier at all. They ride the archive tier; the priority file is kept
    # small on purpose so a new domain's crawl budget reads it whole.
    # The Edition pages are written LAST (they must win the /news.html route), so at
    # this point their directory is empty: the build wipes publish on every run. Asking
    # the filesystem gave nothing. The Edition is asked what days it will write instead.
    _extra = []
    try:
        import edition as _ed_sm
        _extra += [f"/edition/{_d}.html" for _d in _ed_sm.edition_days(items)]
    except Exception as _e:
        print(f"::warning::sitemap: edition days unavailable ({type(_e).__name__})")
    for _sub in ("tables",):
        _dir = os.path.join(PUBLISH, _sub)
        if os.path.isdir(_dir):
            _extra += [f"/{_sub}/{_f}" for _f in sorted(os.listdir(_dir))
                       if _f.endswith(".html")]
    archive = (_extra + _today_dated + [(b["path"], b["lastmod"]) for b in _verdicts] + _c4_months + _brief_month_paths
               + [(f"/articles/{i['slug']}.html", _lm.article(i)) for i in archive_arts])
    w("sitemap-priority.xml", _urlset(prio))
    w("sitemap-archive.xml", _urlset(archive))
    w("sitemap.xml",
      '<?xml version="1.0" encoding="UTF-8"?>\n'
      '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
      f'  <sitemap><loc>{ORIGIN}/sitemap-priority.xml</loc></sitemap>\n'
      f'  <sitemap><loc>{ORIGIN}/sitemap-archive.xml</loc></sitemap>\n'
      f'  <sitemap><loc>{ORIGIN}/news-sitemap.xml</loc></sitemap>\n'
      '</sitemapindex>\n')
    print(f"sitemap: priority {len(prio)} ({len(hub_locs)} hubs), archive {len(archive)}, "
          f"aged out {n_aged}, superseded excluded {n_superseded}")
    # IndexNow (Sprint 8.2, item 5): the key file is served from the root; on a production build
    # the URLs that changed against the live sitemaps are kept for the post-deploy send
    try:
        import indexnow as _ix
        _ix.prepare(PUBLISH)
    except Exception as _e:
        print(f"::warning::indexnow: not prepared ({type(_e).__name__}: {str(_e)[:80]})")

    # NEWS SITEMAP (Google News format): only articles from the last 48 hours, relative to
    # the newest published item so the build stays reproducible (no wall clock). Regenerated
    # every deploy. Google ignores entries older than ~2 days, which is the point.
    w("news-sitemap.xml", render_news_sitemap(items, extra=[{"loc": b["path"], "published_utc": b["published_utc"],
                                                             "title": b["title"]} for b in _verdicts]))
    w("robots.txt", f"User-agent: *\nAllow: /\n\n"
      f"Sitemap: {ORIGIN}/sitemap.xml\nSitemap: {ORIGIN}/news-sitemap.xml\n")

    # U-11: /stamp.txt, so one request names the deploy without parsing a page. Same value
    # as the meta tag on every page; the canary asserts they cannot drift apart.
    w("stamp.txt", f"commit {BUILD_COMMIT}\n"
                   f"built {_build_now().isoformat(timespec='seconds')}\n")
    # RETIRED URLS keep working. When the desk publishes the same development more than once
    # and the duplicates are merged, the surviving story takes the reporting and the retired
    # slugs 301 here. Never delete a published URL: someone linked it, and a 404 punishes the
    # reader for our filing error. Order matters, Netlify takes the first match, so these
    # must precede the catch-all.
    # /rss.xml is the address readers and aggregators try first; the desk publishes at
    # /feed.xml, so alias rather than leave a 404 (2026-08-13 audit).
    rss_alias = "/rss.xml  /feed.xml  301\n"
    # A REDIRECT TO A 404 IS WORSE THAN NO REDIRECT (owner audit 2026-08-29). Every
    # survivor in RETIRED_ARTICLES must actually render, or the retired URL sends a
    # reader and a crawler into a dead end. This shipped once: a survivor slug was
    # transcribed from a truncated console listing ("...next-week-source" for
    # "...next-week-sources-say") and the 301 pointed at nothing for a day. Build-time
    # assertion, loud, because the failure is invisible from the map alone.
    _rendered = {i.get("slug") for i in items if i.get("slug")}
    _dangling = sorted(v for v in set(RETIRED_ARTICLES.values()) if v not in _rendered)
    if _dangling:
        for v in _dangling:
            print(f"::error::RETIRED_ARTICLES points at a survivor that does not exist: "
                  f"{v} (the retired URLs mapped to it would 301 into a 404)")
        raise SystemExit(f"site: {len(_dangling)} dangling redirect target(s); fix "
                         f"RETIRED_ARTICLES before shipping")
    redirects = "".join(f"/articles/{old}.html  /articles/{new}.html  301\n"
                        f"/articles/{old}  /articles/{new}  301\n"
                        for old, new in sorted(RETIRED_ARTICLES.items()))
    # /market-pulse was the Board's old path and now 404s; anything still linking it
    # (directive v2, 2026-09-12) should land on the Board rather than an error page.
    board_alias = ("/market-pulse      /pulse  301\n"
                   "/market-pulse.html /pulse  301\n")
    w("_redirects", rss_alias + board_alias + redirects + "/*  /404.html  404\n")
    # THE EDITION (owner spec 2026-08-03): the composed front replaces the Latest tab
    # at its own URL, and every edition day is preserved as a back issue under
    # /edition/. Rendering layer only; ranking and content come from the items as
    # published. Written LAST so the composed front wins the /news.html route.
    import edition as _edition
    n_ed = _edition.build(items, w, shell=shell)
    if n_ed:
        print(f"site: The Edition composed for {n_ed} day(s) -> news.html + /edition/")

    # C-DONE point 5: no built page links to a page that is not there. Last, after every page is written.
    import deadlinks
    _n_dead = deadlinks.unlink(PUBLISH)
    print(f"deadlinks: {_n_dead} link(s) to a page that is not built drawn as text")

    n_live = sum(1 for i in items if not i.get("example"))
    print(f"site: built {PUBLISH} - {n_live} published stor{'y' if n_live == 1 else 'ies'} "
          f"+ {len(items) - n_live} example, plus home/archive/method/about/standards/404.")
    return 0


def main():
    if "--ingest" in sys.argv:
        ingest()
    build()


if __name__ == "__main__":
    main()
