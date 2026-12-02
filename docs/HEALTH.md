# The health gate, Crypto

One page per desk, the same shape on Sports and Crypto (C-CHECKIN and S-CHECKIN, November 30, 2026).
What an email means and what Jack does about it is the family page, `docs/HEALTH.md` in gcm-newsroom;
this page is how this desk's gate decides. The code is `scripts/health_gate.py`, one file, byte for byte
the same on both desks since the check-in of December 1, 2026: the desk is chosen at run time, and each
desk's test pins the file's sha256 (`FAMILY_PIN` in `scripts/health_gate_test.py`, the same constant on
both), so a change is made on both desks in one session or the gate goes red on the desk that drifted.

## The one mail

`.github/workflows/health.yml` is the only workflow on this desk whose failure is meant to reach Jack.
It reads the public site and the last 24 hours of runs once a day and exits 1, which GitHub mails as
"Run failed: Health gate (7 AM Eastern)", only when the desk has been down long enough to need him.
Every other workflow reaches "failure" only when it did not do its job. A day sends one mail at most:
the day's first gate decides, and every later gate that day stands down green.

## When it runs

| Who starts it | When | What it does |
|---|---|---|
| GitHub's cron, two lines | 11:03 and 12:03 UTC (7:03 AM EDT, 7:03 AM EST) | GitHub delivers these hours late or not at all: on Crypto every day from November 25 to 29, between 1:41 PM and 4:35 PM ET. A run created before 7 AM ET stands down and is nobody's gate. |
| The desk's own Worker-dispatched runs (`health_gate.py --start`, `by=start`) | the watcher, every 30 minutes from 8:00 AM ET; the morning read, 8:15 AM ET (both dispatched by the Worker; the job is `health-start`) | From 7 AM ET, when no gate of today's is queued, running or done, one is started. A run list that cannot be read starts nothing. As read: 11:00 AM ET on Monday November 30 (the first watcher tick after the starter merged), 8:00 AM on Tuesday December 1. |
| Jack, by hand (Actions, Run workflow, no input) | any time | Always runs, and is not counted as the day's gate. |

The day's gate is the first run created at or after 7 AM ET by the cron or by the desk's start. In
standard time the 11:03 UTC line is 6:03 AM ET: it stands down as too early and does not count, so the
12:03 line is still the day's gate (before S-DONE it counted, and a punctual day had no gate at all).

## What makes it mail (Crypto's thresholds)

| Finding | Threshold |
|---|---|
| No Brief or morning read in 24 hours (`/api/v1/brief/latest.json`) | `PUBLISH_HOURS` 24 |
| The site has not built in 24 hours (`/stamp.txt`) | `PUBLISH_HOURS` 24 |
| The Board's prices were older than six hours when the site last built (`/api/v1/markets.json`: `built_utc` minus `prices_as_of_utc`) | `BOARD_HOURS` 6 |
| The site's build stamp, or a feed it reads, does not answer after three tries | any |

Run conclusions are printed in the summary as evidence beside the findings and never fail the gate on
their own. The gate reads what a reader saw, not what the desk says about itself.

## Tested

`scripts/health_gate_test.py`, in the gate. C-CHECKIN added five whole days (a day the desk is down mails once whether the crons arrive on time, late or not at all; a healthy day mails nothing either way) and the workflow cases in `scripts/n1_workflows_test.py` (the `by` input, the two `health-start` jobs, none in the brief the watcher calls). The start rule's cases (the 6:03 AM run is not the
day's gate; a start keeps the day's rule; a hand dispatch always runs; today's gates counted) are the
same on both desks, and so is the family pin: the file's sha256 against `FAMILY_PIN`, red on either desk
the moment its copy differs from its twin's by one byte.
