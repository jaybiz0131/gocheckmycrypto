#!/usr/bin/env python3
"""
whale_flows.py: follow the money, not the feed.

A scrolling list of individual whale transfers is noise. The signal is the AGGREGATE: are
whales, on net, moving coins ONTO exchanges (which historically precedes selling) or OFF
exchanges into self-custody (accumulation)? This script classifies each large transfer by the
owner_type of its endpoints and rolls them up into a higher-perspective view per asset, plus
the biggest single moves onto exchanges.

DATA comes from Whale Alert's FREE public alert archive (keyless; their old keyed REST API
was retired behind paid plans -- see DEVIATIONS D7). The archive names owners ("binance",
"unknown wallet"), so exchanges are identified by a curated name list in common.py, and only
the very large transfers Whale Alert posts publicly (roughly $50M+) appear.

CLASSIFICATION (owner names matched against common.KNOWN_EXCHANGES, read from the address labels inside each alert where
it has them: common._whale_parties):
  wallet/unknown -> exchange   = INFLOW  (money onto an exchange; potential sell pressure)
  exchange -> wallet/unknown   = OUTFLOW (money off an exchange; accumulation / self-custody)
  exchange -> exchange         = INTERNAL (ignored; not directional signal, and most of it is one exchange's own wallets)
  wallet -> wallet             = WALLET  (ignored; no exchange involved)
  an exchange's cold storage <-> a wallet with no name
                               = RESERVE (listed apart, never counted: cold storage is the exchange's own)
  net_usd per asset = outflow - inflow   (positive = net leaving exchanges = accumulation)

This is a HEURISTIC and market data, not news and not advice. Exchange labels come from Whale
Alert; unlabeled wallets are treated as non-exchange. The site frames it as such.

OUTPUT
  out/whale_flows.json          full analysis (runtime)
  site/data/flows.json          the snapshot the site renders (a board, refreshed each run)

USAGE
  python3 whale_flows.py                      # live: Whale Alert public archive (no key)
  python3 whale_flows.py --fixture F          # analyze a saved transactions file (tests)
  python3 whale_flows.py --window 24          # lookback hours (default from config)
  python3 whale_flows.py --example            # write the snapshot flagged example (illustrative)
"""

import json
import os
import sys
from datetime import datetime, timezone

import common
import venues

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out", "whale_flows.json")
SITE_DATA = os.path.join(HERE, "site", "data", "flows.json")
UA = "CryptoCronkite-WhaleFlows/1.0"


def classify(txn):
    ft = (txn.get("from", {}) or {}).get("owner_type", "")
    tt = (txn.get("to", {}) or {}).get("owner_type", "")
    f_ex, t_ex = ft == "exchange", tt == "exchange"
    if f_ex != t_ex and txn.get("reserve"):
        return "reserve"
    if t_ex and not f_ex:
        return "inflow"
    if f_ex and not t_ex:
        return "outflow"
    if f_ex and t_ex:
        return "internal"
    return "wallet"


# Stablecoins invert the signal: a stablecoin moving ONTO an exchange is buying power arriving
# (dry powder), not sell pressure. So we score the sell-pressure/accumulation signal on volatile
# assets only, and report stablecoin exchange inflow separately as incoming buying power.
STABLES = {"USDT", "USDC", "DAI", "BUSD", "TUSD", "FDUSD", "USDE", "PYUSD", "USDD", "GUSD",
           "USDS", "SUSDS", "RLUSD", "USD1"}   # the four the archive carried in 2026 and the volatile total was counting


