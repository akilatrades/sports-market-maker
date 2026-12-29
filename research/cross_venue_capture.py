"""Record synchronized public quotes and trade evidence for paired NBA contracts."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
import json
import math
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from research.cross_venue_pairs import CLOB, KALSHI, POLY_TAPE, POLY_US, discover

SCHEMA = "cross-venue-lines-v1"
VENUES = ("kalshi", "polymarket_us", "polymarket_global")
TAPE_VENUES = ("kalshi", "polymarket_global")
TAPE_SECONDS = 15
LOOKBACK_SECONDS = 60
REQUEST_TIMEOUT = 4


def get_json(url, params=None, missing_ok=False):
    if params:
        url += "?" + urlencode(params)
    request = Request(url, headers={"User-Agent": SCHEMA, "Cache-Control": "no-cache"})
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            return json.load(response)
    except HTTPError as error:
        if missing_ok and error.code == 404:
            return None
        raise


def number(value):
    if isinstance(value, dict):
        value = value.get("value")
    if value is None:
        return None
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("non-finite value")
    return result


def one_level(levels, side, fields):
    usable = []
    for level in levels:
        price, size = (number(level[field]) for field in fields)
        if price is not None and size is not None and 0 < price < 1 and size > 0:
            usable.append((price, size))
    if not usable:
        return None
    best = (max if side == "bid" else min)(p for p, _ in usable)
    return best, sum(size for p, size in usable if p == best)


def complement(price):
    return float(Decimal("1") - Decimal(str(price)))


def book_fields(bid, ask, **details):
    if bid is None or ask is None or bid[0] > ask[0]:
        return dict(details, status="unusable_book")
    return dict(
        details, status="ok", bid=bid[0], ask=ask[0], bid_size=bid[1], ask_size=ask[1]
    )


def read_quote(venue, market, get=get_json):
    instrument = market["instrument"]
    if venue == "kalshi":
        response = get(KALSHI + f"/markets/{instrument}/orderbook", {"depth": 1})
        book = response["orderbook_fp"]
        bid = one_level(book["yes_dollars"] or [], "bid", (0, 1))
        no_bid = one_level(book["no_dollars"] or [], "bid", (0, 1))
        ask = (complement(no_bid[0]), no_bid[1]) if no_bid else None
        return book_fields(bid, ask)
    if venue == "polymarket_global":
        book = get(CLOB + "/book", {"token_id": market["token"]})
        if book["asset_id"] != market["token"] or book["market"] != market["condition"]:
            raise ValueError("response identity mismatch")
        bid = one_level(book["bids"], "bid", ("price", "size"))
        ask = one_level(book["asks"], "ask", ("price", "size"))
        return book_fields(bid, ask, exchange_time_ms=int(book["timestamp"]))
    book = get(POLY_US + f"/v1/markets/{instrument}/book")["marketData"]
    if book["marketSlug"] != instrument:
        raise ValueError("response identity mismatch")
    if book.get("state") != "MARKET_STATE_OPEN":
        return {"status": "unusable_book", "market_state": book.get("state")}
    bid = one_level(book["bids"] or [], "bid", ("px", "qty"))
    ask = one_level(book["offers"] or [], "ask", ("px", "qty"))
    if market.get("invert") and bid and ask:
        bid, ask = (complement(ask[0]), ask[1]), (complement(bid[0]), bid[1])
    stats = book.get("stats") or {}
    return book_fields(
        bid,
        ask,
        exchange_time=book.get("transactTime"),
        cumulative_volume=number(stats.get("sharesTraded")),
    )


def error_details(error):
    return {
        "status": "error",
        "error": type(error).__name__,
        "http_status": getattr(error, "code", None),
    }


def quote(job, get=get_json):
    contract, venue, market = job
    started = time.time_ns()
    try:
        result = read_quote(venue, market, get)
    except (KeyError, TypeError, ValueError, OSError) as error:
        result = error_details(error)
    return dict(
        result,
        contract=contract,
        venue=venue,
        instrument=market["instrument"],
        requested_ns=started,
        received_ns=time.time_ns(),
    )


def normalized_tape(venue, market, start, end, get=get_json):
    """One bounded page-group and an explicit completeness flag."""
    if venue == "kalshi":
        response = get(
            KALSHI + "/markets/trades",
            {
                "ticker": market["instrument"],
                "min_ts": start,
                "max_ts": end,
                "limit": 1000,
            },
        )
        rows = [
            {
                "id": t["trade_id"],
                "exchange_time": t["created_time"],
                "price": number(t["yes_price_dollars"]),
                "size": number(t["count_fp"]),
                "taker_side": t.get("taker_outcome_side", t.get("taker_side")),
                "block": t.get("is_block_trade"),
                "time_basis": "exchange_trade_time",
            }
            for t in response["trades"]
            if t["ticker"] == market["instrument"]
        ]
        return rows, not response.get("cursor")
    cursor = None
    trades = []
    for _ in range(3):
        params = {"condition": market["condition"], "limit": 100}
        if cursor:
            params["cursor"] = cursor
        response = get(POLY_TAPE + "/v2/trades", params)
        page = response["data"]
        trades.extend(
            {
                # Keep the public economics and transaction identifier only.
                "id": t.get("trade_id")
                or t.get("id")
                or [
                    t.get("transaction_hash"),
                    t["timestamp"],
                    t["side"],
                    t["price"],
                    t["size"],
                ],
                "exchange_time": t["timestamp"],
                "price": number(t["price"]),
                "size": number(t["size"]),
                "reported_side": t["side"],
                "time_basis": "block_time",
            }
            for t in page
            if t["token_id"] == market["token"] and start <= t["timestamp"] <= end
        )
        cursor = response["pagination"].get("next_cursor")
        if not cursor or (page and min(t["timestamp"] for t in page) < start):
            return trades, True
    return trades, False


def tape_poll(job, get=get_json):
    contract, venue, market = job
    end = int(time.time())
    start = end - LOOKBACK_SECONDS
    try:
        rows, complete = normalized_tape(venue, market, start, end, get)
        result = {"status": "ok", "trades": rows, "page_complete": complete}
    except (KeyError, TypeError, ValueError, OSError) as error:
        result = error_details(error)
    return dict(
        result,
        contract=contract,
        venue=venue,
        start=start,
        end=end,
        received_ns=time.time_ns(),
    )


def active_jobs(pairs, venues, at):
    return [
        (p["contract"], venue, market)
        for p in pairs
        if p["starts_at"] - 300 > at
        for venue, market in p["venues"].items()
        if venue in venues
    ]


def save_json(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


def write_rows(stream, rows):
    for row in rows:
        stream.write(json.dumps(row, separators=(",", ":")) + "\n")
    stream.flush()


def capture(out, pairs, seconds, interval, get=get_json):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    start = time.time()
    manifest = {
        "schema": SCHEMA,
        "started_at": datetime.fromtimestamp(start, UTC).isoformat(),
        "seconds": seconds,
        "interval": interval,
        "contracts": pairs,
        "quote_time_basis": "local request and receipt, with exchange time where provided",
        "polymarket_us_tape": "unavailable publicly; cumulative matched volume only",
    }
    save_json(out / "manifest.json", manifest)
    counts = Counter()
    seen = set()
    tape_future = None
    stop = time.monotonic() + seconds
    next_quote = time.monotonic()
    next_tape = next_quote

    def save_tape(file, futures):
        for f in futures:
            row = f.result()
            if row["status"] == "ok":
                fresh = []
                for trade in row["trades"]:
                    key = (row["contract"], row["venue"], json.dumps(trade["id"]))
                    if key not in seen:
                        fresh.append(trade)
                        seen.add(key)
                row["trades"] = fresh
                counts[row["venue"] + "_unique_public_trades"] += len(fresh)
                counts[row["venue"] + "_tape_page_complete"] += row["page_complete"]
            counts[row["venue"] + "_tape_" + row["status"]] += 1
            write_rows(file, [row])

    with (
        ThreadPoolExecutor(max_workers=16) as books,
        ThreadPoolExecutor(max_workers=6) as tape,
        (out / "quotes.jsonl").open("x") as quote_file,
        (out / "tape.jsonl").open("x") as tape_file,
    ):
        try:
            while next_quote < stop and time.monotonic() < stop:
                if tape_future and all(f.done() for f in tape_future):
                    save_tape(tape_file, tape_future)
                    tape_future = None
                tick = time.time_ns()
                jobs = active_jobs(pairs, VENUES, tick / 1e9)
                if not jobs:
                    break
                if tape_future is None and time.monotonic() >= next_tape:
                    tape_jobs = active_jobs(pairs, TAPE_VENUES, tick / 1e9)
                    tape_future = [
                        tape.submit(tape_poll, job, get) for job in tape_jobs
                    ]
                    next_tape = time.monotonic() + TAPE_SECONDS
                rows = list(books.map(lambda job: quote(job, get), jobs))
                for row in rows:
                    row["tick_ns"] = tick
                    counts[row["venue"] + "_quote_" + row["status"]] += 1
                write_rows(quote_file, rows)
                counts["ticks"] += 1
                next_quote += interval
                while next_quote < time.monotonic():
                    next_quote += interval
                    counts["missed_ticks"] += 1
                time.sleep(max(0, min(stop, next_quote) - time.monotonic()))
        except KeyboardInterrupt:
            counts["interrupted"] += 1
        if tape_future:
            save_tape(tape_file, tape_future)
    summary = {"finished_at": datetime.now(UTC).isoformat(), "counts": dict(counts)}
    save_json(out / "capture_summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--interval", type=int, default=2)
    parser.add_argument("--games", type=int, default=2)
    parser.add_argument("--props-per-game", type=int, default=1)
    args = parser.parse_args()
    if not (
        1 <= args.seconds <= 21600
        and 2 <= args.interval <= 15
        and 1 <= args.games <= 4
        and 0 <= args.props_per_game <= 2
    ):
        parser.error(
            "use 1–21600 seconds, a 2–15 second interval, 1–4 games, and 0–2 props per game"
        )
    if args.out.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("write capture data outside the repository")
    pairs = discover(get_json, args.games, args.props_per_game, time.time())
    if not pairs:
        parser.error("no paired NBA contracts in the next 36 hours")
    print(json.dumps({p["contract"]: sorted(p["venues"]) for p in pairs}), flush=True)
    print(json.dumps(capture(args.out, pairs, args.seconds, args.interval)), flush=True)


if __name__ == "__main__":
    main()
