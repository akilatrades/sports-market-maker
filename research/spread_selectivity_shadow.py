"""Prospective, public-data comparison of three spread quote policies."""

import argparse
import fcntl
import hashlib
import json
import os
import random
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from kalshi import books, spread_books
from kalshi.fees import maker_fee_bound
from research.nba_entry_runner import public_get
from research.nba_entry_study import complete_trades, save, utcnow
from research.spread_forward_core import EvidenceError, amount, external_book, instant

SERIES = "KXNCAAMBGAME"
SPORT = "basketball_ncaab"
PROTOCOL = "spread-selectivity-v1"
POLICIES = ("baseline", "fair_old_floors", "fair_relaxed")
SIDES = ("yes", "no")
SIZE = 2
TICK = Decimal("0.01")
ERRORS = (OSError, ValueError, KeyError, TypeError, RuntimeError)


def fair_yes(team, opponent, start, events, at):
    """Match both full Kalshi names, allowing extra sportsbook mascot words."""
    matches = []
    for event in events:
        try:
            commence = instant(event.get("commence_time"))
        except EvidenceError:
            continue
        if abs(commence - start) > timedelta(minutes=30) or commence <= at:
            continue
        names = (event.get("home_team"), event.get("away_team"))
        for name, other in (names, names[::-1]):
            if (
                spread_books.name_score(team, name) == 1
                and spread_books.name_score(opponent, other) == 1
            ):
                matches.append((event, name, other))
    if len(matches) != 1:
        return None
    event, name, other = matches[0]
    fresh = {}
    for book in event.get("bookmakers") or []:
        if not book.get("key"):
            continue
        for market in book.get("markets") or []:
            if market.get("key") != "h2h":
                continue
            try:
                updated = instant(market.get("last_update") or book.get("last_update"))
            except (ValueError, TypeError):
                continue
            outcomes = market.get("outcomes") or []
            if (
                timedelta(0) <= at - updated <= timedelta(minutes=20)
                and len(outcomes) == 2
                and {o.get("name") for o in outcomes} == {name, other}
            ):
                previous = fresh.get(book["key"])
                if previous is None or previous[0] < updated:
                    fresh[book["key"]] = (updated, {"markets": [market]})
    result = spread_books.h2h_consensus(
        {"bookmakers": [b for _, b in fresh.values()]}
    ).get(name)
    return round(result[0], 6) if result and result[1] >= 2 else None


def opportunity(market, book, start, fair, at, series_fees, event_fees):
    levels = external_book(book, market["ticker"], [])
    if any(not levels[side] for side in SIDES):
        return None
    prices = {side: amount(levels[side][0][0]) for side in SIDES}
    spread = 1 - sum(prices.values())
    if spread < 3 * TICK or any(price % TICK for price in prices.values()):
        return None
    prices = {side: price + TICK for side, price in prices.items()}
    if any(not 2 * TICK <= p <= 98 * TICK for p in prices.values()):
        return None
    expires = at + timedelta(minutes=65)
    close = instant(market["close_time"])
    if not timedelta(hours=3) <= start - at <= timedelta(hours=24) or expires > close:
        return None
    fees = {
        side: maker_fee_bound(float(price), SIZE, series_fees, event_fees)
        for side, price in prices.items()
    }
    baseline = ["no"] if spread >= 10 * TICK else []
    if spread >= 20 * TICK:
        baseline.append("yes")
    filtered = []
    if fair is not None:
        prob = Decimal(str(fair))
        values = {"yes": prob, "no": 1 - prob}
        filtered = [
            side
            for side in SIDES
            if values[side] - prices[side] - Decimal(str(fees[side])) / SIZE >= 2 * TICK
        ]
    return {
        "ticker": market["ticker"],
        "event": market["event_ticker"],
        "at": at.isoformat(),
        "expires": expires.isoformat(),
        "fair_yes": fair,
        "prices": {s: str(p) for s, p in prices.items()},
        "fees": fees,
        "policies": {
            "baseline": baseline,
            "fair_old_floors": [s for s in filtered if s in baseline],
            "fair_relaxed": filtered,
        },
    }


