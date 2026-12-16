#!/usr/bin/env python3
"""common.py: shared helpers for the Crypto Cronkite pipeline stages."""

import json
import os
import re
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "out")
PROMPTS = os.path.join(HERE, "prompts")
CONFIG = os.path.join(HERE, "config.json")
UA = "CryptoCronkite/1.0 (+news pipeline; +https://gocheckmycrypto.com)"

# HOSTS THAT REJECT AN HONEST UA (2026-09-04). The desk identifies itself by name and
# links its homepage, which is the right default and what most publishers want. ESPN's
# edge does the opposite: it allows generic HTTP client agents (curl, python-requests,
# Python-urllib, okhttp, Go-http-client) and answers 403 to anything branded, and also
# to anything impersonating a browser. Measured 2026-09-04, same URL, same second:
#
#   GoCheckMySports-scores/1.0                            403
#   GoCheckMySports/1.0 (+news pipeline; +https://...)    403
#   Mozilla/5.0 (Macintosh; ...) Chrome/124.0             403
#   Python-urllib/3                                       200
#
# This cost the desk more than a header. The scoreboard ran baseball-only through NFL
# season, and on 2026-09-03 three working ESPN news feeds were retired as dead when the
# only thing wrong with them was the name in this string. Proven from CI, not just a
# laptop: the first scheduled run after the scores fix pulled 9 leagues and 29 games
# from site.api.espn.com on a GitHub runner IP, so the 403 was never about the egress.
#
# This is a narrow exception, not a new policy. It names hosts, it is not a wildcard,
# and the substitute is TRUE: these are Python urllib clients. The desk does not
# impersonate a browser here or anywhere, and every other host still gets the name and
# the link. ESPN's RSS hosts are a SEPARATE and still-unsolved problem: they answer
# datacenter IPs with HTTP 202 bot challenges, which no User-Agent fixes.
GENERIC_CLIENT_UA = "Python-urllib/3"
UA_EXCEPTIONS = ("site.api.espn.com", "now.core.api.espn.com", "sports.core.api.espn.com")


def ua_for(url, default=None):
    """The User-Agent to send to this host.

    Callers pass their OWN branded string as `default`, so each module keeps the identity
    it already advertised everywhere except the listed hosts. Only the exception is
    shared, not the name.
    """
    branded = default or UA
    try:
        from urllib.parse import urlparse
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return branded
    return GENERIC_CLIENT_UA if host in UA_EXCEPTIONS else branded


def gh(level, msg):
    """GitHub Actions annotation, also readable in a plain terminal."""
    print(f"::{level}::{msg}")


def load_config():
    return json.load(open(CONFIG, encoding="utf-8"))


def load_prompt(name, **subs):
    text = open(os.path.join(PROMPTS, name), encoding="utf-8").read()
    for k, v in subs.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def read_out(name):
    return json.load(open(os.path.join(OUT_DIR, name), encoding="utf-8"))


def write_out(name, obj):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, name)
    json.dump(obj, open(path, "w", encoding="utf-8"), indent=2)
    return path


def fetch_text(url, timeout=25):
    """Fetch a URL and return (http_status, plain_text_excerpt). Never raises; on failure
    returns (None, error string) so the verifier can treat unreachable as unconfirmed."""
    code, body = fetch_page(url, timeout=timeout)
    if code is None:
        return code, body
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()
    return code, text


# THE FETCH LAYER IS THE CONTENT LAYER (family audit 2026-09-02). The verifier's rule
# is absolute: a source the desk could not READ can never be VERIFIED, and a story that
# is not VERIFIED never auto-publishes. So every fetch that fails for a mechanical reason
# is a story lost, and the run logs were full of mechanical reasons: CoinDesk answering
# 429 to the sixth request in ten seconds, Google News 503 on three feeds in one run,
# 200-byte challenge stubs, a 200KB read cap that cut PBS pages before their prose
# closed. Three fixes, all honest (the desk's own UA, no disguises):
#   - per-host spacing: at least HOST_GAP seconds between requests to one host, so a
#     run reading twelve stories from one outlet is a polite reader, not a burst;
#   - retry: 429 and 5xx and timeouts get two more tries with backoff (and Retry-After
#     when the server names it); 4xx other than 429 are final, as before;
#   - the headers a browser sends with every request (Accept, Accept-Language), which
#     several CDNs require before they will serve the article markup at all.
HOST_GAP = 1.2
RETRY_STATUSES = {429, 500, 502, 503, 504, 520, 521, 522, 524}
_LAST_HIT = {}


