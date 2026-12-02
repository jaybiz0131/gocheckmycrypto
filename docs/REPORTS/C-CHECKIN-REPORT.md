# C-CHECKIN report

Two sessions. The check of December 1, 2026 is first; the report of November 30, 2026 follows it unchanged.

## The check of December 1, 2026

One Claude Code cloud session, opened Tuesday, December 1, 2026, 9:07 PM ET (02:07 UTC December 2), on gocheckmysports with gocheckmycrypto attached (push) and gcm-newsroom attached read-only. The brief names it the other way round (opened on Crypto, Sports attached); both halves were done. U-5 form: one line per item. No trailer on any commit.

### Opener

- `docs/RULES.md` body hash `4179b2ac06d0dc7fb9de9987dc077884df6f4e1b5ebabe1b6ff1bb2de8b3568d`, equal to its header (Sports' copy `2b3ddc0f...5211`, equal to its own header). Read: RULES.md, HANDOFF.md, HEALTH.md, the C-DONE report, the report of November 30 below, main at `b321b14`. `docs/TESTS.md` does not exist on this desk.
- Items 1 and 2 of the brief were built and merged on November 30 (`dc4848d`, `bb2266c`). This session took the reads again from the logs and production, and built what the reads found.
- The brief's phrase "to be read by the health gate and a check-in session": 0 on main's C-DONE report; nothing to replace.

### Merges

| # | What | Tip | Merge | Onto | Pushed (UTC, Dec 2) | Gate |
|---|---|---|---|---|---|---|
| 1 | The narrative line is not the Brief; the health gate one file on both desks, with its pin (`c-checkin`) | `7daf8a4` | `b55b785` | `b321b14` | 02:24:50 | `C-CHECKIN-logs/gate-7daf8a4.log`: chain exit 0, LAYER 1 CANARY: PASS, 02:21:39 to 02:24:30, load 1.02 at start, 11.81 at end (the Sports gate was running beside it). `[skip netlify]`: no page changes. |
| 2 | A skipped step is not exit 0 (`c-checkin`) | `d462333` | `4f5a683` | `b55b785` | 02:33:48 | `C-CHECKIN-logs/gate-d462333.log`: chain exit 0, LAYER 1 CANARY: PASS, 02:30:58 to 02:33:40, load 0.45 at start, 2.32 at end. `[skip netlify]`. |
| 3 | The scorecard's points 1, 2 and 8, this report (documents only) | named in its merge commit | | | | its gate's status is in its merge commit's message |

- U-8 on merges 1 and 2: HEAD `b55b785` = origin/main `b55b785`, 0 ahead; HEAD `4f5a683` = origin/main `4f5a683`, 0 ahead. Each merged tree equals its gated tree (main had not moved).
- No build followed either merge: `/stamp.txt` read after each is `b321b14`, built 23:17:51Z Dec 1.
- The push-time canary on CI: verify-crypto-pipeline runs 481 (`b55b785`) and 482 (`4f5a683`), both success.
- Byte pins: every existing pin held (both gates green); one new pin, `FAMILY_PIN` (the sha256 of `scripts/health_gate.py`), which has no old value.

### Item 1: the reads

- **Published since November 25.** Evening Brief, by each file's `published_utc`: Nov 25 6:16 PM ET, Nov 26 6:15 PM, Nov 27 6:15 PM, Nov 28 6:14 PM, Nov 29 6:15 PM, Nov 30 6:15 PM; **Dec 1: none (the gap).** Morning read: Nov 25 to Dec 1, seven of seven, each pushed 8:19 to 8:21 AM ET. One Afternoon Brief, Nov 27 10:12 AM ET. Every run of the Brief workflow since Nov 25: `C-CHECKIN-logs/brief-runs-2026-11-25-to-12-02.tsv` (22 runs, 21 success, 1 failure).
- **The gap's cause** (`brief-2026-12-01-evening.log`): run 46767189173 wrote the Evening Brief on a day with no new story; the trace check listed one claim on each of two attempts, both in `narrative_line`, the home's side sentence, written from the wire's top three lines, which the checker is never handed; the sentence cutter reads only the Brief's prose fields, could not locate the claim and refused twice; one short story made no digest; the 7:40 PM and 8:40 PM dispatches stood down at the slot guard by design. The Brief's own text had passed every belt and the check.
- **Board, three production reads, stamp `b321b14` each** (no build reached production in the session): read 1, 9:10 PM ET: /pulse "As of 6:17 PM ET on Dec 1, 2026.", ten readings at one instant, none stale, no banner; the home's Morning Brief card "to 8:17 AM ET, Tuesday, December 1 · 12 hours ago". Read 2, 9:34 PM ET: /pulse "As of 6:17 PM ET on Dec 1, 2026. · 3 hours ago", ten of ten readings "· 3 hours ago", no banner; the home's morning card "· 13 hours ago" beside Board readings "· 3 hours ago". Read 3, 9:58 PM ET: as read 2: /pulse "As of 6:17 PM ET on Dec 1, 2026. · 3 hours ago", ten of ten readings "· 3 hours ago", no banner, no "stale" in the text; the home's morning card "· 13 hours ago" (`board-read-2026-12-01-1.json` to `-3.json`).
- **Board, stored:** sixteen Boards on main since the C-DONE merge, three of them new since Nov 30; every one with seven sections at one instant, none carried. The stamp is the freshest section's time on every day; an older part carrying its own age inline is now seen on production (the morning card, above); no stale banner on a fresh day. A carried Board section has still not happened.
- **Health gate, the day's first run and its conclusion:** Nov 25 3:23 PM ET, Nov 26 2:59 PM, Nov 27 2:48 PM, Nov 28 1:41 PM, Nov 29 1:59 PM (GitHub's cron), Nov 30 11:00 AM (the desk's start, first tick after it merged), **Dec 1 8:00 AM** (the desk's start); Healthy seven of seven; every later gate of a day stood down; no mail from the gate (`health-gates-2026-11-30-to-12-01.log`). In the morning: Nov 30 and Dec 1 only.
- **Runs** Nov 30 15:00 UTC to Dec 2 02:00 UTC: 69; 68 success, 1 failure (the Brief of Dec 1, real).
- **Scorecard:** C-DONE points 1, 2 and 8 rewritten with this evidence; point 2 is red for December 1 with its cause and fix; the state cells of points 3 and 10 now say green or red with the reason the row already gave.

