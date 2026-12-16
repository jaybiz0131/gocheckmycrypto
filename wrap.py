#!/usr/bin/env python3
"""
wrap.py: the DAILY EDITION (The Morning Brief / The Closing Wrap), 2026-07-14.

Jack's product call: the desk is a full media outlet, and a media outlet never posts a
zero-content morning. This stage produces the flagship twice-daily synthesis: what is
really going on, why, and what to watch in the coming days: the voice of reason for a
market in constant panic. It runs AFTER autopilot in the brief workflow and can ALWAYS
publish, because its raw material is already gated: the desk's own published, verified
stories plus the desk's own boards. No new facts enter here.

Gates (fail-closed for the edition, fail-open for the brief: a wrap failure never blocks
story publishing):
  - the writer model is contract-bound to the provided inputs (prompts/wrap.md);
  - a separate checker call (stage "wrapcheck") verifies every specific fact traces to
    the inputs and nothing reads as advice or prediction; one retry with the reasons;
  - deterministic belts: destyle, no em dashes, advice-word lint, length bounds, NFA.

Editions: UTC hour < 14 -> morning (The Morning Brief), else closing (The Closing Wrap).
One edition file per slot per day (rerun-safe). The edition leads the site for its slot
via negative rank (load_content sorts rank ascending within the date; the day's #1 story
is rank 1, morning wrap -1, closing wrap -2 so the newest edition leads).

USAGE
  python3 wrap.py                          # live: write site/content/<date>-<edition>.json
  python3 wrap.py --dry-run                # write out/wrap-preview.json only
  python3 wrap.py --edition morning|closing  # override the clock (tests, replay)
"""

import datetime
import glob
import json
import os
import re
import sys

import common
import edition_repair
import llm as llmlib
import phrases

HERE = os.path.dirname(os.path.abspath(__file__))
CONTENT = os.path.join(HERE, "site", "content")
NFA = "GoCheckMyCrypto reports events. It never advises trades. Nothing here is financial advice."

EDITIONS = {
    "morning": {"name": "The Morning Brief", "slug": "morning-brief", "rank": -1,
                "id_prefix": "wrap-am"},
    # named for the part of the day it covers: a breaking run writes it at any hour between the two slots, and on December 9
    # and 10 "The Afternoon Brief" was published at 10:15 in the morning. The slug is an address and does not change.
    "midday": {"name": "The Midday Brief", "slug": "afternoon-brief", "rank": -2,
               "id_prefix": "wrap-md"},
    "evening": {"name": "The Evening Brief", "slug": "evening-brief", "rank": -3,
                "id_prefix": "wrap-pm"},
    # legacy alias (pre-3-slot cadence); resolves to the evening edition
    "closing": {"name": "The Evening Brief", "slug": "evening-brief", "rank": -3,
                "id_prefix": "wrap-pm"},
}

# THE BOTTOM LINE LANE (owner directive 2026-07-15): the desk's signature element runs
# three times daily forever and is the most interpretation-heavy output the desk
# generates, so it gets its own deterministic guardrail on top of the prompt lane.
# Reporting-synthesis only: no future price direction, no setup/positioning language,
# no advice, no speculative causation.
BOTTOM_LINE_LINT = [
    r"\bsets?\s+(it\s+|us\s+)?up\s+for\b", r"\bpoised\s+(to|for)\b", r"\bbrace\s+for\b",
    r"\bpositioned\s+(to|for)\b", r"\bon\s+track\s+(to|for)\b",
    r"\b(likely|expected|expect(s|ed)?)\s+to\s+(rise|fall|rally|drop|climb|slide|rebound|recover)\b",
    r"\bcould\s+(surge|plunge|rally|crash|moon|tank|soar|collapse)\b",
    r"\bnext\s+leg\b", r"\bbreak(out|down)\s+(toward|to|above|below)\b",
    r"\bmove\s+(higher|lower)\b", r"\b(up|down)side\s+(ahead|coming|from\s+here)\b",
    r"\bprice\s+target\b", r"\bpath\s+to\s+\$", r"\bheading\s+(higher|lower|toward)\b",
    # THE WATCH LINE IS NOT A PRICE CALL (2026-08-27): "watch whether RSI mean
    # reversion triggers a pullback, or if sustained ETF inflows push price past
    # $80,000" killed the 2026-08-26 evening slot at the trace check, which has one
    # retry and no ladder. These two shapes recur; belting them here means the
    # contract ladder rewrites the line at draft time instead.
    r"\bpush(es|ed)?\s+(the\s+)?price\s+(past|above|below|toward)\b",
    r"\btriggers?\s+a\s+(pullback|rally|correction|breakout|rebound)\b",
]


def bottom_line_lint(text):
    """Return the list of directional/predictive lane violations (empty = clean)."""
    low = (text or "").lower()
    return [pat for pat in BOTTOM_LINE_LINT if re.search(pat, low)]


# UNATTRIBUTED EDITORIAL VOICE (2026-07-19): the desk reports attributed observations, it
# does not assert a house opinion. "The honest read is X" states a desk view with no source
# behind it; "the reporting shows X" or "the desk's Whale Watch board shows X" is the same
# thought, sourced. Deterministic belt on top of the prompt rule.
UNATTRIBUTED_LINT = [
    r"\bthe honest read\b", r"\bthe real story (is|here)\b", r"\bthe truth is\b",
    r"\bmake no mistake\b", r"\bwhat(?:'s| is) really going on\b",
    r"\bthe takeaway is clear\b", r"\blet(?:'s| us) be clear\b",
    r"\bthe reality is\b", r"\bmake of (it|that) what you will\b",
]


def unattributed_lint(text):
    """Return unattributed-editorial-voice violations (empty = clean)."""
    low = (text or "").lower()
    return [pat for pat in UNATTRIBUTED_LINT if re.search(pat, low)]

ADVICE_LINT = [r"\byou should\b", r"\bbuy\b", r"\bsell\b", r"\bgood entry\b",
               r"\bwill (rally|crash|pump|dump|10x|moon)\b", r"\bguaranteed\b",
               r"\btime to (buy|sell|enter|exit)\b"]

# Reporting vocabulary, not advice (Editions outage, 2026-07-27): the boards label flows
# with phrases like "sell pressure", and the Tape section quoting them tripped the bare
# \bsell\b pattern on every attempt, so no Edition survived its own belts for two slots
# straight. These compounds DESCRIBE the market; they are stripped before the advice lint
# runs. Bare buy/sell outside them is still advice and still fatal.
REPORTING_VOCAB = re.compile(r"\b(?:buy|sell)(?:-|\s+)(?:off|offs|pressure|orders?|side|wall)s?\b")


def gather_stories(hours=36):
    """The desk's own published stories from the window: already verified + approved, so
    they are legal fact inputs. Editions themselves are excluded (no wrap-of-wraps)."""
    cutoff = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(hours=hours))
    out = []
    for p in sorted(glob.glob(os.path.join(CONTENT, "*.json"))):
        if os.path.basename(p).startswith("example"):
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        if d.get("id", "").startswith("wrap-"):
            continue
        ts = d.get("published_utc") or (d.get("date", "") + "T00:00:00Z")
        try:
            when = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except Exception:
            continue
        if when < cutoff:
            continue
        body = d.get("body", [])
        body = body if isinstance(body, list) else [str(body)]
        out.append({
            "title": d.get("title", ""), "summary": d.get("dek", ""),
            "key_fact": d.get("key_fact", ""),
            "first_paragraphs": body[:2],
            "bottom_line": d.get("bottom_line", ""),
            "date": d.get("date", ""),
            "url": f"/articles/{d.get('slug','')}.html",
        })
    return out


def _dedash(text):
    """House style, applied mechanically: no em/en dashes, entity forms included.
    Same substitutions as site_build.destyle and chartmaster._dedash, applied here so
    the edition never loses a slot to a defect the desk can simply fix."""
    s = str(text or "")
    for ent in ("&mdash;", "&#8212;", "&#x2014;", "&#X2014;"):
        s = s.replace(ent, "\u2014")
    for ent in ("&ndash;", "&#8211;", "&#x2013;", "&#X2013;"):
        s = s.replace(ent, "\u2013")
    s = s.replace(" \u2014 ", ", ").replace("\u2014", ", ")
    return s.replace(" \u2013 ", ", ").replace("\u2013", "-")