def _polite_wait(url):
    import time as _t
    from urllib.parse import urlparse
    host = (urlparse(url or "").netloc or "").lower()
    if not host:
        return
    last = _LAST_HIT.get(host)
    now = _t.monotonic()
    if last is not None and now - last < HOST_GAP:
        _t.sleep(HOST_GAP - (now - last))
    _LAST_HIT[host] = _t.monotonic()


def fetch_page_meta(url, timeout=25, retries=2):
    """Fetch a URL and return the WHOLE story of the fetch, never raising:
    {status, final_url, content_type, bytes, body, error, attempts}.

    WHY THIS EXISTS (owner report 2026-08-25): "0 chars" had become the desks' entire
    diagnostic. The blanket except below collapsed a 403 challenge, a paywall, a
    JS-only shell, a redirect loop and a timeout into the same two words, and nobody
    could fix what the log did not name. An HTTPError in particular carries the real
    status and usually a challenge body; both are kept now.
    """
    import time as _t
    meta = {"status": None, "final_url": url, "content_type": "", "bytes": 0,
            "body": "", "error": "", "attempts": 0}
    headers = {
        "User-Agent": ua_for(url),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    delay = 3.0
    for attempt in range(retries + 1):
        meta["attempts"] = attempt + 1
        _polite_wait(url)
        retry_after = None
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                # 600KB, not 200KB (Kyiv-strike audit 2026-08-31): a live PBS NewsHour
                # article runs ~262KB with its first closing </p> past byte 221,560,
                # so the old cap cut every PBS page before its prose closed.
                raw = r.read(600000)
                meta.update(status=r.getcode(), final_url=r.geturl() or url,
                            content_type=r.headers.get("Content-Type", ""),
                            bytes=len(raw), body=raw.decode("utf-8", "replace"),
                            error="")
            return meta
        except urllib.error.HTTPError as e:
            try:
                raw = e.read(200000)
            except Exception:
                raw = b""
            meta.update(status=e.code, final_url=getattr(e, "url", url) or url,
                        content_type=(e.headers.get("Content-Type", "") if e.headers else ""),
                        bytes=len(raw), body=raw.decode("utf-8", "replace"),
                        error=f"HTTP {e.code}")
            if e.code not in RETRY_STATUSES:
                return meta
            try:
                retry_after = float((e.headers or {}).get("Retry-After") or 0) or None
            except (TypeError, ValueError):
                retry_after = None
        except Exception as e:
            meta["error"] = f"fetch failed: {e}"
        if attempt < retries:
            wait = min(15.0, retry_after or delay)
            print(f"  fetch: {meta.get('error') or 'error'} on {url[:80]}; retry "
                  f"{attempt + 1}/{retries} in {wait:.0f}s")
            _t.sleep(wait)
            delay *= 2
    return meta


def fetch_page(url, timeout=25):
    """Fetch a URL and return (http_status, raw_html). Never raises; on failure returns
    (None, error string). Thin wrapper over fetch_page_meta, kept for every caller."""
    m = fetch_page_meta(url, timeout=timeout)
    if m["status"] is not None:
        return m["status"], m["body"] or m["error"]
    return None, m["error"]



def ldjson_article_body(html_body):
    """The longest articleBody in any <script type="application/ld+json"> block, or ''.
    Most news CMSes embed it server-side even when the visible HTML is a client-rendered
    shell (ported from the news desk 2026-08-25). A malformed block is skipped."""
    best = ""
    for m in re.finditer(r"(?is)<script[^>]*type\s*=\s*[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
                         html_body or ""):
        try:
            data = json.loads(m.group(1).strip())
        except Exception:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                b = node.get("articleBody")
                if isinstance(b, str) and len(b) > len(best):
                    best = b
                stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
            elif isinstance(node, list):
                stack.extend(node)
    return re.sub(r"\s+", " ", best).strip()


def og_description(html_body):
    """The page's own og:description / twitter:description, or ''. The publisher's own
    one-line summary of their own story, served in the same response (owner audit
    2026-08-25)."""
    import html as _h
    for pat in (r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']{40,})',
                r'<meta[^>]+content=["\']([^"\']{40,})["\'][^>]+property=["\']og:description["\']',
                r'<meta[^>]+name=["\']twitter:description["\'][^>]+content=["\']([^"\']{40,})'):
        m = re.search(pat, html_body or "", re.I)
        if m:
            return _h.unescape(m.group(1)).strip()
    return ""


def extract_article_text(html_body, cap=6000):
    """Readability-lite article extraction, stdlib only. Prefers the <article> block if the
    page has one, else collects <p> contents; strips tags/scripts, unescapes entities, and
    drops short boilerplate lines (nav crumbs, cookie banners) so the researcher gets prose,
    not nav-soup. Returns up to `cap` chars."""
    import html as html_mod
    if not html_body:
        return ""
    body = re.sub(r"(?is)<(script|style|noscript|nav|header|footer|aside)[^>]*>.*?</\1>",
                  " ", html_body)
    m = re.search(r"(?is)<article[^>]*>(.*?)</article>", body)
    scope = m.group(1) if m else body
    paras = re.findall(r"(?is)<p[^>]*>(.*?)</p>", scope)
    if not paras and m is None:
        # No <p> tags at all (some CMSes): fall back to the naive strip of the whole page.
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()
        # PROSE HAS SENTENCES (owner report 2026-08-25): a JS/CSS shell stripped of tags
        # can yield thousands of chars of selector soup, which then defeats every
        # downstream length gate as if it were source text. Junk in means invented
        # stories out, so a long no-<p> extraction must show minimal sentence density
        # or it is not prose and returns empty (which the desk handles honestly).
        if len(text) > 400 and (text.count(". ") + text.count("! ") + text.count("? ")
                                ) < max(3, len(text) // 400):
            text = ""
        return _thin_fallbacks(text, html_body)[:cap]
    out = []
    for p in paras:
        t = html_mod.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", p)).strip())
        if len(t) >= 40:  # boilerplate lines (menus, "Share this", bylines) run shorter
            out.append(t)
    return _thin_fallbacks("\n".join(out), html_body)[:cap]


def next_data_text(html_body, cap=6000):
    """Prose embedded in a Next.js page's __NEXT_DATA__ JSON, or ''. Client-rendered
    outlets (Decrypt, and the class that returns 200 with 130 extractable chars) ship
    the article body inside this script block for hydration: the publisher's own text,
    in the same response, invisible to a <p> scan. Strings that read as prose (long,
    with sentences) are collected in document order; a malformed block yields ''."""
    m = re.search(r'(?is)<script[^>]*id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
                  html_body or "")
    if not m:
        return ""
    try:
        data = json.loads(m.group(1).strip())
    except Exception:
        return ""
    out, seen = [], set()
    stack = [data]
    while stack and sum(len(x) for x in out) < cap * 2:
        node = stack.pop(0)
        if isinstance(node, dict):
            stack.extend(v for v in node.values() if isinstance(v, (dict, list, str)))
        elif isinstance(node, list):
            stack.extend(v for v in node if isinstance(v, (dict, list, str)))
        elif isinstance(node, str) and len(node) >= 120:
            t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", node)).strip()
            if (t.count(". ") + t.count("? ") + t.count("! ") + (1 if t.endswith(".") else 0)) < 2:
                continue
            if "{" in t[:5] or t.lower().startswith(("http", "//")):
                continue
            if t in seen:
                continue
            seen.add(t)
            out.append(t)
    return "\n".join(out)[:cap]


def _thin_fallbacks(text, html_body):
    """Server-side text the markup pass missed: the page's own JSON-LD articleBody, then
    its og:description. Both are the publisher's own words in the same response we already
    fetched (owner audit 2026-08-25: MLB.com and CBSSports.com returned 200 with the full
    story present and this extractor read ZERO chars, so the desk asserted what a readable
    source 'did not contain'). A short honest fragment beats a confident false negative."""
    if len(text) < 400:
        ld = ldjson_article_body(html_body)
        if len(ld) > len(text):
            text = ld
    if len(text) < 400:
        nd = next_data_text(html_body)
        if len(nd) > len(text):
            text = nd
    if len(text) < 200:
        og = og_description(html_body)
        if len(og) > len(text):
            text = og
    return text


# ---- Whale Alert public archive ------------------------------------------------
# Whale Alert's old keyed v1 REST API was retired (replacements are a $29.95/mo WebSocket
# and a $699/mo Enterprise API). Instead we use their FREE public archive of every alert
# they post to social media: a gzipped, NEWEST-FIRST JSON array refreshed continuously,
# which Whale Alert explicitly offers for models/algorithms/research. No key. Because it
# is newest-first, the loader streams the gzip and stops at the first alert older than
# the window, so only the first few tens of KB of a ~600MB (decompressed) file are read.
# See DEVIATIONS D7.

WHALE_ARCHIVE_URL = "https://whale-alert.io/whale-alerts-archive.json.gzip"

# The archive attributes owners by NAME only (no owner_type field), so exchange
# classification is a curated name list (normalized substring match). Deliberately not
# listed: DeFi protocols (aave...), custodians (ceffu), issuer treasuries. This is a
# heuristic and the site says so.
KNOWN_EXCHANGES = (
    "binance", "coinbase", "okex", "okx", "kraken", "bitfinex", "huobi", "htx",
    "kucoin", "gate.io", "bybit", "bitget", "gemini", "bitstamp", "poloniex",
    "crypto.com", "cryptocom", "upbit", "bithumb", "mexc", "deribit", "bitmex",
    "korbit", "coincheck", "bitflyer", "coinone", "bittrex", "bitso", "luno",
)


def _whale_owner(name):
    n = (name or "").strip().lower()
    is_exchange = any(x in n for x in KNOWN_EXCHANGES)
    return {"owner": name or "unknown wallet",
            "owner_type": "exchange" if is_exchange else "unknown"}


# WHOSE WALLET IT WAS (15 December 2026). An alert's `from` and `to` are the names Whale Alert had the minute it posted, and
# they are never rewritten. The transfer inside the alert carries a label on every address, and those are kept current. The
# desk read only the first pair. On December 6 Binance moved its bitcoin to new cold wallets of its own, as it had announced
# the day before; the alerts say "binance to unknown wallet", the addresses inside them say binance to binance, and the
# Whale Watch board counted $15.7 billion of it as withdrawn. It was not one event: of the 2,297 transfers the board read as
# volatile coins crossing an exchange's door from April 2 to December 15, 707 were an exchange moving its own coins.
_SAME_HOUSE = {"okex": "okx", "cryptocom": "crypto.com", "huobi": "htx"}


def exchange_house(name):
    """The exchange behind a feed name ("coinbase institutional" and "coinbase" are one house), or ""."""
    n = (name or "").strip().lower()
    hit = next((x for x in KNOWN_EXCHANGES if x in n), "")
    return _SAME_HOUSE.get(hit, hit)


def _whale_side(alert, symbol, side):
    """One side of a transfer as its address labels have it: ({house: coins, "" for no exchange}, {house: coins in its
    cold storage}, {house: the feed's own name for it})."""
    held, cold, names = {}, {}, {}
    for st in (alert.get("transaction") or {}).get("sub_transactions") or []:
        if (st.get("symbol") or "").upper() != (symbol or "").upper():
            continue
        for a in st.get(side) or []:
            try:
                amt = float(a.get("amount") or 0)
            except (TypeError, ValueError):
                continue
            h = exchange_house(a.get("owner"))
            held[h] = held.get(h, 0.0) + amt
            if h:
                names.setdefault(h, a.get("owner"))
                if a.get("address_type") == "cold_wallet":
                    cold[h] = cold.get(h, 0.0) + amt
    return held, cold, names


def _whale_parties(alert, amt):
    """(from, to, share, reserve) for one amount of one alert, read from the address labels where the alert has them.

    An exchange's change and its own wallets are told apart by what reached anyone else: when less than half the amount did,
    the exchange moved its own coins, and both sides carry its name. `share` is how much of the amount the labels place with
    the side they named. `reserve` marks a transfer between an exchange's COLD STORAGE and a wallet with no name on it. A
    customer is paid from a hot wallet and pays into a deposit address; cold storage is the exchange's own, so such a move is
    listed and never counted, until somebody puts a name on the other wallet."""
    frm, to = _whale_owner(alert.get("from")), _whale_owner(alert.get("to"))
    total = float(amt.get("amount") or 0)
    ins, ins_cold, in_names = _whale_side(alert, amt.get("symbol"), "inputs")
    outs, outs_cold, out_names = _whale_side(alert, amt.get("symbol"), "outputs")
    if not total or not ins or not outs or alert.get("transaction_type", "transfer") != "transfer":
        return frm, to, 1.0, False
    f, t = exchange_house(frm["owner"]), exchange_house(to["owner"])
    if f and t:
        return frm, to, 1.0, False
    half, share = total / 2, 1.0
    if not f:
        top = max(ins, key=ins.get)
        if top and ins[top] >= sum(ins.values()) / 2:
            f, frm = top, _whale_owner(in_names[top])
    if f:
        elsewhere = sum(v for h, v in outs.items() if h != f)
        if elsewhere < half:
            return frm, _whale_owner(frm["owner"]), 1.0, False
        if not t:
            named = {h: v for h, v in outs.items() if h and h != f}
            top = max(named, key=named.get) if named else ""
            if top and named[top] >= half:
                t, to = top, _whale_owner(out_names[top])
        share = min(1.0, elsewhere / total)
    elif not t:
        named = {h: v for h, v in outs.items() if h}
        top = max(named, key=named.get) if named else ""
        if top and named[top] >= half:
            t, to = top, _whale_owner(out_names[top])
            share = min(1.0, named[top] / total)
    reserve = bool((f and not t and ins_cold.get(f, 0.0) >= ins.get(f, 0.0) / 2 > 0)
                   or (t and not f and outs_cold.get(t, 0.0) >= outs.get(t, 0.0) / 2 > 0))
    return frm, to, share, reserve


def _whale_alert_to_txns(alert):
    """Map one archive alert to the pipeline's canonical transaction dicts (one per amount)."""
    tx_hash = ""
    for u in alert.get("urls", []) or []:
        m = re.search(r"/transaction/[^/]+/([0-9a-zA-Z]+)", u)
        if m:
            tx_hash = m.group(1)
            break
    txns = []
    for amt in alert.get("amounts", []) or []:
        frm, to, share, reserve = _whale_parties(alert, amt)
        txns.append({
            "timestamp": alert.get("timestamp", 0),
            "blockchain": alert.get("blockchain", ""),
            "transaction_type": alert.get("transaction_type", "transfer"),
            "hash": tx_hash,
            "symbol": amt.get("symbol") or "?",
            "amount": float(amt.get("amount") or 0) * share if share < 1 else amt.get("amount", 0),
            "amount_usd": float(amt.get("value_usd") or 0) * share if share < 1 else amt.get("value_usd", 0),
            "from": frm,
            "to": to,
            "reserve": reserve,
            "text": alert.get("text", ""),
        })
    return txns


def _next_json_object(buf, start=0):
    """Return (parsed_object, end_index) for the first complete top-level {...} in buf,
    or (None, start_of_incomplete_object) if the buffer ends mid-object."""
    begin = buf.find("{", start)
    if begin == -1:
        return None, len(buf)
    depth = 0
    in_str = False
    esc = False
    for i in range(begin, len(buf)):
        c = buf[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(buf[begin:i + 1]), i + 1
                    except Exception:
                        return None, i + 1  # malformed object: skip past it
    return None, begin  # incomplete: caller should read more and retry from `begin`


def whale_archive_transactions(window_hours, archive_url=WHALE_ARCHIVE_URL,
                               max_decompressed_bytes=8_000_000, timeout=60):
    """Stream the newest slice of the Whale Alert public archive and return canonical
    transaction dicts for the last `window_hours`. Raises on network failure (callers
    decide whether that is fail-open or fail-closed for their stage)."""
    import gzip
    import time
    cutoff = time.time() - window_hours * 3600
    req = urllib.request.Request(archive_url, headers={"User-Agent": ua_for(archive_url)})
    txns = []
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        gz = gzip.GzipFile(fileobj=resp)
        buf = ""
        total = 0
        pos = 0
        while True:
            chunk = gz.read(65536)
            if not chunk:
                break
            total += len(chunk)
            buf = buf[pos:] + chunk.decode("utf-8", "replace")
            pos = 0
            done = False
            while True:
                obj, end = _next_json_object(buf, pos)
                if obj is None and end >= len(buf):
                    pos = len(buf)
                    break
                if obj is None:  # incomplete object at `end`; keep tail, read more
                    pos = end
                    break
                pos = end
                if (obj.get("timestamp") or 0) < cutoff:
                    done = True  # newest-first: everything after this is older
                    break
                txns.extend(_whale_alert_to_txns(obj))
            if done or total > max_decompressed_bytes:
                break
    return txns


def hours_phrase(n):
    """'1 hour', '2 hours', '3 days': a window in words, singular when it is one (Sprint 9.1: the
    liquidation window printed "last 1 hours")."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "an unknown window"
    if n >= 48 and n % 24 == 0:
        return f"{n // 24} days"
    return f"{n} hour" if n == 1 else f"{n} hours"
