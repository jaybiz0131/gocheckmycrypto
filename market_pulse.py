#!/usr/bin/env python3
"""
market_pulse.py: the Market Pulse data desk. Free, keyless market context, explained honestly.

Fetches five independent, keyless sources at build time and writes site/data/pulse.json,
which site_build.py renders as the "Market Pulse" page:

  1. Fear & Greed Index        alternative.me          crowd sentiment gauge + 90d history
  2. Price history             CoinGecko (keyless)     365d daily closes for the majors ->
                               RSI-14, MACD(12,26,9), 50/200-day SMAs, 12-month-high
                               distance, 30d realized volatility. All stdlib arithmetic.
  3. Stablecoin supply         DefiLlama (keyless)     total USD-pegged float: crypto's
                               dry powder, current + 30d change + 1y trend
  4. Perp leverage             OKX (Deribit fallback)  funding (current + history), open
                               interest (current + 30d trend), long/short ratio, and
                               recent liquidations: how crowded the bets are
  5. Whole market              CoinGecko /global       total cap + Bitcoin dominance
  6. ETF flows                 Farside Investors       daily US spot BTC/ETH ETF net flows
  7. Bitcoin network           mempool.space           recommended fees + difficulty change

FAIL-OPEN, PER SECTION: each source is fetched independently; a failed source is warned and
omitted while the others still publish. If every source fails, nothing is written and the
previously committed snapshot stands (the site renders whatever sections exist). This is
market DATA, not news: it never touches the editorial pipeline or the human gate, and the
page says so. Like the Whale Watch board, it refreshes at every Netlify build (see
netlify.toml and DEVIATIONS D8).

USAGE
  python3 market_pulse.py            # live fetch -> site/data/pulse.json (+ out/ copy)
"""

import json
import math
import os
import urllib.request
from datetime import datetime, timedelta, timezone

import coin_screen
import common

HERE = os.path.dirname(os.path.abspath(__file__))
SITE_DATA = os.path.join(HERE, "site", "data", "pulse.json")
UA = "CryptoCronkite-MarketPulse/1.0 (+https://gocheckmycrypto.com)"

ASSETS = [("bitcoin", "BTC"), ("ethereum", "ETH"), ("solana", "SOL"), ("ripple", "XRP"),
          ("binancecoin", "BNB"), ("dogecoin", "DOGE"), ("cardano", "ADA")]

# Perp contracts for the leverage desk. OKX's public endpoints are keyless and reachable
# from US build infrastructure (Binance/Bybit geo-block theirs, see DEVIATIONS D9); Deribit
# is the fallback for BTC/ETH. No BNB here: OKX does not list a BNB perp.
LEVERAGE_INSTRUMENTS = [("BTC", "BTC-USDT-SWAP"), ("ETH", "ETH-USDT-SWAP"),
                        ("SOL", "SOL-USDT-SWAP"), ("XRP", "XRP-USDT-SWAP"),
                        ("DOGE", "DOGE-USDT-SWAP")]


# Every CoinGecko call this process makes, retries included, and the 429s among them.
# Printed at the end of the run and handed to the ledger row (out/coingecko-calls.json).
CALLS = {"coingecko": 0, "coingecko_429": 0}
# The keyless tier allows a handful of calls a minute. Our own calls are spaced by this
# much, so the run never meets the limit by its own burst.
COINGECKO_GAP_S = 12
_last_cg = [0.0]
_sleep = None                             # tests replace this to run without waiting


def _wait(seconds):
    import time
    (_sleep or time.sleep)(seconds)


# THE RETRY IS BOUNDED (C-DONE point 1, 25 November 2026). Retry-After was obeyed as sent, so a 429 asking for an
# hour would have held a build for two of them. No wait between tries is longer than this; a source that asks for
# more is refused for this run and its section is carried forward with its own age.
RETRY_WAIT_CAP_S = 90


def _retry_after(e):
    """Seconds a 429 asks us to wait: Retry-After when it says, 60 when it does not, never past RETRY_WAIT_CAP_S."""
    try:
        v = (e.headers or {}).get("Retry-After")
        return min(RETRY_WAIT_CAP_S, max(1, int(float(v)))) if v not in (None, "") else 60
    except (TypeError, ValueError, AttributeError):
        return 60


def get_json(url, timeout=30, attempts=3):
    """Fetch JSON. A 429 waits what Retry-After says, or 60 seconds when it says
    nothing, and tries again, three tries in all; a transient 5xx backs off 20 then 40
    seconds. CoinGecko calls are spaced COINGECKO_GAP_S apart and counted in CALLS."""
    import time
    import urllib.error
    cg = "api.coingecko.com" in url
    delay = 20
    last = None
    for i in range(attempts):
        if cg:
            gap = COINGECKO_GAP_S - (time.monotonic() - _last_cg[0])
            if _last_cg[0] and gap > 0:
                _wait(gap)
            _last_cg[0] = time.monotonic()
            CALLS["coingecko"] += 1
        wait = delay
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                       "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503):
                raise
            if e.code == 429:
                if cg:
                    CALLS["coingecko_429"] += 1
                wait = _retry_after(e)
            last = e
        except Exception as e:
            last = e
        if i < attempts - 1:
            _wait(wait)
            if wait == delay:
                delay *= 2
    raise last


# ---- indicator math (standard definitions, stdlib only) -----------------------

def sma(values, n):
    return sum(values[-n:]) / n if len(values) >= n else None


