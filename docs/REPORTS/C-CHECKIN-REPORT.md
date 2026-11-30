# C-CHECKIN report, November 30, 2026

One Claude Code cloud session on gocheckmycrypto, with gocheckmysports attached (push) and gcm-newsroom attached read-only.
Opened Monday, November 30, 2026, 10:04 AM ET (15:04 UTC). U-5 form: one line per item. No trailer on any commit.

## Opener

- `docs/RULES.md` body hash `4179b2ac06d0dc7fb9de9987dc077884df6f4e1b5ebabe1b6ff1bb2de8b3568d`, equal to its header. Read: RULES.md, HANDOFF.md, the C-DONE report, main at `7b5ce39`. `docs/HEALTH.md` and `docs/TESTS.md` did not exist on this desk at the opener; the family page is gcm-newsroom's `docs/HEALTH.md` (read). This session wrote `docs/HEALTH.md` here.
- The brief's phrase "to be read by the health gate and a check-in session" is not on main's C-DONE report (grep: 0); nothing to replace.

## Merges

| # | What | Tip | Merge | Onto | Pushed (UTC) | Gate |
|---|---|---|---|---|---|---|
| 1 | Item 2: the health gate matches Sports (`c-checkin`) | `3d4fc70` | `dc4848d` | `7b5ce39` | 15:31:03 | `C-CHECKIN-logs/gate-3d4fc70.log`: chain exit 0, LAYER 1 CANARY: PASS, 15:27:32 to 15:30:32, load 0.93 at start, 11.08 at end; the merged tree equals the gated tree (main had not moved). `[skip netlify]`: no page changes. |
| 2 | Item 1: the scorecard's points 1, 2 and 8, this report (documents and one workflow comment) | named in its merge commit | | | | its gate's status is in its merge commit's message |

U-8 on merge 1: HEAD `dc4848d` = origin/main `dc4848d`, 0 ahead.

## Item 1: the reads

- Published since November 25 (main and the run log): Evening Brief Nov 25 6:16 PM, Nov 26 6:15 PM, Nov 27 6:15 PM, Nov 28 6:14 PM, Nov 29 6:15 PM ET; morning read Nov 25 to Nov 30, each 8:19 to 8:21 AM ET; one Afternoon Brief Nov 27 10:12 AM ET (watcher run 46020989156). No gap. Nov 30's Evening Brief is due 6:10 PM ET, after this session.
- Board: thirteen stored boards since the C-DONE merge, every one with its seven sections at one instant; the stamp is the freshest section's time on every day; no section was carried, so "an older section carries its own age inline" is still proven on a local build only (C-DONE's own proof).
- Production reads of the Board, stamp `7b5ce39` each time: read 1, 10:29 AM ET: "As of 8:19 AM ET on Nov 30, 2026.", no banner, no reading marked stale; read 2, 11:22 AM ET: the same line, no banner, every reading printing "· 3 hours ago" and dimmed (Sprint 9.1's three-hour rule); read 3, 11:30 AM ET: as read 2 (`board-read-1.json` to `-3.json`). No build reached production during the session, so the three reads are one stamp; the evening Brief's build is the next.
- Health gate: ran every day Nov 25 to 29, first at 3:23 PM, 2:59 PM, 2:48 PM, 1:41 PM and 1:59 PM ET; "Healthy" all five days; the second cron line stood down every day; no mail. None ran in the morning. **The starter on production, Nov 30:** the first watcher tick after merge 1 (run 46456840628, 11:00:30 AM ET, on `dc4848d`) printed "health_gate: today's gate is started (no gate has run since 7 AM ET)" and run 46456895679, "Health gate (7 AM Eastern) (start)", created 11:00:46 AM ET, read Healthy: site built 8:20 AM, the newest read 8:18 AM, the Board's prices 8:19 AM at an 8:20 AM build (`C-CHECKIN-logs/health-gate-2026-11-30-start.log`). The first Crypto gate before noon since the gate began: its sixteen runs of Nov 22 to 29 were created between 1:14 PM and 6:46 PM ET (C-DONE for Nov 22 to 24, this session for Nov 25 to 29). GitHub's own crons, when they arrive, stand down.
- Runs Nov 25 05:00 UTC to Nov 30 15:00 UTC: 211, 211 success. Week by `ops_ledger.py --week` (ET Nov 23 to 29): 18 runs, 1,204,911 tokens, $1.7556.
- Scorecard: C-DONE points 1, 2 and 8 rewritten with this evidence (point 2 now 7 of 7 days, green).

## Item 2: the gate matches Sports

- `scripts/health_gate.py` is Sports' file plus `board_asof` (Crypto reads the Board by its prices' own time). Thresholds kept: no Brief or morning read in 24 hours, the site unbuilt for 24 hours, the Board's prices over six hours old at its build.
- The starter: `health-start` jobs in `watcher.yml` (from 8:00 AM ET) and `morning-read.yml` (8:15 AM) run `health_gate.py --start`; none in `crypto-news-brief.yml`, which the watcher calls as a reusable workflow (a nested job asking for `actions: write` would fail every breaking run). `health.yml` takes `by`, names it in the run's title, and passes it as `BY`.
- The one-mail rule: only a run created at or after 7 AM ET by the cron or the desk's start is the day's gate; a 6:03 AM EST cron stands down and no longer counts, which on main left a punctual day with no gate at all (shown red on main below).
- Tests (`scripts/health_gate_test.py`, `scripts/n1_workflows_test.py`, both in the canary): five fixture days run through the real `main()` on fixed clocks and counted in mails (down: one mail with the crons on time, late or absent; healthy: none either way), one "later asks start nothing", the Sports start cases, three workflow cases. Red on main: 15 findings in the gate's test (`health-red-on-main.log`, including "down, both crons on time": no gate at all on main) and 3 in the workflow test (`workflows-red-on-main.log`). Plants, each caught (`health-plants.log`): a start dispatch read as a hand dispatch; a 6:03 AM run counted as the day's gate; the start never starts; a running start not seen; the Board read from the envelope; the Brief threshold moved to 48 hours; the watcher's start able to fail its run.
- `docs/HEALTH.md`: written here and in gocheckmysports from one shape; they differ only in each desk's starters and thresholds.

## Open

- A carried section printing its own older time has still not happened on production.
- `scripts/health_gate.py` differs between the desks by `board_asof` only (Crypto ahead); Sports never calls it.

## Jack's

- **The Board's afternoon.** The Board builds at the morning read and the evening Brief, and Sprint 9.1's rule dims every reading and prints its age once it is three hours old, so on every ordinary day from about 11:20 AM to 6:15 PM ET the whole Board reads "· N hours ago" (read 2). It is true and it is not a banner. If a reading the schedule expects to be that old should not dim, the window is one number per surface (`data-asof-hours`); say so and it is one item.

- The Worker deploy (Sports' item 1 in S-DONE): the same deploy would add the 8:45 AM second try of the morning read, which has never dispatched (one morning-read run a day, Nov 25 to 30). C-DONE's optional `C-DONE-worker-health-dispatch.patch` and S-DONE's `S-DONE-worker.patch` both still apply to gcm-newsroom main, together (`git apply --check`).
- Count of record: no build from this desk's merges today (both carry `[skip netlify]` or touch no published file). Worker `/counts/today`, 11:31 AM ET: gocheckmycrypto production ready 1 (the morning read).