def through_volume(row, trades):
    volumes = dict.fromkeys(SIDES, Decimal(0))
    start, end = instant(row["at"]), instant(row["expires"])
    for trade in trades:
        if trade["is_block_trade"] or not start < instant(trade["created_time"]) <= end:
            continue
        taker = trade.get("taker_outcome_side") or trade.get("taker_side")
        if taker not in SIDES:
            raise EvidenceError("unknown_trade_direction")
        maker = "no" if taker == "yes" else "yes"
        price = amount(trade[maker + "_price_dollars"], True)
        opposite = amount(trade[taker + "_price_dollars"], True)
        if price + opposite != 1:
            raise EvidenceError("noncomplementary_trade")
        if price < amount(row["prices"][maker]):
            volumes[maker] += amount(trade["count_fp"], True)
    return {side: str(value) for side, value in volumes.items()}


def score(row, policy, threshold):
    pnl, fills = 0.0, 0
    for side in row["policies"][policy]:
        if "volume" not in row:
            return None
        if amount(row["volume"][side]) < threshold:
            continue
        if "payout_yes" not in row:
            return None
        payout = row["payout_yes"] if side == "yes" else 1 - row["payout_yes"]
        pnl += SIZE * (payout - float(row["prices"][side])) - row["fees"][side]
        fills += SIZE
    return pnl, fills


def bootstrap(values):
    if len(values) < 2:
        return None
    rng = random.Random(20261202)
    estimates = sorted(
        sum(rng.choices(values, k=len(values))) / len(values) for _ in range(2000)
    )
    return [round(estimates[i], 6) for i in (49, 1949)]


def report(state, now):
    rows = list(state["rows"].values())
    output = {
        "manifest": state["manifest"],
        "opportunities": len(rows),
        "scenarios": {},
    }
    fair_coverage = (
        sum(r["fair_yes"] is not None for r in rows) / len(rows) if rows else 0
    )
    output["fair_coverage"] = fair_coverage
    for threshold in (8, 2):
        paired = []
        for row in rows:
            scores = [score(row, p, threshold) for p in POLICIES]
            if all(s is not None for s in scores):
                paired.append((row, scores))
        coverage = len(paired) / len(rows) if rows else 0
        n = len(paired)
        scenario = {"paired": n, "execution_coverage": coverage, "policies": {}}
        totals = []
        for i, policy in enumerate(POLICIES):
            pnl = sum(s[i][0] for _, s in paired)
            totals.append(pnl)
            scenario["policies"][policy] = {
                "quoted": sum(bool(r["policies"][policy]) for r, _ in paired),
                "filled_contracts": sum(s[i][1] for _, s in paired),
                "net_dollars": round(pnl, 6),
                "net_per_opportunity": round(pnl / n, 6) if n else None,
            }
        ready = (
            now >= instant(state["manifest"]["drain_end"])
            and n >= 100
            and coverage >= 0.95
            and fair_coverage >= 0.9
        )
        scenario["comparisons"] = {}
        for i, name in enumerate(("fair_filter", "relax_floors"), 1):
            delta = [s[i][0] - s[i - 1][0] for _, s in paired]
            ci = bootstrap(delta)
            verdict = "inconclusive"
            if threshold == 8 and ready:
                verdict = (
                    "supported" if ci[0] > 0 and totals[i] > 0 else "not_supported"
                )
            scenario["comparisons"][name] = {
                "difference_per_opportunity": round(sum(delta) / n, 6) if n else None,
                "game_bootstrap_95": ci,
                "verdict": verdict,
            }
        output["scenarios"][str(threshold)] = scenario
    return output


def candidates(at, get):
    groups = defaultdict(list)
    cursor = ""
    seen = set()
    while True:
        page = get(
            "/markets",
            {
                "series_ticker": SERIES,
                "status": "open",
                "limit": 1000,
                "cursor": cursor,
            },
        )
        if not isinstance(page, dict) or not isinstance(page.get("markets"), list):
            raise EvidenceError("market_list_unavailable")
        for market in page["markets"]:
            if (
                market.get("event_ticker", "").startswith(SERIES + "-")
                and market.get("ticker", "").startswith(market["event_ticker"] + "-")
                and market.get("status") in {"active", "open"}
                and market.get("market_type") == "binary"
                and "men's college basketball game"
                in market.get("rules_primary", "").lower()
            ):
                groups[market["event_ticker"]].append(market)
        cursor = page.get("cursor")
        if not cursor:
            break
        if cursor in seen:
            raise EvidenceError("market_cursor_cycle")
        seen.add(cursor)
    for event, pair in sorted(groups.items()):
        if len(pair) != 2 or not all(m.get("yes_sub_title") for m in pair):
            continue
        if pair[0]["yes_sub_title"] == pair[1]["yes_sub_title"]:
            continue
        # The event date comes from the ticker. A milestone supplies tip time.
        date = event.split("-", 1)[1][:7]
        if date not in {
            (at + timedelta(days=d)).strftime("%y%b%d").upper() for d in (-1, 0, 1, 2)
        }:
            continue
        payload = get("/milestones", {"related_event_ticker": event, "limit": 100})
        if not isinstance(payload, dict) or not isinstance(
            payload.get("milestones"), list
        ):
            raise EvidenceError("milestones_unavailable")
        starts = {
            instant(m["start_date"])
            for m in payload["milestones"]
            if m.get("type") == "basketball_game"
            and event in m.get("related_event_tickers", [])
            and m.get("start_date")
        }
        if len(starts) != 1:
            continue
        start = starts.pop()
        if timedelta(hours=3) <= start - at <= timedelta(hours=24):
            market, other = sorted(pair, key=lambda m: m["ticker"])
            yield market, other["yes_sub_title"], start