def _scope_etf_flows(text, boards):
    """Deterministic repair for the one belt failure the ladder could not write its
    way out of (2026-08-31): an unscoped ETF flow-direction phrase while the day and
    five-session numbers disagree in sign. The signs disagreed continuously from
    ~Aug 28 and Haiku tripped this belt on nearly every attempt Aug 26-31, so the
    desk lost slot after slot to a defect that is mechanical to fix. Same posture as
    the dash repair in wrap_shape: repair at draft time instead of a paid retry that
    repeats the mistake.

    Each unscoped direction phrase near an ETF mention gets the window its OWN
    direction matches appended ("on the day" / "on the week"). The scope words are
    chosen to bucket correctly in the shared lexicon (consistency_gate.METRICS):
    "sessions" buckets as the DAY window there, so the five-session net is scoped
    "on the week", never "across five sessions", which would re-fail the belt. A
    phrase whose direction matches NEITHER window is left alone and still fails the
    belt: that is a wrong fact, not a missing scope."""
    text = str(text or "")
    try:
        import consistency_gate as cg
    except Exception:
        return text
    btc = ((boards or {}).get("etf_flows") or {}).get("btc") or {}
    day = btc.get("latest_net_usd_m") or 0
    wk = btc.get("last5_sessions_net_usd_m") or 0
    day_sign, wk_sign = (day > 0) - (day < 0), (wk > 0) - (wk < 0)
    if not (day_sign and wk_sign) or day_sign == wk_sign:
        return text  # the repair is only defined while the two windows disagree
    low = text.lower()
    if len(low) != len(text):
        return text  # lower() shifted offsets; do not risk a misplaced insert
    m = cg.METRICS["spot ETF flows"]
    scope_for = {("pos" if day_sign > 0 else "neg"): "on the day",
                 ("pos" if wk_sign > 0 else "neg"): "on the week"}
    edits = set()
    for c in re.finditer(m["context"], low):
        window_lo = max(0, c.start() - m["span"])
        window = low[window_lo:c.end() + m["span"]]
        if any(re.search(m[s], window) for s in ("week", "day")):
            continue  # already scoped; a wrong-window claim is the belt's to fail
        dirs = [k for k in ("pos", "neg") if re.search(m[k], window)]
        if len(dirs) != 1:
            continue  # no direction claimed, or dual-grain phrasing the belt permits
        for dm in re.finditer(m[dirs[0]], window):
            edits.add((window_lo + dm.end(), scope_for[dirs[0]]))
    for pos, phrase in sorted(edits, reverse=True):
        text = text[:pos] + " " + phrase + text[pos:]
    return text


# THE ETF FLOOR (Sprint 8.1, Jack, 14 October 2026). On 14 October the 7:08 PM Edition died on
# the ETF window belts three times (a draft, then two Sonnet rescues), with zero stories to
# build a digest from, so the slot published nothing. The belts were right; one sentence about
# the ETFs cost the whole Brief. Two changes: the model is handed both ETF numbers with their
# named windows, and when the ETF window belt is the ONLY belt still failing after the last
# repair, the sentences naming the ETFs are dropped (logged like a twins drop) and the rest
# publishes. Any other belt failure still fails the wrap as before.
ETF_CONTEXT = r"\betfs?\b"


def is_etf_problem(p):
    return "ETF flow claim says" in p or "unscoped ETF flow direction" in p


def etf_window_note(boards):
    """The two Bitcoin ETF numbers, each with its named window and the words that bucket
    correctly in the belt's lexicon ("on the day", "over the week"). "" when there is no read."""
    btc = ((boards or {}).get("etf_flows") or {}).get("btc") or {}
    day, wk = btc.get("latest_net_usd_m"), btc.get("last5_sessions_net_usd_m")
    if not isinstance(day, (int, float)) or not isinstance(wk, (int, float)):
        return ""

    def fig(v):
        return f"{'+' if v >= 0 else '-'}${abs(v):,.1f}M"
    when = btc.get("latest_date") or "latest session"
    return ("spot_etf_windows (Bitcoin spot ETF net flows; state a direction ONLY with its window "
            "named, and never merge the two):\n"
            f"  - on the day, latest session {when}: {fig(day)} "
            f"({'inflow' if day >= 0 else 'outflow'}); write it with the words \"on the day\"\n"
            f"  - over the week, five sessions through {when}: {fig(wk)} net "
            f"({'inflow' if wk >= 0 else 'outflow'}); write it with the words \"over the week\"\n"
            + ("  - the two disagree in sign; give each its own window or say nothing about "
               "ETF direction\n" if (day >= 0) != (wk >= 0) else "") + "\n")


def finish_shape(o, probs, hold):
    """The end of the shape contract: the draft passes, or the belts' problems raise. When ETF
    window problems are ALL that is left, the draft is kept in `hold` for the ETF floor."""
    hold.clear()
    if probs:
        if all(is_etf_problem(p) for p in probs):
            import copy as _copy
            hold["o"] = _copy.deepcopy(o)
        raise llmlib.LLMError("edition failed deterministic belts: " + "; ".join(probs))
    return o


def call_with_etf_floor(client, stage, system, user, validate, hold, belts_fn, status, stamp=""):
    """client.call_json, with the ETF floor under it: when every rung fails and the LAST rung's
    only remaining belt failure was the ETF window belt (`hold` carries that draft), the
    sentences naming the ETFs are dropped, logged, and the draft goes through `validate` again.
    Anything else re-raises."""
    hold.clear()
    try:
        return client.call_json(stage, system, user, validate=validate)
    except llmlib.LLMError:
        o = hold.get("o")
        if o is None:
            raise
        new, dropped = edition_repair.drop_etf_sentences(o, belts_fn, ETF_CONTEXT)
        if new is None:
            raise
        new = validate(new)            # the whole contract again on what is left
        try:
            import twins_gate
            for sent in dropped:
                twins_gate.log_drop("the Edition (ETF window belt)", sent,
                                    "the ETF window belt still failed on the last repair; "
                                    "the sentence is dropped and the rest publishes", stamp)
        except Exception as e:
            common.gh("warning", f"wrap: ETF drops not logged ({e})")
        status["repairs"].append(f"etf floor: dropped {len(dropped)} ETF sentence(s)")
        common.gh("notice", f"wrap: the ETF window belt still failed on the last repair; "
                            f"dropped {len(dropped)} ETF sentence(s) and publishing the rest")
        return new


def belts(article_body, dek, bottom_line, boards=None):
    """Deterministic checks; returns a list of problems (empty = pass)."""
    problems = []
    text = " ".join([article_body, dek, bottom_line])
    # ETF flow windows. The 2026-07-28 edition called a week "the third straight weekly
    # inflow" while also reporting $402.6M of five-session outflows, and nothing
    # deterministic stopped it: the Chart Master had this belt, the edition did not. Same
    # numbers, same belt now. See chartmaster.etf_flow_problems.
    if boards and boards.get("etf_flows"):
        try:
            import chartmaster
            problems += chartmaster.etf_flow_problems(text.lower(), boards["etf_flows"],
                                                      who="edition")
        except Exception as e:
            common.gh("warning", f"wrap: ETF window belt could not run ({e})")
    # Whale flow windows, for the same reason and on the same terms. The edition is a gate
    # surface too (its Bottom Line co-renders on the homepage), so an unscoped whale
    # direction here blocks the publish exactly as one in the Chart Master does. Belting
    # both means the retry ladder catches it instead of the gate, which has no retry.
    if boards and boards.get("whale_flows"):
        try:
            import chartmaster
            problems += chartmaster.whale_flow_problems(text.lower(), boards["whale_flows"],
                                                        who="edition")
        except Exception as e:
            common.gh("warning", f"wrap: whale window belt could not run ({e})")
    # Bitcoin price windows, same contract. The edition talks about bitcoin's direction more
    # than it talks about anything else, so of the three belts this is the one most likely
    # to catch something here.
    if boards and boards.get("assets"):
        try:
            import chartmaster
            problems += chartmaster.price_problems(text.lower(), boards["assets"],
                                                   who="edition")
        except Exception as e:
            common.gh("warning", f"wrap: price window belt could not run ({e})")
    if "—" in text or "–" in text:
        problems.append("em/en dash in the edition")
    low = REPORTING_VOCAB.sub(" ", text.lower())
    for pat in ADVICE_LINT:
        if re.search(pat, low):
            problems.append(f"advice-lint hit: {pat}")
    # The Bottom Line's own guardrail: directional/predictive language is a lane
    # violation in the signature element (and in the dek that frames it).
    for pat in bottom_line_lint(bottom_line + " " + dek):
        problems.append(f"Bottom Line lane violation (directional/predictive): {pat}")
    # Attributed observations, not house opinion: applies to the WHOLE edition.
    for pat in unattributed_lint(text):
        problems.append(f"unattributed editorial voice (attribute it or drop it): {pat}")
    words = len(article_body.split())
    # The band is a runaway guard, not a style enforcer: the prompt's own cap is 850 and
    # the model aims there, so this belt exists to stop a 2,000-word ramble or a 50-word
    # stub. At 950 it killed the 2026-08-12 midday slot over a 952-word body, two words
    # of drift the reader cannot perceive; a near-miss burns a ladder rung (or the whole
    # slot on the last rung) that a real defect might need.
    if not 120 <= words <= 1050:
        problems.append(f"body {words} words outside 120-1050")
    return problems


