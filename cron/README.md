# Nadgryzieni scheduled wrappers

The active jobs are Hermes cron jobs:

- `nadgryzieni-daily.sh`: daily at 18:00 Europe/Warsaw, script only. RRN is authoritative for mains and public post links. Match the same post ID, creator, episode and full audio metadata on the anonymous creator listing. Do not use preview lengths. From 623 onward a missing companion is retried from the archive gap even on a day without a new main; a repeated gap produces a notice. The numbered pre-Patreon releases remain unchanged. The old primary wrapper is not the daily entry point.
- `nadgryzieni-retry.sh`: Sunday and Tuesday 04:00 local time. This remains script-only and is state-gated.
- `nadgryzieni-upcoming.sh`: invoked every five minutes; the repository gate performs one source probe in each of four UTC windows (04:30, 10:30, 16:30, 22:30) and publishes the validated `upcoming.json` collection. Stable video IDs are re-read in every slot, so title or start-time changes update the existing event.

The active Buffer handoff is the script-only `nadgryzieni-buffer-after-upcoming` job. It ticks at minutes 01, 06, 11, …, 56, reads the completed YouTube probe slot, and runs `nadgryzieni_buffer_reconcile.sh` only once for a new published slot. The slot is marked handled only after Buffer mutation and readback both succeed, so failures retry on the next tick without generating routine API traffic between discovery probes. Each pass reads every future event from `upcoming.json` and reconciles both the 24-hour advance campaign and one-hour reminder campaign for every configured channel. Existing matching future posts are updated in place, missing posts are created, and sent posts are not recreated automatically. The former daily reconciliation, afternoon correction, and single-reminder jobs are paused.

Daily recovery retries only the recorded pending Git commit before ingestion. The legacy Sunday/Tuesday retry is an additional safety net only for an unresolved Friday push, not an episode check. Inspect dirty generated paths or an uncertain push manually; never reset them as a shortcut.

Both archive wrappers invoke the repository-root `nadgryzieni_pipeline.py`. The pipeline keeps its retry marker and process lock outside Git at:

```text
~/.hermes/profiles/r2-d2/state/
```

`patreon_posts.json` is published in the same transaction as the archive. `register-patreon-post.py` remains a manual recovery tool for independently verified public metadata.

Daily runs explicitly unset `PATREON_RSS_URL` and never use the legacy private-feed or scraping paths.
