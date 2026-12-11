# Synchronized Kalshi and Polymarket line research

Capture public top-of-book prices and sizes every two seconds. Use one game winner and up to one player prop per game for the first forward study. The capture compares the same normal game winner on Kalshi, Polymarket US and Polymarket Global where both Polymarket listings are present. For props, it uses the same game, player, stat and threshold on Kalshi and Polymarket US. Store each listed rule in the run manifest. Cancellation, injury and settlement correction terms still require review. Global is excluded from the prop comparison because its no-appearance payout can differ.

## Run

```bash
python -m research.cross_venue_capture --out /tmp/paired-nba-study --seconds 120
python -m research.cross_venue_line_report /tmp/paired-nba-study
```

Use a new output directory per run. `quotes.jsonl` and `tape.jsonl` are readable during collection. The manual `Cross-exchange prop watch` workflow accepts a positive `capture_minutes` to run a longer forward capture with three games. It uploads only aggregate diagnostics. Use a local or research-server run to retain the raw observations.

## Fixed first comparison

- Align same-round observations received within one second of each other. Track request and receipt times per venue plus exchange timestamps where available. Those bounds describe polling alignment.
- Flag a move when one midpoint changes by at least 2¢ over approximately ten seconds and the other changes by less than 1¢. Require continuous overlapping quote coverage and space signals 30 seconds apart per venue pair and direction of lead. Measure 10-second, 1-minute, 5-minute and 15-minute responses. Missing follow-up stays missing.
- Classify one-sided quote changes separately from trade evidence. Kalshi uses non-block public exchange prints. Polymarket Global uses recorded events for the selected token from the public on-chain trade feed. Its block timestamps and indexing delay prevent it from establishing matching-engine order. Polymarket US public books expose cumulative volume. A change shows matched volume but cannot identify individual prices or aggressors.
- Measure the follower at the recorded offer for entry and the recorded bid for exit in the direction of the signal. Require visible size for one contract at both ends. Deduct a conservative fee estimate for the Kalshi follower when the fee metadata is available. Group results by game. The public book snapshots do not confirm execution or queue position.

Collect enough separate slates to compare responses and after-fee quote markouts out of sample. Signed US prints would require the authenticated read-only market-data feed. Keep sportsbook benchmarking optional until the exchange-only timing comparison is measured.
