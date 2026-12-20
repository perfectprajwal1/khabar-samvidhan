# GitHub's scheduled runs for this repo: every slot, and what happened

main 2026-12-20: a scheduler that silently skips is worse than one that is slow, so the slots
are written down here as they are checked, with the evidence. The workflow's cron is
`0 */2 * * *` in UTC, so a slot is an even hour: 00:00, 02:00, ... 22:00 UTC, which is 05:45,
07:45, ... 03:45 Nepal time.

## The change, 2026-12-20 06:35 NPT

The schedule moved off the round hour: `23 * * * *` hourly, plus `53 1,7,13,19 * * *` four
extra slots through the day. A round-hour cron is the busiest slot GitHub's scheduler has,
and four of eight slots in one night produced no run. With the fires an hour apart, a
dropped slot is covered by the next one, and a fire that lands when the work is already
done costs one job that finds it done: step 0 holds when a run is in progress or one
succeeded in the last 90 minutes, the concurrency group never lets two runs overlap, the
claim stops the same article being picked twice, and the ledger stops a second post.
Rows below this point are the off-hour schedule; the rows above it are the old one.

The same change adds a ceiling on builds, not just on fires. The ceiling counts **Kaggle
joins**, not attempts: `scripts/chain.py` keeps `assets/builds.json` per Nepal day with
`started` (the run claimed an article, written at step 1b) and `joined` (the run reached
the Kaggle join, written at step 5, which is where the GPU time goes). Two joins a day is
the ceiling, and four attempts a day is the outer limit so a pipeline broken in a way
nobody has fixed yet cannot spin all day either.

Why joins and not attempts: the first version counted attempts, and on the night it was
written three runs died at step 2 - the script, before any voice or GPU work - which under
that rule would have spent the whole day's quota with no reel to show for it. A cheap
failure should be fixed and retried; a join is what actually costs something. The counter
starts from now; the runs before 06:40 NPT on 2026-12-20 predate it, and only the २३ build
that joined is counted.

A slot counts as **fired** when a `Samvidhan auto reel` run with `event: schedule` exists in the
two hours after it; the delay is that run's `created_at` minus the slot. It counts as
**dropped** when the next slot arrives and no such run appeared. Times are UTC from the GitHub
API; the checks in the last column are the reads that established it.

| Slot (UTC) | Nepal | Result | Delay | Evidence |
|---|---|---|---|---|
| 2026-12-19 10:00 | 15:45 | dropped | - | no scheduled run between 10:00 and 12:00; run list back to 09:20Z shows none |
| 2026-12-19 12:00 | 17:45 | fired | +108 min | run 50495004000 created 13:48:11Z |
| 2026-12-19 14:00 | 19:45 | dropped | - | next scheduled run is 18:03Z |
| 2026-12-19 16:00 | 21:45 | dropped | - | next scheduled run is 18:03Z |
| 2026-12-19 18:00 | 23:45 | fired | +3 min | run 50520971840 created 18:03:00Z |
| 2026-12-19 20:00 | 01:45 | dropped | - | read at 20:16, 20:56 and 21:42Z: no run after 50520971840 |
| 2026-12-19 22:00 | 03:45 | fired | +44 min | run 50549516573 created 22:44:20Z |
| 2026-12-20 00:00 | 05:45 | dropped | - | read at 00:12Z, 00:29Z and 00:45Z: no run after 50549516573; dispatched by hand at 00:45Z as run 50561035964 |
| 2026-12-20 01:23 | 07:08 | dropped | - | first fire of the new hourly schedule; read at 07:35 and 07:58Z: no run after 50561035964 |
| 2026-12-20 01:53 | 07:38 | dropped | - | second fire of the new schedule; read at 07:58Z: still none. Dispatched by hand at 02:13Z as run 50569166592 |
| 2026-12-20 02:00 | 07:45 | dropped | - | the old two-hourly slot, still registered while GitHub picks up the new file; nothing appeared |

What the pattern looks like so far: seven of the eleven slots produced no run at all, and the
ones that fired were between 3 and 108 minutes late. The 00:00Z slot was dispatched by hand
at +45 minutes because main's rule is that a dropped slot does not get waited on. The workflow itself is not the problem -
state `active`, repo public, default branch `main`, not disabled, nothing queued or stuck - and
the other scheduled workflow in this repo (`Comment replies`) did fire inside the same window
(21:39Z), so it is the schedule being dropped, not the account or the runner.

Until it settles, a run that finishes successfully dispatches the next one itself (step 10),
which is the chain's normal way of starting, and the cron is only the watchdog behind it.
