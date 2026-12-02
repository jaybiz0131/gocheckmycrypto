#!/usr/bin/env python3
"""The check-in after C-DONE (December 1, 2026): the narrative line is not the Brief.

WHAT HAPPENED. The Evening Brief of December 1 was not published (run 46767189173, crypto-news-brief.yml #590). Its
body, dek, key takeaway and Bottom Line passed every belt and the trace check. The one item the check listed was in
`narrative_line`, the side sentence the same call writes for the home from `narrative_inputs` (the Board's readings and
the wire's top three), which the checker is never handed: "a quiet session with no fresh news beyond a stablecoin
rulemaking timeline warning from a Fed governor" was the wire's own top line, and absent from the checker's inputs by
construction. `edition_repair.excise_claims` reads body, dek, bottom_line and key_takeaway, so it could not locate the
claim, refused the cut on both attempts, the day's one story was too short for a digest, and the slot guard stood the
7:40 PM and 8:40 PM dispatches down. The whole Brief was lost to a sentence that is not in the Brief.

THE RULE (the part is not the whole, ruled three times on this chassis). A claim the checker flags in the narrative
line costs the narrative line: it is withdrawn, the clause table writes the home's line as it does whenever the model's
does not hold (narrative.edition_line), and the Brief publishes as checked. A claim that is in the prose is still cut at
sentence grain, and a claim that can be located nowhere still refuses, because the offending text might survive.

The fixture is that run's own out/wrap-rejected.json. No network, no model call.

  python3 scripts/checkin_test.py      # exit 1 on any failure
"""
import copy
import inspect
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
FIXTURE = os.path.join(HERE, "fixtures", "checkin", "wrap-rejected-2026-12-01.json")
PROSE = ("hook_title", "dek", "key_takeaway", "body", "bottom_line")


def guarded(fails, msg, fn):
    try:
        ok = bool(fn())
    except Exception as e:                                   # noqa: BLE001
        ok, msg = False, f"{msg} [{type(e).__name__}: {str(e)[:120]}]"
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        fails.append(msg)


def flagged(reasons):
    """The checker's claims as wrap.check hands them to main(): 'kind: CLAIM [evidence] (why)'."""
    return [r.split(": ", 1)[1].split(" [", 1)[0] for r in reasons]


