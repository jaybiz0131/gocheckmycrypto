#!/usr/bin/env python3
"""N-1: the health gate's rules on fixed inputs (no network, no token, no model call).

The crypto case is the desk's own November 22 morning: the live feeds, read at about 8:00 PM ET on
November 21, said the newest Brief was the Evening Brief of November 12 (as_of 2026-11-12T23:16:26Z)
and the Board's prices were stamped 27 seconds before the noon build of November 21. The gate at 7 AM
ET on November 22 would have sent one mail, for the Brief, and none for the Board.

  python3 scripts/health_gate_test.py      # exit 1 on any failure
"""
import datetime as dt
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
UTC = dt.timezone.utc
# THE FAMILY PIN (the check-in of December 1, 2026). scripts/health_gate.py is one file, byte for byte the same on Sports
# and Crypto: the desk is chosen at run time, never by an edit. This is its sha256, and the same constant is in
# gocheckmysports' copy of this test. A change to the gate is made on both desks in the same session and both pins move
# together; a desk whose file drifts goes red here before it can decide a mail differently from its twin.
FAMILY_PIN = "3f10c4b7683894b6089f0395608a53f0b95f381d6d411d0532f955ec6afdabfd"


def guarded(fails, msg, fn):
    try:
        ok = bool(fn())
    except Exception as e:                                   # noqa: BLE001
        ok, msg = False, f"{msg} [{type(e).__name__}: {str(e)[:120]}]"
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        fails.append(msg)


def unit():
    fails = []
    print("N-1 health gate")
    import health_gate as hg
    u = hg.utc
    now = u("2026-11-22T12:03:00Z")                         # 7:03 AM EST
    built, board_asof, board_built = u("2026-11-21T17:01:29Z"), u("2026-11-21T17:01:02Z"), u("2026-11-21T17:01:29Z")
    got = hg.crypto_findings(now, built, u("2026-11-12T23:16:26Z"), board_asof, board_built)
    guarded(fails, "Nov 22: the Brief of Nov 12 is a finding, named with its ET time",
            lambda: len(got) == 1 and got[0].startswith("No Brief or morning read for a full day")
            and "Nov 12, 6:16 PM ET" in got[0])
    guarded(fails, "a Brief from last evening is no finding",
            lambda: not hg.crypto_findings(now, built, u("2026-11-22T00:16:00Z"), board_asof, board_built))
    guarded(fails, "a Brief 23 hours old is no finding; 25 hours is",
            lambda: not hg.crypto_findings(now, built, now - dt.timedelta(hours=23), board_asof, board_built)
            and hg.crypto_findings(now, built, now - dt.timedelta(hours=25), board_asof, board_built))
    guarded(fails, "the Board 18 hours old at its build (a CoinGecko refusal) is a finding",
            lambda: any("Board's prices were 18.0 hours old" in f for f in hg.crypto_findings(
                now, built, now - dt.timedelta(hours=2), board_built - dt.timedelta(hours=18), board_built)))
    guarded(fails, "the Board 5 hours old at its build is no finding (six is the line)",
            lambda: not hg.crypto_findings(now, built, now - dt.timedelta(hours=2), board_built - dt.timedelta(hours=5),
                                           board_built))
    guarded(fails, "the Board's wall-clock age is not the rule: 19 hours after a fresh build is no finding",
            lambda: not hg.crypto_findings(now, built, now - dt.timedelta(hours=2), now - dt.timedelta(hours=19),
                                           now - dt.timedelta(hours=19)))
    guarded(fails, "a site that has not built for 25 hours is a finding, and an unreadable stamp is one",
            lambda: hg.site_finding(now, now - dt.timedelta(hours=25)) and hg.site_finding(now, None)
            and not hg.site_finding(now, now - dt.timedelta(hours=13)))
    guarded(fails, "one gate a day: 6:03 AM ET stands down, 7:03 runs, a second 7 AM run stands down, a dispatch runs",
            lambda: not hg.should_run(u("2026-11-22T11:03:00Z"), "schedule", 0)[0]
            and hg.should_run(u("2026-11-22T12:03:00Z"), "schedule", 0)[0]
            and not hg.should_run(u("2026-11-22T13:20:00Z"), "schedule", 1)[0]
            and hg.should_run(u("2026-11-22T03:00:00Z"), "workflow_dispatch", 3)[0])
    guarded(fails, "in summer the 11:03 UTC tick is 7:03 AM EDT and runs",
            lambda: hg.should_run(u("2026-07-20T11:03:00Z"), "schedule", 0)[0])
    # S-DONE (Sports), brought here by C-CHECKIN, a fault found while reading the rule: in Eastern STANDARD time the 11:03 UTC cron is 6:03 AM ET. It
    # stands down as too early, and was then counted as "today's gate" by the 12:03 one, which stood down as
    # well: on a day GitHub delivered both on time there was no gate at all. Only a run created at or after
    # 7 AM ET is the day's gate.
    guarded(fails, "the 6:03 AM ET run that stood down is not today's gate: the 7:03 one still runs",
            lambda: hg.gates_today(u("2026-11-26T12:03:20Z"), [
                {"id": 1, "event": "schedule", "status": "completed", "display_title": "Health gate (7 AM Eastern)", "created_at": "2026-11-26T11:03:10Z"},
                {"id": 2, "event": "schedule", "status": "in_progress", "display_title": "Health gate (7 AM Eastern)", "created_at": "2026-11-26T12:03:05Z"}], 2) == 0)
    # S-DONE (Sports), brought here by C-CHECKIN: GitHub delivered neither health cron on November 25 by 2:30 PM ET, and the 24th's ran at 4:05 PM.
    # On Crypto GitHub delivered it between 1:41 and 4:59 PM ET every day from November 25 to 29.
    # The desk's Worker-dispatched runs start the day's gate when no gate has run since 7 AM ET.
    R = lambda created, event="schedule", status="completed", title="Health gate (7 AM Eastern)", i=1: {
        "id": i, "event": event, "status": status, "display_title": title, "created_at": created}
    eve = u("2026-11-25T23:40:00Z")                      # 6:40 PM ET, the evening brief's fire
    scases = [
        ("6:40 PM ET and no gate today", eve, [R("2026-11-24T21:05:48Z"), R("2026-11-24T22:07:04Z")], True),
        ("before 7 AM ET", u("2026-11-25T11:50:00Z"), [], False),
        ("GitHub's cron ran today", eve, [R("2026-11-25T12:03:10Z")], False),
        ("a gate the desk started is still running", eve,
         [R("2026-11-25T23:10:00Z", "workflow_dispatch", "in_progress", "Health gate (7 AM Eastern) (start)")], False),
        ("only a hand dispatch today", eve, [R("2026-11-25T15:00:00Z", "workflow_dispatch")], True),
        ("the runs could not be read", eve, None, False),
    ]
    for name, now2, runs, want in scases:
        guarded(fails, f"start: {name}: {'starts' if want else 'does not start'} the gate",
                lambda now2=now2, runs=runs, want=want: hg.start_due(now2, runs)[0] is want)
    guarded(fails, "a gate the desk started keeps the day's rule: it runs when none ran, stands down when one did; a hand dispatch always runs",
            lambda: hg.should_run(eve, "workflow_dispatch", 0, "start")[0]
            and not hg.should_run(eve, "workflow_dispatch", 1, "start")[0]
            and not hg.should_run(u("2026-11-25T11:50:00Z"), "workflow_dispatch", 0, "start")[0]
            and hg.should_run(eve, "workflow_dispatch", 1, "")[0])
    guarded(fails, "today's gates: the cron's and the desk's own count, a hand dispatch and this run do not",
            lambda: hg.gates_today(eve, [R("2026-11-25T12:03:10Z", i=1),
                                         R("2026-11-25T23:10:00Z", "workflow_dispatch", "completed", "Health gate (7 AM Eastern) (start)", 2),
                                         R("2026-11-25T15:00:00Z", "workflow_dispatch", i=3),
                                         R("2026-11-25T23:39:00Z", i=4), R("2026-11-24T22:07:04Z", i=5)], 4) == 2)
    guarded(fails, "the family pin: scripts/health_gate.py is byte for byte the file Sports runs (sha256 pinned on both desks)",
            lambda: hashlib.sha256(open(os.path.join(HERE, "scripts", "health_gate.py"), "rb").read()).hexdigest() == FAMILY_PIN)
    return fails