def check(client, obj, stories, boards, extras=None, edition_date=None):
    """Independent trace check: every specific fact must come from the inputs.

    CALIBRATION (2026-07-26): three straight days of good editions died here on false
    positives (identical dates in different formats, permitted arithmetic synthesis,
    relative weekdays resolved against a story's dateline). The checker's job is
    INVENTED OR CONTRADICTED SUBSTANCE, not formatting.

    THE VERDICT IS DERIVED, NOT ASKED FOR (2026-08-12): asking the model for a global
    APPROVE/REJECT alongside its reasons produced REJECTs whose own reasons said the
    edition was right ("The edition correctly uses 7.4-magnitude... supported by
    inputs" -> REJECT), and a word-list guard could not catch that because the essay
    also contained the word "contradicts". The checker now returns only a structured
    problem list; the verdict is computed here as len(problems) == 0. Fail-closed is
    preserved where it matters, per claim: any claim the checker cannot trace must be
    LISTED, and a malformed problem item fails the contract (climbing the ladder)
    rather than being silently dropped, so sloppy output can never soften the gate.

    `extras` carries any additional permitted inputs the edition was WRITTEN from
    (e.g. the jurisdiction tracker): auditing against fewer inputs than the writer had
    rejects legitimate claims as unverifiable, which cost the 2026-08-12 midday slot.

    `edition_date` is the edition's own slot-anchored ISO date (2026-08-31): without
    it the checker had no way to catch a wrong "today is Friday" framing, because the
    calibration protected weekday references consistent with input datelines, and a
    Sunday edition written as a Friday is exactly that when Friday stories dominate
    the inputs."""
    ed_day = None
    if edition_date:
        try:
            ed_day = datetime.date.fromisoformat(edition_date).strftime("%A")
        except ValueError:
            pass
    user = ("Audit this daily edition against its ONLY permitted inputs. Return every "
            "PROBLEM you find. A problem is exactly one of: a specific fact (number, "
            "name, date, event, outcome) that is ABSENT from the inputs; a specific fact "
            "CONTRADICTED by the inputs ON SUBSTANCE; language that reads as a price "
            "prediction, trade advice, or 'you should' (kind: advice); hype or panic "
            "register (kind: register). These are NOT problems and must never be listed: "
            "(a) the same date or number in a different format ('July 15' vs '15 July "
            "2026'; '60,000' vs 'nearly 60,000'); (b) sums or combinations of input "
            "numbers when the edition labels them as combined or in total; (c) a weekday "
            "reference to a PAST event consistent with that story's own dateline; (d) paraphrase of "
            "an event the inputs carry; (e) phrasing that could be more precise but is "
            "not wrong. Connecting and synthesizing the inputs is allowed and expected; "
            "when two inputs differ because one is newer, the newer figure governs and "
            "citing it is correct. Respond ONLY with JSON: "
            '{"problems": [{"claim": "<the edition\'s exact words>", '
            '"why": "<your reasoning, 1-3 sentences, written FIRST; decide from it: if '
            'your own reasoning concludes the inputs support the claim, do not list '
            'the item at all>", '
            '"kind": "absent"|"contradicted"|"advice"|"register", '
            '"evidence": "<for contradicted: ONLY the conflicting input text QUOTED '
            'VERBATIM, word for word, with no commentary or reasoning of your own; '
            'for absent: a short note; otherwise the offending words>", '
            '"stands": <true|false: your verdict on THIS item alone, decided AFTER '
            'writing why. false whenever your own reasoning concludes the inputs '
            'support, carry, or permit the claim, including characterization, '
            'synthesis, or a through-line built from facts the inputs carry; true '
            'only when a specific fact is genuinely missing or contradicted, or the '
            'language is advice or hype in the desk\'s own voice>}]}. '
            "An edition with nothing wrong returns {\"problems\": []}. List ONLY "
            "problems; never list things the edition got right. If you are unsure "
            "whether a specific fact traces to the inputs, list it as a problem.\n\n"
            "EDITION:\n" + json.dumps(obj, indent=1)
            + "\n\nINPUT STORIES:\n" + json.dumps(stories, indent=1)
            + "\n\nINPUT BOARDS:\n" + json.dumps(boards, indent=1)
            + (("\n\nADDITIONAL PERMITTED INPUTS:\n" + json.dumps(extras, indent=1))
               if extras else "")
            + ((f"\n\nEDITION DATE (computed, authoritative): the edition's own date is "
                f"{edition_date}, a {ed_day}. A weekday presented as the edition's "
                f"current day that is not {ed_day} is a CONTRADICTED fact; a weekday "
                f"reference to a past event is judged against that story's own dateline.")
               if ed_day else ""))
    KINDS = {"absent", "contradicted", "advice", "register"}

    # EVIDENCE IS VERIFIED, NOT TRUSTED (2026-08-12, same evening as the derived
    # verdict): the structured contract exposed WHAT the checker was rejecting on, and
    # two of the first four items refuted themselves ("the input confirms 'per
    # intermediary' so no contradiction" -> listed as a contradiction; a claim listed
    # as ABSENT whose own evidence quoted the input story carrying it). A model cannot
    # be word-listed out of that, but its receipts can be checked mechanically: a
    # CONTRADICTED item must quote the conflicting input verbatim and the quote must
    # actually occur in the inputs; an ABSENT item is invalid if the claim's own words
    # occur verbatim in the inputs. An item that fails verification is a contract
    # violation and climbs the ladder, so the checker either brings real evidence or
    # drops the item; it can never kill a slot with a receipt that does not check out.
    def _norm(s):
        # $1,914.84 and 1914.84 are the same number; the board JSON stores the bare
        # form while prose (and the checker's receipts) carry separators, and the old
        # comma->space scrub made the verbatim window unmatchable (fix list 2026-08-18).
        s = re.sub(r"(?<=\d),(?=\d)", "", str(s))
        return " ".join(re.sub(r"[^a-z0-9$%.]+", " ", s.lower()).split())

    def _windows(s, n=6):
        w = _norm(s).split()
        if len(w) <= n:
            return [" ".join(w)] if w else []
        return [" ".join(w[i:i + n]) for i in range(len(w) - n + 1)]

    # Connectives are arrangement, not content: "opener against Detroit" and "Detroit
    # opener" state one fact. Tuned on the real 2026-08-19 false positive plus two
    # hallucinated controls: with these excluded the true claim scores 1.00 while a
    # wrong-opponent claim scores 0.57 and a wrong-date claim 0.50, so 0.85 keeps a wide
    # margin between "the inputs carry this" and "the writer invented it".
    _STOP = {"the", "a", "an", "of", "to", "in", "on", "at", "for", "and", "or", "is",
             "was", "were", "be", "by", "with", "as", "that", "this", "its", "it",
             "from", "has", "have", "had", "not", "but", "s",
             "against", "over", "after", "before", "between", "during", "amid",
             "versus", "vs", "into", "per"}

    def _claim_words_present(claim, words, need=0.85):
        """Does the input carry this claim's content words, in any order?

        Deliberately strict on CONTENT (numbers and proper nouns are content) and blind to
        arrangement, which is the difference between a fact the inputs carry and a fact
        they do not. A claim whose words are nearly all present is not 'absent'; whether
        it is CONTRADICTED is a different question, judged separately below.
        """
        cw = [w for w in _norm(claim).split() if w not in _STOP]
        if len(cw) < 3:
            return False
        hit = sum(1 for w in cw if w in words)
        return hit / len(cw) >= need


    def check_shape(o):
        # CONTRACT FAILURES ARE FOR MALFORMED OUTPUT ONLY (owner fix list 2026-08-18):
        # the verbatim-receipt rule used to live here, inside the output contract, so a
        # legitimate receipt the normalizer could not match (board JSON is inherently
        # paraphrase; number formatting differed) climbed the retry ladder, exhausted
        # it, and killed slots where nothing was wrong. Receipts are still checked,
        # deterministically, in the screening pass after this call; an unmatchable
        # receipt now routes to binary adjudication instead of failing the run.
        if not isinstance(o.get("problems"), list):
            raise llmlib.LLMError("wrapcheck output missing 'problems' list")
        for p in o["problems"]:
            if not (isinstance(p, dict) and str(p.get("claim", "")).strip()
                    and str(p.get("why", "")).strip()
                    and p.get("kind") in KINDS):
                raise llmlib.LLMError(
                    f"wrapcheck: malformed problem item {str(p)[:120]!r}; every item "
                    f"needs a non-empty 'claim', a non-empty 'why' (your reasoning, "
                    f"written before the verdict), and a 'kind' from "
                    f"absent/contradicted/advice/register")
        return o
    v = client.call_json("wrapcheck",
                         "You are an adversarial fact-trace checker for a news desk. "
                         "List invented or contradicted substance without mercy; never "
                         "list formatting, labeled arithmetic, or paraphrase. You return "
                         "only the problem list; the verdict is computed from it.",
                         user, validate=check_shape)

    # RECEIPT SCREENING, OUTSIDE THE CONTRACT (owner fix list 2026-08-18, item 1): two
    # receipt outcomes disprove the item itself and are deterministic drops: evidence
    # that contains the claim (agreement wearing a contradiction label) and an 'absent'
    # claim occurring verbatim in the inputs. A 'contradicted' receipt that fails the
    # verbatim window is NOT dropped and NOT a contract failure: board-derived evidence
    # is inherently paraphrase, so the item proceeds to the binary adjudication below,
    # which judges claim vs evidence on substance. A judged conflict still kills the
    # edition; fail-closed on real contradictions is unchanged.
    inputs_text = _norm(json.dumps([stories, boards, extras or {}]))
    inputs_words = set(inputs_text.split())

    # BOARDS ARE LICENSED INPUT (2026-08-31): board JSON is inherently paraphrase, so
    # a board-derived figure can never match the verbatim window, and when the binary
    # adjudicator then errored the rejection stood; that chain killed slots over the
    # edition quoting wrap's own permitted boards. An 'absent' claim whose
    # best-matching input chunk is a desk board is a claim ABOUT the boards, and the
    # deterministic direction/window belts already patrol board misstatements. The
    # >= 2 floor keeps a single stray shared word ("etf") from laundering an
    # invented fact through this drop.
    _story_words = [set(_norm(json.dumps(st)).split()) for st in stories]
    _board_words = [set(_norm(json.dumps({k: val})).split())
                    for k, val in (boards or {}).items()]

    def _from_boards(claim):
        cw = set(_norm(claim).split()) - _STOP
        if not cw:
            return False
        best_story = max((len(cw & ws) for ws in _story_words), default=0)
        best_board = max((len(cw & ws) for ws in _board_words), default=0)
        return best_board >= 2 and best_board > best_story

    screened = []
    for p in v["problems"]:
        # THE ITEM'S OWN VERDICT COMES FIRST (family audit 2026-09-02). Every phrase
        # list below was written after a slot died on a self-refuting item ("this is
        # supported paraphrase", "all cited facts align with source material",
        # "permitted under connecting and synthesizing"), and every new wording got
        # past them. The checker now writes its reasoning and THEN says whether the
        # item stands; an item the checker itself withdraws is dropped here, before
        # any word list, and the lists stay as the backstop for a checker that
        # forgets the field.
        _st = p.get("stands", True)
        if _st is False or str(_st).strip().lower() == "false":
            print(f"::notice::wrapcheck: dropped item the checker itself withdrew "
                  f"(stands=false: {str(p.get('claim'))[:80]!r})")
            continue
        if p["kind"] == "register":
            # ATTRIBUTED NEWS IS NOT HYPE (2026-08-25). The register class exists to
            # catch panic or promotion in the DESK'S OWN voice; the checker instead
            # flagged "Iran's Economy Minister said Tehran should 'expect an attack'",
            # a quoted, attributed statement, and the edition died twice for reporting
            # the day's biggest story accurately. If the flagged words carry a
            # quotation or an attribution cue, they are reporting; the check keeps its
            # teeth for unattributed house-voice alarm, which the unattributed-voice
            # belt also patrols.
            _claim = str(p.get("claim", ""))
            _ATTR = re.compile(r'\b(said|says|told|tells|according to|announced|'
                               r'warned|stated|testified|wrote|posted|reported|'
                               r'in a statement|on state television)\b', re.I)
            if ('"' in _claim or '\u201c' in _claim or "\u2018" in _claim
                    or _ATTR.search(_claim)):
                print(f"::notice::wrapcheck: dropped 'register' item that is quoted or "
                      f"attributed reporting, not house-voice hype "
                      f"({_claim[:80]!r})")
                continue
        if p["kind"] == "contradicted":
            ev = str(p.get("evidence", ""))
            nc, ne = _norm(p["claim"]), _norm(ev)
            if nc and ne and (nc in ne or ne in nc):
                print(f"::notice::wrapcheck: dropped 'contradicted' item whose evidence "
                      f"contains the claim itself ({str(p.get('claim'))[:80]!r}); "
                      f"agreement is not a contradiction")
                continue
            # A SELF-REFUTING VERDICT DIES HERE, NOT THE EDITION (owner report
            # 2026-08-25): a checker item affirmed a contradiction, reasoned its way out
            # of it, and ENDED "so this is internally consistent with inputs provided",
            # yet the edition died: the old filter read the START of the rationale and
            # the adjudicator saw evidence[:400], which amputated the reversal at the
            # end. The verdict of finished reasoning lives in its FINAL sentence, so
            # that is what is read. Markers are explicit consistency ASSERTIONS only:
            # "however"/"upon review" alone never trigger the drop, so a real catch
            # whose final sentence still asserts the conflict survives untouched, and
            # the NEG veto stops "NOT internally consistent" from matching.
            rationale = str(p.get("why", "") or ev)
            _sents = [x for x in re.split(r"(?<=[.!?])\s+", rationale.strip()) if x]
            fs = " " + _norm(_sents[-1] if _sents else "") + " "
            _NEG = (" not internally consistent ", " not consistent ", " inconsistent ",
                    " cannot both be true ", " no longer consistent ")
            _POS = (" internally consistent ", " not a contradiction ",
                    " no contradiction ", " can both be true ", " this is consistent ",
                    " is consistent with ")
            if not any(t in fs for t in _NEG) and any(t in fs for t in _POS):
                print(f"::notice::wrapcheck: dropped self-refuting 'contradicted' item "
                      f"whose own reasoning ends by asserting consistency "
                      f"({str(p.get('claim'))[:80]!r})")
                continue
            if not any(w in inputs_text for w in _windows(ev)):
                print(f"::notice::wrapcheck: 'contradicted' receipt is not a verbatim "
                      f"input quote ({str(p.get('claim'))[:80]!r}); treating as "
                      f"paraphrase/board-derived evidence; adjudication decides")
        # A SELF-REFUTING 'ABSENT' DIES HERE TOO (2026-08-27): runs 165 and 896
        # each killed a good edition on 'absent' items whose own reasoning ENDED
        # "The edition's claims match the data exactly" / "confirmed correct". Same
        # final-sentence rule as the contradicted class: explicit support assertions
        # only, with a negation veto, so a real absence whose reasoning merely
        # mentions matching stays listed and still goes to adjudication.
        # THE VERDICT ALSO LIVES UP FRONT AND IN THE RECEIPT (2026-08-31): the
        # Aug 27-29 editions died on items whose no-problem verdict was stated in
        # brackets at the START of the rationale or in the EVIDENCE field
        # ("[Not a problem per rules (e)...]", "[No problem found; claim supported
        # by input board.]"), which a final-sentence-only read never saw. The first
        # sentence and the evidence note are now screened with the same
        # explicit-assertion plus negation-veto rule, per candidate.
        if p["kind"] == "absent":
            _rat = str(p.get("why", "") or p.get("evidence", ""))
            _rs = [x for x in re.split(r"(?<=[.!?])\s+", _rat.strip()) if x]

            def _normsent(s):
                return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", s.lower()).split()) + " "

            _cands = [_normsent(_rs[-1] if _rs else "")]
            if len(_rs) > 1:
                _cands.append(_normsent(_rs[0]))
            if str(p.get("evidence", "")).strip():
                _cands.append(_normsent(str(p.get("evidence", ""))))
            _NEGA = (" does not match ", " do not match ", " not supported ",
                     " cannot be verified ", " not establish ", " conflicts ",
                     " no match ", " not carried ", " not in the inputs ",
                     " not a match ", " is absent ", " not accurate ", " inaccurate ")
            _POSA = (" match the data exactly ", " matches the data exactly ",
                     " match these figures exactly ", " matches these figures exactly ",
                     " no problem ", " not a problem ", " confirmed correct ",
                     " matches the edition ", " supported by the inputs ",
                     " the inputs support ", " claims match ", " is correct ",
                     # the sports desk's run 668 phrasing (2026-08-27)
                     " is accurate ", " statement is accurate ",
                     " statements are accurate ", " claims are accurate ",
                     # the phrasings that killed the Aug 27-29 slots (2026-08-31)
                     " not a problem per rules ", " no actionable problem ",
                     " claim supported by input board ", " no problem found ",
                     " correctly states ")
            if any(not any(t in c for t in _NEGA) and any(t in c for t in _POSA)
                   for c in _cands):
                print(f"::notice::wrapcheck: dropped self-refuting 'absent' item whose "
                      f"own reasoning or evidence asserts the inputs carry it "
                      f"({str(p.get('claim'))[:80]!r})")
                continue
            if _from_boards(p["claim"]):
                print(f"::notice::wrapcheck: dropped 'absent' item whose claim's "
                      f"best-matching input chunk is the desk's own boards, wrap's "
                      f"licensed input ({str(p.get('claim'))[:80]!r})")
                continue
        # ORDER-INDEPENDENT (owner report 2026-08-19). The sliding verbatim window could
        # not match reordered words, so "the Sept. 13 opener against Detroit" failed to
        # match the input's "the Sept. 13 Detroit opener" and a fact the inputs plainly
        # carried survived as an 'absent' problem. Content words, compared as a set, are
        # what "the inputs carry this" actually means.
        if p["kind"] == "absent" and (
                any(w in inputs_text for w in _windows(p["claim"]))
                or _claim_words_present(p["claim"], inputs_words)):
            print(f"::notice::wrapcheck: dropped 'absent' item whose claim occurs "
                  f"verbatim in the inputs ({str(p.get('claim'))[:80]!r})")
            continue
        screened.append(p)
    v["problems"] = screened

    # BINARY ADJUDICATION OF SURVIVORS (2026-08-13, the fourth live run of the night):
    # with the receipts verified, the checker's remaining rejections were quotes that
    # AGREED with the claim ("AS2032" rejected with evidence "identified as AS2032";
    # "above prescribed concentration limits" rejected with "exceeding prescribed
    # safety limits"). Whole-edition auditing is a task the checker demonstrably gets
    # wrong item by item, so each surviving 'contradicted' item is re-asked as the
    # narrowest possible question: input says X, edition says Y, can both be true?
    # Tightly-scoped binary comparison is the regime where these models are reliable;
    # this is the same narrowing that fixed the boundary classifier. An item judged
    # compatible is dropped with a note; a judged conflict stands and still kills the
    # edition (fail-closed on real contradictions is unchanged).
    # The same narrowing for 'absent' items, with retrieval: the sixth live run died on
    # an 'absent' rejection whose own evidence conceded the inputs carry the fact ("The
    # permitted input on Russia cites December 1, 2026 as a stated date") but the claim
    # wrote the date as prose while the input stores it as 2026-12-01, so the verbatim
    # window rule could not see the equivalence, and date-format equivalence is exactly
    # what the calibration says must never cause rejection. Deterministic retrieval
    # picks the input chunks sharing the most words with the claim; the model gets the
    # narrow question "does this excerpt support this statement, any format?".
    def _chunks():
        out = []
        for st in stories:
            out.append(json.dumps(st))
        if boards:
            for k, val in boards.items():
                out.append(json.dumps({k: val}))
        # each permitted block is its own excerpt, and the market context's parts are theirs: one long chunk would put the
        # Fed's sentence and a lawsuit's date in one window
        for k, val in (extras.items() if isinstance(extras, dict) else [("extras", extras)] if extras else []):
            if k == "market_context":
                out += [json.dumps({part: v}) for part, v in val.items()]
            else:
                out.append(json.dumps({k: val}))
        return out

    def _best_excerpts(claim, n=2, size=500):
        """The excerpt must contain the words that made this chunk win.

        WHY NOT c[:size] (owner report 2026-08-19): the chunk is a whole story object
        serialised with title and summary first, so a fixed head slice showed the
        adjudicator the summary fields and cut the body, and it ruled 'unsupported' on a
        fact the body carried two paragraphs down (the Saints' Detroit opener). The window
        now centres on the best-matching region of the chunk, so the evidence that earned
        the ranking is the evidence the model actually reads.
        """
        cw = set(_norm(claim).split())
        scored = sorted(_chunks(), key=lambda c: -len(cw & set(_norm(c).split())))
        out = []
        for c in scored[:n]:
            if len(c) <= size:
                out.append(c)
                continue
            best_at, best_hit = 0, -1
            step = max(1, size // 4)
            for start in range(0, max(1, len(c) - size + 1), step):
                hit = len(cw & set(_norm(c[start:start + size]).split()))
                if hit > best_hit:
                    best_hit, best_at = hit, start
            out.append(("..." if best_at else "") + c[best_at:best_at + size]
                       + ("..." if best_at + size < len(c) else ""))
        return out

    def _date_legend(excerpts):
        """Computed weekday facts for the adjudicator. The checker cannot compute
        weekdays: run 165 killed an edition for calling 2026-08-27 'Thursday'
        because the checker believed that date was a Wednesday (it is a Thursday),
        and the calibration explicitly protects weekday references consistent with
        an input dateline. Deterministic, authoritative, and only for dates the
        excerpts actually carry."""
        days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                "Saturday", "Sunday")
        seen, lines = set(), []
        # the edition's own day rides every legend UNCONDITIONALLY (2026-08-31): a
        # bare wrong "Friday" carries no ISO date to legend, so without this line
        # nothing deterministic could contradict a mislabeled edition day
        if ed_day:
            lines.append(f"the edition's own date is {edition_date}, a {ed_day}; a "
                         f"weekday presented as the edition's current day that is not "
                         f"{ed_day} is a contradicted fact")
        for ds in re.findall(r"\b20\d\d-\d\d-\d\d\b", " ".join(excerpts)):
            if ds in seen:
                continue
            seen.add(ds)
            try:
                lines.append(f"{ds} is a "
                             f"{days[datetime.date.fromisoformat(ds).weekday()]}")
            except ValueError:
                pass
        return (("\nDATE FACTS (computed, authoritative): " + "; ".join(lines) + "\n")
                if lines else "\n")

    kept = []
    for p in v["problems"]:
        if p["kind"] == "absent":
            ex = _best_excerpts(p["claim"])
            q = ("A fact-checker says the EDITION STATEMENT below appears nowhere in the "
                 "permitted inputs. Here are the closest input excerpts.\n"
                 + "\n".join(f"INPUT EXCERPT {i+1}: {e}" for i, e in enumerate(ex))
                 + _date_legend(ex)
                 + f"EDITION STATEMENT: {str(p.get('claim', ''))[:400]}\n"
                 "Do the excerpts carry this statement's substance (the same fact in any "
                 "format; dates and numbers count as the same fact in any format)? "
                 "Synthesis is permitted in this edition: if the statement is a "
                 "characterization, a through-line, or an interpretation built from "
                 "facts the excerpts carry, rather than a NEW specific fact (a new "
                 "number, name, date, event, or outcome), answer supported=true. Answer "
                 "supported=false ONLY when the statement asserts a specific checkable "
                 "fact the excerpts do not carry. "
                 'Respond ONLY with JSON: {"supported": true|false, "why": "<one '
                 'sentence>"}.')
            def _abs_shape(o):
                if not isinstance(o.get("supported"), bool):
                    raise llmlib.LLMError("wrapcheck adjudication missing boolean 'supported'")
                return o
            try:
                a = client.call_json("wrapcheck",
                                     "You judge whether an input excerpt carries a "
                                     "statement's substance. Format differences are "
                                     "irrelevant; substance is what matters.",
                                     q, validate=_abs_shape)
            except llmlib.LLMError:
                kept.append(p)  # adjudication unavailable -> the rejection stands
                continue
            if a["supported"]:
                print(f"::notice::wrapcheck: dropped 'absent' item the inputs carry "
                      f"({str(p.get('claim'))[:80]!r}): {str(a.get('why'))[:120]}")
            else:
                kept.append(p)
            continue
        if p["kind"] != "contradicted":
            kept.append(p)
            continue
        _adj_ev = str(p.get("evidence", ""))
        if not any(w in inputs_text for w in _windows(_adj_ev)):
            # evidence that is not verbatim input text must never impersonate the input
            # (owner report 2026-08-25): adjudicate against retrieved input excerpts
            _adj_ev = " / ".join(_best_excerpts(str(p.get("claim", ""))))
        q = ("Two statements about the same event.\n"
             f"INPUT SAYS: {_adj_ev[:600]}\n"
             f"EDITION SAYS: {str(p.get('claim', ''))[:400]}\n"
             "Could both be true at once (including when one merely rephrases, "
             "abbreviates, or rounds the other)? Respond ONLY with JSON: "
             '{"conflict": true|false, "why": "<one sentence>"}. '
             "conflict=true ONLY if they cannot both be true.")
        def _adj_shape(o):
            if not isinstance(o.get("conflict"), bool):
                raise llmlib.LLMError("wrapcheck adjudication missing boolean 'conflict'")
            return o
        try:
            a = client.call_json("wrapcheck",
                                 "You compare two short statements and say whether they "
                                 "conflict. Paraphrase and rounding are not conflicts.",
                                 q, validate=_adj_shape)
        except llmlib.LLMError:
            kept.append(p)  # adjudication unavailable -> the rejection stands (fail-closed)
            continue
        if a["conflict"]:
            kept.append(p)
        else:
            print(f"::notice::wrapcheck: dropped self-agreeing 'contradicted' item "
                  f"({str(p.get('claim'))[:80]!r}): {str(a.get('why'))[:120]}")
    v["problems"] = kept
    reasons = [f"{p['kind']}: {p['claim']}"
               + (f" [{p['evidence']}]" if str(p.get("evidence", "")).strip() else "")
               + (f" ({p.get('why')})" if str(p.get("why", "")).strip() else "")
               for p in v["problems"]]
    # the surviving claims ride along verbatim so main() can cut exactly those
    # sentences (edition_repair.excise_claims) instead of losing the slot
    check.last_claims = [str(p.get("claim") or "") for p in v["problems"]]
    return not v["problems"], reasons


