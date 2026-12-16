#!/usr/bin/env python3
"""macro.py: what moves crypto from outside it (Jack, 15 December 2026).

"Understand what the narrative is ... why the market is going up or down ... things that are coming up
to be aware of that could affect the market like Fed meetings."

WHAT HAPPENED. The Federal Reserve raised its rate on December 9, 2026. The desk's editor ranked it first that
evening, the wire's number check threw the line out, and no Brief from December 9 to December 15 said a word about
it, while the S&P 500 fell five percent in five sessions and Bitcoin fell with it. The Brief is written from the
desk's own stories and its own boards, and neither carried the Fed, the inflation report, the jobs report or the
stock market. A reader asking "why is it down" got no answer the desk could have given from public pages.

This module reads three official pages and three daily closes, and nothing else:

  fed      the Federal Reserve's own statement, at the address its meeting date gives
           (federalreserve.gov/newsevents/pressreleases/monetaryYYYYMMDDa.htm): what it did and the range it set
  cpi      the Bureau of Labor Statistics' current Consumer Price Index summary
  jobs     the Bureau's current Employment Situation summary
  markets  the S&P 500, the Nasdaq Composite and the 10-year Treasury yield, daily closes (Yahoo's chart feed,
           the source why_evidence.py already reads)

Rules, each held by scripts/macro_test.py:
  - A figure is read from the agency's own sentence or it is not printed. A page that does not parse gives nothing,
    and the last good reading stands with its own date.
  - A close is a finished session's. A bar for a session still trading is not a close and is not used.
  - The sentences say what came out and when. None says what it did to a price: the desk does not know that.
  - No model call anywhere here.

desk_calendar.py stores the record in site/data/calendar.json ("macro"), which the runs already commit. wrap.py
reads it fresh for the Brief. home.py prints it.
"""
import datetime as _dt
import json
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
CAL_DIR = os.path.join(HERE, "data", "calendar")
CALENDAR = os.path.join(HERE, "site", "data", "calendar.json")
SEED = os.path.join(CAL_DIR, "macro-2026-12-15.json")    # the first reading, from the pages themselves; a run's own replaces it

FED_PAGE = "https://www.federalreserve.gov/newsevents/pressreleases/monetary{ymd}a.htm"
CPI_PAGE = "https://www.bls.gov/news.release/cpi.nr0.htm"
JOBS_PAGE = "https://www.bls.gov/news.release/empsit.nr0.htm"
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1mo&interval=1d"

# (symbol, the name a reader knows, unit). The yield is a rate, so its change is in points, not percent of itself.
MARKETS = (("^GSPC", "S&P 500", "pct"), ("^IXIC", "Nasdaq", "pct"), ("^TNX", "10-year Treasury yield", "points"))
CLOSE_ET = (16, 15)              # the cash session ends at 4:00 PM ET; a bar is a close from 4:15
MAX_DAY_PCT = 15.0               # an index day beyond this is a bad bar, not a market

RUN_MIN = 90                     # one run's steps share one reading for this long
RELEASED_DAYS = 3                # a result is news to the Brief for this many days
COMING_DAYS = 10                 # the Brief's look ahead

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:                                  # pragma: no cover
    ET = _dt.timezone(_dt.timedelta(hours=-5))


def _utcnow():
    return _dt.datetime.now(_dt.timezone.utc)


def _iso(t):
    return t.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- numbers as the agencies write them ---------------------------------------------------------------------------

_DASH = "-‐‑‒–"
_UNI = {"¼": "1/4", "½": "1/2", "¾": "3/4", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8",
        "⅞": "7/8"}
_NUM = rf"(?:\d+(?:\.\d+)?(?:[{_DASH} ]\d/\d)?|\d/\d)"


def plain(text):
    """The page's text on one line, with its vulgar fractions written out ('4¼' reads as '4-1/4')."""
    t = str(text or "")
    for ch, frac in _UNI.items():
        t = re.sub(rf"(\d){ch}", rf"\1-{frac}", t).replace(ch, frac)
    return re.sub(r"\s+", " ", t.replace("−", "-").replace(" ", " ")).strip()


def number(s):
    """'4-1/4' is 4.25, '3‑3/4' is 3.75, '1/4' is 0.25, '4.25' is 4.25; None for anything else."""
    s = str(s or "").strip()
    m = re.fullmatch(rf"(?:(\d+)[{_DASH} ])?(\d)/(\d)", s)
    if m:
        den = int(m.group(3))
        return (int(m.group(1) or 0) + int(m.group(2)) / den) if den else None
    try:
        return float(s)
    except ValueError:
        return None


