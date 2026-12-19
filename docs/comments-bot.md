# Comments bot — state, and why the DM half is parked

The bot reads the new comments on the channel's Instagram and Facebook posts and answers each one in public, under the comment itself: a comment carrying the word `khabarminute` (or खबरमिनेट) gets that post's article clause and the Law Commission link, any other comment gets the gate's own line. Nothing else: no likes, no deletes, no moderation, no private messages.

## The gate

`assets/gate.json` holds both switches.

- `enabled` — the public replies. On.
- `dm_enabled` — the private-message half. Off, and it stays off until Meta App Review grants `instagram_manage_messages` and the account's "Allow access to messages" switch is turned on in the Instagram app. Until then the DM half is parked.

## What runs while `dm_enabled` is false

Nothing on the DM path. The code, not memory:

- Step one, the follow ask sent off the comment, is inside `platform == 'instagram' and gate_config().get('dm_enabled') and has_word(...)` in the reply loop (`scripts/comments_bot.py`, around line 621).
- Step two, the clause sent after the person answers, runs only inside `if gate_config().get('dm_enabled')` near the end of the run (around line 766).
- `private_reply()` is defined once and called from exactly one place: inside that step-one guard.

With `dm_enabled` false the bot only ever posts public replies.

## Known state of the reads (2026-12-19 evening)

- Instagram: the comment read returns an empty list for media `18000208338026268` while the post itself reports `comments_count: 2`. The Page token is valid, non-expiring, and carries `instagram_basic` and `instagram_manage_comments`; a freshly minted token with the same scopes behaves the same. Public replies work whenever Meta's read returns the comments.
- Facebook: reads posts and comments normally; the Page posts have no comments yet.
- Threads: the Threads API has no direct messages at all, so the DM half can never exist there. Replies also wait on a token: `threads_read_replies` is ready for testing and khabarminutenepal holds the Threads Tester role, but the tester invitation has to be accepted in the Threads app or website under Settings → Account → Website permissions before a token can be generated.
