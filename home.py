#!/usr/bin/env python3
"""
home.py: the home page, the five-minute read (Program 5, sections 2 and 3; Sprint 2).

Above the fold, phone first at 390, in the order of section 2 and nothing else (Sprint 9.5 names them as the
site does now): the verdict card when Bitcoin's move is graded (it is the first object, an aside and not a block),
then the tape (Bitcoin in one line), the Brief card, where Bitcoin stands (the chart card, the 200-day average),
top story checked, what was reported, the money, sentiment, moving today (top 20), today, mine:

    [verdict], tape, top, narrative, since, why, wire, outside, today, money, mood, movers, mine

JACK, 15 DECEMBER 2026: "Make sure that we got the proper number showing all the correct pricing top coins ... be aware
of things that are coming up ... that could affect the market like Fed meetings." Three blocks answer it, each the day's
own stored data: `top` (the biggest coins' prices, under Bitcoin's line; they used to be three tiles far down the page),
`outside` (stocks, the Fed's rate, inflation and the 10-year yield, macro.py) and `today`, now "Coming up" (the next ten
days' dates, then the next Fed decision, inflation report and jobs report). It used to name one next date.

The desktop at 1440 is the same blocks in two columns (left: tape to the wire; right: the
money to mine), so the DOM order is the phone order and the desktop only places it.

Every block renders from what the build hands it: the snapshot (the data contract of
October 5), its views of pulse.json and flows.json, wire.json, narrative.json and
calendar.json. Nothing here reads an endpoint; the tape's live read and the mine block's
snapshot read are the page's only runtime requests. A block with no data says what it is
waiting for in one line and invents nothing. The markets read's percentage fields are
never printed (the twins gate's rule from Sprint 1b): the tape's week is drawn from its
closes, never from a 7-day percentage.

`above_fold(...)` is pure on its arguments, so the canary renders it from fixtures.
"""

import datetime as _dt
import json
import os
import re

ABOVE_FOLD = ("tape", "top", "narrative", "since", "why", "wire", "outside", "today", "money", "mood",
              "movers", "mine")
LEFT = ABOVE_FOLD[:6]
OPTIONAL = ("outside", "today")     # drawn only when the day's data holds something for them
TOP_COINS = 12                      # the biggest coins after Bitcoin, whose price is the tape's
COIN_NAMES = {"ETH": "Ether"}       # the site's word where it is not CoinGecko's
# The Edition's cron, 23:08 UTC (crypto-news-brief.yml), said in Eastern time on the day.
EDITION_UTC = (23, 8)
# The morning read's slot, 8:15 AM Eastern. The Worker computes it in America/New_York, so it
# holds across the November 1 change to EST (the Edition's cron does not: 23:08 UTC).
MORNING_ET = (8, 15)
EMPTY_MINE = "Pins come from any coin page."
NO_CAL = "nothing scheduled"

try:
    from zoneinfo import ZoneInfo
    _ET = ZoneInfo("America/New_York")
except Exception:                                  # pragma: no cover
    _ET = _dt.timezone(_dt.timedelta(hours=-4))


def _e(s):
    """The site's own escape (site_build.esc): &, <, > and the double quote."""
    return ("" if s is None else str(s)).replace("&", "&amp;").replace("<", "&lt;") \
        .replace(">", "&gt;").replace('"', "&quot;")