# ---- the Federal Reserve's statement ------------------------------------------------------------------------------

_FED_VERB = {"raise": "raised", "increase": "raised", "lower": "lowered", "reduce": "lowered", "decrease": "lowered",
             "maintain": "held", "keep": "held", "leave": "held"}
_FED = re.compile(rf"decided to (raise|increase|lower|reduce|decrease|maintain|keep|leave) the target range for the "
                  rf"federal funds rate(?: unchanged)?(?: by ({_NUM}) (?:of a )?percentage points?,?)? (?:to|at) "
                  rf"({_NUM}) to ({_NUM}) percent", re.I)
_VOTE = re.compile(rf"by an? (\d{{1,2}})\s*[{_DASH}]\s*(\d{{1,2}}) vote", re.I)


def fed_statement(text):
    """{action, by, low, high, vote} from the Committee's own sentence, or None when it is not there."""
    t = plain(text)
    m = _FED.search(t)
    if not m:
        return None
    action = _FED_VERB[m.group(1).lower()]
    by, low, high = number(m.group(2)) if m.group(2) else None, number(m.group(3)), number(m.group(4))
    if low is None or high is None or not 0 <= low < high <= 25 or high - low > 1:
        return None
    if action == "held":
        by = None
    v = _VOTE.search(t)
    return {"action": action, "by": by, "low": low, "high": high, "vote": f"{v.group(1)} to {v.group(2)}" if v else ""}


def fed_meetings(root=CAL_DIR):
    """[end date] of every meeting in the desk's yearly files, oldest first."""
    ends = []
    for fn in sorted(os.listdir(root)):
        if re.fullmatch(r"fomc-\d{4}\.json", fn):
            with open(os.path.join(root, fn), encoding="utf-8") as fh:
                ends += [m["end"] for m in json.load(fh).get("meetings") or [] if m.get("end")]
    return sorted(set(ends))


def read_fed(today, fetch, read_utc, root=CAL_DIR):
    """The latest decision on record. On a decision day before 2 PM the new page does not exist yet, so the meeting
    before it is read: the rate in force is still that one."""
    done = [d for d in fed_meetings(root) if d <= today]
    last = None
    for end in reversed(done[-2:]):
        url = FED_PAGE.format(ymd=end.replace("-", ""))
        try:
            got = fed_statement(strip_tags(fetch(url, "html")))
        except Exception as e:                                               # noqa: BLE001
            last = last or f"{type(e).__name__}: {e}"
            continue
        if got:
            return dict(got, date=end, source={"name": "Federal Reserve", "url": url}, read_utc=read_utc)
        last = last or "the statement's sentence was not found on the page"
    raise ValueError(last or "no concluded meeting in the yearly files")


# ---- the Bureau of Labor Statistics -------------------------------------------------------------------------------

_UP = r"increased|rose|grew|advanced|edged up|expanded"
_DOWN = r"decreased|fell|declined|dropped|edged down|contracted"
_REL_DATE = re.compile(r"embargoed until.{0,60}?(?:Mon|Tues|Wednes|Thurs|Fri)day, ([A-Z][a-z]+) (\d{1,2}), (\d{4})")
_CPI_MONTH = re.compile(rf"\(CPI-U\) (?:({_UP})|({_DOWN})|was unchanged)(?: by)?(?: (\d+\.\d+) percent)? on a seasonally "
                        rf"adjusted basis in ([A-Z][a-z]+)")
_CPI_YEAR = re.compile(rf"[Oo]ver the last 12 months, the all items index (?:({_UP})|({_DOWN})) (\d+\.\d+) percent")
_CPI_CORE = re.compile(rf"all items less food and energy index (?:({_UP})|({_DOWN})) (\d+\.\d+) percent over the "
                       rf"(?:year|last 12 months|past 12 months)")
_JOBS = re.compile(r"Total nonfarm payroll employment (.{20,420})")
_JOBS_PAREN = re.compile(r"\(([+-])(\d[\d,]*)\)")
_JOBS_VERB = re.compile(rf"(?:({_UP})|({_DOWN}))(?: by)? (\d[\d,]*)(?![\d.]| percent)")
_JOBS_RATE = re.compile(r"unemployment rate[^.]*?(\d{1,2}\.\d) percent")
_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December")


def _release_date(t):
    m = _REL_DATE.search(t)
    if not m:
        return None
    try:
        return _dt.datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date().isoformat()
    except ValueError:
        return None