def unit():
    fails = []
    print("The check-in: the narrative line is not the Brief")
    import edition_repair as er
    import narrative
    import wrap
    fx = json.load(open(FIXTURE, encoding="utf-8"))
    rejected, claims = fx["obj"], flagged(fx["reasons"])
    guarded(fails, "the fixture is the December 1 run's: one flagged claim, verbatim in the narrative line and in no prose field",
            lambda: len(claims) == 1 and claims[0] in rejected["narrative_line"]
            and not any(claims[0] in str(rejected[k]) for k in PROSE) and er.locate(claims[0], rejected) == [])

    def dec1():
        return wrap.repair_by_cutting(copy.deepcopy(rejected), list(claims))

    guarded(fails, "December 1: the Brief the check rejected is repaired, not refused",
            lambda: dec1()[0] is not None)
    guarded(fails, "December 1: every word of the Brief stands as checked (title, dek, key takeaway, body, Bottom Line)",
            lambda: all(dec1()[0][k] == rejected[k] for k in PROSE))
    guarded(fails, "December 1: the narrative line is withdrawn, so the flagged words are in nothing that publishes",
            lambda: dec1()[0]["narrative_line"] == "" and claims[0] not in json.dumps(dec1()[0]))
    guarded(fails, "December 1: the repair is named for the run's log and its status file",
            lambda: "narrative line" in dec1()[1])
    guarded(fails, "a withdrawn line is written by the clause table (narrative.edition_line: by 'table'), never left empty",
            lambda: (lambda ln, by: by == "table" and len(ln) > 20)(
                *narrative.edition_line(dec1()[0]["narrative_line"], {}, [], None)))

    body_claim = "The story states only that this date is on the calendar; it does not characterize what the report might show or how markets might react."
    guarded(fails, "the fixture's body carries the sentence the next cases flag",
            lambda: body_claim in rejected["body"])

    def both():
        return wrap.repair_by_cutting(copy.deepcopy(rejected), [body_claim] + list(claims))

    guarded(fails, "a claim in the body and a claim in the line: the sentence is cut, the line withdrawn, the rest publishes",
            lambda: both()[0] is not None and body_claim not in both()[0]["body"] and both()[0]["narrative_line"] == ""
            and both()[0]["bottom_line"] == rejected["bottom_line"])

    def body_only():
        return wrap.repair_by_cutting(copy.deepcopy(rejected), [body_claim])

    guarded(fails, "a claim in the body alone: the sentence is cut and the narrative line stands as written",
            lambda: body_only()[0] is not None and body_claim not in body_only()[0]["body"]
            and body_only()[0]["narrative_line"] == rejected["narrative_line"])
    twice = copy.deepcopy(rejected)
    twice["body"] = twice["body"] + " " + twice["narrative_line"]

    def in_both():
        return wrap.repair_by_cutting(copy.deepcopy(twice), list(claims))

    guarded(fails, "a claim the body repeats from the line leaves both: the sentence is cut and the line withdrawn, the words survive nowhere",
            lambda: in_both()[0] is not None and claims[0] not in json.dumps(in_both()[0])
            and in_both()[0]["narrative_line"] == "" and in_both()[0]["bottom_line"] == rejected["bottom_line"])
    guarded(fails, "a claim located nowhere still refuses the repair (the offending text might survive), with the line it could not find named",
            lambda: (lambda o, why: o is None and "could not locate" in str(why))(
                *wrap.repair_by_cutting(copy.deepcopy(rejected), ["an invented merger between two exchanges nobody named"])))
    guarded(fails, "a claim located nowhere beside a claim in the line: still refused, nothing half repaired",
            lambda: wrap.repair_by_cutting(copy.deepcopy(rejected), list(claims) + ["an invented merger between two exchanges nobody named"])[0] is None)
    titled = dict(copy.deepcopy(rejected), hook_title="Zebra Quorum Yields Umbrella Verdict")   # words no field shares
    guarded(fails, "a claim that is the title, and nowhere else, still refuses (the chassis cutter's own rule), and the line stands",
            lambda: (lambda o, why: o is None and "title" in str(why))(
                *wrap.repair_by_cutting(titled, [titled["hook_title"]])))
    guarded(fails, "an Edition with no narrative line is repaired as before (the sentence cut, no line invented)",
            lambda: (lambda o: o is not None and body_claim not in o["body"] and "narrative_line" not in o)(
                wrap.repair_by_cutting({k: v for k, v in copy.deepcopy(rejected).items() if k != "narrative_line"}, [body_claim])[0]))
    guarded(fails, "a word or two shared with the line does not withdraw it: the claim must be the line's own (coverage 0.6, or 0.9 beside a prose match)",
            lambda: (lambda o, why: o is None)(*wrap.repair_by_cutting(copy.deepcopy(rejected), ["a Fed governor resigned over a quiet merger"])))

    src = inspect.getsource(wrap.main)
    guarded(fails, "main()'s trace loop repairs through repair_by_cutting and calls excise_claims nowhere itself",
            lambda: "repair_by_cutting(cand, claims)" in src and "excise_claims" not in src)
    guarded(fails, "repair_by_cutting still cuts prose with edition_repair.excise_claims (the chassis cutter, unchanged)",
            lambda: "edition_repair.excise_claims" in inspect.getsource(wrap.repair_by_cutting))
    return fails


def main():
    fails = unit()
    print(f"\nThe check-in: {'PASS' if not fails else 'FAIL'} ({len(fails)} failure(s))")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
