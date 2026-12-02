"""Collect pregame line paths and score fair-value evidence using public GETs."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path

import pandas as pd

from kalshi import books, spread_books
from kalshi.fees import maker_fee_bound
from markets.nba.kalshi import SERIES as NBA_SERIES
from research import fair_value_audit as audit
from research.fair_value_benchmarks import moneyline_benchmark, nba_benchmark
from research.nba_entry_runner import public_get
from research.nba_entry_study import complete_trades, save, utcnow
from research.spread_forward_core import EvidenceError, amount, external_book, instant
from research.spread_forward_recorder import Store
from research.spread_selectivity_shadow import (
    SPORT,
    TICK,
    candidates as ncaa_candidates,
)

PROTOCOL = "pregame-fair-value-audit-v1"
FAILURES = (OSError, ValueError, TypeError, RuntimeError, KeyError)
FAMILY = ("ncaa-winners", "nba-props")


def snapshot(family, market, payload, benchmark, requested, at, fees, event_fees):
    row = {
        "family": family,
        "ticker": market["ticker"],
        "game": market["game"],
        "tip": market["tip_utc"],
        "at": at.isoformat(),
        "book_requested_at": requested.isoformat(),
        "benchmark": benchmark,
        "mid": None,
        "bid": None,
        "ask": None,
        "quotes": {},
    }
    if family == "nba-props":
        row.update(stat=market["stat"], line=float(market["line"]))
    if not timedelta(0) <= at - requested <= timedelta(seconds=20):
        return dict(row, reason="late_kalshi_book")
    if payload is None:
        return dict(row, reason="kalshi_book_unavailable")
    levels = external_book(payload, market["ticker"], [])
    row["depth"] = levels
    if any(not levels[side] for side in audit.SIDES):
        return dict(row, reason="one_sided_book")
    top = {side: amount(levels[side][0][0]) for side in audit.SIDES}
    spread = 1 - sum(top.values())
    if spread <= 0:
        return dict(row, reason="locked_or_crossed")
    row.update(
        bid=float(top["yes"]),
        ask=float(1 - top["no"]),
        mid=float(top["yes"] + spread / 2),
    )
    if not market.get("close_time") or at + audit.QUOTE_LIFE > min(
        instant(row["tip"]), instant(market["close_time"])
    ):
        return dict(row, reason="outside_quote_window")
    # Improve by a cent only on a whole-cent book when it still rests. On
    # a tighter or fractional book use an observed valid tick and join.
    improve = spread > TICK and all(p % TICK == 0 for p in top.values())
    for side, price in top.items():
        bid = price + TICK if improve else price
        fee = maker_fee_bound(float(bid), audit.SIZE, fees, event_fees)
        edge = None
        if benchmark is not None:
            prob = Decimal(str(benchmark["p_yes"]))
            value = prob if side == "yes" else 1 - prob
            edge = value - bid - Decimal(str(fee)) / audit.SIZE
        row["quotes"][side] = {
            "price": float(bid),
            "ahead": 0 if improve else float(amount(levels[side][0][1])),
            "fee": fee,
            "edge_cents_after_fee": float(100 * edge) if edge is not None else None,
            "qualifies": edge is not None and edge >= 2 * TICK,
        }
    considered = ("no",) if family == "nba-props" else audit.SIDES
    if benchmark is None:
        reason = "benchmark_missing"
    elif any(row["quotes"][side]["qualifies"] for side in considered):
        reason = "qualified"
    else:
        reason = "price_above_ceiling"
    return dict(row, reason=reason)


def nba_panel(at, projections, store):
    # The projection feed provides identity and schedule. The audit never
    # uses its statistical forecasts or its archived Kalshi quote.
    frame = pd.read_csv(projections, low_memory=False)
    tip = pd.to_datetime(frame.tip_utc, utc=True, errors="coerce")
    observed = pd.to_datetime(frame.snapshot_utc, utc=True, errors="coerce")
    frame = frame[
        (tip - at).between(timedelta(hours=1), timedelta(hours=6))
        & (observed <= at)
        & frame.stat.isin(NBA_SERIES.values())
    ].dropna(
        subset=[
            "game_id",
            "ticker",
            "event_ticker",
            "player_key",
            "line",
            "home_espn",
            "away_espn",
        ]
    )
    for (game, stat), group in frame.groupby(["game_id", "stat"], sort=True):
        slot = f"{game}:{stat}"
        selected = store.meta(slot)
        if selected is None:
            group = group.drop_duplicates("ticker", keep=False)
            if group.empty:
                continue
            r = min(
                group.to_dict("records"),
                key=lambda row: sha256((PROTOCOL + row["ticker"]).encode()).hexdigest(),
            )
            selected = {
                k: r[k]
                for k in (
                    "ticker",
                    "event_ticker",
                    "tip_utc",
                    "player_key",
                    "home_espn",
                    "away_espn",
                    "stat",
                    "line",
                )
            }
            selected["game"] = str(game)
            store.meta(slot, selected)
        elif selected["ticker"] in set(group.ticker):
            # Schedule updates keep the fixed contract identity.
            later = group[group.ticker.eq(selected["ticker"])]
            if len(later) == 1:
                selected["tip_utc"] = later.tip_utc.iloc[0]
                store.meta(slot, selected)
        yield selected, None


def ncaa_panel(at, get):
    for market, opponent, tip in ncaa_candidates(at, get):
        yield (
            dict(market, game=market["event_ticker"], tip_utc=tip.isoformat()),
            opponent,
        )


def payload_with_identity(get, path, key, ident, value):
    payload = get(path, {})
    row = (payload or {}).get(key, {})
    if row.get(ident) != value:
        raise EvidenceError(f"{key}_identity_missing")
    return row


def collect(
    store,
    family,
    get=public_get,
    *,
    odds=None,
    projections=None,
    nba_books=None,
    per_book=None,
    clock=utcnow,
):
    at = clock()
    source = None
    if family == "ncaa-winners":
        source = odds()
        source_observed = clock()
        panel = ncaa_panel(at, get)
    else:
        panel = nba_panel(at, projections, store)
    start = clock()
    if store.meta("manifest") is None:
        store.meta(
            "manifest",
            {
                "protocol": PROTOCOL,
                "family": family,
                "start": start.isoformat(),
                "end": (start + timedelta(days=30)).isoformat(),
                "drain_end": (start + timedelta(days=37)).isoformat(),
            },
        )
    manifest = store.meta("manifest")
    if (manifest["protocol"], manifest["family"]) != (PROTOCOL, family):
        raise EvidenceError("cohort_identity_mismatch")
    counts = Counter()
    margins = Counter()
    series_fees, event_fees = {}, {}
    for market, opponent in panel:
        ticker = market["ticker"]
        event = market["event_ticker"]
        series = ticker.split("-")[0]
        requested = clock()
        if requested >= instant(manifest["end"]):
            break
        try:
            if series not in series_fees:
                series_fees[series] = payload_with_identity(
                    get, "/series/" + series, "series", "ticker", series
                )
            if event not in event_fees:
                event_fees[event] = payload_with_identity(
                    get, "/events/" + event, "event", "event_ticker", event
                )
            if family == "nba-props":
                detail = payload_with_identity(
                    get, "/markets/" + ticker, "market", "ticker", ticker
                )
                market = dict(market, close_time=detail["close_time"])
            requested = clock()
            book = get("/markets/" + ticker + "/orderbook", {"depth": 0})
            observed = clock()
            if observed >= min(instant(market["tip_utc"]), instant(manifest["end"])):
                continue
            # Guard against reusing a bookmaker update received after the
            # start of this particular Kalshi book request.
            benchmark = (
                moneyline_benchmark(
                    market["yes_sub_title"],
                    opponent,
                    instant(market["tip_utc"]),
                    source,
                    requested,
                )
                if family == "ncaa-winners"
                else nba_benchmark(market, nba_books, requested, per_book)
            )
            if benchmark is not None and family == "ncaa-winners":
                benchmark["observed_at"] = source_observed.isoformat()
            row = snapshot(
                family,
                market,
                book,
                benchmark,
                requested,
                observed,
                series_fees[series],
                event_fees[event],
            )
            if benchmark is not None:
                prices = benchmark["books"]
                # For NBA translations, different thresholds are not book
                # disagreements. Keep their input rows and leave this null.
                comparable = bool(prices) and benchmark["source"] != "translated"
                benchmark["dispersion"] = (
                    max(p["p_yes"] for p in prices) - min(p["p_yes"] for p in prices)
                    if comparable
                    else None
                )
            identity = f"{ticker}:{int(observed.timestamp()) // int(audit.CADENCE.total_seconds())}"
            store.put("snapshot", identity, row, observed)
            counts[row["reason"]] += 1
            bucket = audit.margin_bucket(row)
            if bucket:
                margins[bucket] += 1
        except FAILURES as error:
            counts["unavailable_" + type(error).__name__] += 1
    cycle_id = int(at.timestamp()) // int(audit.CADENCE.total_seconds())
    store.put(
        "cycle",
        cycle_id,
        {"at": at.isoformat(), "counts": dict(counts), "margins": dict(margins)},
        at,
    )
    return dict(counts)


def follow_up(store, get=public_get, clock=utcnow):
    at = clock()
    manifest = store.meta("manifest")
    recorded = store.ids("settlement")
    ranges = {}
    for row in store.iter_values("snapshot"):
        ticker = row["ticker"]
        if ticker in recorded:
            continue
        tip, observed = instant(row["tip"]), instant(row["at"])
        first, last = ranges.get(ticker, (observed, tip))
        ranges[ticker] = min(first, observed), max(last, tip)
    for ticker, (start, end) in ranges.items():
        if not end + timedelta(minutes=2) <= at <= instant(manifest["drain_end"]):
            continue
        try:
            market = (
                get("/markets/" + ticker, {})
                or get("/historical/markets/" + ticker, {})
            )["market"]
            if market.get("ticker") != ticker:
                raise EvidenceError("settlement_identity_missing")
            if market.get("status") not in {"settled", "finalized"}:
                continue
            result = market.get("result")
            if result in audit.SIDES:
                payout = float(result == "yes")
            elif result == "scalar":
                payout = float(amount(market["settlement_value_dollars"]))
                if not 0 <= payout <= 1:
                    continue
            else:
                continue
            store.put(
                "outcome",
                ticker,
                {
                    "ticker": ticker,
                    "payout_yes": payout,
                    "binary": result in audit.SIDES,
                },
            )
            trades = complete_trades(get, ticker, start, end)
            store.put("settlement", ticker, {"ticker": ticker, "trades": trades})
        except FAILURES as error:
            store.fault("followup", error)


def report(store):
    evidence = {r["ticker"]: r for r in store.iter_values("outcome")}
    for row in store.iter_values("settlement"):
        evidence.setdefault(row["ticker"], {}).update(row)
    cycles = store.values("cycle")
    capture_counts = Counter()
    for row in cycles:
        capture_counts.update(row["counts"])
    return {
        "manifest": store.meta("manifest"),
        "capture_cycles": len(cycles),
        "recording_counts": dict(capture_counts),
        **audit.summarize(store.iter_values("snapshot"), evidence),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("record", "settle", "report"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--family", choices=FAMILY, default=FAMILY[0])
    p.add_argument(
        "--projections", type=Path, default=Path("outputs/projections/latest.csv")
    )
    p.add_argument("--nba-books", type=Path, default=books.LATEST)
    p.add_argument("--nba-per-book", type=Path)
    args = p.parse_args()
    home = args.out.resolve()
    if home.is_relative_to(Path(__file__).resolve().parents[1]):
        p.error("write audit state outside the repository")
    odds, book_rows, per_book = None, None, None
    if args.action == "record":
        if args.family == "ncaa-winners":
            try:
                key = books.api_key()
            except books.BooksError:
                p.error(
                    "the NCAA fair-value audit requires ODDS_API_KEY in its environment"
                )

            def odds():
                return spread_books.fetch_h2h(key, SPORT)[0]
        else:
            book_rows = pd.read_csv(args.nba_books, low_memory=False)
            if args.nba_per_book:
                per_book = pd.read_csv(args.nba_per_book, low_memory=False)
    elif not (home / "audit.sqlite3").exists():
        p.error("no recorded study at this path")
    os.umask(0o077)
    home.mkdir(parents=True, exist_ok=True)
    with (home / "audit.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        store = Store(home / "audit.sqlite3")
        with closing(store.db):
            if args.action == "record":
                counts = collect(
                    store,
                    args.family,
                    odds=odds,
                    projections=args.projections,
                    nba_books=book_rows,
                    per_book=per_book,
                )
                last_cycle = list(store.iter_values("cycle"))[-1]
                print(
                    json.dumps(
                        {
                            "counts": counts,
                            "best_edge_buckets": last_cycle.get("margins", {}),
                        }
                    )
                )
                return
            if args.action == "settle":
                follow_up(store)
            result = report(store)
            save(home / "report.json", result)
            print(json.dumps(result))


if __name__ == "__main__":
    main()