def analyze(txns, window_hours, top_assets=6, top_moves=6, example=False, date=None):
    assets = {}
    vol_in = vol_out = 0.0
    stable_in = stable_out = 0.0
    counted = 0
    inflow_moves = []
    outflow_moves = []
    apart = []
    exchanges = {}
    ex_kind = {}   # SPRINT B, B1: (exchange, "stablecoins"|"volatile") -> in/out, so the tiles can be summed from rows
    for t in txns:
        kind = classify(t)
        sym = (t.get("symbol") or "?").upper()
        usd = float(t.get("amount_usd") or 0)
        if kind == "reserve":
            apart.append({"symbol": sym, "usd": round(usd),
                          "from": venues.canonical((t.get("from", {}) or {}).get("owner") or "unknown wallet"),
                          "to": venues.canonical((t.get("to", {}) or {}).get("owner") or "unknown wallet"),
                          "blockchain": t.get("blockchain", ""), "hash": t.get("hash", ""),
                          "ts": float(t.get("timestamp") or 0)})
        if kind in ("internal", "wallet", "reserve"):
            continue
        counted += 1
        is_stable = sym in STABLES
        if kind in ("inflow", "outflow"):
            move = {"symbol": sym, "amount": float(t.get("amount") or 0), "usd": usd,
                    # venues.canonical: one name table, so the feed's "okex" is
                    # written as OKX here and every surface downstream agrees
                    "to": venues.canonical((t.get("to", {}) or {}).get("owner") or (
                        "unknown exchange" if kind == "inflow" else "unknown wallet")),
                    "from": venues.canonical((t.get("from", {}) or {}).get("owner") or (
                        "unknown wallet" if kind == "inflow" else "unknown exchange")),
                    "blockchain": t.get("blockchain", ""), "hash": t.get("hash", ""),
                    "url": t.get("url", ""),  # explorer receipt (fallback source only)
                    "ts": float(t.get("timestamp") or 0), "stable": is_stable}
            (inflow_moves if kind == "inflow" else outflow_moves).append(move)
            # exchange concentration: who is receiving (inflow) or dispensing (outflow)
            ex_name = move["to"] if kind == "inflow" else move["from"]
            e = exchanges.setdefault(ex_name, {"exchange": ex_name,
                                               "inflow_usd": 0.0, "outflow_usd": 0.0})
            e["inflow_usd" if kind == "inflow" else "outflow_usd"] += usd
            ek = ex_kind.setdefault((ex_name, "stablecoins" if is_stable else "volatile"),
                                    {"exchange": ex_name, "kind": "stablecoins" if is_stable else "volatile",
                                     "inflow_usd": 0.0, "outflow_usd": 0.0})
            ek["inflow_usd" if kind == "inflow" else "outflow_usd"] += usd
        if is_stable:
            if kind == "inflow":
                stable_in += usd
            else:
                stable_out += usd
            continue
        # volatile asset: this is the directional sell-pressure / accumulation signal
        a = assets.setdefault(sym, {"symbol": sym, "inflow_usd": 0.0, "outflow_usd": 0.0})
        if kind == "inflow":
            a["inflow_usd"] += usd
            vol_in += usd
        else:
            a["outflow_usd"] += usd
            vol_out += usd

    by_asset = []
    for a in assets.values():
        a["net_usd"] = round(a["outflow_usd"] - a["inflow_usd"])  # + = net off exchanges
        a["inflow_usd"] = round(a["inflow_usd"])
        a["outflow_usd"] = round(a["outflow_usd"])
        by_asset.append(a)
    by_asset.sort(key=lambda x: abs(x["net_usd"]), reverse=True)
    by_asset = by_asset[:top_assets]

    inflow_moves.sort(key=lambda m: m["usd"], reverse=True)
    outflow_moves.sort(key=lambda m: m["usd"], reverse=True)
    by_exchange = []
    for e in exchanges.values():
        e["net_usd"] = round(e["outflow_usd"] - e["inflow_usd"])  # + = net dispensing
        e["inflow_usd"] = round(e["inflow_usd"])
        e["outflow_usd"] = round(e["outflow_usd"])
        by_exchange.append(e)
    by_exchange.sort(key=lambda e: e["inflow_usd"] + e["outflow_usd"], reverse=True)
    # B1: the rows behind the two tiles. The five busiest exchanges by name; every other exchange is folded into one
    # "All other exchanges" row per class, so the rows ALWAYS sum to the tile (the page asserts it).
    keep = {e["exchange"] for e in by_exchange[:5]}
    folded = {}
    kind_rows = []
    for (name, kd), r in ex_kind.items():
        if name in keep:
            kind_rows.append(dict(r))
        else:
            o = folded.setdefault(kd, {"exchange": "All other exchanges", "kind": kd,
                                       "inflow_usd": 0.0, "outflow_usd": 0.0})
            o["inflow_usd"] += r["inflow_usd"]
            o["outflow_usd"] += r["outflow_usd"]
    kind_rows += list(folded.values())
    for r in kind_rows:
        r["net_usd"] = round(r["outflow_usd"] - r["inflow_usd"])   # + = net off exchanges, as everywhere
        r["inflow_usd"], r["outflow_usd"] = round(r["inflow_usd"]), round(r["outflow_usd"])
    kind_rows.sort(key=lambda r: (r["exchange"] == "All other exchanges", -(r["inflow_usd"] + r["outflow_usd"])))
    net = vol_out - vol_in  # positive = net off exchanges (accumulation)
    direction = "off exchanges" if net >= 0 else "onto exchanges"

    return {
        "example": example,
        "generated": date or "undated",
        # see market_pulse: full instant so the board can show its own age honestly
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_hours": window_hours,
        "txn_count": counted,
        "volatile": {
            "inflow_usd": round(vol_in), "outflow_usd": round(vol_out),
            "net_usd": round(net), "direction": direction,
        },
        "stablecoins": {
            "inflow_usd": round(stable_in), "outflow_usd": round(stable_out),
            "net_buying_power_usd": round(stable_in - stable_out),
            # B1: the ONE convention. Positive = net off exchanges, exactly as volatile.net_usd and every table row.
            # net_buying_power_usd is the same fact with the opposite sign; nothing on the site reads it for display.
            "net_usd": round(stable_out - stable_in),
        },
        "by_asset": by_asset,
        "by_exchange": by_exchange[:5],
        "by_exchange_kind": kind_rows,
        "top_inflows": inflow_moves[:top_moves],
        "top_outflows": outflow_moves[:top_moves],
        "set_apart": {"usd": sum(m["usd"] for m in apart), "count": len(apart),
                      "moves": sorted(apart, key=lambda m: -m["usd"])[:top_moves]},
        "note": ("Data: Whale Alert public alert archive; exchanges identified by the name on each "
                 "address, and only the very large transfers Whale Alert posts (roughly $50M+) "
                 "appear. An exchange moving coins between its own wallets is not counted. For volatile "
                 "assets, coins moving onto exchanges can precede selling and coins moving off "
                 "suggests accumulation or self-custody. Stablecoins are the opposite: onto an "
                 "exchange is money staged to buy, so they are scored separately. Market data, "
                 "not news, not advice."),
    }