def _signed(up, down, figure):
    v = float(figure)
    return -v if down else v


def cpi_release(text):
    """{date, month, month_pct, year_pct, core_year_pct} from the summary's own sentences, or None."""
    t = plain(text)
    d, m, y = _release_date(t), _CPI_MONTH.search(t), _CPI_YEAR.search(t)
    if not (d and m and y) or m.group(4) not in _MONTH_NAMES:
        return None
    if (m.group(1) or m.group(2)) and not m.group(3):
        return None
    core = _CPI_CORE.search(t)
    return {"date": d, "month": m.group(4),
            "month_pct": _signed(m.group(1), m.group(2), m.group(3)) if m.group(3) else 0.0,
            "year_pct": _signed(y.group(1), y.group(2), y.group(3)),
            "core_year_pct": _signed(core.group(1), core.group(2), core.group(3)) if core else None}


def jobs_release(text):
    """{date, month, change, unemployment_pct} from the summary's own sentences, or None."""
    t = plain(text)
    d, s = _release_date(t), _JOBS.search(t)
    rate = _JOBS_RATE.search(t)
    if not (d and s and rate):
        return None
    first = s.group(1)
    mon = re.search(r" in (" + "|".join(_MONTH_NAMES) + r")\b", first)
    paren, verb = _JOBS_PAREN.search(first), _JOBS_VERB.search(first)
    if paren:
        change = int(paren.group(2).replace(",", "")) * (-1 if paren.group(1) == "-" else 1)
    elif verb:
        change = int(verb.group(3).replace(",", "")) * (-1 if verb.group(2) else 1)
    else:
        return None
    if not mon or abs(change) > 25_000_000:
        return None
    return {"date": d, "month": mon.group(1), "change": change, "unemployment_pct": float(rate.group(1))}


# ---- the wider market ---------------------------------------------------------------------------------------------

def closes(body, now):
    """[(ET date, close)] of finished sessions, oldest first, from one chart answer. A bar with no close is no
    session; today's bar is a close only after the cash session has ended."""
    r = (((body or {}).get("chart") or {}).get("result") or [None])[0] or {}
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    by = {}
    for t, c in zip(r.get("timestamp") or [], q.get("close") or []):
        if isinstance(c, (int, float)) and c > 0:
            by[_dt.datetime.fromtimestamp(int(t), _dt.timezone.utc).astimezone(ET).date().isoformat()] = float(c)
    et = now.astimezone(ET)
    if (et.hour, et.minute) < CLOSE_ET:
        by.pop(et.date().isoformat(), None)
    return sorted((d, c) for d, c in by.items() if d <= et.date().isoformat())


def market_row(name, unit, series):
    """{name, unit, date, close, chg, chg5} from the finished sessions, or None: the last close against the one
    before it, and against the close five sessions back."""
    if len(series) < 6:
        return None
    (d, last), (_p, prev), (d5, back) = series[-1], series[-2], series[-6]
    if unit == "points":
        chg, chg5 = round(last - prev, 2), round(last - back, 2)
    else:
        chg, chg5 = round((last / prev - 1) * 100, 2), round((last / back - 1) * 100, 2)
        if abs(chg) > MAX_DAY_PCT:
            return None
    return {"name": name, "unit": unit, "date": d, "close": round(last, 3), "chg": chg, "chg5": chg5, "from5": d5}


def read_markets(now, fetch, read_utc):
    rows = []
    for sym, name, unit in MARKETS:
        url = CHART.format(sym=urllib.parse.quote(sym, safe="="))
        try:
            row = market_row(name, unit, closes(fetch(url, "json"), now))
        except Exception as e:                                               # noqa: BLE001
            print(f"::notice::macro: {name} not read ({type(e).__name__}: {str(e)[:80]})")
            continue
        if row:
            rows.append(dict(row, source={"name": "Yahoo Finance daily closes",
                                          "url": "https://finance.yahoo.com/quote/" + urllib.parse.quote(sym)},
                             read_utc=read_utc))
    days = {r["date"] for r in rows}
    if len(days) > 1:                       # one day per block: a row from an older session is not set beside a newer one
        rows = [r for r in rows if r["date"] == max(days)]
    return rows


# ---- the record ---------------------------------------------------------------------------------------------------

def strip_tags(html):
    h = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", str(html or ""))
    import html as _h
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", h)))


def _fetch(url, kind="json"):
    import why_evidence
    return why_evidence.live_fetch(url, kind)


