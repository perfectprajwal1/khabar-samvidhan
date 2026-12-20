# What one reel costs in Buffer API calls

main 2026-12-20: the plan's API limit is a real constraint on how many reels a day the channel
can post, so here is exactly where the calls go, and what was cut. Counted from
`scripts/publish.py` on the code as it stands. Buffer's GraphQL endpoint counts one call per
request; each query or mutation below is one request.

## Now: a healthy pass is 3 calls

| # | Call | What it is for | Always? |
|---|------|----------------|---------|
| 1 | `createPost` tiktok | schedule the reel | yes |
| 2 | `createPost` facebook | schedule the reel | yes |
| 3 | `createPost` youtube | schedule the reel | yes |

The channel list is not fetched: it is read from `assets/buffer_channels.json`, which the first
pass wrote. Two calls (`organizations`, then `channels`) are paid only when that file is missing,
or when a service it names no longer has exactly one live channel - a reconnect or a new account
- and then it is fetched once and rewritten.

`createPost` answers with the post's id and status, so the read-back is not paid on a healthy
pass. It is paid - one call per channel - only when `createPost` came back without a status,
because then it is the only thing that proves the post exists.

So: **3 calls a pass**, 4 when YouTube refuses the title field and the channel is re-posted
without the metadata, and up to 6 if any `createPost` comes back without a status. Two reels a
day is 6 to 8 calls, down from 16 to 18.

## What it used to cost

| # | Call | What it was for |
|---|------|-----------------|
| 1 | `query{account{organizations}}` | find the organization that owns the channels |
| 2 | `query channels(organizationId)` | list the channels and their service names |
| 3-5 | `createPost` per channel | schedule the reel |
| 6-8 | `ReadPost` per channel | read every post back, healthy or not |

8 calls a pass, 9 when YouTube refused the title. That was 16 to 18 a day for two reels.

## The key is shared with the news chain

`khabar-brain-open` posts through the same Buffer account with the same key, so the plan's limit
is shared between the two channels. That is a hypothesis from the shared account and the shared
key, not something measured here. To test it cheaply, log what the news chain does the next time
it runs - the calls it makes and any 429 it gets - beside the reel chain's own:

| When (NPT) | Chain | Pass | Calls | 429 seen | Note |
|---|---|---|---|---|---|
| 2026-12-20 04:50 | samvidhan (२३) | publish | 9 | facebook read-back 429; every call after it 429 | the read-back was the first 429, so the limit was already gone before it |

The pass above ran into 429s at its read-backs, which is why the read-backs came out of the
healthy path.

**Measured 2026-12-20 07:35 NPT, after the window rolled over.** The news chain's
`scripts/post_reconcile.py` was the spender: it runs on the auto-collect cron (`7,27,47 * * * *`,
72 runs a day) and re-read the whole ledger each time. Nine `posted` rows had no `tiktok_url`
and none had ever reconciled, so all nine were read on every tick - 72 x 9 = 648 requests
against a 600-request day. It was broken as well as chatty: its query took the id as a bare
argument, a shape the live surface no longer answers, so no read ever succeeded and no row ever
stopped being read. Fixed in khabar-brain-open `b3e99a0` (input-object shape first, rows older
than 12 hours skipped, an unconfirmed row not asked again for 6 hours). Re-run against its real
ledger with a counting wrapper: **0 Buffer calls, 0 rows checked**, down from 9 calls a tick.

This chain's pass that completed २३ at 07:35 NPT cost 5 calls: two read-backs of २३'s TikTok and
Facebook posts, one read-back of the new YouTube post, one channel fetch that wrote
`assets/buffer_channels.json`, and one YouTube `createPost`. The channel fetch does not repeat,
so a reel costs 3 from now on.