HISTORY_WEEKS = 13

# The public archive only carries the very largest transfers (~$50M+), so a quiet day can
# leave the configured window with zero exchange-relevant moves. Rather than publish a blank
# board, widen the lookback step by step until something appears, and label the board with
# the window it actually shows (render_flows explains the widening to the reader).
WIDEN_HOURS = (48, 72, 168)


def load_from_archive(cfg, window_hours, max_decompressed_bytes=8_000_000):
    """Pull the window's transfers from Whale Alert's FREE public alert archive (keyless;
    see common.whale_archive_transactions and DEVIATIONS D7). Only transfers count as flow
    signal; mints/burns/freezes are not exchange flows."""
    wa = cfg["sources"].get("whale_alert", {})
    url = wa.get("archive_url", common.WHALE_ARCHIVE_URL)
    txns = common.whale_archive_transactions(window_hours, archive_url=url,
                                             max_decompressed_bytes=max_decompressed_bytes)
    return [t for t in txns if t.get("transaction_type") == "transfer"]


# ---- Blockscout fallback (outage cover, 2026-07-25) ---------------------------
# whale-alert.io went dark Jul 22-25 and the board silently served its last snapshot the
# whole time. This fallback keeps the board moving on a keyless second source: Blockscout's
# public Ethereum explorer. Its advanced-filters API does the size filtering server-side
# (per-address paging cannot span a day on a hot wallet: one Binance page covers ~4
# minutes), so each query returns only transfers over the floor, network-wide. Coverage is
# narrower than Whale Alert (Ethereum ERC-20 majors only), so this runs ONLY when the
# archive fetch fails, keeps the same $50M floor the board copy promises, and stamps the
# snapshot with its source so the page attributes the data honestly.
BLOCKSCOUT_API = "https://eth.blockscout.com/api/v2"
BLOCKSCOUT_TX = "https://eth.blockscout.com/tx/"
FALLBACK_MIN_USD = 50_000_000  # same floor as the archive, so "$50M+" stays true

# The ERC-20 majors that carry exchange-flow signal on Ethereum. Stables price at 1.0;
# the rest are priced from Blockscout's own token exchange_rate at fetch time.
FALLBACK_TOKENS = (
    ("USDT", "0xdAC17F958D2ee523a2206206994597C13D831ec7", 6, True),
    ("USDC", "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", 6, True),
    ("WBTC", "0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599", 8, False),
    # no WETH: exchanges take native ETH (which advanced-filters cannot scan without
    # timing out), and WETH transfers are DeFi wrap traffic, not exchange flow signal
)