NARRATIVE_FLOOR = 0.6      # edition_repair.locate's own floor: the claim is this field's
NARRATIVE_VERBATIM = 0.9   # near-verbatim: the line carries the claim wherever else it also is


def narrative_claims(obj, claims):
    """THE NARRATIVE LINE IS NOT THE BRIEF (the check-in of December 1, 2026).

    The Evening Brief of December 1 was withheld whole (run 46767189173) over one item the trace check
    listed in `narrative_line`: the side sentence this same call writes for the home from
    `narrative_inputs`, which check() is never handed, so a line that names the wire's top item is
    "absent" by construction. edition_repair reads body, dek, bottom_line and key_takeaway; it could
    not locate the claim, refused the cut twice, and a Brief whose every checked word had passed was
    lost with it. The part is not the whole: a claim flagged in the narrative line costs the line.
    It is withdrawn here and narrative.edition_line then writes the clause table's, as it does
    whenever the model's line does not hold.

    Returns (obj, the claims still to be cut from the prose, 1 if the line was withdrawn else 0).
    A claim is the line's when the line carries it near verbatim, or when no prose field carries it
    and the line reaches the cutter's own floor. A claim in neither stays in the list, so the cutter
    refuses it exactly as before."""
    line = str((obj or {}).get("narrative_line") or "").strip()
    if not line:
        return obj, list(claims), 0
    rest, withdrawn = [], 0
    for c in claims:
        c = str(c or "").strip()
        if not c:
            continue
        score = edition_repair._coverage(c, line)
        in_prose = bool(edition_repair.locate(c, obj))
        if score >= NARRATIVE_VERBATIM or (not in_prose and score >= NARRATIVE_FLOOR):
            withdrawn = 1
            if in_prose:
                rest.append(c)
        else:
            rest.append(c)
    if not withdrawn:
        return obj, rest, 0
    new = dict(obj)
    new["narrative_line"] = ""
    return new, rest, 1