# ---- C-CHECKIN (November 30, 2026): the gate brought to the Sports shape, read as whole days -----------------
# A day is a list of gate runs in the order GitHub created them. Each run is the real main() on a fixed clock
# with the site's stamps, the feeds and the run list answered from the fixture (no network, no token). A run
# that exits 1 is the one "Run failed" mail. The Worker-dispatched runs (the watcher from 8:00 AM ET, the
# morning read at 8:15) ask start_due() first and add a "(start)" run when it says so.

def _site(built, brief, prices, board_built):
    return {"stamp.txt": f"commit abc\nbuilt {built}\n", "brief/latest": {"as_of_utc": brief},
            "markets": {"as_of_utc": prices, "built_utc": board_built, "data": {"prices_as_of_utc": prices}}}


def run_day(day, site, crons, starts):
    """Simulate one ET day. `crons`: UTC times GitHub delivered a cron. `starts`: UTC times a
    Worker-dispatched run asked whether to start the gate. Returns [(created, kind, exit)], where exit
    is 0 (ran, healthy), 1 (ran, the one mail) or "down" (stood down)."""
    import types
    import health_gate as hg
    u = hg.utc
    runs, out, n = [], [], [100]
    events = sorted([(u(t), "cron") for t in crons] + [(u(t), "ask") for t in starts], key=lambda e: e[0])

    def gate(created, event, by):
        n[0] += 1
        rid = n[0]
        title = "Health gate (7 AM Eastern)" + (f" ({by})" if by else "")
        me = {"id": rid, "event": event, "status": "in_progress", "display_title": title,
              "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ")}
        runs.insert(0, me)

        class Fixed(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return created + dt.timedelta(seconds=20)
        keep = (hg.datetime, hg.fetch, hg.feed, hg.gh_api, dict(os.environ))
        try:
            hg.datetime = types.SimpleNamespace(datetime=Fixed, timedelta=dt.timedelta, timezone=dt.timezone)
            hg.fetch = lambda url, **k: site["stamp.txt"] if url.endswith("/stamp.txt") else None
            hg.feed = lambda base, name: site.get(name)
            hg.gh_api = lambda path: {"workflow_runs": [dict(r) for r in runs]} if "health.yml" in path else {"workflow_runs": []}
            os.environ.update({"GITHUB_EVENT_NAME": event, "BY": by, "GITHUB_RUN_ID": str(rid),
                               "GITHUB_REPOSITORY": "jaybiz0131/gocheckmycrypto"})
            os.environ.pop("GITHUB_STEP_SUMMARY", None)
            import contextlib
            import io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = hg.main([])
            if "standing down" in buf.getvalue():
                code = "down"                      # stood down: neither a gate nor a mail
        finally:
            hg.datetime, hg.fetch, hg.feed, hg.gh_api = keep[:4]
            os.environ.clear()
            os.environ.update(keep[4])
        me["status"] = "completed"
        out.append((created, "start" if by else event, code))

    for t, kind in events:
        if kind == "cron":
            gate(t, "schedule", "")
        elif getattr(hg, "start_due", None):        # a gate with no starter (main before C-CHECKIN) starts nothing
            due, _why = hg.start_due(t, [dict(r) for r in runs])
            if due:
                gate(t + dt.timedelta(seconds=30), "workflow_dispatch", "start")
    return out


def days():
    fails = []
    print("C-CHECKIN: the gate as whole days (one mail when down, none when not, run by 8:16 AM ET)")
    asks = ["2026-12-01T13:00:30Z", "2026-12-01T13:15:30Z", "2026-12-01T13:30:30Z", "2026-12-01T23:00:30Z"]
    # Tuesday December 1, 2026 (Eastern standard time). DOWN: the newest Brief is Sunday evening's, 37 hours
    # old at 8 AM; the site last built Monday 8:20 AM. GitHub delivers both crons on time (6:03 and 7:03 AM).
    down = _site("2026-11-30T13:20:13Z", "2026-11-29T23:15:09Z", "2026-11-30T13:19:51Z", "2026-11-30T13:20:13Z")
    ok = _site("2026-12-01T13:20:10Z", "2026-11-30T23:15:00Z", "2026-12-01T13:19:50Z", "2026-12-01T13:20:10Z")
    cases = [
        ("down, both crons on time and no starter needed: the 7:03 AM run is the day's gate and mails once",
         down, ["2026-12-01T11:03:10Z", "2026-12-01T12:03:10Z"], asks, 1),
        ("down, GitHub delivers the crons at 2:59 and 4:23 PM: the 8:00 AM start mails once, the crons stand down",
         down, ["2026-12-01T19:59:04Z", "2026-12-01T21:23:53Z"], asks, 1),
        ("down, no cron at all: the desk's own start still mails once",
         down, [], asks, 1),
        ("healthy (the read of November 29): no mail, whichever starts it", ok,
         ["2026-12-01T19:59:04Z", "2026-12-01T21:23:53Z"], asks, 0),
        ("healthy, both crons on time: no mail", ok, ["2026-12-01T11:03:10Z", "2026-12-01T12:03:10Z"], asks, 0),
    ]
    for name, site, crons, starts, mails in cases:
        def verdict(site=site, crons=crons, starts=starts, mails=mails):
            got = run_day("2026-12-01", site, crons, starts)
            sent = sum(1 for _t, _k, c in got if c == 1)
            # the day's gate (a run that did not stand down) ran by 8:16 AM ET: GitHub's 7:03 or the desk's start
            gated = [t for t, _k, c in got if c in (0, 1) and t <= dt.datetime(2026, 12, 1, 13, 16, tzinfo=UTC)]
            print(f"         {[(t.strftime('%H:%MZ'), k, c) for t, k, c in got]}")
            return sent == mails and bool(gated)
        guarded(fails, name, verdict)
    import health_gate as hg
    guarded(fails, "after the day's gate, the watcher's later asks start nothing (one gate a day)",
            lambda: [k for _t, k, _c in run_day("2026-12-01", ok, [], asks)].count("start") == 1)
    guarded(fails, "Crypto keeps its own thresholds: a Brief 24 hours old and a Board six hours old at its build",
            lambda: hg.PUBLISH_HOURS == 24 and hg.BOARD_HOURS == 6)
    guarded(fails, "the Board's age is read from the prices' own time when the feed carries it",
            lambda: hg.board_asof({"as_of_utc": "2026-12-01T01:00:00Z", "data": {"prices_as_of_utc": "2026-12-01T13:19:50Z"}})
            == hg.utc("2026-12-01T13:19:50Z"))
    return fails


def main():
    fails = unit() + days()
    print(f"\nN-1 health gate: {'PASS' if not fails else 'FAIL'} ({len(fails)} failure(s))")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
