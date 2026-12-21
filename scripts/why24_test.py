#!/usr/bin/env python3
"""
Why it moved reads its 24 hours (December 21, 2026; Jack's ruling in docs/RULINGS.md).

59 of the 60 verdicts of December 6 to 21 were Unclear: the grade counted only news from 11 PM ET onward,
timed against the largest run of the record's 24 hours, which most days began before midnight. The ruling:
the grade reads the record's own 24 hours, and of the scheduled releases only the major ones (the Fed,
inflation, jobs, GDP) can be named. These cases hold it, on three real records of December 2026
(fixtures/why24/, copied from site/data/why/ as the desk wrote them):

  December 3 morning   Bitcoin -15.0% from 8:35 AM: the 8:30 AM "GDP by County and Personal Income by County"
                       release passed the timing test on the 24 hours. It is minor: never named.
  December 10 morning  the Fed decision of December 9, 2:00 PM: Likely, and named once (the Fed's statement
                       and its implementation note came at the same minute under one name).
  December 11 morning  the Consumer Price Index release, 8:30 AM: Likely.

    python3 scripts/why24_test.py
"""
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import verdict as vd           # noqa: E402
import why_evidence as we      # noqa: E402

FIX = os.path.join(HERE, "fixtures", "why24")


def rec(name):
    return json.load(open(os.path.join(FIX, name + ".json"), encoding="utf-8"))


def main():
    fails, n = [], 0

    def check(label, fn):
        nonlocal n
        n += 1
        try:
            ok = bool(fn())
        except Exception as e:                                   # noqa: BLE001
            ok, label = False, f"{label} (raised {type(e).__name__}: {e})"
        print(("PASS " if ok else "FAIL ") + label)
        if not ok:
            fails.append(label)

    major = ["Employment Situation", "The Employment Situation", "Consumer Price Index", "Producer Price Index",
             "Personal Income and Outlays, November 2026", "Gross Domestic Product, 3rd Quarter 2026 (Advance Estimate)",
             "GDP (Advance Estimate), 3rd Quarter 2026", "FOMC", "Federal Funds Rate", "Non-Farm Employment Change",
             "Core CPI m/m", "Advance GDP q/q"]
    minor = ["GDP by County and Personal Income by County", "GDP by State", "Real Earnings",
             "U.S. International Transactions and Investment Position", "CB Consumer Confidence",
             "Real Personal Consumption Expenditures by State and Real Personal Income by State",
             "Job Openings and Labor Turnover Survey"]
    check("the major releases are credited: " + ", ".join(major),
          lambda: not any(we.minor_release({"scheduled": True, "kind": "release", "release_name": m}) for m in major))
    check("the minor releases are not: " + ", ".join(minor),
          lambda: all(we.minor_release({"scheduled": True, "kind": "release", "release_name": m}) for m in minor))
    check("a reported item is never minor, whatever it names, and neither is a scheduled token unlock",
          lambda: not we.minor_release({"scheduled": False, "kind": "wire", "line": "Real Earnings, November (wire)"})
          and not we.minor_release({"scheduled": True, "kind": "unlock", "line": "TIA token unlock"}))
    marked = we.mark_minor([{"scheduled": True, "kind": "release", "release_name": "Real Earnings", "secondary": False, "secondary_why": ""},
                            {"scheduled": True, "kind": "release", "release_name": "Consumer Price Index", "secondary": False, "secondary_why": ""}])
    check("the evidence step lists a minor release as secondary, with its reason, and leaves a major one graded",
          lambda: marked[0]["secondary"] and marked[0]["secondary_why"] == we.MINOR_WHY and not marked[1]["secondary"])

    pulse = {"movers": {"top100": [{"symbol": "BTC", "price": 45000.0, "open_et": 45656.0, "open_et_day": "2026-12-21",
                                    "chg_24h_pct": -4.4}]}}
    check("the run grades on the evidence record's 24 hours even when the Board has the ET day (grade_day is None)",
          lambda: vd.day_moves(pulse, "2026-12-21")["basis"] == "et_day" and vd.grade_day(pulse, "2026-12-21") is None)

    d3 = rec("2026-12-03-morning")
    g3 = vd.grade(d3, "BTC", vd.grade_day(None, "2026-12-03"))
    check("December 3: Bitcoin's 15% fall is not put on GDP by County (" + str(g3.get("grade")) + ")",
          lambda: g3["kind"] == "graded" and g3["grade"] == "Unclear"
          and not any("county" in (r.get("text") or "").lower() for r in g3.get("refs") or [])
          and "county" not in " ".join(g3.get("line") or []).lower())
    check("December 3: the county release is still in the list beside the move, marked minor",
          lambda: any("by County" in (c.get("line") or "") and we.minor_release(c) for c in d3.get("candidates") or []))

    g10 = vd.grade(rec("2026-12-10-morning"), "BTC", vd.grade_day(None, "2026-12-10"))
    line10 = " ".join(g10.get("line") or [])
    check("December 10: the Fed decision is Likely, over the last 24 hours (" + str(g10.get("grade")) + ")",
          lambda: g10["grade"] == "Likely" and g10["window_words"] == "over the last 24 hours" and "Fed decision" in line10)
    check("December 10: the Fed decision is named once on the card",
          lambda: line10.count("the Fed decision") == 1)

    g11 = vd.grade(rec("2026-12-11-morning"), "BTC", vd.grade_day(None, "2026-12-11"))
    check("December 11: the Consumer Price Index release is Likely (" + str(g11.get("grade")) + ")",
          lambda: g11["grade"] == "Likely" and "Consumer Price Index" in " ".join(g11.get("line") or []))

    a = int(dt.datetime(2026, 12, 20, 13, 35, tzinfo=dt.timezone.utc).timestamp())
    rd = {"hour": "onset", "start_utc": we._iso(a), "end_utc": we._iso(a + 3600), "rows": [], "patterns": []}
    later = int(dt.datetime(2026, 12, 21, 13, 20, tzinfo=dt.timezone.utc).timestamp())
    html_next = vd._readings_html(rd, "x", rows=True, with_section=False, ref=later)
    html_same = vd._readings_html(rd, "x", rows=True, with_section=False, ref=a + 7200)
    check("the readings hour of the day before carries its day (" + html_next[html_next.find("began"):][:48] + ")",
          lambda: "Sun 8:35 AM ET to 9:35 AM ET" in html_next)
    check("the readings hour of the card's own day carries none",
          lambda: "began, 8:35 AM ET to 9:35 AM ET" in html_same)

    print(f"\n{n - len(fails)} of {n} pass")
    if fails:
        print("FAILING:\n  " + "\n  ".join(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