def repair_by_cutting(cand, claims):
    """The trace loop's one deterministic repair: (the repaired Edition, what was cut) or (None, why).

    The narrative line first (narrative_claims), then the chassis cutter on whatever the checker
    flagged in the prose. Nothing here calls a model and nothing is added: a sentence leaves, or the
    side line does, and what the check passed publishes."""
    cand2, rest, line = narrative_claims(cand, claims)
    if line and not rest:
        return cand2, "withdrawing the narrative line the trace check flagged (the clause table writes it)"
    repaired, cut = edition_repair.excise_claims(cand2, rest)
    if repaired is None:
        return None, cut
    return repaired, (f"cutting {cut} sentence(s) the trace check flagged"
                      + (" and withdrawing the narrative line it flagged (the clause table writes it)" if line else ""))


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _earlier_briefs(date, days):
    """The text of the Briefs published on the `days` days before `date`."""
    out = []
    for n in range(1, days + 1):
        d = (datetime.date.fromisoformat(date) - datetime.timedelta(days=n)).isoformat()
        for ed in EDITIONS.values():
            b = _read_json(os.path.join(CONTENT, f"{d}-{ed['slug']}.json"))
            out += [str(b.get("dek") or ""), str(b.get("bottom_line") or "")] + [str(x) for x in b.get("body") or []]
    return " ".join(out)