def previous(path=CALENDAR, seed=SEED):
    """The record the last run stored; before any run has stored one, the first reading, which is on file. {} with neither."""
    for p, key in ((path, "macro"), (seed, None)):
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        d = d.get(key) if key else d
        if d:
            return d
    return {}


def current(mode="live", now=None, fetch=None):
    """This run's record. The first step that asks reads the pages and leaves the answer in out/macro.json, so the wire and
    the Brief of one run print one reading. A replay reads nothing and gets what is on file."""
    import common
    if mode != "live":
        return previous()
    now = now or _utcnow()
    try:
        rec = common.read_out("macro.json")
        if 0 <= (now - _dt.datetime.fromisoformat(rec["read_utc"].replace("Z", "+00:00"))).total_seconds() < RUN_MIN * 60:
            return rec
    except (OSError, ValueError, KeyError, TypeError):
        pass
    rec = read(now, fetch)
    common.write_out("macro.json", rec)
    return rec


def read(now=None, fetch=None, prev=None, root=CAL_DIR):
    """The record, read now. Each part fails on its own: what could not be read keeps the last good reading with that
    reading's own date, and the run says so."""
    now, fetch = now or _utcnow(), fetch or _fetch
    prev = previous() if prev is None else (prev or {})
    today, stamp = now.astimezone(ET).date().isoformat(), _iso(now)
    rec = {"what": "the Fed, inflation and jobs from the agencies' own pages, and the wider market's closes (macro.py)",
           "read_utc": stamp, "not_read": []}

    def part(key, fn):
        try:
            got = fn()
            if not got:
                raise ValueError("the page's sentences did not parse")
            old = prev.get(key)
            if isinstance(got, dict) and isinstance(old, dict) and str(old.get("date") or "") > str(got.get("date") or ""):
                got = old                       # never step back to an older release
            rec[key] = got
        except Exception as e:                                               # noqa: BLE001
            print(f"::notice::macro: {key} not read ({type(e).__name__}: {str(e)[:120]}); the last good reading stands")
            rec["not_read"].append(key)
            if prev.get(key):
                rec[key] = prev[key]

    def bls(page, parse, name):
        got = parse(strip_tags(fetch(page, "html")))
        return dict(got, source={"name": name, "url": page}, read_utc=stamp) if got else None
    part("fed", lambda: read_fed(today, fetch, stamp, root))
    part("cpi", lambda: bls(CPI_PAGE, cpi_release, "Bureau of Labor Statistics"))
    part("jobs", lambda: bls(JOBS_PAGE, jobs_release, "Bureau of Labor Statistics"))
    part("markets", lambda: read_markets(now, fetch, stamp))
    return rec


# ---- the sentences, said one way everywhere -----------------------------------------------------------------------

def _day(iso, year=False):
    d = _dt.date.fromisoformat(str(iso)[:10])
    return d.strftime("%B ") + str(d.day) + (f", {d.year}" if year else "")


def _weekday(iso):
    return _dt.date.fromisoformat(str(iso)[:10]).strftime("%A")


def rate_range(fed):
    """'4.00% to 4.25%'."""
    return f"{fed['low']:.2f}% to {fed['high']:.2f}%"


_STEP = {0.25: "a quarter point", 0.5: "half a point", 0.75: "three quarters of a point", 1.0: "a full point"}


def fed_line(fed):
    """'The Federal Reserve raised its rate by a quarter point, to 4.00% to 4.25%, on December 9.'"""
    if fed["action"] == "held":
        return f"The Federal Reserve held its rate at {rate_range(fed)} on {_day(fed['date'])}."
    by = fed.get("by")
    step = f" by {_STEP.get(by) or f'{by:g} points'}," if by else ""
    return f"The Federal Reserve {fed['action']} its rate{step} to {rate_range(fed)}{',' if step else ''} on {_day(fed['date'])}."


def cpi_line(cpi):
    """'Consumer prices were up 3.7% over the year in November, and down 0.1% from the month before.'"""
    y, m = cpi["year_pct"], cpi["month_pct"]
    year = f"{'up' if y >= 0 else 'down'} {abs(y):.1f}% over the year"
    month = "unchanged from the month before" if m == 0 else f"{'up' if m > 0 else 'down'} {abs(m):.1f}% from the month before"
    return f"Consumer prices were {year} in {cpi['month']}, and {month}."


