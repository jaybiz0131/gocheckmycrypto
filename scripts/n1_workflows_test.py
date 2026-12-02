#!/usr/bin/env python3
"""N-1 (November 22, 2026): the run reaches "failure" only when the desk did not do its job, and each workflow has one trigger.

  1. One trigger per workflow (class D). The Worker (gcm-newsroom/slot-trigger) dispatches the Brief (three times a night),
     the morning read (8:15 AM Eastern) and the watcher (every 30 minutes, 8 AM to 10:59 PM Eastern). Their GitHub crons
     doubled each failing run and each mail; they are removed. A workflow the Worker does not dispatch keeps its cron.
  2. The edition-gap step is a warning (class A). It runs dead last, after publish, and reports a gap; the run it closes has
     already done everything it could. The gap issue edition_check files is unchanged, and the health gate is the mail.
  3. Every workflow that pushes to main is in the one publish group, crypto-publish, so two never write at once.
  4. The health gate (Phase 3) exists, runs daily at 7 AM Eastern, pushes nothing and holds no publish lock.

Stdlib only: the workflows install nothing but Pillow.
  python3 scripts/n1_workflows_test.py      # exit 1 on any failure
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(HERE, ".github", "workflows")
WORKER_DISPATCHED = ("crypto-news-brief.yml", "morning-read.yml", "watcher.yml")


def read(name):
    p = os.path.join(WF, name)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""


def active_crons(txt):
    return re.findall(r'^\s*-\s*cron:\s*["\']([^"\']+)["\']', txt, re.M)


def on_block(txt):
    m = re.search(r"^on:\s*\n(.*?)(?=^\S)", txt, re.M | re.S)
    return m.group(1) if m else ""


def guarded(fails, msg, fn):
    try:
        ok = bool(fn())
    except Exception as e:                                   # noqa: BLE001
        ok, msg = False, f"{msg} [{type(e).__name__}: {str(e)[:120]}]"
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        fails.append(msg)


def conditions(txt):
    """Every `if:` condition in a workflow, as (line number, text); a folded block is joined to one line."""
    out, lines, i = [], txt.split("\n"), 0
    while i < len(lines):
        m = re.match(r"^(\s*)(?:- )?if:\s*(.*)$", lines[i])
        if m:
            indent, val, n = len(m.group(1)), m.group(2).strip(), i + 1
            if val in (">", ">-", "|", "|-", ""):
                parts, j = [], i + 1
                while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > indent):
                    parts.append(lines[j].strip())
                    j += 1
                val, i = " ".join(x for x in parts if x), j - 1
            out.append((n, val))
        i += 1
    return out


def skipped_reads_as_zero(txt):
    """Conditions that compare a step's output with '0' and do not require that step to have run: (line, step id).

    The check-in of December 1, 2026. A skipped step has no outputs. GitHub reads the missing value as null, and
    null == '0' is TRUE (unlike types are both made numbers, and both are 0). On Crypto the step that closes the
    "Edition stage failed" issues was written `if: always() && steps.wrap.outputs.rc == '0'`: in a run the slot
    guard stood down, wrap never ran, the condition held, the step read the status file the canary's own replay
    had left in the checkout, and it closed issue #134, the flag of that evening's unpublished Brief, 26 minutes
    after it opened, with a note saying an edition had been served (run 46772006405). The same line was on Sports.
    A condition on a step's exit status asks first whether the step ran: steps.ID.outcome == 'success'."""
    bad = []
    for n, cond in conditions(txt):
        for sid in re.findall(r"steps\.([\w-]+)\.outputs\.[\w-]+\s*==\s*'?0'?(?![\w.'])", cond):
            if not re.search(r"steps\.%s\.(?:outcome|conclusion)\s*==\s*'success'" % re.escape(sid), cond):
                bad.append((n, sid))
    return bad