def build_item(edition, obj, stories, date, published_utc):
    ed = EDITIONS[edition]
    from site_build import destyle
    paras = [destyle(p.strip()) for p in str(obj.get("body", "")).split("\n") if p.strip()]
    return {
        "id": f"{ed['id_prefix']}-{date}",
        "slug": f"{ed['slug']}-{date}",
        "kind": "brief",
        "title": destyle(f"{ed['name']}: {obj.get('hook_title','').strip()}"
                         if str(obj.get("hook_title") or "").strip() else ed["name"]),
        "dek": destyle(obj.get("dek", "")),
        "date": date, "published_utc": published_utc,
        "category": "daily edition",
        "rank": ed["rank"],
        "author": "GoCheckMyCrypto",
        "key_fact": destyle(obj.get("key_takeaway", "")),
        "bottom_line": destyle(obj.get("bottom_line", "")),
        "human_take": "",
        "body": paras,
        # a quiet-day (boards-only) edition cites what it actually read: the desk's
        # own market boards. An edition with no citation at all fails the canary, and
        # should: every edition names its inputs (owner directive 2026-08-25).
        "sources": ([{"title": s["title"], "url": s["url"]} for s in stories]
                    or [{"title": "The desk's own market boards (quiet-day edition)",
                         "url": "/"}]),
    }


def write_narrative(model_line, readings, wire_top, now_utc, gate=None, path=None):
    """The Edition's narrative line, stored with the readings it was written from
    (narrative.py). The model's line when it holds, the clause table's when it does not."""
    import narrative
    import twins_gate
    gate = gate or twins_gate.Gate(twins_gate.current_snapshot())
    line, by = narrative.edition_line(model_line, readings, wire_top, gate)
    gate.save()
    rec = narrative.record(line, by, readings, wire_top, now_utc)
    narrative.write(rec, path)
    print(f"wrap: narrative line ({by}): {line}")
    return rec


def twins_gate_brief(obj, status=None, gate=None):
    """THE TWINS GATE ON THE BRIEF (Jack, 6 October 2026, and the October 6 Edition's two
    extensions). Our text yields to the snapshot at the run's stamp, never the other way:
      - the lead line (the hook, the dek and the key takeaway): a Bitcoin dollar figure
        more than 1% off the snapshot's price is dropped with its sentence;
      - every field: a week or month figure for a Board coin that is not the snapshot
        series' own, and a direction word about a Board reading that the snapshot's sign
        contradicts, are dropped with their sentence.
    Every drop is logged with both numbers (out/twins-gate.json). The Board is read for
    the comparison only and is never changed."""
    import twins_gate
    gate = gate or twins_gate.Gate(twins_gate.current_snapshot())
    out = dict(obj)
    for k in ("hook_title", "dek", "key_takeaway"):
        if isinstance(out.get(k), str) and out[k].strip():
            out[k] = gate.text(out[k], f"the Brief's lead line ({k})")
    if isinstance(out.get("bottom_line"), str):
        out["bottom_line"] = gate.text(out["bottom_line"], "the Brief's bottom line",
                                       dollars=False)
    if isinstance(out.get("body"), str):
        paras = [p for p in out["body"].split("\n") if p.strip()]
        out["body"] = "\n".join(gate.paragraphs(paras, "the Brief's body", dollars=False))
    elif isinstance(out.get("body"), list):
        out["body"] = gate.paragraphs(out["body"], "the Brief's body", dollars=False)
    # A dek the gate emptied takes the body's first sentence, which already passed; an
    # emptied hook leaves the title as the edition's name alone (build_item).
    if not str(out.get("dek") or "").strip():
        body = out.get("body")
        first = body.split("\n")[0] if isinstance(body, str) else (body or [""])[0]
        out["dek"] = (twins_gate.sentences(first) or [""])[0]
    gate.save()
    if status is not None and gate.drops:
        status.setdefault("repairs", []).append(gate.report())
        status["twins_gate"] = gate.drops
    return out