def jobs_line(jobs):
    """'Payrolls were little changed in November (down 6,000), and unemployment was 4.0%.'"""
    n = jobs["change"]
    if abs(n) < 50_000:
        head = f"Payrolls were little changed in {jobs['month']} ({'up' if n >= 0 else 'down'} {abs(n):,})"
    else:
        head = f"Employers {'added' if n > 0 else 'cut'} {abs(n):,} jobs in {jobs['month']}"
    return f"{head}, and unemployment was {jobs['unemployment_pct']:.1f}%."


def market_words(row):
    """'The S&P 500 closed at 6,893.46 on Tuesday, down 1.30% on the day and down 5.01% over five sessions.'"""
    def move(v):
        if v == 0:
            return "unchanged"
        size = f"{abs(v):.2f} points" if row["unit"] == "points" else f"{abs(v):.2f}%"
        return f"{'up' if v > 0 else 'down'} {size}"
    level = f"{row['close']:.2f}%" if row["unit"] == "points" else f"{row['close']:,.2f}"
    return (f"The {row['name']} closed at {level} on {_weekday(row['date'])}, {move(row['chg'])} on the day and "
            f"{move(row['chg5'])} over five sessions.")


LINES = (("fed", fed_line, "Rate decision"), ("cpi", cpi_line, "Inflation report (CPI)"),
         ("jobs", jobs_line, "Jobs report"))

# the calendar's own titles, in the words a reader uses. Each names the thing; none says what it will do to a price.
PLAIN = ((r"^FOMC meeting concludes", "The Fed's rate decision"), (r"^CPI\b", "Inflation report (CPI)"),
         (r"^PCE\b", "The Fed's inflation gauge (PCE)"), (r"^Jobs report\b", "Jobs report"),
         (r"^GDP\b", "Economic growth (GDP)"), (r"^Retail sales\b", "Retail sales"))


def plain_event(entry):
    """A calendar entry's name in a reader's words; its own title when the desk has no shorter one."""
    title = str(entry.get("title") or "")
    return next((name for pat, name in PLAIN if re.search(pat, title)), title)


def decisive(entry):
    """True for the dates the whole market waits on: a rate decision, or a macro release."""
    return entry.get("kind") == "macro" or (entry.get("kind") == "fomc" and "concludes" in str(entry.get("title") or "").lower())


# ---- what a page may print as the last word ------------------------------------------------------------------------

REPORT_DAYS = 45                 # a monthly report is the latest one for no longer than this
CLOSE_DAYS = 4                   # a close is the last one across a long weekend, and no further


def standing(rec, today, root=CAL_DIR):
    """The record with every part that is no longer the last word left out: the Fed's decision once a later meeting has
    ended, a monthly report past its month, a close from another week. A page prints what is left and never an old figure
    as today's."""
    rec, out = rec or {}, {}
    age = lambda d: (_dt.date.fromisoformat(today) - _dt.date.fromisoformat(str(d)[:10])).days
    fed = rec.get("fed")
    if fed and not [m for m in fed_meetings(root) if fed["date"] < m < today]:
        out["fed"] = fed
    for k in ("cpi", "jobs"):
        if rec.get(k) and 0 <= age(rec[k]["date"]) <= REPORT_DAYS:
            out[k] = rec[k]
    out["markets"] = [r for r in rec.get("markets") or [] if 0 <= age(r["date"]) <= CLOSE_DAYS]
    return out


# ---- the Brief's block --------------------------------------------------------------------------------------------

def brief_block(cal, rec, edition_date, earlier=""):
    """What the Brief is handed beside its stories and boards: {released, in_force, coming, wider_market}. Every line is
    a finished sentence from this module, so the writer copies a figure and never works one out. `released` is a result of
    the last three days that no Brief has told yet (`earlier` is their text): told once, and told late rather than never."""
    day = _dt.date.fromisoformat(edition_date)
    lo = (day - _dt.timedelta(days=RELEASED_DAYS)).isoformat()
    released, in_force = [], []
    for key, line, name in LINES:
        r = (rec or {}).get(key)
        if not r or str(r.get("date")) > edition_date:
            continue
        row = {"event": name, "date": f"{_weekday(r['date'])}, {_day(r['date'], year=True)}", "result": line(r),
               "source": (r.get("source") or {}).get("name", "")}
        (released if str(r["date"]) >= lo and not said(name, earlier) else in_force).append(row)
    ents = sorted((e for e in (cal or {}).get("entries") or [] if decisive(e) and str(e.get("date")) > edition_date),
                  key=lambda e: e["date"])
    hi = (day + _dt.timedelta(days=COMING_DAYS)).isoformat()
    coming, seen = [], set()
    for e in ents:
        name = plain_event(e)
        # every one inside the look ahead, then the next of each of the three the market waits on
        far = e["date"] > hi and (name in seen or not re.search(r"^(FOMC|CPI|Jobs report)", str(e.get("title") or "")))
        seen.add(name)
        if not far:
            coming.append({"event": name, "date": f"{_weekday(e['date'])}, {_day(e['date'], year=True)}",
                           **({"time": e["time_et"]} if e.get("time_et") else {})})
    out = {"released": released, "in_force": in_force, "coming": coming,
           "wider_market": [market_words(r) for r in (rec or {}).get("markets") or []
                            if str(r.get("date")) >= lo and str(r.get("date")) <= edition_date]}
    return {k: v for k, v in out.items() if v}