def unit():
    fails = []
    print("N-1 workflows")
    for name in WORKER_DISPATCHED:
        t = read(name)
        guarded(fails, f"{name}: the Worker dispatches it, so it has no GitHub cron and no schedule: key",
                lambda t=t: t and not active_crons(t) and not re.search(r"^\s+schedule:", on_block(t), re.M))
        guarded(fails, f"{name}: it still takes workflow_dispatch", lambda t=t: "workflow_dispatch" in on_block(t))
    brief = read("crypto-news-brief.yml")
    step = re.search(r"- name: (?:Warn|Fail the run) if the edition gap breached.*?(?=\n      - name:|\Z)", brief, re.S)
    guarded(fails, "the edition-gap step warns and never sets the run failed",
            lambda: step and "core.setFailed" not in step.group(0) and "core.warning" in step.group(0))
    guarded(fails, "the Edition stage failing still fails the run (the desk did not publish its Edition)",
            lambda: "core.setFailed(`Edition stage failed" in brief)
    for name in sorted(os.listdir(WF)):
        t = read(name)
        if re.search(r"^\s*(?:if |)git push\b|\bgit push\b", t, re.M) and "git push" in t:
            guarded(fails, f"{name}: pushes to main, so it holds the crypto-publish group",
                    lambda t=t: re.search(r"concurrency:\s*\n\s+group:\s*crypto-publish\b", t))
    h = read("health.yml")
    guarded(fails, "health.yml exists, runs scripts/health_gate.py on a daily cron at 7 AM Eastern (11:03 and 12:03 UTC, "
                   "one per offset; the script stands down before 7 AM ET and after the day's first gate)",
            lambda: h and "scripts/health_gate.py" in h and set(active_crons(h)) == {"3 11 * * *", "3 12 * * *"})
    guarded(fails, "health.yml pushes nothing and holds no publish lock",
            lambda: h and "git push" not in h and "crypto-publish" not in h)
    # C-CHECKIN (November 30, 2026): the Sports shape. A dispatch the desk's own runs make carries by=start, which
    # the script reads as BY, and the run's title names it, which is how the next run knows it is today's gate.
    guarded(fails, "health.yml takes the by input, hands it to the script as BY, and names it in the run's title",
            lambda: h and re.search(r"workflow_dispatch:\s*\n\s+inputs:\s*\n\s+by:", h) and "BY: ${{ inputs.by }}" in h
            and "run-name: Health gate (7 AM Eastern)${{ inputs.by && format(' ({0})', inputs.by) || '' }}" in h)
    for name in ("watcher.yml", "morning-read.yml"):
        t = read(name)
        job = re.search(r"\n  health-start:\n.*?(?=\n  [a-z][\w-]*:\n|\Z)", t or "", re.S)
        guarded(fails, f"{name}: a health-start job starts the day's gate, may dispatch it, and never fails the run",
                lambda job=job: job and "python3 scripts/health_gate.py --start ||" in job.group(0)
                and re.search(r"permissions:\s*\n\s+contents: read\s*\n\s+actions: write", job.group(0))
                and "needs:" not in job.group(0))
    guarded(fails, "the brief, which the watcher calls as a reusable workflow, carries no start job "
                   "(a nested job asking for actions: write would fail every breaking run)",
            lambda: "health_gate.py --start" not in read("crypto-news-brief.yml"))
    # the check-in of December 1, 2026: a skipped step's output is null, and null == '0' is true
    guarded(fails, "the trap is seen: `always() && steps.wrap.outputs.rc == '0'` runs when wrap was skipped (the line both desks had)",
            lambda: skipped_reads_as_zero("        if: always() && steps.wrap.outputs.rc == '0'\n") == [(1, "wrap")])
    guarded(fails, "the trap is seen in a folded condition too, and for each step it reads",
            lambda: skipped_reads_as_zero("      - name: x\n        if: >-\n          always() && steps.a.outputs.rc == '0'\n          && steps.b-2.outputs.n == 0\n        run: true\n")
            == [(2, "a"), (2, "b-2")])
    guarded(fails, "a condition that first asks whether the step ran is not the trap; nor is != '0', nor == '01', nor another step's outcome",
            lambda: not skipped_reads_as_zero("        if: always() && steps.wrap.outcome == 'success' && steps.wrap.outputs.rc == '0'\n"
                                              "        if: always() && steps.wrap.outputs.rc != '' && steps.wrap.outputs.rc != '0'\n"
                                              "        if: steps.wrap.outputs.rc == '01'\n")
            and skipped_reads_as_zero("        if: steps.guard.outcome == 'success' && steps.wrap.outputs.rc == '0'\n") == [(1, "wrap")])
    import glob as _glob2
    traps = []
    for path in sorted(_glob2.glob(os.path.join(WF, "*.yml"))):
        traps += [f"{os.path.basename(path)}:{n} (steps.{sid})" for n, sid in skipped_reads_as_zero(open(path, encoding="utf-8").read())]
    guarded(fails, "every workflow: no condition reads a step's output against '0' unless that step ran (a skipped step's output is null, and null == '0' is true)"
            + (f" [{', '.join(traps[:4])}]" if traps else ""), lambda: not traps)
    _brief = read("crypto-news-brief.yml")
    _clear = [c for n, c in conditions(_brief) if "steps.wrap.outputs.rc == '0'" in c]
    guarded(fails, "the brief: the edition flags are closed only by a run whose own wrap step ran and exited 0 (never by a run that stood down)",
            lambda: len(_clear) == 1 and "steps.wrap.outcome == 'success'" in _clear[0] and "close_edition_flags.py" in _brief)
    return fails


def main():
    fails = unit()
    print(f"\nN-1 workflows: {'PASS' if not fails else 'FAIL'} ({len(fails)} failure(s))")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