def main():
    argv = sys.argv[1:]
    dry = "--dry-run" in argv
    now = datetime.datetime.now(datetime.timezone.utc)
    # three slots (Eastern audience clock): 10:40 UTC morning, 17:00 UTC midday,
    # 23:00 UTC evening; the hour windows resolve whichever slot is running
    # MIDNIGHT DRIFT (owner-approved fix, 2026-08-03): the evening cron regularly fires
    # after 00:00 UTC (measured scheduler drift of 1-3 hours), and wall-clock resolution
    # then reads it as the NEXT day's morning slot with an empty story window. Both this
    # desk (2026-08-02 evening, fired 00:07) and its sibling (fired 01:09) lost their
    # evening editions to exactly that. A fire before 05:00 UTC is the previous day's
    # evening slot, dated to the previous day; no scheduled slot legitimately runs in
    # that window.
    # WHICH SLOT IS THIS? Ask the cron that fired, not the clock (2026-08-04: the desk
    # had never once published all three slots in a day, best 2/3, usually 1/3). Cause:
    # wall-clock buckets plus GitHub's measured drift made runs land in the WRONG
    # bucket and steal each other's slots. A morning cron drifting past 14:00 resolved
    # as "midday" and published the midday edition; the real midday run then hit the
    # once-per-slot guard and skipped, so morning AND midday were lost from one drift.
    # github.event.schedule names the cron exactly; the clock is only the fallback for
    # dispatch and watcher-fired runs.
    CRON_SLOT = {"40 10 * * *": "morning", "8 17 * * *": "midday", "8 23 * * *": "evening",
                 "55 10 * * *": "morning", "25 11 * * *": "morning", "23 17 * * *": "midday"}
    cron = (os.environ.get("SLOT_CRON") or "").strip()
    # SLOT_NAME: the slot this run was fired FOR, named by the caller, and it outranks
    # both the cron and the clock. The watcher's slot recovery re-fires the pipeline for
    # a specific missed slot, but the fired run inherits the WATCHER'S cron in SLOT_CRON
    # (not a slot cron), so wrap fell through to the wall clock and regenerated whatever
    # slot the clock said instead (2026-08-12: every recovery of the missed morning brief
    # resolved 'midday' after 14:00, so a morning slot could never be recovered once the
    # clock moved on, and the watcher re-fired it uselessly all afternoon). Accepts the
    # EDITIONS key or the slug, because the watcher names slots by slug.
    slot_name = (os.environ.get("SLOT_NAME") or "").strip().lower()
    # first-wins: "closing" is a legacy alias sharing evening-brief's slug, and the
    # midnight day-anchor below matches on the canonical key
    slug_to_key = {}
    for k, v in EDITIONS.items():
        slug_to_key.setdefault(v["slug"], k)
    if "--edition" in argv:
        edition = argv[argv.index("--edition") + 1]
    elif slot_name in EDITIONS or slot_name in slug_to_key:
        edition = slug_to_key.get(slot_name, slot_name)
        # a recovered evening slot fired past midnight still belongs to its own day
        if edition == "evening" and now.hour < 5:
            now = now - datetime.timedelta(hours=now.hour + 1)
    elif cron in CRON_SLOT:
        edition = CRON_SLOT[cron]
        # A cron that drifts past midnight still belongs to its OWN day, for ALL three
        # slots, judged by the cron's own scheduled hour: a fire earlier in the day than
        # the cron's hour can only mean the fire wrapped past midnight (crons never fire
        # early). The old evening-only <05:00 anchor missed both halves of this:
        # Aug 27's midday cron fired 01:26 and published the NEXT day's afternoon brief
        # 15 hours early (consuming the real Aug-28 slot), and Aug 27's evening cron
        # fired 06:52, outside the 5-hour window, so it targeted Aug 28's evening.
        # The evening brief still publishes onto its own day (the closing wrap read a
        # little late); a wrapped morning or midday fire is a slot whose day has ENDED,
        # so it stands down instead of writing itself onto the next day.
        try:
            cron_hour = int(cron.split()[1])
        except (IndexError, ValueError):
            cron_hour = None
        if cron_hour is not None and now.hour < cron_hour:
            now = now - datetime.timedelta(hours=now.hour + 1)
            if edition != "evening":
                print(f"wrap: cron {cron!r} fired past midnight; the {edition} slot's "
                      f"own day ({now.date().isoformat()}) has ended -> skip")
                return 0
    elif now.hour < 5:
        edition = "evening"
        now = now - datetime.timedelta(hours=now.hour + 1)  # anchor date to the slot's day
    else:
        edition = "morning" if now.hour < 14 else "midday" if now.hour < 20 else "evening"
    # the watcher's own crons are not slot crons and fire this workflow routinely;
    # a notice for them is noise (fix list 2026-08-18, hygiene)
    _watcher_crons = {"17,47 * * * *", "2,17,32,47 * * * *"}
    if (cron and cron not in CRON_SLOT and cron not in _watcher_crons
            and "--edition" not in argv
            and slot_name not in EDITIONS and slot_name not in slug_to_key):
        common.gh("notice", f"wrap: unrecognised cron {cron!r}; resolved '{edition}' "
                            f"by clock. Add it to CRON_SLOT if it is a slot cron.")
    if edition not in EDITIONS:
        print(f"wrap: unknown edition '{edition}'"); return 1
    if os.path.exists(os.path.join(HERE, "PAUSE")):
        print("wrap: PAUSE file present -> skipping"); return 0
    date = now.date().isoformat()
    breaking = os.environ.get("BREAKING") == "1"
    # rerun-safe: one edition per slot per day, EXCEPT a breaking run REGENERATES the
    # current slot's edition in place (owner directive 2026-07-15: a Bottom Line that
    # does not know about the hack from an hour ago reads as asleep). Same file, same
    # URL, refreshed read.
    final_path = os.path.join(CONTENT, f"{date}-{EDITIONS[edition]['slug']}.json")
    refreshing = os.path.exists(final_path)
    if not dry and refreshing and not breaking:
        common.write_out("wrap-status.json", {"edition": edition, "date": date,
                                              "mode": "skip", "reasons": ["already served"]})
        print(f"wrap: {EDITIONS[edition]['name']} already published today -> skip"); return 0

    stories = gather_stories()
    boards = None
    try:
        import chartmaster
        boards = chartmaster.digest()
    except Exception as e:
        common.gh("warning", f"wrap: desk boards unavailable ({e}); edition from stories only")
    if not stories and not boards:
        # nothing to say AND nothing to show: silent is honest, but it is now LOUD
        # silent (owner directive 2026-08-25; the 42h dark spell was invisible because
        # this was a bare print)
        common.gh("warning", "wrap: zero stories in the window and no boards; the "
                             "edition abstains. edition_check counts the gap and fails "
                             "the run once it breaches.")
        common.write_out("wrap-status.json", {"edition": edition, "date": date,
                                              "mode": "abstain",
                                              "reasons": ["no stories and no boards"]})
        return 0
    if not stories:
        # BOARDS-ONLY QUIET-DAY EDITION (owner directive 2026-08-25, and the desk's own
        # doctrine all along: never-empty-slot, and prompts/wrap.md licenses a short
        # honest quiet day). The boards are fresh every run; a market desk with zero
        # publishable stories still has a market to read. The old code checked stories
        # BEFORE fetching boards, so the boards-only edition its own docstring promised
        # was structurally unreachable, and the desk went dark for 42 hours behind
        # green runs while the writer was refusing unreadable sources.
        common.gh("notice", "wrap: zero stories in the window; writing the boards-only "
                            "quiet-day edition the doctrine calls for")

    # within-day continuity: later editions UPDATE and EXTEND the day's coverage rather
    # than repeating it; give the model what already ran today so it can move forward
    earlier = []
    for slug in ("morning-brief", "afternoon-brief"):
        p = os.path.join(CONTENT, f"{date}-{slug}.json")
        if os.path.exists(p) and not p == final_path:
            try:
                e = json.load(open(p, encoding="utf-8"))
                earlier.append({"edition": e.get("title", ""), "dek": e.get("dek", ""),
                                "watch": e.get("bottom_line", "")})
            except Exception:
                pass

    # JURISDICTION TRACKER: regulatory storylines move in steps months apart, so the
    # 36-hour story window forgets them. The tracker carries them (and any dates the desk's
    # own reporting stated) into every edition so a checkpoint never slips. Fail-open.
    regwatch_block = []
    try:
        import regwatch
        regwatch.update()
        regwatch_block = regwatch.for_edition()
    except Exception as e:
        common.gh("warning", f"wrap: jurisdiction tracker unavailable ({e}); edition continues")

    cfg = common.load_config()
    client = llmlib.Client(cfg)
    # WHAT CAME OUT, WHAT IS NEXT, AND THE WIDER MARKET (Jack, 15 December 2026). The Brief was written from the desk's
    # stories and its own boards, and neither carried the Fed, an inflation report or the stock market: the Fed raised its
    # rate on December 9 and no Brief that week said so. macro.py reads the agencies' own pages; every line it hands over
    # is a finished sentence. No model call. Fail-open: without it the Brief is the Brief it was.
    market_context, macro_rec = {}, {}
    try:
        import desk_calendar
        import macro
        macro_rec = macro.current("dry" if dry else client.mode)
        market_context = macro.brief_block(desk_calendar.with_schedules(_read_json(macro.CALENDAR), date), macro_rec,
                                           date, earlier=_earlier_briefs(date, macro.RELEASED_DAYS))
    except Exception as e:
        common.gh("warning", f"wrap: the market context is unavailable ({type(e).__name__}: {e}); edition continues")
    permitted = {k: v for k, v in (("regulatory_watch", regwatch_block), ("market_context", market_context)) if v}
    system = common.load_prompt("wrap.md")
    # one outcome record per slot (out/wrap-status.json): mode synthesis|digest|failed,
    # the repairs applied, and the reasons; the ops ledger and the workflow read it
    status = {"edition": edition, "date": date, "mode": "synthesis", "repairs": [],
              "reasons": []}

    def _belts_fn(o):
        return belts(str(o.get("body", "")), str(o.get("dek", "")),
                     str(o.get("bottom_line", "")), boards)
    # THE WRITER IS TOLD WHAT DAY IT IS (2026-08-31): it never was, so it inferred
    # "today" from the datelines inside the input stories, and the Sunday Aug 30
    # morning brief framed the whole edition as a Friday because the weekend story
    # window was dominated by Friday-dated reporting. Computed from the slot-anchored
    # `date`, never a fresh now(), so the midnight-drift anchoring above is preserved.
    day_name = datetime.date.fromisoformat(date).strftime("%A")
    user = (f"edition: {edition}\n"
            f"edition_date: {day_name}, {date} (this is today; any weekday word "
            f"describing the edition's own day must be {day_name}; input stories may "
            f"describe earlier days by their own datelines)\n\n"
            f"todays_stories:\n{json.dumps(stories, indent=1)}\n\n"
            + (f"desk_boards:\n{json.dumps(phrases.model_boards(boards), indent=1)}\n\n" if boards else
               "desk_boards: (unavailable this run)\n\n")
            + phrases.numbers_block(boards)
            + etf_window_note(boards)
            + (("regulatory_watch (live storylines the desk has covered, with dates its own "
                "reporting stated; name any whose checkpoint is near in WHAT TO WATCH, and "
                "only these dates, never invented ones):\n"
                + json.dumps(regwatch_block, indent=1) + "\n\n") if regwatch_block else "")
            + (("market_context (the Fed, inflation, jobs and stocks, read by the desk from the agencies' own pages and "
                "the last daily closes. `released` came out in the last three days: say what each one said, in its own "
                "figures. `in_force` is what stands. `coming` goes in WHAT TO WATCH with its date. Say what moved and "
                "when; never that one moved the other, unless a story says so):\n"
                + json.dumps(market_context, indent=1) + "\n\n") if market_context else "")
            + (("earlier_editions_today (UPDATE and EXTEND, never repeat; lead with what "
                "changed since):\n" + json.dumps(earlier, indent=1) + "\n") if earlier else ""))

    # THE NARRATIVE LINE'S INPUTS (Sprint 1b item 2): the Board's readings at the run's
    # stamp and the wire's top three, for the one sentence the same call writes.
    narr_r, narr_wire = {}, []
    try:
        import narrative as _narr
        import twins_gate as _tgn
        import wire as _wiren
        narr_r = _narr.readings(_tgn.current_snapshot())
        narr_wire = ((_wiren.load() or {}).get("items") or [])[:3]
        user += ("\nnarrative_inputs (for narrative_line ONLY; never a fact source for the "
                 "body):\n" + json.dumps({"readings": narr_r,
                                          "wire_top3": [w.get("line") for w in narr_wire]},
                                         indent=1) + "\n")
    except Exception as e:
        common.gh("warning", f"wrap: narrative inputs unavailable ({e}); the clause table "
                             f"writes the line")

    etf_hold = {}

    def wrap_shape(o):
        etf_hold.clear()      # only the LAST rung's failure can reach the ETF floor
        # Shape AND belts ride the contract ladder (2026-07-15): a belt failure (length,
        # dash, advice, Bottom-Line lane) retries with the error explained and then gets
        # the Sonnet rescue rung, instead of a same-model retry repeating the mistake
        # (Haiku wrote 993 words against the cap twice before this).
        #
        # EXCEPT DASHES, which are REPAIRED, not retried (2026-08-03: the evening
        # edition died on one em dash, its rescue rung came back empty, and the desk
        # published no edition that slot). House style is a mechanical substitution the
        # site already performs at render (site_build.destyle) and in the Chart Master's
        # read (chartmaster._dedash); bouncing it to a paid model retry that can fail
        # closed traded a certainty for a coin flip. The belt below still runs, so a
        # dash the substitution somehow misses fails the edition exactly as before.
        for k in ("hook_title", "dek", "body", "bottom_line"):
            if isinstance(o.get(k), str):
                o[k] = _dedash(o[k])
            elif isinstance(o.get(k), list):
                o[k] = [_dedash(x) if isinstance(x, str) else x for x in o[k]]
        for k in ("hook_title", "dek", "body", "bottom_line"):
            if not str(o.get(k, "")).strip():
                raise llmlib.LLMError(f"wrap output missing '{k}'")
        # THE WORD CAP IS REPAIRED, NOT RETRIED (2026-08-31, the dash posture): the
        # Aug 30 evening slot burned rungs on 1062- and 1140-word bodies. A body over
        # the 1050 belt is truncated at the last paragraph boundary that brings it
        # under the cap, never below the 120 minimum (a body that cannot be truncated
        # legally still fails the belt exactly as before).
        body = str(o.get("body", ""))
        if len(body.split()) > 1050:
            paras = body.split("\n")
            while paras and len(" ".join(paras).split()) > 1050:
                paras.pop()
            repaired = "\n".join(paras).rstrip()
            if len(repaired.split()) >= 120:
                print(f"::notice::wrap: repaired over-cap body ({len(body.split())} "
                      f"words) by truncating at a paragraph boundary to "
                      f"{len(repaired.split())} words")
                o["body"] = repaired
        probs = belts(str(o.get("body", "")), str(o.get("dek", "")),
                      str(o.get("bottom_line", "")), boards)
        # UNSCOPED FLOW DIRECTION IS REPAIRED TOO (2026-08-31): when the ONLY belt
        # failure is an unscoped ETF flow direction while the day and five-session
        # signs disagree, the window each claim's own direction matches is appended
        # deterministically from the same digest the belt reads (see
        # _scope_etf_flows), instead of burning a rung on the failure mode Haiku
        # repeated on nearly every attempt Aug 26-31. A direction contradicting BOTH
        # windows still fails: that is a wrong fact, not a missing scope.
        if probs and all("unscoped ETF flow direction" in p for p in probs):
            for k in ("dek", "body", "bottom_line"):
                if isinstance(o.get(k), str):
                    o[k] = _scope_etf_flows(o[k], boards)
            reprobed = belts(str(o.get("body", "")), str(o.get("dek", "")),
                             str(o.get("bottom_line", "")), boards)
            if not reprobed:
                print("::notice::wrap: repaired unscoped ETF flow direction by naming "
                      "the window each claim's own direction matches")
            probs = reprobed
        if probs:
            # THE EDITION IS NOT THE SENTENCE (family audit 2026-09-02): a belt hit is
            # cut at sentence grain before a paid rung is spent restating it. The cut
            # cannot invent anything; a belt the cut cannot clear still climbs the
            # ladder exactly as before.
            repaired, cut = edition_repair.belt_repair(
                o, _belts_fn, edition_repair.sentence_probe(_belts_fn))
            if repaired is not None:
                print(f"::notice::wrap: repaired a belt failure by cutting {cut} "
                      f"sentence(s) ({'; '.join(probs)[:160]})")
                status["repairs"].append(f"belt: cut {cut} sentence(s)")
                o.update(repaired)
                probs = []
        return finish_shape(o, probs, etf_hold)

    # THE FLOOR UNDER THE GUARANTEED EDITION (family audit 2026-09-02). Between Aug 25
    # and Sep 2 the three desks filed 40+ "Edition stage failed" issues, and the run
    # logs showed the trace checker withdrawing its own objections in its reasoning
    # while the slot died anyway, after a Haiku attempt and a Sonnet rescue. The
    # order is now: synthesis -> deterministic sentence cuts of exactly what the
    # checker flagged -> the Sonnet rescue -> cuts again -> a plain digest of the
    # desk's own published stories. Every rung after the first is deterministic or
    # already-verified text, so nothing below the synthesis can invent a fact, and
    # the slot is served, which also stops the watcher re-firing the whole story
    # pipeline every 30 minutes for a slot the stories already filled.
    def _trace(o):
        if client.mode != "live":
            return True, [], []
        ok_, reasons_ = check(client, o, stories, boards or {},
                                extras=permitted or None, edition_date=date)
        return ok_, reasons_, list(getattr(check, "last_claims", []) or [])

    obj, failure = None, ""
    try:
        cand = call_with_etf_floor(client, "wrap", system, user, wrap_shape, etf_hold,
                                   _belts_fn, status, stamp=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        for attempt in (1, 2):
            ok, reasons, claims = _trace(cand)
            if ok:
                obj = cand
                break
            # cut first when the damage is small (a few sentences); a rescue rewrite
            # trades one error surface for another, which the kill streaks proved
            if attempt == 2 or len(claims) <= 3:
                # the narrative line is a part too (December 1, 2026): repair_by_cutting
                # withdraws it when the flagged claim is the line's, then cuts the prose
                repaired, cut = repair_by_cutting(cand, claims)
                if repaired is not None:
                    common.gh("notice", f"wrap: repaired the edition by {cut}; the rest "
                                        f"publishes ({'; '.join(reasons)[:200]})")
                    status["repairs"].append(f"trace: {cut} on attempt {attempt}")
                    obj = repaired
                    break
                print(f"::notice::wrap: could not repair by cutting ({cut})")
            if attempt == 2:
                failure = f"trace check failed twice ({'; '.join(reasons[:4])})"
                status["reasons"] = reasons
                common.write_out("wrap-rejected.json", {"edition": edition, "obj": cand,
                                                        "reasons": reasons})
                break
            # the corrective rewrite runs on the rescue model (stage wraprescue, Sonnet):
            # three same-day editions died on legit catches with Haiku retrying Haiku
            cand = call_with_etf_floor(client, "wraprescue", system, user
                                       + "\n\nYour previous attempt failed the fact-trace "
                                         "check; fix exactly these and return the full "
                                         "JSON again:\n- " + "\n- ".join(reasons),
                                       wrap_shape, etf_hold, _belts_fn, status,
                                       stamp=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    except llmlib.LLMError as e:
        failure = f"model stage failed: {e}"
        status["reasons"] = [str(e)]

    if obj is None:
        status["mode"] = "digest"
        fallback = (cfg.get("edition") or {}).get("fallback_digest", True)
        dg = edition_repair.digest_edition(stories, _belts_fn, bottom_line_lint) \
            if fallback else None
        if dg is None:
            status["mode"] = "failed"
            common.write_out("wrap-status.json", status)
            common.gh("error", f"wrap: {failure} and no digest could be built -> NOT "
                               f"published (stories unaffected)")
            return 1
        common.gh("warning", f"wrap: synthesis did not clear its gates ({failure[:300]}); "
                             f"publishing the digest edition built from the desk's own "
                             f"published stories so the slot is served. Read "
                             f"out/wrap-rejected.json for the rejected synthesis.")
        obj = dg

    try:
        obj = twins_gate_brief(obj, status)
    except Exception as e:
        # the gate drops sentences; a crash in it must not cost the slot its Brief
        common.gh("warning", f"wrap: twins gate crashed ({type(e).__name__}: {e}); the "
                             f"Brief publishes as the trace check and belts passed it")
    # a result the whole market waited for is never left out: one the writer did not mention is added in the agency's figures
    try:
        obj, added = macro.ensure_events(obj, market_context, date)
        if added:
            common.gh("notice", f"wrap: the Brief did not mention {len(added)} scheduled result(s); added from the "
                                f"agencies' own pages: {' '.join(added)}")
            status["repairs"].append(f"added {len(added)} scheduled result(s)")
    except Exception as e:
        common.gh("warning", f"wrap: the scheduled results were not checked ({type(e).__name__}: {e})")
    if not dry:
        try:
            write_narrative(obj.get("narrative_line"), narr_r, narr_wire,
                            now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        except Exception as e:
            common.gh("warning", f"wrap: the narrative line was not written ({e}); the "
                                 f"previous one stands")
    item = build_item(edition, obj, stories, date, now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    try:
        item["sources"] += macro.sources(macro_rec, " ".join([item["dek"], item["bottom_line"]] + item["body"]))
    except Exception as e:
        common.gh("warning", f"wrap: the agencies' pages were not added to the sources ({type(e).__name__}: {e})")
    if obj.get("digest"):
        item["digest"] = True
    status["words"] = len(" ".join(item["body"]).split())
    if dry:
        common.write_out("wrap-preview.json", item)
        common.write_out("wrap-status.json", status)
        print(f"wrap: DRY RUN {EDITIONS[edition]['name']} "
              f"({len(' '.join(item['body']).split())} words, {len(stories)} input stories) "
              f"-> out/wrap-preview.json")
        return 0
    json.dump(item, open(final_path, "w", encoding="utf-8"), indent=2)
    common.write_out("wrap-status.json", status)
    print(f"wrap: published {EDITIONS[edition]['name']} [{status['mode']}] "
          f"({len(' '.join(item['body']).split())} words) -> {os.path.relpath(final_path)} "
          f"[budget {client.budget.summary()}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