def _utc(ts):
    try:
        return _dt.datetime.strptime(str(ts or "").strip(),
                                     "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
    except ValueError:
        return None


def _stamp(ts):
    import snapshot
    return snapshot.stamp_et(ts)


def _now():
    return _dt.datetime.now(_dt.timezone.utc)


def edition_time_et(now=None):
    """'7:08 PM ET', the Edition's scheduled time on the day of `now`, in Eastern."""
    now = now or _now()
    t = now.replace(hour=EDITION_UTC[0], minute=EDITION_UTC[1], second=0, microsecond=0)
    return t.astimezone(_ET).strftime("%-I:%M %p ET")


def _pctx(v, dp=2):
    return f"{v:+.{dp}f}%"


def _dir(v):
    if not isinstance(v, (int, float)) or v == 0:
        return ""
    return "up" if v > 0 else "down"


def _tn(key):
    """A destination's task name, from the one table in site_build (Sprint 6.3)."""
    import site_build as sb
    return sb.task_name(key)


def _reading(name):
    """A stored board_reading as a reader sees it (wire.reading_label): the Markets readings were renamed."""
    import wire as _w
    return _w.reading_label(name)


def _block(name, inner, label=None, cls=""):
    lab = f'<h2 class="h-h">{_e(label)}</h2>' if label else ""
    extra = f" {cls}" if cls else ""
    return f'<section class="h-b h-{name}{extra}" data-block="{name}">{lab}{inner}</section>'


def drawn(html):
    """The blocks of section 2 a page must carry, in order, given what its data let it draw: an optional block is
    expected only where the page has it. One rule for every check that reads a home."""
    return tuple(b for b in ABOVE_FOLD if b not in OPTIONAL or f'data-block="{b}"' in html)


# ---- the tape ------------------------------------------------------------------------------

def spark_points(closes, w=300, h=56, pad=3):
    """The seven-day line to scale: x evenly by close, y from the week's own low to high.
    Straight segments between published points; nothing interpolated."""
    if isinstance(closes, dict):                  # {UTC date: close}, the snapshot's shape
        closes = [closes[k] for k in sorted(closes)]
    vals = [float(c) for c in closes or [] if isinstance(c, (int, float))]
    if len(vals) < 2:
        return []
    lo, hi = min(vals), max(vals)
    rg = (hi - lo) or 1.0
    step = (w - 2 * pad) / (len(vals) - 1)
    return [(round(pad + i * step, 1), round(pad + (h - 2 * pad) * (1 - (v - lo) / rg), 1))
            for i, v in enumerate(vals)]


# THE BITCOIN CARD'S CHART (Program 7, Sprint 7.1; the week to scale since Sprint 6.2). The
# SVG keeps its own aspect (the box is CHART_W:CHART_H by CSS aspect-ratio), so a dot stays
# round and a glow stays even at every width; the viewBox is a phone's width, so the glow's
# blur (stdDeviation 4) is about 4 px where Jack judges it, at 375. Inside it: three light
# gridlines, an area fill fading from 28 percent to 0, the line 3 px in the card's direction
# color with a gaussian glow merged twice under it, the high and low CLOSE as white dots
# ringed in green and red, and today's point (the last close) as a 6 px dot on a soft halo.
# The labels sit over the SVG in percent of the box, in the mono, so they stay readable.
CHART_W, CHART_H, CHART_PAD_X, CHART_PAD_Y = 360, 132, 14, 30
ARROW = {"up": "\u25b2", "down": "\u25bc"}


def _whole(v):
    """$85,945 for the chart's labels: whole dollars from $1,000 up."""
    import site_build as sb
    return f"${v:,.0f}" if v >= 1000 else sb._price_fmt(v)


def change_html(v, cls, attrs=""):
    """A change with its own arrow and color, the same sign everywhere (color truth)."""
    d = _dir(v)
    word = {"up": "up", "down": "down"}.get(d, "unchanged")
    return (f'<span class="{cls} {d or "flat"}"{attrs} aria-label="{word} {abs(v):.2f} percent">'
            f'{ARROW.get(d, "")}{" " if d else ""}{abs(v):.2f}%</span>')


def tape_chart(week, fmt=None):
    """The week: line, fill, gridlines, the low and high close glowing on the line with their
    figures, today's point on a halo, day labels under it. "" under two closes.

    ITS OWN WINDOW, ITS OWN COLOR (Jack, 12 October 2026, 3:00 PM): the line, the fill, the
    glow and the halo take the week's direction, first close to last point, never the
    24-hour change in the badge above it. A down week draws red beside a green day."""
    import datetime as _d
    closes = (week or {}).get("closes")
    days = []
    if isinstance(closes, dict):
        keys = sorted(k for k in closes if isinstance(closes[k], (int, float)))
        days = keys
        closes = [closes[k] for k in keys]
    vals = [float(c) for c in closes or [] if isinstance(c, (int, float))]
    pts = spark_points(vals, CHART_W - 2 * CHART_PAD_X, CHART_H - 2 * CHART_PAD_Y, 0)
    if not pts:
        return ""
    pts = [(round(x + CHART_PAD_X, 1), round(y + CHART_PAD_Y, 1)) for x, y in pts]
    poly = " ".join(f"{x},{y}" for x, y in pts)
    base = CHART_H - CHART_PAD_Y + 6
    area = (f"M{pts[0][0]},{base} " + " ".join(f"L{x},{y}" for x, y in pts)
            + f" L{pts[-1][0]},{base} Z")
    lo_i, hi_i = vals.index(min(vals)), vals.index(max(vals))
    last = len(vals) - 1
    d = "up" if vals[-1] > vals[0] else "down" if vals[-1] < vals[0] else "flat"
    top, bot = CHART_PAD_Y, CHART_H - CHART_PAD_Y
    grid = "".join(f'<line class="h-grid" x1="0" x2="{CHART_W}" y1="{y:.1f}" y2="{y:.1f}"/>'
                   for y in (top, (top + bot) / 2, bot))
    lx, ly = pts[last]
    marks_svg = (f'<circle class="h-halo" cx="{lx}" cy="{ly}" r="16" fill="url(#h-halo-g)"/>'
                 f'<circle class="h-dot h-dot-hi" cx="{pts[hi_i][0]}" cy="{pts[hi_i][1]}" r="4.5"/>'
                 f'<circle class="h-dot h-dot-lo" cx="{pts[lo_i][0]}" cy="{pts[lo_i][1]}" r="4.5"/>'
                 f'<circle class="h-dot-now {d}" cx="{lx}" cy="{ly}" r="3"/>')

    def label(i, cls, word):
        x, y = pts[i]
        left = round(100 * x / CHART_W, 2)
        side = " h-k-r" if left > 70 else " h-k-l" if left < 30 else ""
        t = round(100 * y / CHART_H, 2)
        return (f'<span class="h-k {cls}{side}" style="left:{left}%;top:{t}%">'
                f'{word} <b>{_e(_whole(vals[i]))}</b></span>')
    labels = label(hi_i, "h-k-hi", "7D HIGH CLOSE") + label(lo_i, "h-k-lo", "7D LOW CLOSE")
    dl = ""
    if days and len(days) == len(pts):
        spans = []
        for (x, _y), k in zip(pts, days):
            try:
                wd = _d.date.fromisoformat(k).strftime("%a")
            except ValueError:
                wd = ""
            spans.append(f'<span style="left:{round(100 * x / CHART_W, 2)}%">{_e(wd)}</span>')
        dl = f'<div class="h-days" aria-hidden="true">{"".join(spans)}</div>'
    stop = {"up": "var(--up-line)", "down": "var(--down-line)"}.get(d, "var(--ink)")
    return (f'<div class="h-chart-w"><div class="h-chart">'
            f'<svg class="h-spark {d}" viewBox="0 0 {CHART_W} {CHART_H}" role="img" '
            f'aria-label="Bitcoin, {len(pts)} daily closes, low {_e(_whole(min(vals)))}, '
            f'high {_e(_whole(max(vals)))}">'
            f'<defs><linearGradient id="h-area-g" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" style="stop-color:{stop};stop-opacity:.28"/>'
            f'<stop offset="1" style="stop-color:{stop};stop-opacity:0"/></linearGradient>'
            f'<radialGradient id="h-halo-g"><stop offset="0" style="stop-color:{stop};'
            f'stop-opacity:.55"/><stop offset="1" style="stop-color:{stop};stop-opacity:0"/>'
            f'</radialGradient>'
            f'<filter id="h-glow" filterUnits="userSpaceOnUse" x="-20" y="-20" '
            f'width="{CHART_W + 40}" height="{CHART_H + 40}">'
            f'<feGaussianBlur in="SourceGraphic" stdDeviation="4" result="b"/>'
            f'<feMerge><feMergeNode in="b"/><feMergeNode in="b"/>'
            f'<feMergeNode in="SourceGraphic"/></feMerge></filter></defs>'
            f'{grid}<path class="h-area" d="{area}" fill="url(#h-area-g)"/>'
            f'<polyline class="h-line {d}" pathLength="1" points="{poly}" '
            f'filter="url(#h-glow)"/>'
            f'<g class="h-marks" filter="url(#h-glow)">{marks_svg}</g></svg>'
            f'{labels}</div>{dl}</div>')


def _asof_attr(ts):
    import snapshot
    return snapshot.asof_attr(ts)


def _coin_tile(name, price_html, chg, gid=None, href=""):
    d = _dir(chg) if isinstance(chg, (int, float)) else ""
    attrs = f' data-tape-chg="{gid}"' if gid else ""
    ch = change_html(chg, "h-ac", attrs) if isinstance(chg, (int, float)) else ""
    tile_attr = f' data-tile="{gid}"' if gid else ""
    label = f'<a href="{_e(href)}">{_e(name)}</a>' if href else _e(name)
    return (f'<li class="h-coin {d or "flat"}"{tile_attr}>'
            f'<span class="h-as">{label}</span>{price_html}{ch}</li>')


# ---- the top coins ------------------------------------------------------------------------

def top_coins(snap):
    """[(symbol, coin)]: the biggest coins after Bitcoin by market value, from the snapshot's Top 100. A stablecoin is left
    out: its price is a dollar by design and tells a reader nothing."""
    import snapshot
    rows = [(s, c) for s, c in (snapshot.value(snap, "coins") or {}).items()
            if s != "BTC" and not c.get("stablecoin") and isinstance(c.get("price"), (int, float))]
    rows.sort(key=lambda r: -(r[1].get("mcap_usd") or 0))
    return rows[:TOP_COINS]


def _coin_name(sym, c):
    """The name on a tile, or the ticker when the name is too long for one."""
    n = COIN_NAMES.get(sym) or str(c.get("name") or sym)
    return n if len(n) <= 9 else sym


def whole_market(snap):
    """'All crypto $1.69T, the Top 100 down 0.35% in 24 hours'. CoinGecko's own change for the whole market prints only when
    it passed the desk's check (snapshot.check_market_change); otherwise the line carries the change the desk works out
    from the Top 100 and names it. It used to say "no 24h figure" on every day the check failed."""
    import site_build as sb
    import snapshot
    cap = snapshot.value(snap, "total_cap") or {}
    if not isinstance(cap.get("usd"), (int, float)):
        return ""
    chg, own = cap.get("chg_24h_pct"), cap.get("top100_chg_24h_pct")
    tail = ""
    if isinstance(chg, (int, float)):
        tail = f' {change_html(chg, "h-ac")} 24h'
    elif isinstance(own, (int, float)):
        tail = f' &middot; the Top 100 together {change_html(own, "h-ac")} 24h'
    return f'All crypto <b>{_e(sb.fmt_usd(cap["usd"]))}</b>{tail}'


def coins(snap):
    """TOP COINS: the price and the 24-hour change of the twelve biggest coins after Bitcoin, a tile each, every tile a link
    to its coin's page. The tape's script reads a live price into each one, in the one request it already makes."""
    import site_build as sb
    rows = top_coins(snap)
    if not rows:
        return _block("top", '<p class="h-wait">Waiting for the snapshot\'s Top 100.</p>', "Top coins")
    tiles = "".join(_coin_tile(_coin_name(s, c),
                               f'<span class="h-ap"{_tape_attr(c)}>{_e(sb._price_fmt(c["price"]))}</span>',
                               c.get("chg_24h_pct"), c.get("id"), "/coins/" + sb._coin_slug(dict(c, symbol=s)))
                    for s, c in rows)
    foot = " &middot; ".join(x for x in (whole_market(snap), '<a href="/pulse/prices">All 100 prices</a>') if x)
    return _block("top", f'<ul class="h-coins">{tiles}</ul><p class="h-allc">{foot}</p>', "Top coins")


def _tape_attr(c):
    return f' data-tape="{_e(c["id"])}"' if c.get("id") else ""


def _tape_parts(snap):
    """(btc, d, chg, asof, read) for the tape: Bitcoin's snapshot entry, its 24-hour direction, the change,
    the coins' stamp and the coins' read time. None when the snapshot has no Bitcoin price."""
    import snapshot
    btc = snapshot.coin(snap, "BTC")
    if not isinstance(btc.get("price"), (int, float)):
        return None
    chg = btc.get("chg_24h_pct")
    d = _dir(chg) if isinstance(chg, (int, float)) else ""
    read = ((snap.get("fields") or {}).get("coins") or {}).get("read_utc")
    asof = _stamp(read) or snap.get("stamp_et") or ""
    return btc, d, chg, asof, read


def tape(snap):
    """BITCOIN IN ONE LINE (Sprint 9.5, AUDIT.md 3.4 move 1): the price, the 24-hour change and the live
    stamp, and nothing else. The card with the week's chart, the 24-hour range and the other coins is
    bitcoin_card(), drawn under "Where Bitcoin stands", so the verdict card is the home's first object and
    Bitcoin's price no longer takes the first screen."""
    import site_build as sb
    parts = _tape_parts(snap)
    if parts is None:
        return _block("tape", '<p class="h-wait">The tape is waiting for the snapshot\'s '
                              'Bitcoin price (CoinGecko /coins/markets).</p>')
    btc, d, chg, asof, read = parts
    # COLOR TRUTH: the price and the badge take one sign, the 24-hour change printed beside the price.
    chg_html = (change_html(chg, "h-badge", ' data-tape-chg="bitcoin"')
                if isinstance(chg, (int, float)) else "")
    inner = (f'<p class="h-bline {d or "flat"}" data-btc-line>'
             f'<span class="h-name">Bitcoin</span>'
             f'<span class="h-px {d or "flat"}" data-tape="bitcoin">{_e(sb._price_fmt(btc["price"]))}</span>'
             f'{chg_html}<span class="h-w">24h</span></p>'
             f'<p class="h-live" id="tapeLive" data-built="{_e(asof)}"{_asof_attr(read)}>as of {_e(asof)}</p>'
             f'{eth_line(snap)}')
    return _block("tape", inner)


def eth_line(snap):
    """ETHER IN ONE LINE (Sprint 9.5b, the desktop board): the same line Bitcoin has, from the Board's own Ether
    reading (the snapshot's coins, CoinGecko /coins/markets), at 1280 pixels and up only. It is the one element 9.5b
    adds to the home, and it is marked data-wide: under 1280 it is display:none, so the 375 layout, the text a reader
    meets and the accessibility tree are Sprint 9.5's. From 1280 the Ether tile under "Where Bitcoin stands" is the one
    hidden instead, so Ether's price prints once at every width.

    SOURCED AND STAMPED: it names the source the Board names for the coins, and it sits in the tape block under the
    one stamp the Board has (the coins' read time, Jack, 7 October): that stamp is drawn below both lines and the
    tape's script writes the new price's time into it when one lands, which covers this line too, because this
    line's price and change carry the same data-tape attributes the script reads. Nothing is invented: no Ether price
    is no line, and no 24-hour change is a price with no change, never a zero."""
    import site_build as sb
    import snapshot
    eth = snapshot.coin(snap, "ETH")
    if not isinstance(eth.get("price"), (int, float)):
        return ""
    chg = eth.get("chg_24h_pct")
    chg_html = (change_html(chg, "h-badge", ' data-tape-chg="ethereum"')
                if isinstance(chg, (int, float)) else "")
    src = str(((snap.get("fields") or {}).get("coins") or {}).get("source") or "").split(" ")[0]
    tail = " \u00b7 ".join(x for x in (["24h"] if chg_html else []) + ([_e(src)] if src else []))
    tail_html = f'<span class="h-w">{tail}</span>' if tail else ""
    return (f'<p class="h-bline h-eline" data-eth-line data-wide>'
            f'<span class="h-name">Ether</span>'
            f'<span class="h-px" data-tape="ethereum">{_e(sb._price_fmt(eth["price"]))}</span>'
            f'{chg_html}{tail_html}</p>')


def bitcoin_card(snap):
    """The Bitcoin card that used to open the home, now under "Where Bitcoin stands": the week's chart and the
    24-hour high and low. The price and its change print once, on the tape's line; the other coins are coins()."""
    import site_build as sb
    import snapshot
    parts = _tape_parts(snap)
    if parts is None:
        return ""
    btc, d, chg, asof, read = parts
    week = (snapshot.value(snap, "week") or {}).get("BTC") or {}
    chart = tape_chart(week, sb._price_fmt)
    # THE 24-HOUR HIGH AND LOW, named for their window (13 October 2026). The chart's HIGH and LOW
    # are the week's daily closes and say "7D"; the 24-hour pair is the snapshot's own field, the
    # one the coin page's 1D chart prints, and absent (not guessed) when the snapshot lacks it.
    hl24 = ""
    if isinstance(btc.get("high_24h"), (int, float)) and isinstance(btc.get("low_24h"), (int, float)):
        hl24 = (f'<p class="h-hl24" data-hl24>24h high <b>{_e(_whole(btc["high_24h"]))}</b>'
                f' \u00b7 low <b>{_e(_whole(btc["low_24h"]))}</b></p>')
    inner = (f'<div class="h-btc {d or "flat"}" data-btc-card>'
             f'{hl24}{chart}</div>'
             f'<p class="h-board">Readings below are as of {_e(_board_stamp(snap) or asof)}.'
             f'{_e(__import__("snapshot").older_note(snap))}</p>')
    return inner


# ---- the narrative band -------------------------------------------------------------------

def band_line(narr, snap=None):
    """(line, readings, replaced). The band's sentence never quotes a change (Program 6.2,
    enforced in Sprint 7.1): a stored line that carries a percentage is replaced at render
    by the clause table's line, written from the snapshot the tape prints, so its words
    ("drifting higher") cannot disagree with the tape either."""
    import narrative as _n
    narr = narr or {}
    line = str(narr.get("line") or "").strip()
    import phrases
    if line and (_n.quotes_change(line) or phrases.has_old_name(line)):
        r = _n.readings(snap) if snap else (narr.get("readings") or {})
        return _n.table_line(r, narr.get("wire_top3") or []), r, True
    return line, narr.get("readings"), False


_SLOT_NAMES = (("morning", "MORNING"), ("midday", "MIDDAY"), ("afternoon", "MIDDAY"), ("evening", "EVENING"))


def brief_name(ed):
    """'EVENING BRIEF · SUNDAY': the Brief it actually is, by its slot and its day (NAMES.md section 4:
    The Brief, with Morning Brief and Evening Brief for the two editions). A morning read
    (morning.json) carries its own date and is always the Morning Brief. A slot the file does not name
    prints 'THE BRIEF · SUNDAY'."""
    if not ed:
        return "THE BRIEF"
    slug = str(ed.get("slug") or ed.get("id") or "")
    slot = "MORNING" if ed.get("morning") else next((w for k, w in _SLOT_NAMES if k in slug), "")
    try:
        day = _dt.date.fromisoformat(str(ed.get("date") or ed.get("date_et"))[:10]).strftime("%A").upper()
    except ValueError:
        day = ""
    head = f"{slot} BRIEF" if slot else "THE BRIEF"
    return head + (f" \u00b7 {day}" if day else "")


def next_slot(now=None):
    """('morning'|'evening', 'this morning at 8:15 AM ET' | 'tonight at 7:08 PM ET' | 'tomorrow
    at 8:15 AM ET'): the next slot off the clock in Eastern. ONE function for the Brief card and
    the daily answer, so the two can never name different next slots (Sprint 8.1)."""
    now = (now or _now()).astimezone(_ET)
    morning = now.replace(hour=MORNING_ET[0], minute=MORNING_ET[1], second=0, microsecond=0)
    # the Edition's cron is fixed in UTC, so its Eastern wall time moves with DST
    evening = _dt.datetime(now.year, now.month, now.day, EDITION_UTC[0], EDITION_UTC[1],
                           tzinfo=_dt.timezone.utc).astimezone(_ET)
    mt = morning.strftime("%-I:%M %p ET")
    if now < morning:
        return "morning", f"this morning at {mt}"
    if now < evening:
        return "evening", f"tonight at {evening.strftime('%-I:%M %p ET')}"
    return "morning", f"tomorrow at {mt}"


def next_brief(ed, now=None):
    """The real next slot, read off the clock in Eastern: 'Next Brief this morning at 8:15 AM
    ET', 'tonight at 7:08 PM ET' or 'tomorrow at 8:15 AM ET'. Two slots a day: the morning
    read (MORNING_ET, the Worker's) and the Edition (EDITION_UTC, the cron's)."""
    return f"Next Brief {next_slot(now)[1]}"


def usable_morning(morning, ed, now=None):
    """The morning read, when it is today's (Eastern) and no later Edition has superseded
    it; else None, and the card falls back to the last Edition with its honest label."""
    if not morning or not morning.get("headline") or not morning.get("sentences"):
        return None
    now = (now or _now()).astimezone(_ET)
    if str(morning.get("date_et") or "") != now.date().isoformat():
        return None
    mu, eu = _utc(morning.get("published_utc")), _utc((ed or {}).get("published_utc"))
    if mu is None or (eu is not None and eu >= mu):
        return None
    # HOTFIX 9.9h: a stored sentence that calls Markets by its old name is withheld, as a sentence the copy law refuses is cut
    # (the part is not the whole). The sentences left are printed exactly as stored; nothing is reworded (J-10).
    import phrases
    kept = [s for s in morning["sentences"] if not phrases.has_old_name(s)]
    if not kept:
        return None
    return dict(morning, sentences=kept, morning=True, date=morning.get("date_et"))


def brief_is_today(ed, now=None):
    """True when the Edition was published on the ET day of `now`, its date is that day, and its article slug carries the
    same date (the badge's weekday and the linked article cannot disagree)."""
    import re
    pu = _utc((ed or {}).get("published_utc"))
    if pu is None:
        return False
    day = (now or _now()).astimezone(_ET).date()
    d = str((ed or {}).get("date") or "")[:10]
    m = re.search(r"\d{4}-\d{2}-\d{2}", str((ed or {}).get("slug") or ""))
    return (pu.astimezone(_ET).date() == day and d == day.isoformat()
            and (m is None or m.group(0) == d))


def last_brief_note(ed, now=None):
    """'Last night's Brief, 7:16 PM ET': said whenever the Brief on the card is not today's."""
    pu = _utc((ed or {}).get("published_utc"))
    if pu is None:
        return ""
    now = (now or _now()).astimezone(_ET)
    t = pu.astimezone(_ET)
    if t.date() >= now.date():
        return ""
    word = "Last night's Brief" if t.hour >= 17 and t.date() == now.date() - _dt.timedelta(days=1) \
        else "An earlier Brief"
    return f"{word}, {t.strftime('%-I:%M %p ET')}"


def _brief_title(ed):
    t = str((ed or {}).get("title") or "")
    for pre in ("The Evening Brief:", "The Morning Brief:", "The Midday Update:",
                "The Midday Brief:", "The Afternoon Brief:"):
        if t.startswith(pre):
            return t[len(pre):].strip()
    return t


# PROGRAM 8, SPRINT 8.1: one line under the Brief card sends a reader to the daily answer.
TODAY_LINK = '<p class="h-today"><a href="/today/">Why it moved &rarr;</a></p>'


def _cites(html_text, date_et):
    """Sprint 9.4 (AUDIT.md 3.2, "Linked"): the morning Brief cites the Big movers it mentions (movers.cite, no
    model call); fails open to the text as it was."""
    try:
        import movers
        return movers.cite(html_text, str(date_et or "")[:10])
    except Exception:                                             # noqa: BLE001
        return html_text


def narrative_band(narr, snap, ed=None, now=None, morning=None):
    """THE BRIEF CARD (Program 7, Sprint 7.1; the morning edition, Sprint 7.2): the edition by
    name and day, its headline, the narrative sentence (never quoting a change), and when the
    next Brief is due. In the morning the card holds the morning read when it ran; when it did
    not, it holds last night's Brief and says so with its time."""
    now = now or _now()
    m = usable_morning(morning, ed, now)
    # SPRINT A, A3: NEVER FILL A SLOT WITH OLD TEXT. The card holds today's Brief or nothing: the morning read of this ET
    # day, or an Edition published on this ET day whose badge weekday (its date) is its linked article's date. An earlier
    # Brief under today's masthead is not drawn; the data lead says what the day's numbers say.
    if not m and not brief_is_today(ed, now):
        # the slot keeps only what is true now: when the next Brief is due, and the way to the day's answer
        return _block("narrative", f'<p class="h-next">{_e(next_brief(None, now))}</p>' + TODAY_LINK, cls="h-band")
    if m:
        eye = f'<p class="h-eye">{_e(brief_name(m))}</p>'
        head = f'<h2 class="h-bt">{_e(m.get("headline"))}</h2>'
        # C-DONE point 3 (25 November 2026): THE ONE LINE FIRST. The card stood 504 px tall at 375 with the morning read on
        # it and pushed the movers under the fold. It opens on the read's one line; the long read follows, and on a phone
        # sits behind "The full read" (a checkbox and its label, no script, the pattern the tables use). Every sentence
        # stays on the page.
        full = f'<p class="h-nline h-nbody">{_cites(_e(" ".join(m.get("sentences") or [])), m.get("date_et"))}</p>'
        line = (m.get("line") or "").strip()
        body = (f'<p class="h-nline h-nsum">{_e(line)}</p>'
                f'<input type="checkbox" class="h-ncb" id="h-nfull">'
                f'<label class="h-nmore" for="h-nfull">The full read</label>' + full) if line else full
        stamp = f'Written {_e(m.get("published_et") or "")}.'
        return _block("narrative", eye + head + body
                      + f'<p class="h-nsmall">{stamp}</p>'
                      + f'<p class="h-next">{_e(next_brief(m, now))}</p>' + TODAY_LINK, cls="h-band")
    eye = f'<p class="h-eye">{_e(brief_name(ed))}</p>'
    head = (f'<h2 class="h-bt"><a href="/articles/{_e(ed.get("slug"))}.html">'
            f'{_e(_brief_title(ed))}</a></h2>' if ed else "")
    last = last_brief_note(ed, now)
    last_html = f'<p class="h-nsmall h-nlast">{_e(last)}</p>' if last else ""
    nxt = f'<p class="h-next">{_e(next_brief(ed, now))}</p>'
    line, _r, replaced = band_line(narr, snap)
    if replaced:
        narr = dict(narr, readings=_r, written_et=snap.get("stamp_et") or "")
    stamp = _board_stamp(snap)
    if not line:
        return _block("narrative", eye + head + last_html
                      + f'<p class="h-nsmall">Markets as of {_e(stamp)}.</p>' + nxt + TODAY_LINK,
                      cls="h-band")
    # the small line names the readings the sentence was written from and prints none of
    # their figures (Sprint 6.2): each prints once on the page, Bitcoin's day change on the
    # tape only. A record with no readings stored keeps no small line rather than print the
    # stored one, which carries the figures.
    small = ""
    if narr.get("readings"):
        try:
            import narrative as _n
            small = _n.band_names(narr["readings"])
        except Exception:
            small = ""
    when = narr.get("written_et") or ""
    tail = f" ({when})" if when and small else ""
    return _block("narrative", eye + head + last_html + f'<p class="h-nline">{_e(line)}</p>'
                  + (f'<p class="h-nsmall">{_e(small)}{_e(tail)}.</p>' if small else "")
                  + nxt + TODAY_LINK, cls="h-band")


# ---- since yesterday ----------------------------------------------------------------------

def gap_bar(gap):
    """The distance from the 200-day average as a 12 px bar: green with a green glow above
    it, red with a red glow below. The scale runs from the average to 25 percent, or to the
    next 5 past the gap when it is wider, and both ends are printed."""
    import math
    d = "up" if gap >= 0 else "down"
    scale = max(25, int(math.ceil(abs(gap) / 5.0)) * 5)
    w = round(100 * min(abs(gap), scale) / scale, 1)
    word = "above" if gap >= 0 else "below"
    return (f'<span class="h-gap {d}" role="img" aria-label="{abs(gap):.1f} percent {word} '
            f'the 200-day average, on a scale to {scale} percent">'
            f'<span class="h-gap-t"><i style="width:{w}%"></i></span>'
            f'<span class="h-gap-e"><span>200-day average</span><span>bar scale ends at {scale}%</span></span>'
            f'</span>')


def since(pulse, deltas, card=""):
    """Where Bitcoin stands (Sprint 6.2; Sprint 9.5): the card that used to open the page (the week's chart,
    the 24-hour range, the other coins), then Bitcoin against its 200-day average, then what the week came
    to, then Bitcoin's share of the whole market. No day change here: Bitcoin's prints on the tape's line
    only, the whole market's beside the other coins, and Fear & Greed's in the sentiment block."""
    import site_build as sb
    import snapshot
    rows = []
    btc = sb._btc(pulse) or {}
    px, sma = btc.get("price"), btc.get("sma200")
    gap = snapshot.sma200_gap(px, sma)   # B2: the one gap
    if gap is not None:
        thru = sb._series_stamp(btc, pulse, html=False)
        thru = f' <span class="h-thru">({_e(thru)})</span>' if thru else ""
        rows.append(f'<li>Bitcoin is <span class="h-d">{abs(gap):.1f}%</span> '
                    f'{"above" if gap >= 0 else "below"} its 200-day average of '
                    f'<span class="h-d">{_e(sb._price_fmt(sma))}</span>{thru}.'
                    f'{gap_bar(gap)}</li>')
    # THE WEEK IN ONE FIGURE (16 December 2026; Jack: "for a weekly standpoint"). The chart above is the week, and no number
    # on the page said what it came to. It is the stored closes' own week (snapshot.series_windows), the figure the desk's
    # text prints and the same series as the chart and the 200-day, so the line above dates it. Never the rolling seven days
    # of /coins/markets, which ends at the read: the two were 1.4 points apart on December 15.
    wk = btc.get("series_chg_7d_pct")
    if isinstance(wk, (int, float)):
        came = ("level" if round(abs(wk), 1) == 0 else
                f'{"up" if wk > 0 else "down"} <span class="h-d">{abs(wk):.1f}%</span>')
        rows.append(f'<li>Over the past week Bitcoin is {came}, by its daily closes.</li>')
    mkt = (pulse or {}).get("market") or {}
    dom = mkt.get("btc_dominance_pct")
    if isinstance(dom, (int, float)):
        rows.append(f'<li>Bitcoin is <span class="h-d">{dom:.1f}%</span> of the whole '
                    f'market.</li>')
    if not rows:
        return _block("since", card + '<p class="h-wait">Waiting for the 200-day and dominance readings.</p>',
                      "Where Bitcoin stands")
    return _block("since", card + f'<ul class="h-since">{"".join(rows)}</ul>', "Where Bitcoin stands")


# ---- the why and the wire -----------------------------------------------------------------

def _wire_items(wire):
    return [w for w in ((wire or {}).get("items") or []) if w.get("line")]


def why(wire, now=None):
    note = (wire or {}).get("checked") or {}
    items = {w.get("id"): w for w in _wire_items(wire)}
    if wire is None:
        return _block("why", f'<p class="h-wait">The day\'s checked note arrives with the '
                             f'Edition at {_e(edition_time_et(now))}.</p>', "Top story, checked")
    w = items.get(note.get("id")) if note else None
    if not note or not w:
        return _block("why", '<p class="h-wait">No wire item cleared the checks today, so '
                             'there is no checked note.</p>', "Top story, checked")
    src = note.get("source") or ((w.get("links") or [{}])[0]).get("url") or ""
    reads = (f'<p class="h-reads">Related data: {_e(_reading(w["board_reading"]))}</p>'
             if w.get("board_reading") else "")
    link = (f' <a href="{_e(src)}" rel="noopener">The source</a>' if src else "")
    return _block("why", f'<p><span class="badge verified">{_e(note.get("badge"))}</span></p>'
                         f'<h3 class="h-why-h">{_e(w["line"])}</h3>'
                         f'<p class="h-why-p">{_e(note.get("says"))} '
                         f'{_e(note.get("unconfirmed"))}{link}</p>{reads}',
                  "Top story, checked")


def _top_story_id(wire):
    """The wire id the Top story card prints (why() draws a card only when the checked note names a listed item), else None."""
    note = (wire or {}).get("checked") or {}
    nid = note.get("id")
    return nid if nid and any(w.get("id") == nid for w in _wire_items(wire)) else None


def wire_top(wire, cadence, now=None, skip_id=None):
    import wire as _w
    head = f'<p class="h-cad">{_e(cadence)}</p>' if cadence else ""
    if wire is None:
        return _block("wire", head + f'<p class="h-wait">The day\'s wire arrives with the '
                                     f'Edition at {_e(edition_time_et(now))}.</p>',
                      "What was reported")
    note = (wire or {}).get("checked") or {}
    # SPRINT A (Nov 7 audit): nothing twice. On the home the item the Top story card prints is not listed again here
    items = [w for w in _wire_items(wire) if not (skip_id and w.get("id") == skip_id)][:5]
    rows = []
    for w in items:
        links = w.get("links") or []
        lead = links[0] if links else {}
        checked = bool(note) and note.get("id") == w.get("id")
        mark = (f'<span class="badge verified">{_e(note.get("badge"))}</span>' if checked
                else '<span class="h-wm">Reported</span>')
        n = int(w.get("source_count") or 0)
        bits = []
        if w.get("board_reading"):
            bits.append(f'Related data: {_e(_reading(w["board_reading"]))}')
        bits.append(f'{n} source{"" if n == 1 else "s"}')
        if w.get("primary"):
            bits.append('<span class="h-prim">Primary source</span>')
        if lead.get("url"):
            bits.append(f'<a href="{_e(lead["url"])}" rel="noopener">'
                        f'{_e(lead.get("outlet") or "Source")}</a>')
        rows.append(f'<li class="h-wi">{mark}<span class="h-wl">{_e(w["line"])}</span>'
                    f'<span class="h-wmeta">{" &middot; ".join(bits)}</span></li>')
    what = (wire or {}).get("what_a_wire_line_is") or _w.WHAT_A_WIRE_LINE_IS
    body = (f'<ol class="h-wire">{"".join(rows)}</ol>' if rows else
            '<p class="h-wait">The wire has no items today.</p>')
    # SPRINT 8.1: the block carries ITS OWN time. The morning run re-ranks the wire with the
    # deterministic desk editor and wire.refresh stamps refreshed_et; the block used to print
    # ranked_et only, the Edition's time, so the 8:18 AM build read "Ranked 7:14 PM ET on Oct 13".
    ranked, refreshed = (wire or {}).get("ranked_et"), (wire or {}).get("refreshed_et")
    st = (f'<p class="h-st">Re-ranked {_e(refreshed)}</p>' if refreshed and refreshed != ranked
          else f'<p class="h-st">Ranked {_e(ranked)}</p>' if ranked else "")
    return _block("wire", head + body + f'<p class="h-what">{_e(what)}</p>' + st,
                  "What was reported")


# ---- the money and the mood ---------------------------------------------------------------

def _field(snap, name):
    """(value, source, stamp). THE BOARD'S STAMP IS ITS FRESHEST READ (Jack, 24 November 2026, replacing the one
    oldest stamp of 7 October): a tile read with the Board's fresh group carries the Board's stamp, and a tile whose
    field was carried from an earlier run carries its own read time, so one refused source ages its own tile and
    nothing else (snapshot.field_stamp)."""
    f = ((snap or {}).get("fields") or {}).get(name) or {}
    if not f:
        return None, "", ""
    import snapshot
    return f.get("value"), f.get("source") or "", snapshot.field_stamp(snap, name)


def _board_stamp(snap):
    """The Board's stamp: its fresh read (C-DONE point 1); the oldest read when the snapshot predates the field."""
    return (snap or {}).get("fresh_et") or (snap or {}).get("stamp_et") or ""


def cadence(now=None):
    """'8:15 AM ET and 6:08 PM ET': when the desk refreshes the Board, read from the schedule next_slot reads
    (MORNING_ET, the Worker's morning slot; EDITION_UTC, the evening dispatch, said in Eastern time on the day)."""
    now = (now or _now()).astimezone(_ET)
    morning = now.replace(hour=MORNING_ET[0], minute=MORNING_ET[1], second=0, microsecond=0)
    evening = _dt.datetime(now.year, now.month, now.day, EDITION_UTC[0], EDITION_UTC[1],
                           tzinfo=_dt.timezone.utc).astimezone(_ET)
    return f"{morning.strftime('%-I:%M %p ET')} and {evening.strftime('%-I:%M %p ET')}"


SLOT_GRACE_MIN = 45        # a slot's run fetches, writes and builds; its read is on the page inside this


def fresh_window_hours(now=None):
    """The longest stretch the schedule leaves between two refreshes, plus the run's own time: the evening slot to
    the next morning's. A Board older than this has missed a slot; inside it the Board is as fresh as the desk
    promises, and the stale banner stays off."""
    now = (now or _now()).astimezone(_ET)
    morning = now.replace(hour=MORNING_ET[0], minute=MORNING_ET[1], second=0, microsecond=0)
    evening = _dt.datetime(now.year, now.month, now.day, EDITION_UTC[0], EDITION_UTC[1],
                           tzinfo=_dt.timezone.utc).astimezone(_ET)
    day = (evening - morning).total_seconds() / 3600.0
    return max(day, 24.0 - day) + SLOT_GRACE_MIN / 60.0


def _tile(fn, *a):
    """A tile builder's output, or "" when its reading is absent."""
    try:
        return fn(*a) or ""
    except KeyError:
        return ""


def t_etf(snap, pulse):
    import site_build as sb
    import tile
    etf, src, st = _field(snap, "etf_flows")
    b = (etf or {}).get("btc") or {}
    net = b.get("latest_net_usd_m")
    if not isinstance(net, (int, float)) or not st:
        return ""
    fig = (f"{'+' if net > 0 else '-' if net < 0 else ''}{sb.fmt_usd(abs(net) * 1e6)}"
           if net else "flat")
    rec = [r for r in ((((pulse or {}).get("etf_flows") or {}).get("btc") or {})
                       .get("recent") or []) if isinstance(r.get("net_usd_m"), (int, float))]
    word = "inflow" if net > 0 else "outflow" if net < 0 else "flat"
    if len(rec) >= 2:
        pm = rec[-2]["net_usd_m"]
        pw = "in" if pm > 0 else "out" if pm < 0 else "flat"
        since_t = (f"Net {word}; the session before was {sb.fmt_usd(abs(pm) * 1e6)} {pw}"
                   if pm else f"Net {word}; the session before was flat")
    else:
        since_t = f"Net {word}; no session before it on record"
    day = sb.us_date(b.get("latest_date")) or b.get("latest_date")
    return tile.render("etf-net", fig, direction=_dir(net),
                       window=f"spot Bitcoin ETFs, net, one trading day, {day}", since=since_t,
                       source=src.split(" (")[0], stamp=st)


def t_float(snap, deltas):
    import site_build as sb
    import tile
    stv, src, st = _field(snap, "stablecoin_float")
    if not isinstance((stv or {}).get("total_usd"), (int, float)) or not st:
        return ""
    d = (deltas.get("stables") or {}).get("pct")
    since_t = (f"{'Up' if d > 0 else 'Down' if d < 0 else 'Level'} {abs(d):.2f}% since "
               f"yesterday" if isinstance(d, (int, float)) else "First reading")
    return tile.render("stablecoin-float", sb.fmt_usd(stv["total_usd"]),
                       window="all stablecoins, now",
                       since=since_t, source=src.split(" ")[0], stamp=st)


def t_whale(snap, flows):
    import site_build as sb
    import tile
    wv, src, st = _field(snap, "whale_net")
    if not isinstance((wv or {}).get("net_usd"), (int, float)) or not st \
            or not sb._flows_have_data(flows):
        return ""
    amt, words, cls = sb.flow_words(wv["net_usd"])
    # flows.json keeps weekly history, not a daily record, so there is no yesterday to
    # compare with, and the tile says so rather than pass a week off as a day.
    return tile.render("whale-net", amt, direction=cls,
                       window=f"{sb._win_phrase(wv.get('window_hours', 24))}, all coins",
                       since=f"Net {words}; first reading",
                       source="Whale Alert", stamp=st)


def _funding_hist(pulse):
    for a in (((pulse or {}).get("leverage") or {}).get("assets") or []):
        if a.get("symbol") == "BTC":
            return [h for h in a.get("funding_history_pct") or []
                    if isinstance(h, (int, float))]
    return []


def _funding_since(word, pulse):
    hist = _funding_hist(pulse)
    if len(hist) >= 4:
        return f"{word.capitalize()}; {_fund(hist[-4])} a day earlier"
    return f"{word.capitalize()}; no settlement a day back on record"


def _fund(v):
    import snapshot
    return snapshot.fmt_funding(v)


def t_funding(snap, pulse):
    import narrative
    import tile
    fund, src, st = _field(snap, "funding")
    f = (fund or {}).get("BTC") or {}
    v = f.get("funding_8h_pct")
    if not isinstance(v, (int, float)) or not st:
        return ""
    return tile.render("funding", _fund(v), label="Funding, per 8 hours",
                       window="Bitcoin perpetual, current 8-hour period",
                       since=_funding_since(narrative.funding_band(v), pulse),
                       source=f.get("venue") or "OKX", stamp=st)


def t_leverage(snap, pulse):
    """The Board's Leverage tile (K-5): Bitcoin's funding rate, annualized."""
    import narrative
    import tile
    fund, src, st = _field(snap, "funding")
    f = (fund or {}).get("BTC") or {}
    ann, v = f.get("funding_annual_pct"), f.get("funding_8h_pct")
    if not isinstance(ann, (int, float)) or not isinstance(v, (int, float)) or not st:
        return ""
    return tile.render("funding", _fund(ann), label="Funding rate, annualized",
                       window=f"Bitcoin perpetual, {_fund(v)} per 8 hours, annualized",
                       since=_funding_since(narrative.funding_band(v), pulse),
                       source=f.get("venue") or "OKX", stamp=st)


def t_oi(snap, deltas):
    import site_build as sb
    import tile
    oi, src, st = _field(snap, "open_interest")
    o = (oi or {}).get("BTC") or {}
    if not isinstance(o.get("usd"), (int, float)) or not st:
        return ""
    venue = o.get("venue") or "OKX"
    d = (deltas.get("leverage") or {}).get("pct")
    pv = (deltas.get("leverage") or {}).get("btc_prev_usd")
    if isinstance(d, (int, float)):
        return tile.render(
            "open-interest", f"{d:+.2f}%", label="Open interest change",
            window=f"since yesterday's close, five coins on {venue}",
            # B3: which figure is current and which is prior
            since=(f"Bitcoin {sb.fmt_usd(o['usd'])} open now, {sb.fmt_usd(pv)} at yesterday's close"
                   if isinstance(pv, (int, float)) and pv else f"Bitcoin {sb.fmt_usd(o['usd'])} open now"),
            source=venue, stamp=st)
    return tile.render(
        "open-interest", sb.fmt_usd(o["usd"]), label="Open interest",
        window=f"Bitcoin perpetuals on {venue}, now",
        since="First reading", source=venue, stamp=st)


def t_fng(snap, deltas):
    import site_build as sb
    import tile
    fg, src, st = _field(snap, "fear_greed")
    if not isinstance((fg or {}).get("value"), (int, float)) or not st:
        return ""
    val = fg["value"]
    fd = deltas.get("fng") or {}
    word = sb._fng_band(val)
    since_t = (f"{word}; {fd['prev']:g} yesterday" if isinstance(fd.get("prev"), (int, float))
               else f"{word}; first reading")
    return tile.render("fear-greed", f"{val:g}", window="today",
                       since=since_t, source="alternative.me", stamp=st)


def t_bitcoin(snap, pulse, deltas):
    """The Board's Bitcoin tile: the snapshot's price, its 24 hours, and the 200-day from
    the stored series with that series' through date (ruling 2b, 6 October)."""
    import site_build as sb
    import snapshot
    import tile
    c = snapshot.coin(snap, "BTC")
    st = snapshot.field_stamp(snap, "coins")         # the prices' own read when they were carried (C-DONE point 1)
    if not isinstance(c.get("price"), (int, float)) or not st:
        return ""
    btc = sb._btc(pulse) or {}
    d = (deltas.get("bitcoin") or {}).get("pct")
    since_t = (f"{'Up' if d > 0 else 'Down' if d < 0 else 'Level'} {abs(d):.2f}% since "
               f"yesterday's close" if isinstance(d, (int, float))
               else "First reading")
    ch = c.get("chg_24h_pct")
    win = "24 hours"
    sma = btc.get("sma200")
    gap = snapshot.sma200_gap(c.get("price"), sma)   # B2: the one gap
    if gap is not None:
        since_t += f"; {abs(gap):.1f}% {'above' if gap >= 0 else 'below'} its 200-day average"
        thru = sb._series_stamp(btc, pulse, html=False)
        if thru:
            win += f"; 200-day from {thru}"
    return tile.render("bitcoin", sb._price_fmt(c["price"]),
                       change=ch if isinstance(ch, (int, float)) else None,
                       since_change=d, window=win,
                       since=since_t, source="CoinGecko", stamp=st)


def t_cap(snap, deltas):
    import site_build as sb
    import tile
    cap, src, st = _field(snap, "total_cap")
    if not isinstance((cap or {}).get("usd"), (int, float)) or not st:
        return ""
    dom = (snapshot_value(snap, "dominance") or {}).get("btc_pct")
    d = (deltas.get("market") or {}).get("pct")
    since_t = (f"{'Up' if d > 0 else 'Down' if d < 0 else 'Level'} {abs(d):.2f}% since "
               f"yesterday's close" if isinstance(d, (int, float))
               else "First reading")
    if isinstance(dom, (int, float)):
        since_t += f"; Bitcoin is {dom:.1f}% of it"
    ch = cap.get("chg_24h_pct")
    if cap.get("chg_state") == "unchecked":
        since_t += ("; the 24-hour change is not printed: the source's figure disagreed with "
                    "Bitcoin, Ether and the Top 100")
    return tile.render("total-cap", sb.fmt_usd(cap["usd"]),
                       change=ch if isinstance(ch, (int, float)) else None,
                       since_change=d, window="every coin, 24 hours",
                       since=since_t, source="CoinGecko", stamp=st)


def t_fee(snap, deltas):
    import tile
    nw, src, st = _field(snap, "network_fee")
    fee = (nw or {}).get("fastest_fee")
    if not isinstance(fee, (int, float)) or not st:
        return ""
    nd = deltas.get("network") or {}
    pts = nd.get("points")
    since_t = ("First reading" if pts is None else
               "Unchanged since yesterday" if pts == 0 else
               f"{'Up' if pts > 0 else 'Down'} {abs(pts):g} sat/vB since yesterday")
    return tile.render("network-fee", f"{fee:g} sat/vB", window="next block, fastest rate",
                       since=since_t, source="mempool.space", stamp=st)


def snapshot_value(snap, name):
    import snapshot
    return snapshot.value(snap, name)


def c_etf(snap):
    import site_build as sb
    import tile
    etf, src, st = _field(snap, "etf_flows")
    b = (etf or {}).get("btc") or {}
    net = b.get("latest_net_usd_m")
    if not isinstance(net, (int, float)):
        return ""
    fig = (f"{'+' if net > 0 else '-' if net < 0 else ''}{sb.fmt_usd(abs(net) * 1e6)}"
           if net else "flat")
    day = sb.us_date(b.get("latest_date")) or b.get("latest_date") or ""
    return tile.card("etf-net", fig, f"spot Bitcoin ETFs, net \u00b7 one trading day, {day} \u00b7 {src.split(' (')[0]}",
                     direction=_dir(net))


def c_whale(snap, flows):
    import site_build as sb
    import tile
    wv, src, st = _field(snap, "whale_net")
    if not isinstance((wv or {}).get("net_usd"), (int, float)) or not sb._flows_have_data(flows):
        return ""
    amt, words, cls = sb.flow_words(wv["net_usd"])
    return tile.card("whale-net", amt, f"{words}, {sb._win_phrase(wv.get('window_hours', 24))}"
                                       f" \u00b7 Whale Alert", label="Whale flows", direction=cls)


def c_float(snap):
    import site_build as sb
    import tile
    stv, src, st = _field(snap, "stablecoin_float")
    if not isinstance((stv or {}).get("total_usd"), (int, float)):
        return ""
    return tile.card("stablecoin-float", sb.fmt_usd(stv["total_usd"]),
                     f"all stablecoins, now \u00b7 {src.split(' ')[0]}", label="Stablecoin supply")


def c_funding(snap):
    import narrative
    import tile
    fund, src, st = _field(snap, "funding")
    f = (fund or {}).get("BTC") or {}
    v = f.get("funding_8h_pct")
    if not isinstance(v, (int, float)):
        return ""
    fig = _fund(v)     # B3: two decimals with a sign, or "flat"; never a "-0.0000%"
    return tile.card("funding", fig,
                     f"{narrative.funding_band(v)}, per 8 hours \u00b7 {f.get('venue') or 'OKX'}")


def money(snap, pulse, flows, deltas):
    """THE MONEY (Program 7, Sprint 7.1): two by two, Spot ETF net, Whales, Stablecoins and
    Funding, each its label, its figure and one line of window or source. The Board's one
    stamp is the tape's line above."""
    cards = [c_etf(snap), c_whale(snap, flows), c_float(snap), c_funding(snap)]
    if not any(cards):
        return _block("money", '<p class="h-wait">Waiting for the snapshot\'s flows.</p>',
                      "The money")
    import tile
    return _block("money", tile.grid(cards, "tl-cards"), "The money")


def gauge(v):
    """A semicircle from 0 to 100, the amber arc glowing up to the value, a white marker at
    its end. Static: it draws whole and never moves."""
    import math
    v = max(0.0, min(100.0, float(v)))
    r, cx, cy = 80, 100, 96
    a = math.pi * (1 - v / 100.0)
    mx, my = cx + r * math.cos(a), cy - r * math.sin(a)
    arc = f"M{cx - r},{cy} A{r},{r} 0 0 1 {cx + r},{cy}"
    return (f'<svg class="h-gauge" viewBox="0 0 200 110" aria-hidden="true">'
            f'<defs><filter id="h-gglow" filterUnits="userSpaceOnUse" x="-20" y="-20" '
            f'width="240" height="150"><feGaussianBlur in="SourceGraphic" stdDeviation="4" '
            f'result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/>'
            f'<feMergeNode in="SourceGraphic"/></feMerge></filter></defs>'
            f'<path class="h-g-track" d="{arc}"/>'
            f'<path class="h-g-arc" d="{arc}" pathLength="100" '
            f'stroke-dasharray="{v:g} 100" filter="url(#h-gglow)"/>'
            f'<circle class="h-g-mark" cx="{mx:.1f}" cy="{my:.1f}" r="7"/></svg>')


def mood(snap, pulse, deltas):
    """THE MOOD (Program 7, Sprint 7.1): Fear & Greed as a gauge, the number in its center,
    the word beside it with its source and stamp, and yesterday's figure when one was kept."""
    import site_build as sb
    fg, src, st = _field(snap, "fear_greed")
    if not isinstance((fg or {}).get("value"), (int, float)) or not st:
        return _block("mood", '<p class="h-wait">Waiting for the snapshot\'s Fear &amp; Greed '
                              'reading.</p>', "Sentiment")
    val = fg["value"]
    word = sb._fng_band(val)
    fd = (deltas or {}).get("fng") or {}
    prev = (f'<p class="h-mood-s">{fd["prev"]:g} yesterday</p>'
            if isinstance(fd.get("prev"), (int, float)) else "")
    inner = (f'<div class="h-moodc" data-reading="fear-greed">'
             f'<div class="h-g">{gauge(val)}<p class="h-g-n">{val:g}</p></div>'
             f'<div class="h-mood-r"><p class="h-mood-l"><a href="/learn.html#fear-greed">'
             f'Fear &amp; Greed</a></p><p class="h-mood-w">{_e(word)}</p>{prev}'
             f'<p class="h-mood-src">alternative.me &middot; {_e(st)}</p></div></div>')
    return _block("mood", inner, "Sentiment")


# ---- moving today, today, mine ------------------------------------------------------------

HOME_STANDOUTS = 6      # the home names this many of the Top 100's standouts, the biggest moves first


def movers(snap):
    """MOVING TODAY: the Top 100's biggest 24-hour moves, beyond 5% either way, a row each with its price. The biggest coins
    carry their own change on their tiles now, so a coin the tape or a tile prints is not listed again here (nothing twice,
    Sprint 6.2), and the rows a top-20 list used to fill go to the coins that actually moved."""
    import site_build as sb
    import snapshot
    mv = snapshot.value(snap, "movers") or {}
    title = "Moving today, Top 100"
    if not mv:
        return _block("movers", '<p class="h-wait">Waiting for the snapshot\'s top 100.</p>', title)
    shown = {"BTC"} | {s for s, _c in top_coins(snap)}
    # the movers board's order (/pulse/movers): the size of the 24-hour move, then rank
    stand = sorted((c for c in mv.get("standouts") or [] if c.get("symbol") not in shown),
                   key=lambda c: (-abs(c.get("chg_24h_pct") or 0), c.get("rank") or 0))

    def row(c):
        ch, px = c.get("chg_24h_pct"), snapshot.coin(snap, c.get("symbol")).get("price")
        price = f'<span class="h-mx">{_e(sb._price_fmt(px))}</span>' if isinstance(px, (int, float)) else '<span class="h-mx"></span>'
        return (f'<li><a href="/coins/{_e(sb._coin_slug(c))}">{_e(c.get("symbol"))}</a>'
                f'<span class="h-mn">{_e(c.get("name") or "")}</span>{price}'
                f'<span class="h-mc {_dir(ch)}">{_pctx(ch)}</span></li>')
    more = len(stand) - HOME_STANDOUTS
    link = f'<a href="/pulse/movers">{more} more</a>' if more > 0 else '<a href="/pulse/movers">All movers</a>'
    if not stand:
        return _block("movers", f'<p class="h-stand">None of the rest has moved 5% either way in 24 hours. {link}</p>', title)
    return _block("movers", f'<ol class="h-movers">{"".join(row(c) for c in stand[:HOME_STANDOUTS])}</ol>'
                            f'<p class="h-stand">Beyond 5% either way in 24 hours. {link}</p>', title)


def _src_links(sources):
    """'Federal Reserve &middot; FRED': each source once, linked, under the name a reader knows it by."""
    out, seen = [], set()
    for src in sources:
        url = str((src or {}).get("url") or "")
        name = next((n for host, n in SOURCE_NAMES if host in url), (src or {}).get("name") or "")
        if name and name not in seen:
            seen.add(name)
            out.append(f'<a href="{_e(url)}" rel="noopener">{_e(name)}</a>' if url else _e(name))
    return " &middot; ".join(out)


SOURCE_NAMES = (("fred.stlouisfed.org", "FRED"), ("bls.gov", "BLS"), ("bea.gov", "BEA"), ("census.gov", "Census Bureau"),
                ("federalreserve.gov", "Federal Reserve"), ("nyse.com", "NYSE"), ("deribit.com", "Deribit"),
                ("federalregister.gov", "Federal Register"), ("finance.yahoo.com", "Yahoo Finance"))


def outside(cal, now=None):
    """OUTSIDE CRYPTO: stocks, the Fed's rate, inflation and the 10-year yield, each at its last reading with that reading's
    own date (macro.py). It says what they are. It does not say what they did to Bitcoin: the desk does not know that."""
    import macro
    import tile
    rec = macro.standing((cal or {}).get("macro"), (now or _now()).astimezone(_ET).date().isoformat())
    rows = {r["name"]: r for r in rec.get("markets") or []}
    wk = lambda r: _dt.date.fromisoformat(r["date"]).strftime("%A") + "'s close"

    def five(r):
        size = f'{abs(r["chg5"]):.2f}' + (" points" if r["unit"] == "points" else "%")
        return f'{"up" if r["chg5"] > 0 else "down"} {size} in five sessions' if r["chg5"] else "level over five sessions"
    cards, srcs = [], []
    st, ty, fed, cpi = rows.get("S&P 500"), rows.get("10-year Treasury yield"), rec.get("fed"), rec.get("cpi")
    if st:
        d = _dir(st["chg"])
        cards.append(tile.card("stocks", f'{ARROW.get(d, "")} {abs(st["chg"]):.2f}%'.strip(), f"{wk(st)} \u00b7 {five(st)}", direction=d))
        srcs.append(st.get("source"))
    if fed:
        what = "held" if fed["action"] == "held" else fed["action"] + (f' {macro._STEP.get(fed["by"], "")}' if fed.get("by") in macro._STEP else "")
        cards.append(tile.card("fed-rate", f'{fed["low"]:.2f}-{fed["high"]:.2f}%', f'{what}, {macro._day(fed["date"])}'))
        srcs.append(fed.get("source"))
    if cpi:
        cards.append(tile.card("inflation", f'{cpi["year_pct"]:.1f}%', f'over the year to {cpi["month"]}'))
        srcs.append(cpi.get("source"))
    if ty:
        cards.append(tile.card("treasury-10y", f'{ty["close"]:.2f}%', f"{wk(ty)} \u00b7 {five(ty)}"))
        srcs.append(ty.get("source"))
    if not cards:
        return ""
    return _block("outside", tile.grid(cards, "tl-cards") + f'<p class="h-src">{_src_links(srcs)}</p>', "Outside crypto")


COMING_ROWS = 9         # the home's list stops here; /data/calendar.json holds every date


def _expiry_words(ents, snap):
    """'Bitcoin and Ether options expire, $10.6B open': one line for the day, the open contracts at the snapshot's prices."""
    import site_build as sb
    import snapshot
    open_by = {}
    for e in ents:
        if e.get("unit") and isinstance(e.get("open_interest"), (int, float)):
            open_by[e["unit"]] = max(open_by.get(e["unit"], 0), e["open_interest"])     # a month that ends a quarter is listed twice
    usd, names = 0.0, []
    for sym, word in (("BTC", "Bitcoin"), ("ETH", "Ether")):
        px = snapshot.coin(snap, sym).get("price") if sym in open_by and snap else None
        if sym in open_by:
            names.append(word)
            usd = usd + open_by[sym] * px if isinstance(px, (int, float)) and usd is not None else None
    if not names:
        return str(ents[0].get("title") or "")
    return f'{" and ".join(names)} options expire' + (f", {sb.fmt_usd(usd)} open" if usd else "")


def coming(cal, now=None, snap=None):
    """[(date, time, words, [sources])] for "Coming up": everything dated in the next ten days that a market waits on, then
    the next Fed decision, inflation report and jobs report after that, in date order."""
    import macro
    et = (now or _now()).astimezone(_ET)
    day, clock = et.date(), et.time()
    when = lambda t: _dt.datetime.strptime(t.replace(" ET", ""), "%I:%M %p").time() if t else _dt.time(0, 0)
    hi = (day + _dt.timedelta(days=macro.COMING_DAYS)).isoformat()

    def ahead(e):
        """Still to come: a later day, or today with no time or a time not yet passed."""
        d = str(e.get("date") or "")
        return d > day.isoformat() or (d == day.isoformat() and not (e.get("time_et") and when(e["time_et"]) <= clock))
    ents = sorted((e for e in (cal or {}).get("entries") or [] if e.get("title") and ahead(e)
                   and e.get("kind") != "difficulty" and not str(e["title"]).startswith("FOMC meeting begins")),
                  key=lambda e: e["date"])
    rows, far = [], set()
    for d in sorted({e["date"] for e in ents}):
        same = [e for e in ents if e["date"] == d]
        exp = [e for e in same if e.get("kind") == "expiry"]
        for e in same:
            big = re.match(r"(FOMC|CPI|Jobs report)", str(e["title"]))
            if d > hi:
                if not big or big.group(1) in far:
                    continue
            if big:
                far.add(big.group(1))
            if e.get("kind") == "expiry":
                if e is exp[0]:
                    rows.append((d, e.get("time_et"), _expiry_words(exp, snap), [x.get("source") for x in exp]))
                continue
            rows.append((d, e.get("time_et"), macro.plain_event(e), [e.get("source")]))
    rows.sort(key=lambda r: (r[0], when(r[1])))
    return rows[:COMING_ROWS]


def today(cal, now=None, snap=None):
    """COMING UP (it was "Next date", one date). Each row is the day, the event in a reader's words and its Eastern time when
    the source gives one. No date ahead draws no block: an empty day is not a section (C-DONE, 24 November 2026)."""
    now = now or _now()
    rows = coming(cal, now, snap)
    if not rows:
        return ""
    lis = []
    for d, tm, words, _src in rows:
        dd = _dt.date.fromisoformat(d)
        # a date, never "today" or "tomorrow": the page stands from one build to the next, and those go false at midnight
        lis.append(f'<li><time class="h-cd" datetime="{_e(d)}">{dd.strftime("%a, %b")} {dd.day}</time>'
                   f'<span class="h-ce">{_e(words)}</span><span class="h-ct">{_e((tm or "").replace(" ET", ""))}</span></li>')
    srcs = _src_links([s for r in rows for s in r[3]])
    return _block("today", f'<ul class="h-cal">{"".join(lis)}</ul><p class="h-src">Times are Eastern. {srcs}</p>', "Coming up")


def mine():
    return _block("mine", f'<div class="h-mine" data-mine>'
                          f'<p class="h-mine-empty">{_e(EMPTY_MINE)}</p></div>', "Mine")


# ---- below the fold --------------------------------------------------------------------

BELOW_FOLD = ("board", "whales", "record")


# NOTHING TWICE (Program 6, Sprint 6.2): every reading the fold above already prints, by its
# tile key. Bitcoin's price and the whole market are on the tape, the 200-day in since
# yesterday, the ETF, the float and the whales in the money, funding (and so its annualized
# Leverage tile), open interest and Fear & Greed in the mood. The Board below the fold
# draws only what is left, and links the full Board for the rest.
# Program 7, Sprint 7.1: the mood is the Fear & Greed gauge alone and funding sits in the
# money, so open interest, no longer above, draws in the Board below.
ABOVE_READINGS = ("bitcoin", "total-cap", "etf-net", "whale-net", "stablecoin-float",
                  "funding", "fear-greed", "stocks", "fed-rate", "inflation", "treasury-10y")


def board(snap, pulse, flows, deltas):
    """The Board below the fold: the Board's tiles, every one through tile.render, less
    every reading already printed above the fold."""
    import re
    tiles = [t_bitcoin(snap, pulse, deltas), t_cap(snap, deltas), t_etf(snap, pulse),
             t_whale(snap, flows), t_leverage(snap, pulse), t_float(snap, deltas),
             t_oi(snap, deltas), t_fng(snap, deltas), t_fee(snap, deltas)]
    tiles = [t for t in tiles if t and re.search(r'data-reading="([a-z-]+)"', t).group(1)
             not in ABOVE_READINGS]
    import tile
    head = (f'<p class="h-sub">As of {_e(_board_stamp(snap))}.{_e(__import__("snapshot").older_note(snap))} '
            f'<a href="/pulse.html">{_e(_tn("markets"))}, in full</a></p>')
    if not any(tiles):
        return _block("board", head + '<p class="h-wait">Waiting for the snapshot.</p>',
                      _tn("markets"))
    return _block("board", head + tile.grid(tiles, "tl-4" if len(tiles) >= 4 else ""),
                  _tn("markets"))


SIGN_LINE = ("Each bar is one week's net, transfers of $50 million and up, all coins. Off "
             "exchanges is positive and drawn up in green; onto exchanges is negative and "
             "drawn down in red.")


def whale_bars(history, w=600, h=150, pad=4):
    """[(x, y, width, height, cls)] for each published week: one bar per point, from the
    zero line, to scale against the largest week either way. Nothing interpolated."""
    pts = [r for r in history or [] if isinstance(r.get("net_usd"), (int, float))]
    if not pts:
        return []
    top = max(abs(r["net_usd"]) for r in pts) or 1.0
    mid = h / 2
    slot = (w - 2 * pad) / len(pts)
    bw = max(2.0, slot * 0.7)
    out = []
    for i, r in enumerate(pts):
        v = r["net_usd"]
        bh = (h / 2 - pad) * abs(v) / top
        x = pad + i * slot + (slot - bw) / 2
        y = mid - bh if v >= 0 else mid
        out.append((round(x, 1), round(y, 1), round(bw, 1), round(max(bh, 0.5), 1),
                    "up" if v > 0 else "down" if v < 0 else "flat", r))
    return out


def whales(flows):
    import site_build as sb
    hist = (flows or {}).get("history") or []
    bars = whale_bars(hist)
    if not bars:
        return _block("whales", '<p class="h-wait">Waiting for Whale Alert\'s weekly '
                                'history.</p>', "Whales, 13 weeks")
    rects = "".join(
        f'<rect class="{c}" x="{x}" y="{y}" width="{bw}" height="{bh}">'
        f'<title>Week ending {_e(r.get("week_ending"))}: {_e(sb.flow_words(r["net_usd"])[0])} '
        f'{_e(sb.flow_words(r["net_usd"])[1])}</title></rect>'
        for x, y, bw, bh, c, r in bars)
    first, last = bars[0][5].get("week_ending"), bars[-1][5].get("week_ending")
    svg = (f'<svg class="h-wbars" viewBox="0 0 600 150" preserveAspectRatio="none" role="img" '
           f'aria-label="Weekly whale net, {len(bars)} weeks, week ending {_e(first)} to '
           f'{_e(last)}"><line x1="0" y1="75" x2="600" y2="75"/>{rects}</svg>')
    n = len(bars)
    # said only of weeks counted that way (15 December 2026): a file written before the rule carries no such field
    own = " An exchange moving its own coins is not counted." if "set_apart_usd" in hist[-1] else ""
    return _block("whales", f'<p class="h-sub">{n} weeks, week ending {_e(first)} to '
                            f'{_e(last)}. <a href="/flows.html">{_e(_tn("flows"))}</a></p>{svg}'
                            f'<p class="h-sign">{_e(SIGN_LINE)}{own} Source: Whale Alert public '
                            f'archive.</p>', f"Whales, {n} weeks")


def brief(ed, now=None):
    """The Brief, the day's edition as current_bottom_line resolved it, with its stamp."""
    if not ed:
        return _block("brief", f'<p class="h-wait">The Brief arrives with the Edition at '
                               f'{_e(edition_time_et(now))}.</p>', _tn("brief"))
    st = _stamp(ed.get("published_utc"))
    lead = ed.get("bottom_line") or ed.get("dek") or ""
    return _block("brief", f'<h3 class="h-bh"><a href="/articles/{_e(ed.get("slug"))}.html">'
                           f'{_e(ed.get("title"))}</a></h3>'
                           + (f'<p class="h-bl">{_e(lead)}</p>' if lead else "")
                           + f'<p class="h-st">Published {_e(st)}</p>', _tn("brief"))


def record(items):
    """The Record's lanes, one piece each: the lane's first evergreen pick."""
    import site_build as sb
    by_lane, _ = sb._record_inventory(items)
    lis = []
    for slug, name, _tags, _home in sb.RECORD_LANES:
        lane = by_lane.get(slug) or []
        it = lane[0] if lane else None
        if not it:
            continue
        if sb.lane_quiet(lane):
            # Jack, 24 November 2026: a lane with nothing new in 14 days comes off the home (site_build.LANE_QUIET_DAYS)
            continue
        lis.append(f'<li data-lane="{_e(slug)}"><span class="h-ln">{_e(name)}</span>'
                   f'<a href="/articles/{_e(it.get("slug"))}.html">{_e(it.get("title"))}</a>'
                   f'<span class="h-st">{_e(sb.fmt_date(it.get("date")) if it.get("date") else "")}'
                   f'</span></li>')
    if not lis:
        return ""                # every home lane is quiet (or empty): no block, never an empty one
    return _block("record", f'<ul class="h-rec">{"".join(lis)}</ul>'
                            f'<p class="h-sub"><a href="/record.html">{_e(_tn("record"))}, in full</a></p>',
                  _tn("record"))


def below_fold(snap, pulse, flows, deltas, items, ed, now=None):
    return (f'<div class="h-below" data-fold="below">'
            f'{board(snap, pulse, flows, deltas)}{whales(flows)}'
            f'{record(items)}</div>')



# ---- the page -----------------------------------------------------------------------------

def above_fold(snap, pulse, flows, deltas, wire, narr, cal, cadence, now=None, ed=None,
               morning=None, verdict=None, lead=None):
    """The ten blocks of section 2, in order, as one string. `ed` is the day's edition
    (site_build.current_bottom_line), which the Brief card names. `verdict` (Sprint 9.3) is the
    current verdict record.

    THE ANSWER FIRST (Sprint 9.5, AUDIT.md 3.4 move 1): when Bitcoin's verdict is graded, its card is the
    home's FIRST object, ahead of the ten blocks, at 375 and at 1440 (the left column's top). Bitcoin
    shrinks to one line (the tape block). SPRINT 9.9.1 (Review 1, area 1): the card is the first object also when it
    carries "Verdict at the next read", with its reason and the time of the next read in the one line (the window flipped since the run, or
    no read yet today), and the tape moves under it. When there is no card to draw (a flat
    day on the ET day, the cap reached) nothing stands in for it: no empty slot, no invented card. The first
    object is then the tape's one line, and the Brief card, the desk's own read of the day, follows it at once."""
    blocks = {
        "tape": tape(snap), "top": coins(snap), "narrative": narrative_band(narr, snap, ed, now, morning),
        "outside": outside(cal, now),
        "since": since(pulse, deltas, bitcoin_card(snap)), "why": why(wire, now),
        "wire": wire_top(wire, cadence, now, skip_id=_top_story_id(wire)), "money": money(snap, pulse, flows, deltas),
        "mood": mood(snap, pulse, deltas), "movers": movers(snap),
        "today": today(cal, now, snap), "mine": mine(),
    }
    card, graded = "", False
    try:
        import verdict as _verdict
        kind = ((verdict or {}).get("coins") or {}).get("BTC", {}).get("kind")
        if now is not None and not _verdict.is_today(verdict, now):
            # SPRINT 9.9.1: no read has run on this ET day, so the card's place says so and when the next read is (the
            # ruling of October 20 on J-8, and Review 1); it is never last night's card standing in for today's
            card, kind = _verdict.no_read_html(now), "no_read"
        elif verdict:
            # SPRINT 9.9.1: the stored verdict as published, the same record /today/ and the Bitcoin page draw (round 4: no page
            # re-grades or withholds a graded verdict to fit a window)
            card = _verdict.card_html(verdict, "BTC", where="home", live=True, now=now)
        # the card or its notice leads the home: a graded card, the notice for a move the last read did not grade in the page's window, the notice for no read
        graded = kind in ("graded", "next_read", "no_read")
    except Exception:                                # fail open: the home without a card
        card, graded = "", False
    # SPRINT A, A2: THE DATA LEAD (morning_line.py). With no read today the Why it moved block is the lead, dated, from the
    # boards on this page, in place of the no-read notice; with a read it follows the written Brief. `lead` None is the page
    # as it was.
    # C-DONE point 3 (Jack, 24 and 25 November 2026): THE BOARD LEADS THE HOME and the home prints nothing twice. The
    # long read stays /today/'s; here the tape is followed by the one figure no other block prints, Bitcoin since
    # midnight ET, as one line. With no read today nothing stands in for the card: the tape leads.
    if lead:
        import morning_line
        if kind == "no_read":
            card, graded = "", False
        _ln = morning_line.home_html(lead)
        if _ln:
            blocks["tape"] += _block("lead", _ln)
    if graded and not (lead and kind == "no_read"):
        left = card + "".join(blocks[k] for k in LEFT)
    else:
        # a withheld verdict (the day's cap) is the desk's notice, not an answer: it follows the tape's line
        left = blocks["tape"] + card + "".join(blocks[k] for k in LEFT[1:])
    right = "".join(blocks[k] for k in ABOVE_FOLD if k not in LEFT)
    return (f'<div class="h-cols" data-fold="above"><div class="h-l">{left}</div>'
            f'<div class="h-r">{right}</div></div>')


def load_json(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return None


# THE RUNTIME HALF: the tape's live read and the mine block. One script, first party, no
# library. The tape asks for prices once on load (the family's own route, CoinGecko behind it); a price
# that changes fades its digits; the stamp changes only after an OK answer that carried a price. Mine reads the device's
# pins and, only when there are some, the snapshot.
HOME_JS = """<script>(function(){
  var RM=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
  function etClock(){try{return new Date().toLocaleTimeString('en-US',{timeZone:'America/New_York',hour:'numeric',minute:'2-digit'})+' ET';}catch(e){return '';}}
  function px(n){return '$'+Number(n).toLocaleString('en-US',{minimumFractionDigits:n>=1?2:(n>=0.01?4:6),maximumFractionDigits:n>=1?2:(n>=0.01?4:6)});}
  function pc(p){return (p>=0?'+':'')+p.toFixed(2)+'%';}
  // ===== Sprint 9.7: the live-price route (scripts/sprint95b_test.py cuts this block out and holds the rest to Sprint 9.5's text) =====
  // The route first, when the page names one (a gcm-live-prices meta): the family's own /v1/crypto-prices, one read for every
  // reader, from CoinMarketCap's official feed or CoinGecko. It is used only when it answers OK, inside 3 seconds, with a Bitcoin
  // price and the time of that price. Any other outcome, and a page with no meta, is the CoinGecko read below, as it always was.
  var LM=document.querySelector('meta[name="gcm-live-prices"]'),LIVE=LM?LM.getAttribute('content'):'';
  // 15 December 2026: one request reads every price the page prints (Bitcoin's line and the Top coins), by the ids on the page
  var IDS=[].map.call(document.querySelectorAll('[data-tape]'),function(e){return e.getAttribute('data-tape');})
    .filter(function(x,i,a){return a.indexOf(x)===i;}).sort().join(',')||'bitcoin';
  // 16 December 2026: a live price is written as the build writes it (site_build._price_fmt): cents from a dollar up, four digits
  // below it. Dogecoin's $0.04408 came back from a live read as $0.0430, one digit short.
  px=function(n){return '$'+(n>=1?Number(n).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})
    :n>0?n.toFixed(Math.min(20,3-Math.floor(Math.log10(Number(n.toExponential(3)))))):'?');};
  function cg(){return fetch('https://api.coingecko.com/api/v3/simple/price?ids='+encodeURIComponent(IDS)+'&vs_currencies=usd&include_24hr_change=true')
   .then(function(r){if(!r.ok)throw new Error(r.status);return r.json();});}
  function viaRoute(){
    if(!LIVE||!window.fetch)return Promise.resolve(null);
    var ac=window.AbortController?new AbortController():null,tm=ac?setTimeout(function(){ac.abort();},3000):0;
    return fetch(LIVE+'?ids='+encodeURIComponent(IDS),ac?{signal:ac.signal}:{})
      .then(function(r){if(!r.ok)throw new Error(r.status);return r.json();})
      .then(function(r){clearTimeout(tm);var x=r&&r.ok===true&&r.stale===false&&r.data,p=x&&x.prices;
        return p&&p.bitcoin&&typeof p.bitcoin.usd==='number'&&clockOf(x.asOf)?x:null;})
      .catch(function(){clearTimeout(tm);return null;});
  }
  function clockOf(t){var d=new Date(typeof t==='string'?t:NaN);return isNaN(d)?'':d.toLocaleTimeString('en-US',{timeZone:'America/New_York',hour:'numeric',minute:'2-digit'})+' ET';}
  var VIA=null;   // the route's answer, when it is the one the page prints
  (LIVE?viaRoute().then(function(x){VIA=x;return x?x.prices:cg();}):cg()).then(function(d){
  // ===== end Sprint 9.7 =====
    var landed=0;
    document.querySelectorAll('[data-tape]').forEach(function(el){
      var v=d[el.getAttribute('data-tape')]; if(!v||typeof v.usd!=='number')return;
      landed++; var s=px(v.usd);
      if(el.textContent!==s){el.textContent=s; if(!RM){el.classList.remove('h-fade');void el.offsetWidth;el.classList.add('h-fade');}}
    });
    if(!landed)return;
    // COLOR TRUTH: one sign per coin. The change, its arrow, its color, the price beside it,
    // its tile and (for Bitcoin) the card take the new 24-hour change; the week's chart is a
    // different window and is never recolored from it.
    function dir(c){return c>0?'up':c<0?'down':'flat';}
    function recl(el,dd){if(el)el.className=el.className.replace(/ (up|down|flat)\\b/g,'')+' '+dd;}
    document.querySelectorAll('[data-tape-chg]').forEach(function(el){
      var id=el.getAttribute('data-tape-chg'), v=d[id]; if(!v||typeof v.usd_24h_change!=='number')return;
      var c=v.usd_24h_change, dd=dir(c), a=dd==='up'?'\\u25b2 ':dd==='down'?'\\u25bc ':'';
      el.textContent=a+Math.abs(c).toFixed(2)+'%';
      el.setAttribute('aria-label',(dd==='flat'?'unchanged':dd)+' '+Math.abs(c).toFixed(2)+' percent');
      recl(el,dd);
      if(id==='bitcoin'){recl(document.querySelector('.h-px[data-tape="bitcoin"]'),dd);
        recl(document.querySelector('[data-btc-card]'),dd);}  // the week's chart keeps its own window's color
      else recl(document.querySelector('[data-tile="'+id+'"]'),dd);
    });
    // SPRINT 9.1: "live" covers only what moved. The price and its change are live; the 24-hour
    // high and low and the week's chart are the build's, so the line says so and keeps the build's
    // stamp for them (asof.js then adds its age). The masthead never claims LIVE: it is the page's
    // build stamp, and the Brief under it was written at the build, not now.
    // ===== 16 December 2026: whose price it is, and when (scripts/sprint95b_test.py puts Sprint 9.5's two lines back) =====
    // The route's price can be minutes old, so the line prints the price's own time, never the reader's clock, and the credit
    // CoinMarketCap's terms ask for, with its link. The build's stamp stays last: an age asof.js adds at the end is that stamp's.
    // Ether's line, from 1280 pixels, stands right above this one and stops naming CoinGecko: the credit here is its source now.
    var st=document.getElementById('tapeLive'); if(st){var b=st.getAttribute('data-built')||'';
      st.textContent=VIA?'price as of '+clockOf(VIA.asOf):'price live \\u00b7 '+etClock();
      var cr=VIA&&VIA.credit; if(cr&&cr.text&&/^https:\\/\\//.test(cr.url)){var a=document.createElement('a');a.href=cr.url;a.rel='noopener';a.textContent=cr.text;
        st.appendChild(document.createTextNode(' \\u00b7 '));st.appendChild(a);
        var es=document.querySelector('.h-eline .h-w');if(es)es.textContent='24h';}
      st.appendChild(document.createTextNode(b?' \\u00b7 range and chart as of '+b:''));st.classList.add('on');}
    // ===== end 16 December 2026 =====
  }).catch(function(){});
  var host=document.querySelector('[data-mine]'); if(!host)return;
  var picks=[]; try{picks=JSON.parse(localStorage.getItem('gcmc_coins')||'[]');}catch(e){return;}
  if(!picks.length)return;
  fetch('/data/snapshot.json').then(function(r){return r.ok?r.json():null;}).then(function(s){
    var coins=(((s||{}).fields||{}).coins||{}).value||{};
    var rows=picks.filter(function(k){return coins[k]&&typeof coins[k].price==='number';});
    if(!rows.length)return;
    host.innerHTML='<ul class="h-mine-l">'+rows.map(function(k){var c=coins[k],ch=c.chg_24h_pct;
      return '<li><a href="/coins/'+k.toLowerCase()+'">'+k+'</a><span class="h-mp">'+px(c.price)+'</span>'
        +(typeof ch==='number'?'<span class="h-mc '+(ch>0?'up':ch<0?'down':'')+'">'+pc(ch)+'</span>':'')+'</li>';}).join('')
      +'</ul><p class="h-st">As of '+(s.stamp_et||'')+'</p>';
  }).catch(function(){});
})();</script>"""