### Item 2: the gate matches Sports

- `scripts/health_gate.py` is one file on both desks, byte for byte (sha256 `3f10c4b7683894b6089f0395608a53f0b95f381d6d411d0532f955ec6afdabfd`): Sports took this desk's copy in its merge of this session (`822d7c7` on gocheckmysports), and `FAMILY_PIN` in each desk's `scripts/health_gate_test.py` is that hash. The file is unchanged here, so the pin was seen red by planting (`family-pin-plants.log`): `BOARD_HOURS` 6 to 7 on this desk alone; the gate's hour 7 to 8.
- The conclusion logic, the one-mail rule and the thresholds are therefore the same code; Crypto's thresholds are unchanged (no Brief or morning read in 24 hours, the site unbuilt for 24 hours, the Board's prices over six hours old at its build).
- The fixture days of November 30 hold in the gate: a day the desk is down mails once whether the crons arrive on time, late or not at all; a healthy day mails nothing (`scripts/health_gate_test.py`: 27 cases with the pin, 0 failing).
- `docs/HEALTH.md` on both desks: the same page but for each desk's starters, thresholds and the hours its gate has run at.

### Built from what the reads found

- **The narrative line is not the Brief** (merge 1). `wrap.repair_by_cutting`: a claim the trace check flags in `narrative_line` withdraws the line (the clause table writes the home's line) and the Brief publishes as checked; a claim in the prose is still cut at sentence grain; a claim located nowhere still refuses. Test `scripts/checkin_test.py`, in the canary, on run 46767189173's own rejected Edition (`fixtures/checkin/wrap-rejected-2026-12-01.json`, from the run's artifact). Red on main: 16 findings, and main's cutter printing the run's own refusal (`narrative-line-red-on-main.log`). Plants, each caught (`narrative-line-plants.log`): the line never withdrawn; main() calling the chassis cutter itself; the line marked withdrawn with its words left; any flagged claim withdrawing the line; a withdrawn line excusing a claim located nowhere; the floor lowered to 0.3; a claim in both the line and the prose dropped from the cut list (not caught at first: a case was added, then caught); the same claim leaving the line standing.
- **A skipped step is not exit 0** (merge 2). Issue #134, "Edition stage failed: evening 2026-12-01", opened 6:17 PM ET and was closed at 6:43 PM by run 46772006405, which had stood down, with the note "An edition was served for the morning 2026-12-01 slot (synthesis)". The closing step's condition `steps.wrap.outputs.rc == '0'` is true when wrap is skipped (null == '0'), and the step read the status file the canary's replay leaves in the checkout. Now `steps.wrap.outcome == 'success' && ...`, on Sports too; `scripts/n1_workflows_test.py` reads every workflow for the class. Red on main: 2 findings (`skipped-step-red-on-main.log`). Plants, each caught (`skipped-step-plants.log`): the line as main had it; another step's outcome asked; the detector switched off; a new folded condition of the same kind.
- `CLAUDE.md`, section 3: one row for each.

### Open

- The Evening Brief of December 2 (6:10 PM ET) is the first through merge 1; read at the next check.
- December 1 has no Evening Brief and was not recovered: a dispatch for the slot stands down at the guard, and a breaking dispatch spends outside a scheduled run (U-4).
- Issue #134 was left closed, as found.
- The trace check still audits the narrative line without the inputs it was written from, so on a wire day the model's line will be flagged again and the table will write the line. Handing the checker those inputs changes a model prompt and cannot be tested without a model call (U-4); not done.
- A carried Board section printing its own older time: not yet on production.
- `CLAUDE.md` section 4 on this desk still lists P0 and P1 as pending; Sports' copy records both as landed on September 21. Not changed.
- Count of record (Worker `/counts/today`, 9:49 PM ET Dec 1): gocheckmycrypto production ready 2 for 2026-12-01 (the morning read and the evening run), none from this session; gocheckmysports ready 1, none from this session.
- IndexNow: not sent; no merge of this session changed an indexed page.

### Jack's

1. **Nothing is needed for the two fixes.** December 1 stays without an Evening Brief; the desk dispatched nothing that spends.
2. **The Worker** (Sports' item, unchanged): deploy from current gcm-newsroom main. The one optional patch is now `docs/REPORTS/S-CHECKIN-worker.patch` in gocheckmysports: it dispatches the health gate on both desks at 7:05 AM ET with `by=start`. It replaces `C-DONE-worker-health-dispatch.patch` here, which dispatches with no input and would no longer count as the day's gate; and the report of November 30 below says that patch and S-DONE's apply together, which they do not (both edit the same lines). Commands: `docs/REPORTS/S-CHECKIN-REPORT.md` in gocheckmysports, "Jack's".
3. **Points 3 and 10** are red until ruled (C-DONE "Jack's" items 8 and 5), unchanged. **The Board's afternoon** (the report of November 30, below) is unchanged: read 2 tonight shows the same dimming three hours after the evening build.

---

## The report of November 30, 2026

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
