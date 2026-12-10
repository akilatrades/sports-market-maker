# Start here

A guide for anyone joining the project. Plan on about an hour of reading,
then a walkthrough with the owner.

## The project in one minute

- **The market.** Kalshi lists player-prop contracts such as "Will this
  player score 25+ points?" A contract pays $1 if the answer is yes and $0
  if not, so its price (say 40¢) is the market's probability (40%). Every
  contract has two sides: YES and NO.
- **The idea.** The bot only buys **NO**, and only with **resting** limit
  orders: it posts a price and waits for someone to trade with it, instead
  of paying the asking price. The people buying YES at the ask are mostly
  fans backing a player, so on average NO is slightly underpriced.
- **The filter.** Before posting, the bot estimates the real probability
  from sportsbook odds (when at least two books agree) or from the
  project's own stats model, and posts only where NO is priced at or below
  that estimate.
- **The evidence.** In a replay of the 2025–26 NBA season the rule earned
  about 3¢ per contract. That replay assumed the bot was always first in
  line and used rules chosen on that same season, so it is optimistic.
- **A second strategy.** The spread maker quotes both sides one cent
  inside wide spreads (8¢ or more) in 61 smaller series, only before the
  event starts. A filled YES+NO pair pays $1 for less than $1; a
  one-sided fill is held to settlement.
- **The current phase.** From October 2026 three bots (NBA, NFL, spread)
  traded real money under small, fixed limits. The first month broke even
  (+$3.04 on 1,756 contracts, live), and live NBA fills won about 4 points
  less often than the replay. All three were stopped on 30 November – 1
  December 2026. The project now collects data and runs paper tests;
  nothing is proven yet.

## Reading order (about an hour)

