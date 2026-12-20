# What one reel costs in Buffer API calls

main 2026-12-20: the free plan's API limit is a real constraint on how many reels a day the
channel can post, so here is exactly where the calls go. Counted from `scripts/publish.py` on
the code as it stands (423dff5). Buffer's GraphQL endpoint counts one call per request; the
queries and mutations below are one request each.

| # | Call | What it is for | Always? |
|---|------|----------------|---------|
| 1 | `query{account{organizations}}` | find the organization that owns the channels | yes, once per pass |
| 2 | `query channels(organizationId)` | list the channels and their service names | yes, once per organization (this account has one) |
| 3 | `createPost` tiktok | schedule the reel | yes |
| 4 | `ReadPost` tiktok | read the post back to confirm it exists and its status | yes |
| 5 | `createPost` facebook | schedule the reel | yes |
| 6 | `ReadPost` facebook | read it back | yes |
| 7 | `createPost` youtube | schedule the reel | yes |
| 8 | `ReadPost` youtube | read it back | yes |

**A clean pass is 8 calls.** Add one more (9) when YouTube refuses the title field: the code
re-posts that channel without the metadata, which is a second `createPost`. That is what
happened on the २३ run, so that pass cost 9.

Two reels a day is 16 to 18 calls. A partial pass costs less: a channel already in the ledger
is skipped entirely, both its `createPost` and its read-back. Pulling a post (`scripts/unpost.py`)
is a separate call and is not part of a build.

Where the calls could come down, if the limit is what stands between us and two reels a day:

* the two lookup calls (1 and 2) are the same answer every time. Caching the channel ids in
  the repo would remove them from every pass: 8 -> 6.
* the three read-backs (4, 6, 8) are 3 of the 8. They are the only proof a post exists, so
  dropping them trades certainty for calls; keeping them only when `createPost` comes back
  without a status would remove most of them on a healthy pass: 8 -> 5 or 6.

The key is also used by the news chain (`khabar-brain-open` posts through the same Buffer
account), so the plan limit is shared between the two channels. That is a hypothesis from the
shared account and the shared key, not something measured here.