# what counts as saying it: the bank with its rate, the report with a figure. "Pending Federal Reserve sign-off" on a
# stablecoin rule names the Fed and says nothing about its decision (the December 10 wire's own line).
_FED_NAMED = r"(?:Federal Reserve|the Fed\b|The Fed\b|FOMC)"
_FED_RATE = r"\b(?:rates?|hiked?|quarter[- ]point|half[- ]point|basis points)\b"
_SAID = {"Rate decision": rf"{_FED_NAMED}[^.]*{_FED_RATE}|{_FED_RATE}[^.]*{_FED_NAMED}",
         "Inflation report (CPI)": r"\b(?:CPI|[Cc]onsumer prices?|[Ii]nflation)\b[^.]*\d",
         "Jobs report": r"\b(?:[Pp]ayrolls?|[Uu]nemployment|[Jj]obs report|[Ee]mployers)\b[^.]*\d"}


def said(event, text):
    return bool(re.search(_SAID[event], str(text or "")))


def missing_events(text, block):
    """The finished sentences for results the Brief was handed as untold and did not tell."""
    return [r["result"] for r in (block or {}).get("released") or [] if not said(r["event"], text)]


_MARKET_SAID = {"S&P 500": r"S&P", "Nasdaq": r"\bNasdaq\b", "10-year Treasury yield": r"\b(10-year|Treasury)\b"}


def sources(rec, text):
    """[{title, url}] for each reading the text uses, so a Brief that states one links the page it was read from."""
    out = []
    for key, _line, name in LINES:
        r = (rec or {}).get(key)
        if r and said(name, text):
            out.append({"title": f"{r['source']['name']}: {name}, {_day(r['date'], year=True)}", "url": r["source"]["url"]})
    for r in (rec or {}).get("markets") or []:
        if re.search(_MARKET_SAID[r["name"]], str(text or "")):
            out.append({"title": f"{r['source']['name']}: {r['name']}", "url": r["source"]["url"]})
    return out


def ensure_events(obj, block, edition_date=None):
    """(obj, added). A RESULT THE WHOLE MARKET WAITED FOR IS NEVER LEFT OUT (15 December 2026): one the writer did not
    mention is added as the body's second paragraph, in the sentence read from the agency's own page. Nothing the writer
    wrote is changed, and a Brief that covered it gains nothing.

    THE DAY'S RELEASE IS THE DAY'S NEWS (16 December 2026, the release run): one that came out on the Brief's own day and is
    in neither the title nor the summary opens the summary, where the home and every list print it. It is then said, so the
    body does not say it again."""
    added = []
    if edition_date:
        own = f"{_weekday(edition_date)}, {_day(edition_date, year=True)}"
        top = " ".join(str(obj.get(k) or "") for k in ("hook_title", "dek"))
        lead = [r["result"] for r in (block or {}).get("released") or [] if r["date"] == own and not said(r["event"], top)]
        if lead:
            obj, added = dict(obj, dek=" ".join(lead + [str(obj.get("dek") or "")]).strip()), lead
    text = " ".join(str(obj.get(k) or "") for k in ("dek", "body", "bottom_line"))
    lines = missing_events(text, block)
    if not lines:
        return obj, added
    paras = [p for p in str(obj.get("body") or "").split("\n") if p.strip()]
    paras.insert(min(1, len(paras)), " ".join(lines))
    return dict(obj, body="\n\n".join(paras)), added + lines


def main():
    rec = read()
    for key, line, _n in LINES:
        print(f"macro: {line(rec[key]) if rec.get(key) else key + ': no reading'}")
    for r in rec.get("markets") or []:
        print("macro: " + market_words(r))
    if rec["not_read"]:
        print("macro: not read this time: " + ", ".join(rec["not_read"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