def _bs_get(path, timeout=30):
    """One Blockscout API call with a single polite retry."""
    import time as _time
    import urllib.request
    last = None
    for i in range(2):
        try:
            req = urllib.request.Request(BLOCKSCOUT_API + path,
                                         headers={"User-Agent": UA,
                                                  "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as e:
            last = e
            if i == 0:
                _time.sleep(3)
    raise last


def _bs_owner(addr_obj, fallback_name=""):
    """Label one side of a transfer from Blockscout's public address tags, reusing the
    pipeline's canonical exchange matcher."""
    tags = ((addr_obj or {}).get("metadata") or {}).get("tags") or []
    for t in tags:
        name = (t.get("meta") or {}).get("main_entity") or t.get("name") or ""
        if name:
            o = common._whale_owner(name)
            if o["owner_type"] == "exchange":
                return o
    name = (addr_obj or {}).get("name") or fallback_name
    return common._whale_owner(name if name else None)


def _bs_ts(iso):
    return datetime.fromisoformat((iso or "").replace("Z", "+00:00")).timestamp()


def _bs_label(addr, cache):
    """Entity label for an arbitrary address. The advanced-filters response strips the
    public tags, and the single-address endpoint never carries them; the one place they
    reliably appear is on LIST-response address objects. So: read the address's freshest
    token-transfers page and label it from its own object there. Cached per address."""
    a = (addr or "").lower()
    if not a:
        return common._whale_owner(None)
    if a not in cache:
        owner = common._whale_owner(None)
        try:
            d = _bs_get(f"/addresses/{addr}/token-transfers?type=ERC-20")
            for it in d.get("items") or []:
                for side in (it.get("from"), it.get("to")):
                    if (side or {}).get("hash", "").lower() == a:
                        owner = _bs_owner(side)
                        break
                else:
                    continue
                break
        except Exception:
            pass  # unlabeled beats unfetched: classify() treats unknown as non-exchange
        cache[a] = owner
    return cache[a]


def load_from_blockscout(window_hours, max_pages=3):
    """The window's $50M+ transfers of the ERC-20 majors, network-wide, in canonical txn
    dicts. One advanced-filters query per token (server-side amount floor), then entity
    labels for each endpoint address. Returns [] on a genuinely quiet window."""
    import time as _time
    cutoff = _time.time() - window_hours * 3600
    txns, seen = [], set()
    labels = {}
    ok_queries = 0
    for sym, contract, dec, is_stable in FALLBACK_TOKENS:
        price = 1.0
        if not is_stable:
            try:
                price = float(_bs_get(f"/tokens/{contract}").get("exchange_rate") or 0)
            except Exception:
                price = 0
            if not price:
                continue  # unpriceable token: skip rather than invent a USD figure
        floor_units = int(FALLBACK_MIN_USD / price)
        page = ""
        base = (f"/advanced-filters?transaction_types=ERC-20"
                f"&token_contract_address_hashes_to_include={contract}"
                f"&amount_from={floor_units}")
        try:
            for _ in range(max_pages):
                d = _bs_get(base + page, timeout=150)
                ok_queries += 1
                done = False
                for it in d.get("items") or []:
                    if not it.get("timestamp"):
                        continue  # pending item; no block time yet
                    ts = _bs_ts(it.get("timestamp"))
                    if ts < cutoff:
                        done = True
                        break
                    if it.get("status") not in (None, "ok", "success"):
                        continue
                    amount = float((it.get("total") or {}).get("value") or 0) / (10 ** dec)
                    usd = amount * price
                    if usd < FALLBACK_MIN_USD:
                        continue
                    h = it.get("hash") or ""
                    key = (h, sym, str((it.get("total") or {}).get("value")))
                    if key in seen:
                        continue
                    seen.add(key)
                    frm = (it.get("from") or {}).get("hash", "")
                    to = (it.get("to") or {}).get("hash", "")
                    txns.append({"timestamp": ts, "blockchain": "ethereum",
                                 "transaction_type": "transfer", "hash": h,
                                 "symbol": sym, "amount": amount, "amount_usd": usd,
                                 "from": _bs_label(frm, labels),
                                 "to": _bs_label(to, labels),
                                 "url": BLOCKSCOUT_TX + h})
                np = {k: v for k, v in (d.get("next_page_params") or {}).items()
                      if v is not None}
                if done or not np:
                    break
                from urllib.parse import urlencode
                page = "&" + urlencode(np)
        except Exception as e:
            common.gh("warning", f"whale_flows: Blockscout query for {sym} failed ({e})")
    if not ok_queries:
        raise RuntimeError("every Blockscout advanced-filters query failed")
    return txns


FALLBACK_NOTE = ("Data: Blockscout public explorer, shown while Whale Alert's feed is "
                 "unavailable: only the very largest Ethereum ERC-20 transfers (USDT, USDC, "
                 "WBTC; $50M and up) appear, so this view is narrower than usual and "
                 "a quiet board may understate activity. For volatile assets, coins moving "
                 "onto exchanges can precede selling and coins moving off suggests "
                 "accumulation or self-custody. Stablecoins are the opposite: onto an "
                 "exchange is money staged to buy, so they are scored separately. Market "
                 "data, not news, not advice.")


def weekly_history(txns, weeks=HISTORY_WEEKS, now=None):
    """Roll exchange-relevant transfers into CALENDAR weeks ending Saturday, Eastern time (oldest -> newest): net volatile
    flow (the accumulation/sell-pressure signal, same scoring as the board) plus the count of exchange-relevant moves.
    SPRINT B (Jack's ruling, Nov 11): calendar weeks, to match the "week ending Nov 07" labels the site already uses. The
    last row is the CURRENT week, still in progress, labeled with the Saturday it will end on; the page draws it hatched
    as "week to date". The trend view for 'have whales been accumulating lately'."""
    import time as _time
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    et = ZoneInfo("America/New_York")
    now = now or _time.time()
    today = datetime.fromtimestamp(now, et).date()
    cur_end = today + timedelta(days=(5 - today.weekday()) % 7)      # Monday=0, Saturday=5
    buckets = [{"net_usd": 0.0, "moves": 0, "apart": 0.0} for _ in range(weeks)]
    for t in txns:
        d = datetime.fromtimestamp(float(t.get("timestamp") or 0), et).date()
        e = d + timedelta(days=(5 - d.weekday()) % 7)
        idx = (cur_end - e).days // 7
        if idx < 0 or idx >= weeks:
            continue
        kind = classify(t)
        if kind in ("internal", "wallet"):
            continue
        b = buckets[idx]
        if kind == "reserve":
            if (t.get("symbol") or "").upper() not in STABLES:
                b["apart"] += float(t.get("amount_usd") or 0)
            continue
        b["moves"] += 1
        if (t.get("symbol") or "").upper() in STABLES:
            continue  # stables are scored separately on the board; the trend is volatile-only
        usd = float(t.get("amount_usd") or 0)
        b["net_usd"] += usd if kind == "outflow" else -usd
    out = []
    for i in range(weeks - 1, -1, -1):
        end = (cur_end - timedelta(days=7 * i)).strftime("%b %d")
        out.append({"week_ending": end, "net_usd": round(buckets[i]["net_usd"]),
                    "moves": buckets[i]["moves"], "set_apart_usd": round(buckets[i]["apart"])})
    return out


def volatile_reading(result):
    """True when the volatile board measured something: a per-asset row, or a nonzero
    inflow or outflow. Stablecoin transfers alone are not a volatile reading."""
    v = (result or {}).get("volatile") or {}
    return bool((result or {}).get("by_asset") or (v.get("inflow_usd") or 0)
                or (v.get("outflow_usd") or 0))


def run(fixture=None, window=None, example=False):
    cfg = common.load_config()
    window_hours = window or cfg.get("whale_flows", {}).get("window_hours", 24)
    top_assets = cfg.get("whale_flows", {}).get("top_assets", 6)
    top_moves = cfg.get("whale_flows", {}).get("top_moves", 6)

    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    history = None
    source = "whale-alert"
    if fixture:
        txns = json.load(open(fixture, encoding="utf-8")).get("transactions", [])
        example = True  # a fixture-derived board is always illustrative
    else:
        import time as _time
        try:
            # One archive read covers both views: the last HISTORY_WEEKS of transfers feed
            # the weekly trend, and the freshest window_hours slice feeds the board.
            txns_hist = load_from_archive(cfg, HISTORY_WEEKS * 7 * 24,
                                          max_decompressed_bytes=32_000_000)
            cutoff = _time.time() - window_hours * 3600
            txns = [t for t in txns_hist if float(t.get("timestamp") or 0) >= cutoff]
            history = weekly_history(txns_hist)
        except Exception as e:
            # SECOND SOURCE before giving up (Jul 22-25 outage postmortem): the archive
            # being down used to freeze the board on its last snapshot indefinitely.
            common.gh("warning", f"whale_flows: archive fetch failed ({e}) -> "
                                 f"trying the Blockscout fallback")
            try:
                txns_hist = load_from_blockscout(WIDEN_HOURS[1])
                cutoff = _time.time() - window_hours * 3600
                txns = [t for t in txns_hist if float(t.get("timestamp") or 0) >= cutoff]
                source = "blockscout"
            except Exception as e2:
                # Fail-open for the BOARD only: keep the committed snapshot rather than
                # fail a deploy over a market-data hiccup. News gates are unaffected.
                common.gh("warning", f"whale_flows: Blockscout fallback failed too ({e2}) "
                                     f"-> skipping (no board written; the previous "
                                     f"snapshot stands).")
                return 0

    result = analyze(txns, window_hours, top_assets, top_moves, example=example, date=date)
    # AN EMPTY VOLATILE READ IS NOT A READING (8 October 2026). The 7 October 23:12Z read
    # held three exchange transfers, all stablecoins, so txn_count was 3 and this widening
    # never ran: the board was written with no volatile row and a net of $0, committed,
    # and /pulse printed "$0 net off exchanges". The widening now runs whenever the
    # volatile board is empty, and when a week holds no volatile move the last good file
    # stays, with its own stamp.
    if not fixture and not volatile_reading(result):
        import time as _time
        for wider in WIDEN_HOURS:
            if wider <= window_hours:
                continue
            cutoff = _time.time() - wider * 3600
            txns = [t for t in txns_hist if float(t.get("timestamp") or 0) >= cutoff]
            result = analyze(txns, wider, top_assets, top_moves, example=example, date=date)
            if volatile_reading(result):
                result["window_widened_from"] = window_hours
                break
        else:
            # Even a week of lookback holds no volatile move: keep the committed snapshot
            # rather than overwrite it with a blank board (same fail-open as an archive
            # fetch error).
            common.gh("warning", f"whale_flows: no volatile exchange transfer in the last "
                                 f"{WIDEN_HOURS[-1]}h -> keeping the previous snapshot.")
            return 0
    if history:
        result["history"] = history
        # baseline: the median week's |net| lets the page say whether the current window
        # is running hot or quiet relative to the last quarter
        import statistics
        abs_nets = sorted(abs(w["net_usd"]) for w in history[:-1] or history)   # the partial current week is not a baseline week
        result["weekly_median_abs_usd"] = round(statistics.median(abs_nets)) if abs_nets else 0
    if source == "blockscout":
        # the page must attribute the data honestly, and the 13-week trend cannot be
        # rebuilt from a window fetch: carry the previous snapshot's history forward.
        result["source"] = "blockscout"
        result["note"] = FALLBACK_NOTE
        try:
            prev = json.load(open(SITE_DATA, encoding="utf-8"))
        except Exception:
            prev = {}
        if not result.get("history") and prev.get("history"):
            result["history"] = prev["history"]
            result["weekly_median_abs_usd"] = prev.get("weekly_median_abs_usd", 0)
    common.write_out(os.path.basename(OUT), result)
    os.makedirs(os.path.dirname(SITE_DATA), exist_ok=True)
    json.dump(result, open(SITE_DATA, "w", encoding="utf-8"), indent=2)
    tag = " [EXAMPLE]" if result["example"] else ""
    v = result["volatile"]
    print(f"whale_flows{tag}: {result['txn_count']} exchange-relevant transfers, volatile net "
          f"${v['net_usd']:,} {v['direction']}, stablecoins onto exchanges "
          f"${result['stablecoins']['net_buying_power_usd']:,} -> {os.path.relpath(SITE_DATA)}")
    return 0


def main():
    argv = sys.argv[1:]
    fixture = argv[argv.index("--fixture") + 1] if "--fixture" in argv else None
    window = int(argv[argv.index("--window") + 1]) if "--window" in argv else None
    example = "--example" in argv
    sys.exit(run(fixture=fixture, window=window, example=example))


if __name__ == "__main__":
    main()