def settle(row, get):
    quote, expiry = instant(row["at"]), instant(row["expires"])
    if "volume" not in row:
        row["volume"] = through_volume(
            row, complete_trades(get, row["ticker"], quote, expiry)
        )
    if "payout_yes" in row or not any(
        amount(v) >= SIZE for v in row["volume"].values()
    ):
        return
    ticker = row["ticker"]
    payload = get("/markets/" + ticker, {}) or get("/historical/markets/" + ticker, {})
    market = (payload or {}).get("market", {})
    if market.get("ticker") != ticker:
        raise EvidenceError("settlement_identity_missing")
    if market.get("status") in {"settled", "finalized"}:
        result = market.get("result")
        if result in SIDES:
            row["payout_yes"] = float(result == "yes")
        elif result == "scalar":
            payout = amount(market["settlement_value_dollars"])
            if 0 <= payout <= 1:
                row["payout_yes"] = float(payout)


def cycle(home, get=public_get, odds=None):
    path = home / "state.json"
    at = utcnow()
    implementation = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    state = (
        json.loads(path.read_text())
        if path.exists()
        else {
            "manifest": {
                "protocol": PROTOCOL,
                "implementation": implementation,
                "start": at.isoformat(),
                "end": (at + timedelta(days=30)).isoformat(),
                "drain_end": (at + timedelta(days=37)).isoformat(),
            },
            "rows": {},
        }
    )
    if (
        state["manifest"]["protocol"] != PROTOCOL
        or state["manifest"]["implementation"] != implementation
    ):
        raise EvidenceError("protocol_mismatch")
    errors = Counter()
    if odds is not None and at < instant(state["manifest"]["end"]):
        events = odds()
        series = get("/series/" + SERIES, {})["series"]
        if series.get("ticker") != SERIES:
            raise EvidenceError("series_mismatch")
        for market, opponent, start in candidates(at, get):
            event = market["event_ticker"]
            if event in state["rows"]:
                continue
            try:
                event_fees = get("/events/" + event, {})["event"]
                if event_fees.get("event_ticker") != event:
                    raise EvidenceError("event_fee_identity_missing")
                requested = utcnow()
                book = get("/markets/" + market["ticker"] + "/orderbook", {"depth": 0})
                observed = utcnow()
                if observed - requested > timedelta(seconds=20):
                    continue
                fair = fair_yes(
                    market["yes_sub_title"], opponent, start, events, observed
                )
                row = opportunity(
                    market, book, start, fair, observed, series, event_fees
                )
                if row is not None:
                    state["rows"][event] = row
                    save(path, state)
            except ERRORS as error:
                errors["entry_" + type(error).__name__] += 1
    end = instant(state["manifest"]["drain_end"])
    for row in state["rows"].values():
        if not instant(row["expires"]) + timedelta(minutes=2) <= at <= end:
            continue
        try:
            settle(row, get)
        except ERRORS as error:
            errors["followup_" + type(error).__name__] += 1
    save(path, state)
    result = {**report(state, at), "errors": dict(errors)}
    save(home / "latest.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("cycle", "report"))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    home = args.out.resolve()
    if home.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("write study state outside the repository")
    if args.action == "report":
        print(
            json.dumps(report(json.loads((home / "state.json").read_text()), utcnow()))
        )
        return
    os.umask(0o077)
    home.mkdir(parents=True, exist_ok=True)
    try:
        key = books.api_key()
    except books.BooksError:
        parser.error("the shadow recorder requires ODDS_API_KEY in its environment")
    with (home / "study.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(
            json.dumps(cycle(home, odds=lambda: spread_books.fetch_h2h(key, SPORT)[0]))
        )


if __name__ == "__main__":
    main()