def ema_series(values, n):
    if len(values) < n:
        return []
    k = 2 / (n + 1)
    out = [sum(values[:n]) / n]  # seed with SMA
    for v in values[n:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rolling_sma(values, n):
    """Full rolling SMA series; result[k] corresponds to values[k + n - 1]."""
    if len(values) < n:
        return []
    out = []
    s = sum(values[:n])
    out.append(s / n)
    for i in range(n, len(values)):
        s += values[i] - values[i - n]
        out.append(s / n)
    return out


def _date_label(ts_seconds):
    return datetime.fromtimestamp(int(ts_seconds), timezone.utc).strftime("%b %d")


def _date_iso(ts_seconds):
    """D-9: the unambiguous form of the same instant.

    _date_label prints "%b %d" with no year, so a 365-point series labelled its window
    "Sep 16 to Sep 15" - Sep 16 2025 to Sep 15 2026, a full year, reading as if the start
    came after the end. Every window now carries ISO dates beside the display labels, and
    the renderers do their arithmetic on those."""
    return datetime.fromtimestamp(int(ts_seconds), timezone.utc).strftime("%Y-%m-%d")


def rsi14(closes, n=14):
    if len(closes) < n + 1:
        return None
    gains, losses = [], []
    for a, b in zip(closes[:-1], closes[1:]):
        d = b - a
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    avg_g = sum(gains[:n]) / n
    avg_l = sum(losses[:n]) / n
    for g, l in zip(gains[n:], losses[n:]):  # Wilder smoothing
        avg_g = (avg_g * (n - 1) + g) / n
        avg_l = (avg_l * (n - 1) + l) / n
    if avg_l == 0:
        return 100.0
    rs = avg_g / avg_l
    return 100 - 100 / (1 + rs)


def macd(closes, fast=12, slow=26, signal_n=9):
    if len(closes) < slow + signal_n:
        return None
    ema_f = ema_series(closes, fast)
    ema_s = ema_series(closes, slow)
    line = [f - s for f, s in zip(ema_f[len(ema_f) - len(ema_s):], ema_s)]
    sig = ema_series(line, signal_n)
    if not sig:
        return None
    return {"macd": line[-1], "signal": sig[-1], "hist": line[-1] - sig[-1]}


def realized_vol_30d(closes):
    if len(closes) < 31:
        return None
    rets = [math.log(b / a) for a, b in zip(closes[-31:-1], closes[-30:]) if a > 0]
    if len(rets) < 2:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(365) * 100


def downsample(values, n=48):
    if len(values) <= n:
        return [round(v, 6) for v in values]
    step = (len(values) - 1) / (n - 1)
    return [round(values[int(i * step)], 6) for i in range(n)]


# ---- sections (each independently fail-open) ----------------------------------

def section_fng():
    d = get_json("https://api.alternative.me/fng/?limit=90")["data"]
    newest = d[0]
    hist = [int(x["value"]) for x in reversed(d)]  # oldest -> newest
    return {"value": int(newest["value"]), "label": newest["value_classification"],
            "history": hist,
            "window": {"start": _date_label(d[-1]["timestamp"]),
                       "end": _date_label(newest["timestamp"]),
                       "start_iso": _date_iso(d[-1]["timestamp"]),
                       "end_iso": _date_iso(newest["timestamp"])}}


def asset_from_closes(cid, sym, dates, closes):
    """One coin's Board entry from its daily closes, oldest first; the last value is the
    day's price. `dates` are the UTC dates the closes belong to, same length. The
    indicator math is the math the 365-day read used, on the same list of numbers."""
    last = closes[-1]
    hi = max(closes)
    m = macd(closes)
    s50, s200 = sma(closes, 50), sma(closes, 200)
    win = closes[-90:]
    # rolling SMA series sliced to the same 90-day window and downsampled in step with
    # the price spark, so the dashboard can overlay them on one chart
    sma50_win = rolling_sma(closes, 50)[-90:]
    sma200_win = rolling_sma(closes, 200)[-90:]
    d0, d1 = dates[-90] if len(dates) >= 90 else dates[0], dates[-1]

    def lab(iso):
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%b %d")
    return {
        # keep cents on cheap coins: $1.10 must not flatten to $1 (4 decimals below $100)
        "symbol": sym, "name": cid, "price": round(last, 2 if last >= 100 else 4),
        "chg_24h_pct": round((last / closes[-2] - 1) * 100, 2),
        "rsi14": round(rsi14(closes), 1),
        "macd_above_signal": bool(m and m["hist"] >= 0),
        "sma50": round(s50, 2), "sma200": round(s200, 2),
        "above_sma200": last >= s200,
        "golden_cross": s50 >= s200,
        # Ship the percentage AND the price it is measured against. Without the
        # second field a writer wanting "X% below its 12-month high of $Y" has only
        # spark_high to reach for, which is the 90-DAY high used for chart scaling, and
        # pairing the two produces a sentence where the percentage and the dollar
        # figure describe different windows. The edition shipped exactly that on
        # 2026-07-28 ("49% below its 12-month high of $82,018.37", when 49% is measured
        # against roughly $124,700) and the trace check caught it. Same source, one
        # field apart, so they cannot disagree.
        "pct_from_high_12m": round((last / hi - 1) * 100, 1),
        "high_12m_usd": round(hi, 2 if hi >= 100 else 4),
        "vol30_pct": round(realized_vol_30d(closes), 1),
        "spark": downsample(win, 64),
        "spark_sma50": downsample(sma50_win, 64),
        "spark_sma200": downsample(sma200_win, 64),
        "spark_high": round(max(win), 2), "spark_low": round(min(win), 2),
        "window": {"start": lab(d0), "end": lab(d1), "start_iso": d0, "end_iso": d1},
    }


def section_assets(day_prices=None, now=None, fetch=None, root=None, log=None):
    """THE STORED SERIES (Jack, 6 October 2026). Each Board coin's history lives in
    data/history/<coin>.json and grows by appending; see history.py. This section is
    computed from that series plus the day's price from this run's /coins/markets read
    (`day_prices`, {symbol: price}), so it is never carried forward: a coin whose series
    could not be read is absent, and a coin whose append failed is computed from the
    closes it holds, with its through date beside it.

    Returns (assets, notes): notes is one line per coin that was not brought current,
    naming the coin, the endpoint and the error."""
    import history
    now = now or datetime.now(timezone.utc)
    fetch = fetch or get_json
    log = log or (lambda m: common.gh("warning", m))
    day_prices = day_prices or {}
    out, notes = [], []
    bootstrap_left = 1                       # one 365-day read per run, never a burst
    today = now.date().isoformat()
    for cid, sym in ASSETS:
        series, status, reason = history.update(cid, sym, fetch, now=now, root=root,
                                                allow_bootstrap=bootstrap_left > 0)
        if status == "bootstrap" or (status == "failed" and history.needs_bootstrap(
                history.load(cid, root), now)):
            bootstrap_left -= 1
        if reason:
            line = f"market_pulse: assets {reason}"
            notes.append(line)
            log(line)
        dates, closes = history.closes(series)
        if not closes:
            continue
        px = day_prices.get(sym)
        if isinstance(px, (int, float)) and px > 0:
            dates, closes = dates + [today], closes + [px]
        if len(closes) < 210:
            line = (f"market_pulse: assets {sym}: only {len(closes)} daily closes in "
                    f"data/history/{cid}.json; omitted")
            notes.append(line)
            log(line)
            continue
        a = asset_from_closes(cid, sym, dates, closes)
        a["through"] = series.get("through") or dates[-1]
        a["history_source"] = history.ENDPOINT.replace("{id}", cid)
        # THE WEEK AND THE MONTH (7 October 2026): from the stored daily closes by date,
        # the through date against seven and thirty days before it. The only source for a
        # week or month figure in the desk's own text (snapshot.series_windows).
        import snapshot as _snapshot
        a.update(_snapshot.series_windows(series.get("closes") or {}))
        out.append(a)
    return out, notes


def section_stables():
    d = get_json("https://stablecoins.llama.fi/stablecoincharts/all")
    pts = [(int(p["date"]), (p.get("totalCirculatingUSD") or {}).get("peggedUSD"))
           for p in d if (p.get("totalCirculatingUSD") or {}).get("peggedUSD")]
    pts.sort()
    year_pts = pts[-365:]
    year = [v for _, v in year_pts]
    cur = year[-1]
    prev30 = year[-31] if len(year) > 31 else year[0]
    return {"total_usd": round(cur), "change_30d_pct": round((cur / prev30 - 1) * 100, 2),
            "spark": downsample(year, 64),
            "spark_high": round(max(year)), "spark_low": round(min(year)),
            "window": {"start": _date_label(year_pts[0][0]),
                       "end": _date_label(year_pts[-1][0]),
                       "start_iso": _date_iso(year_pts[0][0]),
                       "end_iso": _date_iso(year_pts[-1][0])}}


def stored_closes(gecko_id):
    """{date: close} from the stored series in data/history/ for a coin that has one, else
    {}. The week's line reads it only for a completed day the sparkline does not reach."""
    import history
    s = history.load(gecko_id) if gecko_id else None
    return dict((s or {}).get("closes") or {})


# THE SPARKLINE'S CLOCK (16 December 2026). `sparkline_in_7d` on /coins/markets is a list of hourly prices with no
# times on it. The points stand on the hour, and the last is the hour BEFORE the last full hour: a read at 11:39 UTC ends
# at 10:00. Until December 16 each point was timed back from the coin's `last_updated`, as if the last one were the price
# at the read, so every "daily close" the site drew was the price at 22:00 UTC and "since midnight Eastern" was counted
# from 10 PM the evening before. On 8 of the 66 daily answers then on file that turned the day's sign. Timed this way
# the captured read of October 6 gives the stored closes (market_chart, which stamps every point) to the cent on all 63
# coins that have them. spark_behind() proves it again on every read.
SPARK_BEHIND_H = 1


def spark_times(points, last_updated, behind=SPARK_BEHIND_H):
    """[(UTC datetime, price)] for a sparkline's points, oldest first; [] when the clock is not known. A missing point is
    left out and keeps its hour, so it never moves the others."""
    if behind is None:
        return []
    try:
        end = datetime.strptime(str(last_updated)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return []
    last = end.replace(minute=0, second=0, microsecond=0) - timedelta(hours=behind)
    n = len(points or [])
    return [(last - timedelta(hours=n - 1 - i), p) for i, p in enumerate(points or [])
            if isinstance(p, (int, float)) and not isinstance(p, bool)]


def spark_behind(rows, stored=stored_closes):
    """How many hours the line's last point stands before the last full hour, PROVED on this read: the one shift at which
    the points at UTC midnight are the stored closes. It has been 1 on every read on file; another is used and said. None
    when the stored closes fit no shift: then no close and no midnight price is read from the sparkline. With nothing
    stored to check against, the known clock stands and the log says so."""
    errs = {h: [] for h in range(7)}
    for c in rows or []:
        real = stored(c.get("id"))
        if not real:
            continue
        pts = (c.get("sparkline_in_7d") or {}).get("price") or []
        for h in errs:
            for t, v in spark_times(pts, c.get("last_updated"), h):
                d = (t.date() - timedelta(days=1)).isoformat()
                if t.hour == 0 and isinstance(real.get(d), (int, float)) and real[d]:
                    errs[h].append(abs(v / real[d] - 1))
    if not any(errs.values()):
        print("::warning::sparkline clock: no stored close to check this read against; the known clock stands")
        return SPARK_BEHIND_H
    mid = {h: sorted(e)[len(e) // 2] for h, e in errs.items() if e}
    h = min(mid, key=lambda k: (mid[k], k))
    if mid[h] > 0.0005:
        print(f"::warning::sparkline clock: the stored closes fit no shift (best {h} h, {mid[h] * 100:.2f}% off); "
              "no close and no midnight price is read from it")
        return None
    if h != SPARK_BEHIND_H:
        print(f"::warning::sparkline clock: the last point stands {h} h before the last full hour, not {SPARK_BEHIND_H}")
    return h


def week_closes(points, last_updated, now=None, stored=None, behind=SPARK_BEHIND_H):
    """THE WEEK'S LINE (6 October 2026), from the sparkline the movers read already
    carries (`sparkline=true` on /coins/markets): 168 hourly prices, timed by spark_times.
    The close of a UTC day is the price at its end (history.utc_day_closes, the stored
    series' own rule), and a day has one only when the line reaches that end. Completed
    days only, the seven ending yesterday (UTC); the week's low and high over every point.
    Nothing when the field is short.

    A day the line lacks is taken from `stored`, the coin's stored series of daily closes,
    and a day the line has is never replaced. A coin with no stored series keeps the days
    its line reaches."""
    import history
    pts = [p for p in (points or []) if isinstance(p, (int, float))]
    if len(pts) < 24:
        return {}
    stamped = spark_times(points, last_updated, behind)
    try:
        read = now or datetime.strptime(str(last_updated)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return {}
    days = {}
    if stamped:
        reached = stamped[-1][0]
        for d, v in history.completed(history.utc_day_closes([[t.timestamp() * 1000, v] for t, v in stamped]), read).items():
            if datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1) <= reached:
                days[d] = v
    yesterday = read.astimezone(timezone.utc).date() - timedelta(days=1)
    for k in range(7):
        d = (yesterday - timedelta(days=k)).isoformat()
        if d not in days and isinstance((stored or {}).get(d), (int, float)) and stored[d]:
            days[d] = stored[d]
    keep = sorted(days)[-7:]

    def px(v):                             # cents from a dollar up, six figures below it
        return round(v, 2) if v >= 1 else float(f"{v:.6g}")
    return {"closes7d": {d: px(days[d]) for d in keep},
            "low7d": px(min(pts)), "high7d": px(max(pts))}


def et_open(points, last_updated, behind=SPARK_BEHIND_H):
    """THE ET DAY'S OPEN (Sprint 9.1, AUDIT.md 1.1). The price at the most recent midnight
    Eastern, from the same hourly line week_closes reads: {"open_et": price, "open_et_day":
    "YYYY-MM-DD"} for that ET day, or {} when the line does not reach it. From midnight to
    1 AM the line still ends in the evening, so there is no open yet, and the pages say the
    rolling 24 hours instead. /today/'s direction is the move since this price."""
    from zoneinfo import ZoneInfo
    et = ZoneInfo("America/New_York")
    stamped = spark_times(points, last_updated, behind)
    if len(stamped) < 24:
        return {}
    read = datetime.strptime(str(last_updated)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    midnight = read.astimezone(et).replace(hour=0, minute=0, second=0, microsecond=0)
    if stamped[-1][0] < midnight:
        return {}
    v = next((p for t, p in reversed(stamped) if t <= midnight), None)
    if v is None:
        return {}
    return {"open_et": round(v, 2) if v >= 1 else float(f"{v:.6g}"),
            "open_et_day": midnight.date().isoformat()}


def hold_range(row):
    """The coin's 24-hour high and low, widened to hold its own price. CoinGecko's pair trails its price by minutes: at
    9:59 AM ET on December 16, 2026 a Bitcoin of $43,310 was sent beside a 24-hour low of $43,560. The price was paid inside
    those 24 hours, so a price past an end of the range is that end. A missing end stays missing."""
    p = row.get("price")
    for key, past in (("low_24h", lambda v: p < v), ("high_24h", lambda v: p > v)):
        v = row.get(key)
        if isinstance(p, (int, float)) and p > 0 and isinstance(v, (int, float)) and past(v):
            row[key] = p
    return row


def section_movers(top_n=5, universe=100, fetch=160):
    """One call, two boards: the full top-100 price table (with 7-day sparklines) and the
    top gainers/losers derived from it, so micro-cap pump coins never make either board.

    Fetches deeper than it publishes so coin_screen can drop coins whose market cap is not
    backed by a market, and the freed slots backfill from below rather than leaving holes.
    See coin_screen.py for what fails and why; the short version is a captive venue, no
    trading at all, or a supply the coin's own listing does not confirm."""
    d = get_json("https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd"
                 f"&order=market_cap_desc&per_page={max(fetch, universe)}&page=1"
                 "&price_change_percentage=24h,7d,30d&sparkline=true")
    _read_at = datetime.now(timezone.utc)
    _behind = spark_behind(d)
    import stablecoins
    stable_ids = stablecoins.ids()

    # Read-only: the build applies the cached verdicts and never screens. Screening is a
    # separate scheduled job precisely so a rate-limited API cannot delay a publish. See
    # coin_screen.py, "COST CONTROL".
    screen = coin_screen.load_cache()
    d, dropped = coin_screen.apply(d, screen, limit=universe)
    if coin_screen.is_stale(screen):
        print("::warning::coin screen cache is stale; Top 100 is using older verdicts")
    for c in dropped:
        print(f"::notice::top100: dropped {(c.get('symbol') or '').upper()} "
              f"(rank {c.get('market_cap_rank')}), "
              f"{coin_screen.why_dropped(screen, c)[1]}")

    def pack(c, spark=False):
        # C-L1: the coin pages need a coin's own numbers, and every one of these is
        # already in this response or is one more field on the same query string. The
        # request count does not change. A figure the source did not send is left out
        # rather than defaulted: a coin with no max supply has no max supply, and a
        # zero there would be a claim the desk cannot make.
        chg = c.get("price_change_percentage_24h")
        out = {"symbol": (c.get("symbol") or "").upper(), "name": c.get("name") or "",
               "price": c.get("current_price"),
               "chg_24h_pct": round(chg, 2) if chg is not None else None,
               "mcap_usd": c.get("market_cap"), "rank": c.get("market_cap_rank"),
               "gecko_id": c.get("id") or ""}
        for src, key in (("price_change_percentage_7d_in_currency", "chg_7d_pct"),
                         ("price_change_percentage_30d_in_currency", "chg_30d_pct")):
            v = c.get(src)
            if v is not None:
                out[key] = round(v, 2)
        for src, key in (("circulating_supply", "supply"),
                         ("total_supply", "supply_total"),
                         ("max_supply", "supply_max"),
                         ("total_volume", "volume_24h"),
                         ("ath", "ath"), ("ath_date", "ath_date"),
                         ("high_24h", "high_24h"), ("low_24h", "low_24h")):
            v = c.get(src)
            if v is not None:
                out[key] = v
        hold_range(out)
        if spark:
            pts = ((c.get("sparkline_in_7d") or {}).get("price")) or []
            out["spark7d"] = downsample(pts, 28) if len(pts) >= 2 else []
            out.update(week_closes(pts, c.get("last_updated"), now=_read_at,
                                   stored=stored_closes(c.get("id")), behind=_behind))
            out.update(et_open(pts, c.get("last_updated"), behind=_behind))
        if (c.get("id") or "") in stable_ids:
            out["stablecoin"] = True
        return out

    movers = [c for c in d if c.get("price_change_percentage_24h") is not None]
    movers.sort(key=lambda c: c["price_change_percentage_24h"])
    top100 = sorted(d, key=lambda c: (c.get("market_cap_rank") or 999))
    return {"universe": universe,
            "screened_out": [{"symbol": (c.get("symbol") or "").upper(),
                              "name": c.get("name") or "",
                              "rank": c.get("market_cap_rank"),
                              "reason": coin_screen.why_dropped(screen, c)[0]}
                             for c in dropped],
            "gainers": [pack(c) for c in reversed(movers[-top_n:])],
            "losers": [pack(c) for c in movers[:top_n]],
            "top100": [pack(c, spark=True) for c in top100]}


def section_leverage():
    """The derivatives tape for the majors: funding (current + history), open interest
    (current + 30d trend), the long/short account ratio, and recent liquidations. All from
    OKX's keyless public API (Binance/Bybit geo-block US build infra, DEVIATIONS D9);
    Deribit's public ticker is the BTC/ETH snapshot fallback. Per-asset fail-open inside
    the section; the section publishes if at least one asset resolved."""
    import time
    OKX = "https://www.okx.com/api/v5"
    # contract sizes for liquidation notionals (sz is in contracts, not coins)
    ct_val = {}
    try:
        for inst in get_json(f"{OKX}/public/instruments?instType=SWAP")["data"]:
            ct_val[inst["instId"]] = float(inst.get("ctVal") or 0)
    except Exception as e:
        common.gh("warning", f"market_pulse: leverage instruments lookup failed ({e})")
    out = []
    for i, (sym, inst) in enumerate(LEVERAGE_INSTRUMENTS):
        if i:
            time.sleep(1)  # OKX allows bursts, but a build can afford politeness
        try:
            f = get_json(f"{OKX}/public/funding-rate?instId={inst}")["data"][0]
            o = get_json(f"{OKX}/public/open-interest?instId={inst}")["data"][0]
            rate = float(f["fundingRate"])  # fraction per 8h funding interval
            a = {
                "symbol": sym, "venue": "OKX",
                "funding_8h_pct": round(rate * 100, 4),
                "funding_annual_pct": round(rate * 3 * 365 * 100, 1),
                "next_funding_utc": datetime.fromtimestamp(
                    int(f["fundingTime"]) / 1000, timezone.utc).strftime("%H:%M UTC"),
                "open_interest_usd": round(float(o["oiUsd"])),
            }
            ccy = sym  # rubik stats key by base currency
            try:  # funding history: is the cost of the bet rising or fading?
                hist = get_json(f"{OKX}/public/funding-rate-history?instId={inst}&limit=21")["data"]
                a["funding_history_pct"] = [round(float(h["realizedRate"]) * 100, 4)
                                            for h in reversed(hist)]
            except Exception:
                pass
            try:  # 30d open-interest trend (daily, USD)
                oi = get_json(f"{OKX}/rubik/stat/contracts/open-interest-volume"
                              f"?ccy={ccy}&period=1D")["data"]
                a["oi_history_usd"] = [round(float(x[1])) for x in reversed(oi[:30])]
            except Exception:
                pass
            try:  # long/short account ratio: which way the crowd leans
                ls = get_json(f"{OKX}/rubik/stat/contracts/long-short-account-ratio"
                              f"?ccy={ccy}&period=1D")["data"]
                a["long_short_ratio"] = round(float(ls[0][1]), 2)
                a["long_short_history"] = [round(float(x[1]), 2) for x in reversed(ls[:30])]
            except Exception:
                pass
            try:  # recent liquidations: forced closes, split by side
                liq = get_json(f"{OKX}/public/liquidation-orders?instType=SWAP"
                               f"&state=filled&uly={inst.rsplit('-', 1)[0]}")["data"]
                details = [d for row in liq for d in (row.get("details") or [])]
                cv = ct_val.get(inst, 0)
                if details and cv:
                    longs = [d for d in details if d.get("posSide") == "long"]
                    shorts = [d for d in details if d.get("posSide") == "short"]
                    usd = lambda ds: round(sum(
                        float(d.get("sz") or 0) * cv * float(d.get("bkPx") or 0) for d in ds))
                    oldest = min(int(d.get("ts") or 0) for d in details)
                    hours = max(1, round((time.time() * 1000 - oldest) / 3_600_000))
                    a["liquidations"] = {
                        "window_hours": hours, "count": len(details),
                        "longs_usd": usd(longs), "shorts_usd": usd(shorts),
                    }
            except Exception:
                pass
            out.append(a)
        except Exception as e:
            common.gh("warning", f"market_pulse: leverage {sym} via OKX failed ({e})")
    if not any(a["symbol"] in ("BTC", "ETH") for a in out):
        for sym in ("BTC", "ETH"):
            try:
                d = get_json("https://www.deribit.com/api/v2/public/ticker"
                             f"?instrument_name={sym}-PERPETUAL")["result"]
                out.append({
                    "symbol": sym, "venue": "Deribit",
                    "funding_8h_pct": round(float(d.get("funding_8h", 0)) * 100, 4),
                    "funding_annual_pct": round(float(d.get("funding_8h", 0)) * 3 * 365 * 100, 1),
                    "next_funding_utc": "",
                    "open_interest_usd": round(float(d.get("open_interest", 0))),
                })
            except Exception as e:
                common.gh("warning", f"market_pulse: leverage {sym} via Deribit failed ({e})")
    if not out:
        raise ValueError("no leverage venue reachable")
    return {"assets": out,
            "note": ("Perpetual-swap funding and open interest from public exchange data "
                     "(single-venue snapshots, not market-wide totals).")}


def section_market():
    """The whole-market frame: total cap and Bitcoin dominance, from CoinGecko's keyless
    global endpoint (the same one the browser ticker already calls)."""
    g = get_json("https://api.coingecko.com/api/v3/global")["data"]
    return {
        "total_mcap_usd": round((g.get("total_market_cap") or {}).get("usd", 0)),
        # a missing field is missing, not 0.00% (Sprint 9.1: the fake-zero class)
        "mcap_change_24h_pct": (round(g["market_cap_change_percentage_24h_usd"], 2)
                                if isinstance(g.get("market_cap_change_percentage_24h_usd"),
                                              (int, float)) else None),
        "btc_dominance_pct": round((g.get("market_cap_percentage") or {}).get("btc", 0), 1),
    }


def get_text(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _parse_farside(html):
    """Rows of Farside's flow table: [(date, total_usd_m), ...] oldest->newest, plus the
    cumulative total. HTML scrape, so parse defensively and return nothing on any doubt.
    Farside PRE-PUBLISHES the next trading day as a row of zeros before flows settle, so
    trailing rows where every fund cell is zero/blank are dropped (an all-zero placeholder
    is not a $0 flow day); interior zero days, if any, are kept."""
    import re as _re
    days, cumulative = [], None
    for tr in _re.findall(r"<tr[^>]*>(.*?)</tr>", html, _re.S):
        cells = [_re.sub(r"<[^>]+>", "", c).replace("&nbsp;", " ").strip()
                 for c in _re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, _re.S)]
        if len(cells) < 3:
            continue

        def num(s):
            s = s.replace(",", "").strip()
            neg = s.startswith("(") and s.endswith(")")
            s = s.strip("()")
            try:
                v = float(s)
            except ValueError:
                return None
            return -v if neg else v

        if _re.match(r"^\d{1,2} \w{3} \d{4}$", cells[0]):
            v = num(cells[-1])
            if v is not None:
                fund_vals = [num(c) for c in cells[1:-1]]
                settled = any(fv for fv in fund_vals if fv)
                days.append((cells[0], v, settled))
        elif cells[0] == "Total":
            cumulative = num(cells[-1])
    while days and not days[-1][2]:
        days.pop()
    return [(d, v) for d, v, _ in days], cumulative


def section_etf_flows():
    """Daily US spot-ETF net flows for BTC and ETH from Farside Investors' public tables
    (the flows themselves are the funds' published data). An HTML scrape is brittle by
    nature (DEVIATIONS D12), so any parse doubt drops the board rather than shipping a
    wrong number."""
    import time
    out = {}
    for key, url in (("btc", "https://farside.co.uk/btc/"), ("eth", "https://farside.co.uk/eth/")):
        try:
            days, cumulative = _parse_farside(get_text(url))
            if not days:
                raise ValueError("no parseable flow rows")
            latest_date, latest = days[-1]
            out[key] = {
                "latest_date": latest_date,
                "latest_net_usd_m": round(latest, 1),
                "recent": [{"date": d, "net_usd_m": round(v, 1)} for d, v in days[-10:]],
                "cumulative_usd_m": round(cumulative, 1) if cumulative is not None else None,
            }
        except Exception as e:
            common.gh("warning", f"market_pulse: etf flows ({key}) failed ({e})")
        time.sleep(1)
    if not out:
        raise ValueError("no ETF flow board parsed")
    out["note"] = ("US spot ETF net creations/redemptions in USD millions, as published by "
                   "the funds and tabulated by Farside Investors. Flow data lags a trading "
                   "day and pauses on market holidays.")
    return out


def section_network():
    fees = get_json("https://mempool.space/api/v1/fees/recommended")
    diff = get_json("https://mempool.space/api/v1/difficulty-adjustment")
    return {"fastest_fee": fees.get("fastestFee"), "hour_fee": fees.get("hourFee"),
            "difficulty_change_pct": round(diff.get("difficultyChange", 0), 1),
            "retarget_blocks": diff.get("remainingBlocks")}


# The sections that ARE "the market boards" for stamping purposes. etf_flows is a
# separate board with its own cadence (daily prints, published late), so its age is
# recorded per-section and must not decide whether live prices look stale.
# "assets" left this list on 6 October 2026: it is a stored series with its own through
# date on the tiles that use it, not a reading, and it never sets the page's stamp.
CORE_SECTIONS = ("fng", "movers", "stables", "leverage", "market", "network")


DAILY_KEEP = 30        # D-1: thirty daily points per section, which is the tile window


def _section_value(pulse, section):
    """The one number that represents a section for the daily record. None when the
    section is not in this run's file."""
    p = pulse or {}
    if section == "bitcoin":
        for a in (p.get("assets") or []):
            if a.get("symbol") == "BTC":
                return a.get("price")
        return None
    if section == "market":
        return (p.get("market") or {}).get("total_mcap_usd")
    if section == "stables":
        return (p.get("stables") or {}).get("total_usd")
    if section == "fng":
        return (p.get("fng") or {}).get("value")
    if section == "network":
        return (p.get("network") or {}).get("fastest_fee")
    if section == "leverage":
        tot = 0
        for a in ((p.get("leverage") or {}).get("assets") or []):
            v = a.get("open_interest_usd")
            if isinstance(v, (int, float)):
                tot += v
        return tot or None
    return None


# which pulse.json section each record depends on, so a carried-forward section never
# becomes the day's record
_RECORD_SOURCE = {"bitcoin": "movers", "market": "market", "stables": "stables",
                  "fng": "fng", "network": "network", "leverage": "leverage"}


def daily_record(pulse, carried):
    """D-1/D-2b: two readings per UTC day per section, "o" and "c".

    "o" is the first fresh reading after 00:00 UTC and never changes once set. "c" is the
    last fresh reading of the day, overwritten on every fresh run, so at any moment it is
    the most recent real number the desk holds for that day - and when the day ends it is
    that day's close.

    Yesterday's close is then literally yesterday's "c". It exists on any day the desk ran
    at all, which the first cut's 04:00 UTC guard did not: that guard required a commit
    between midnight and 4 AM UTC, and three of the last seventeen days had none, so on
    those days the Board silently lost its reference.

    A carried-forward section never writes either value. A carried reading is yesterday's
    number wearing today's date, and a series built from those compares a day to itself.
    """
    import datetime as _dt
    now = _dt.datetime.now(_dt.timezone.utc)
    day = now.date().isoformat()
    stamp = now.strftime("%H:%M")
    daily = pulse.get("daily") or {}
    carried = set(carried or ())
    wrote_o, wrote_c = [], []
    for name, source in _RECORD_SOURCE.items():
        if source in carried:
            continue                      # not a fresh reading; not today's record
        val = _section_value(pulse, name)
        if not isinstance(val, (int, float)):
            continue
        series = [r for r in (daily.get(name) or []) if isinstance(r, dict)]
        # The first cut of this record wrote one value per day as "v"/"t". Those rows
        # are real readings and should not be stranded: a row with only "v" becomes both
        # the open and the close of its day, which is what a single daily reading is.
        for r in series:
            if "v" in r and "o" not in r:
                r["o"] = r["c"] = r.pop("v")
                r["ot"] = r["ct"] = r.pop("t", "")
        today = next((r for r in series if r.get("d") == day), None)
        if today is None:
            today = {"d": day, "o": val, "ot": stamp}
            series.append(today)
            wrote_o.append(name)
        today["c"] = val                  # the close, until a later fresh run replaces it
        today["ct"] = stamp
        wrote_c.append(name)
        series.sort(key=lambda r: r.get("d") or "")
        daily[name] = series[-DAILY_KEEP:]
    pulse["daily"] = daily
    if wrote_o:
        print(f"market_pulse: opened {day} for {', '.join(wrote_o)}")
    if wrote_c:
        print(f"market_pulse: closed {day} at {stamp} for {', '.join(wrote_c)}")
    return wrote_c


def _record_calls():
    """The run's CoinGecko call count, printed and added to out/coingecko-calls.json,
    which the ledger row reads. Added, because a run can refresh the boards twice."""
    path = os.path.join(HERE, "out", "coingecko-calls.json")
    try:
        prev = json.load(open(path, encoding="utf-8"))
    except Exception:
        prev = {}
    tot = {k: int(prev.get(k) or 0) + v for k, v in CALLS.items()}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(tot, open(path, "w", encoding="utf-8"))
    print(f"market_pulse: CoinGecko calls this run {CALLS['coingecko']} "
          f"({CALLS['coingecko_429']} answered 429)")


def main():
    _now = datetime.now(timezone.utc)
    _now_s = _now.strftime("%Y-%m-%dT%H:%M:%SZ")
    pulse = {
        "generated": _now.strftime("%Y-%m-%d"),
        # DATA-AGE TRIPWIRE (audit 2026-07-28): the boards are only as fresh as the deploy
        # that built them. A date alone cannot tell a reader (or the renderer) whether that
        # was an hour ago or yesterday, so stamp the full instant and let site_build show
        # it and label the board stale when it outruns the refresh promise.
        #
        # THE STAMP IS THE AGE OF THE DATA, NOT OF THE ATTEMPT (owner report 2026-08-28).
        # This was written as "now" unconditionally, while the carry-forward below keeps a
        # FAILED section's previous values. On Netlify, where this runs at every deploy and
        # CoinGecko rate-limits the build IP, that combination shipped July prices wearing a
        # same-morning timestamp: the site showed BTC $63,654 stamped 07:05 UTC on 28 Aug,
        # 21% below the market, while the desk's own story that week quoted $79,291. Every
        # honesty mechanism downstream reads this field (data_stamp's stale banner, the
        # ticker's built-vintage label, the article board snapshot), so a false stamp here
        # silently disarmed all of them at once. generated_utc is now the OLDEST section
        # actually present, so a board is only as fresh as its stalest number.
        "generated_utc": _now_s,
        "note": ("Free public market data, computed with standard formulas at build time: "
                 "sentiment from alternative.me, prices from CoinGecko, stablecoin float from "
                 "DefiLlama, Bitcoin network data from mempool.space. Market data, not news, "
                 "not advice."),
    }
    # "assets" is not in this list: it is computed below from the stored series and the
    # movers read, and it is never carried forward (Jack, 6 October 2026).
    sections = [("fng", section_fng),
                ("movers", section_movers), ("stables", section_stables),
                ("leverage", section_leverage), ("market", section_market),
                ("etf_flows", section_etf_flows), ("network", section_network)]
    # SNAPSHOT CARRY-FORWARD (run 30162489012 postmortem): a failed section used to be
    # omitted outright, so one rate-limited source OVERWROTE the committed snapshot with a
    # pulse missing that section - the posture board went blank and chartmaster/wrap refused
    # to run ("no pulse snapshot"). Same fail-open doctrine as whale_flows: keep the previous
    # snapshot's section (stale-but-real beats missing) and say so in the log.
    try:
        prev = json.load(open(SITE_DATA, encoding="utf-8"))
    except Exception:
        prev = {}
    prev_sec = (prev.get("sections_utc") or {})
    prev_gen = (prev.get("generated_utc") or "").strip()
    got, sections_utc, carried = 0, {}, []
    for name, fn in sections:
        try:
            pulse[name] = fn()
            sections_utc[name] = _now_s
            got += 1
        except Exception as e:
            if prev.get(name):
                pulse[name] = prev[name]
                # the carried values keep the age they were fetched at, so nothing
                # inherits this run's freshness by riding along in the same file
                sections_utc[name] = prev_sec.get(name) or prev_gen or ""
                carried.append(name)
                common.gh("warning", f"market_pulse: section '{name}' failed ({e}) -> "
                                     f"carrying the previous snapshot's {name} forward "
                                     f"(dated {sections_utc[name] or 'unknown'})")
            else:
                common.gh("warning", f"market_pulse: section '{name}' failed ({e}) -> omitted")
    # THE STORED SERIES. The day's price is this run's /coins/markets read, the one the
    # snapshot carries; a movers section carried from an earlier run is not today's price.
    day_prices = {}
    if "movers" not in carried:
        for r in ((pulse.get("movers") or {}).get("top100") or []):
            if r.get("symbol") and isinstance(r.get("price"), (int, float)):
                day_prices.setdefault(r["symbol"], r["price"])
    try:
        assets, notes = section_assets(day_prices, now=_now)
    except Exception as e:
        assets, notes = [], [f"market_pulse: assets failed ({e}); section absent"]
        common.gh("warning", notes[0])
    if assets:
        pulse["assets"] = assets
        pulse["history_through"] = min(a["through"] for a in assets)
        got += 1
    if notes:
        pulse["assets_notes"] = notes
    _record_calls()
    if got == 0:
        common.gh("warning", "market_pulse: every source failed -> nothing written "
                             "(the previous snapshot stands).")
        return 0
    # provenance, then the honest headline stamp: written_utc is when this ran, and
    # generated_utc drops back to the oldest section the file actually carries. An unknown
    # age counts as the oldest thing there is, because it cannot be shown to be fresh.
    pulse["written_utc"] = _now_s
    pulse["sections_utc"] = sections_utc
    # C-DONE point 1: the Board's own stamp line reads its freshest core section; generated_utc below stays the
    # oldest, for every reader that needs the conservative instant
    pulse["fresh_utc"] = max([v for k, v in sections_utc.items() if k in CORE_SECTIONS and v] or [_now_s])
    if carried:
        pulse["carried_forward"] = carried
        # WHAT "THE MARKET BOARDS" ACTUALLY SHOW drives the headline stamp, and nothing
        # else does. Taking the oldest of ALL sections was the first cut and it overshot
        # on its first live run: prices, movers, leverage and sentiment all fetched clean
        # at BTC $79,355, one slow ETF-flow source carried forward, and the whole board
        # would have worn a "30 days ago" banner over numbers that were seconds old.
        # Understating freshness is a smaller lie than overstating it, but it is still
        # one, and a banner that cries stale over live prices teaches readers to ignore
        # the banner that matters. So the stamp is the oldest CORE section, the ones the
        # market boards render, while every section keeps its own date in sections_utc
        # for any board that wants to stamp itself.
        core = [v for k, v in sections_utc.items() if k in CORE_SECTIONS]
        if any(not sections_utc.get(n) for n in carried if n in CORE_SECTIONS):
            pulse["generated_utc"] = ""     # data_stamp renders "age cannot be verified"
        elif core:
            pulse["generated_utc"] = min(core)
        pulse["generated"] = (pulse["generated_utc"] or _now_s)[:10]
        common.gh("warning",
                  f"market_pulse: {len(carried)} section(s) carried forward "
                  f"({', '.join(carried)}); the board is stamped with its oldest data "
                  f"({pulse['generated_utc'] or 'age unknown'}), not this run's clock")
    # D-1: carry the previous file's daily records forward, then add today's from any
    # section that fetched fresh this run.
    try:
        _old = json.load(open(SITE_DATA, encoding="utf-8"))
        if isinstance(_old.get("daily"), dict):
            pulse["daily"] = _old["daily"]
    except Exception:
        pass
    daily_record(pulse, carried)

    os.makedirs(os.path.dirname(SITE_DATA), exist_ok=True)
    json.dump(pulse, open(SITE_DATA, "w", encoding="utf-8"), indent=2)
    common.write_out("market_pulse.json", pulse)
    parts = [n for n, _ in sections if n in pulse] + (["assets"] if "assets" in pulse else [])
    print(f"market_pulse: {got}/{len(sections) + 1} sections -> {os.path.relpath(SITE_DATA)} "
          f"({', '.join(parts)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