1. The [dashboard](https://akilatrades.github.io/sports-market-maker/dashboard/):
   results and status at a glance (5 minutes).
2. The [README](../README.md): what was tried, what worked, what did not
   (10 minutes).
3. The [project brief](PROJECT_BRIEF.md): the one-page case study of both
   strategies, then the [design decisions](DESIGN_DECISIONS.md) behind the
   numbers (10 minutes).
4. The two sections below, *How a game night works* and *Where things
   run* (5 minutes).
5. The [NBA production worker](../deploy/PROD_NBA_AUTO.md): the live order
   rules and limits (10 minutes).
6. The [research log](../RESEARCH_LOG.md): skim the headings, then read the
   decomposition entry, which is where the strategy came from (15 minutes).
7. The [forward-validation rules](FORWARD_VALIDATION.md): how live results
   are judged (5 minutes).

Files with a date in the name are snapshots of what was known that day.
Read them for history, not for how things work now.

## How a game night works (NBA)

1. **Morning and afternoon, on GitHub Actions.** Scheduled jobs refresh
   stats and injury news, build player projections, collect sportsbook
   lines (four full snapshots a day, plus every 20 minutes for games
   starting within 6½ hours) and publish a checked input file to the
   repository.
2. **From six hours before tip-off, on the server.** Every few minutes the
   NBA worker downloads that input file, reads Kalshi's order books and,
   for each prop, compares the NO price with its estimate. Where the edge
   is big enough and every limit allows it, it posts a NO order one cent
   better than the best current bid. New orders start two to six hours
   before tip-off.
3. **Until tip-off.** Orders rest. The worker cancels an order if the edge
   disappears, if its inputs fail checks (including injury news from ESPN or
   the NBA's official injury report, read every scan), or if a stop is hit.
4. **At tip-off.** Unfilled orders expire. They cost nothing; the cash
   comes back.
5. **After the game.** Kalshi settles each contract at $1 or $0, and the
   settled profit and loss appears on the dashboard.

The NFL worker follows the same pattern on game days, with its own,
smaller limits; its orders start 10 minutes to 2 hours before kickoff.

## Where things run

| Place | What runs there | Who controls it |
|---|---|---|
| GitHub Actions (public) | Data refreshes, projections, sportsbook lines, tests, dry-run order logs, the dashboard | Scheduled jobs; server actions are owner-only |
| DigitalOcean server (private) | The three funded workers (NBA, NFL, spread maker) on timers, the Kalshi key, the live P&L feed, the hourly private fills export | Owner only, through the Go live / Stop and Deploy buttons and the spread maker's setup script |
| Kalshi | The account, orders and settlement | Owner only |

Merging code does **not** change the live bots by itself. The owner
deploys a reviewed commit to the server with a separate button
([how](../deploy/README.md)), which is why every change is reviewed as if it
will run there.

## Current live limits

These come straight from the code. If they disagree with any document, the
code is right. **All bots have been stopped since 30 November – 1 December
2026;** these are the limits they would run under if the owner restarts
them.

| Limit | NBA ([`prod_nba_auto.py`](../live/prod_nba_auto.py)) | NFL ([`nfl_policy.py`](../live/nfl_policy.py)) |
|---|---:|---:|
| Rules version | v9 (longshots only: NO at 65¢+; books as a sanity check) | v4 (book-priced) |
| Price source | Books: exact line (1+ book), else nearby lines; never the model | Books: exact line only; never the model |
| Contracts per order | 1 | 1 |
| Cost per order | $4 | $3 |
| Orders per game | 40 | 2 |
| Cost per game | $50 | $3 |
| Cost per team | $25 per day | $3 (lifetime) |
| Open orders at once | $150 | $15 |
| New orders per day | $150 | $30 |
| New orders per scan | 6 (3 until 19 November) | 1 (none since 19 November: NFL places no new orders) |
| Edge needed to post | −3¢ to 8¢ (books); the model is not used | 3¢ to 15¢ (books), model must not disagree |
| Sportsbook price age | 60 min to post; a resting order keeps one up to 120 min | unchanged |
| Price range | 65–95¢ NO (v8: 5–95¢) | 10–90¢ |
| Lifetime orders placed | $5,000 | $50 |

The NBA bot's sportsbook lines and model inputs can come from the server
itself rather than GitHub's scheduler ([deploy/NBA_SERVER_FEED.md](../deploy/NBA_SERVER_FEED.md)).

NBA and NFL together ([`shared_account_risk.py`](../live/shared_account_risk.py)):
at most $165 open, $180 placed per day and $5,050 placed in total. All
three bots, including the spread maker, stop for the day after $20 of
realized account losses and for good after $100 (the spread maker's losses
are counted from its own fills). Dollar
limits include a 10% cushion for fees. An edge above 15¢ is treated as a
likely data error, not a bargain.

A third bot, the **spread maker pilot** ([`prod_spread_auto.py`](../live/prod_spread_auto.py),
limits in [`spread_policy.py`](../live/spread_policy.py)), quotes both sides
of wide-spread markets outside NBA and NFL props: up to 2 contracts per
order and 2 per market side, $100 open, its own −$15 daily and −$40 total
loss stops, and the account stops above. It quotes only before a known event
start (rules v2, v3 from 23 October, v5 from 30 October, v6 once deployed
after 2 November, v7 once deployed after 16 November, v8 once deployed
after 19 November, v9 once deployed after 24 November): since v7 it quotes
esports series only (v6: every series below) and runs no pass during Kalshi's
Thursday 3–5am ET maintenance or while Kalshi reports trading paused. A new
quote needs a spread of 10¢ or more (v6–v7: 4¢), a YES bid needs 20¢ or
more (new in v8), and the start
3 hours to 24 hours away (v2–v8: 85 minutes), every market of an event is quoted (v5: one),
esports included (v5: none), and every quote is cancelled 20 minutes before
the start. On NCAA men's first-half spreads it sells NO only, 5 contracts an
order (the scan's best series; YES lost there). It considers markets from 24 hours before Kalshi's expected expiration and
takes start times from the ticker or, failing that, the earlier of a
validated Kalshi milestone and a cautious per-series gap before expiry; a
start never moves later. It leaves out three daily financial series and
can submit up to 60 orders a pass and 9,000 a day (6,000 until 4 November).
It places orders only after the owner arms it
([deploy/PROD_SPREAD_AUTO.md](../deploy/PROD_SPREAD_AUTO.md)).

## Repository map

| Path | What is in it | Start with |
|---|---|---|
| `live/` | Production workers, risk limits, projections, input checks | `prod_nba_auto.py`, `shared_account_risk.py` |
| `kalshi/` | Market data, fees, fills, sportsbook consensus, signed order client | `maker.py`, `stats.py` |
| `markets/nba/`, `markets/nfl/` | Stat features and probability models | |
| `research/` | Backtests and studies behind every rule | `nba_launch_audit.py` |
| `deploy/` | Server setup, the Go live / Stop and Deploy helpers, runbooks | `README.md` |
| `.github/workflows/` | Scheduled data jobs, tests and the owner-only buttons | `droplet-control.yml` |
| `dashboard/` | The public dashboard | `index.html` |
| `tests/` | 500+ tests, including failure cases for the live workers | |
| `outputs/` | Research outputs and published snapshots | |

## Set up and try it

```bash
git clone https://github.com/<your-account>/sports-market-maker.git
cd sports-market-maker
python -m pip install -r requirements.txt   # Python 3.11 or 3.12
pytest -q                                   # offline test suite
python -m research.nba_launch_audit         # recompute the historical audit
```

None of these place orders, and none need any keys.

## Open questions, and good first projects

1. **Do live fills match the replay?** Each night, compare the orders that
   filled with what the replay predicts for the same orders, using
   Kalshi's public trade history. This is the biggest open question.
2. **How much can the strategy hold?** Estimate what share of the trading
   at our price we actually get. That number decides how far the strategy
   can scale.
3. **Does the edge hold up this season?** Keep a running out-of-sample
   scorecard for 2026–27.
4. **More markets.** Other stat types, the NFL side, other sports. Each new
   market brings new trading to fill against.

Start any of these as an entry in the research log: write the question,
the method and the pass/fail bar *before* looking at results.

## Using AI (Claude) to get up to speed

You can learn the project, and test ideas, with your own Claude account. It
only ever sees the public files here, never the trading account or server.

**Option 1: ask questions, no code.** In Claude, create a Project, then in
its knowledge panel choose **+ → GitHub**, paste
`https://github.com/akilatrades/sports-market-maker` and select a handful of
files rather than the whole repository (it is too large):
`CLAUDE.md`, `README.md`, `docs/START_HERE.md`, `docs/PROJECT_BRIEF.md`,
`RESEARCH_LOG.md`, `docs/nba-model.md` and `docs/FORWARD_VALIDATION.md`.
Press **Sync now** later to pick up changes.

**Option 2: run and change things.** Fork the repository, then open your fork
in Claude Code on the web (claude.ai/code; check that your Claude plan
includes it). Claude reads [CLAUDE.md](../CLAUDE.md) automatically, so it
starts with the project's rules. Ask it to run the tests and replays, try an
idea, and push a branch to your fork; then open a pull request here.

**Good first questions:**

- "Explain this strategy to someone new to trading. What is a resting NO
  order, and why might it make money?"
- "Walk me through RESEARCH_LOG.md: what was tested, what failed, and why the
  passive-NO rule survived."
- "Run `python -m research.fill_sizing_replay` and explain every column.
  Which assumptions make it optimistic?"
- "How is the fair probability computed, sportsbook consensus versus the
  model? Where could it be wrong?"
- "Suggest three ways to improve the model. For each, draft the research-log
  entry (question, method, pass/fail bar) before running anything."

**Ground rules:** never paste keys, account screenshots or the server's
address into an AI chat. Ask the owner about live results. Every idea starts
as a research-log entry, and every change arrives as a pull request.

## Words you will see

| Term | Meaning |
|---|---|
| Bid / ask | The best price someone will pay / accept right now |
| Spread | The gap between bid and ask |
| Tick | The smallest price step, 1¢ |
| Resting (limit) order | An order that waits on the book at a set price |
| Maker / taker | The side whose order was waiting / the side that traded against it |
| Fill | When someone trades against a resting order |
| Queue | Other orders at the same price, ahead of ours |
| Edge | Estimated fair value minus the price paid |
| Settlement | Kalshi paying $1 or $0 after the game |
| Drawdown | The biggest drop from a high point in profit to a later low |
| In-sample / out-of-sample | Tested on the data the rule was built from / on new data |
| Game-clustered | Statistics that treat props from the same game as related |

## Rules of the road

How to contribute: [CONTRIBUTING.md](../CONTRIBUTING.md). Why there is no
write access, and what stays private:
[deploy/GITHUB_ACCESS.md](../deploy/GITHUB_ACCESS.md).
