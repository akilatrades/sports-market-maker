"""Measure paired moves and quoted markouts from a cross-venue capture."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import permutations
import json
import math
from pathlib import Path
from statistics import mean

from research.cross_venue_capture import SCHEMA, complement
from research.cross_venue_pairs import timestamp

NS = 1_000_000_000
HORIZONS = (10, 60, 300, 900)
LOOKBACK = 10
SIGNAL_SPACING = 30
SMALL = 1e-9


def file_rows(path):
    with path.open() as stream:
        for line in stream:
            if not line.endswith("\n"):
                break  # a reader may observe the last append in progress
            yield json.loads(line)


def midpoint(row):
    return (row["bid"] + row["ask"]) / 2


def aligned_rounds(books, leader, follower, interval):
    samples = []
    for tick, quotes in sorted(books.items()):
        a, b = quotes.get(leader), quotes.get(follower)
        if not a or not b or a["status"] != "ok" or b["status"] != "ok":
            continue
        received = max(a["received_ns"], b["received_ns"])
        if (
            received - tick <= interval * NS
            and abs(a["received_ns"] - b["received_ns"]) <= NS
        ):
            samples.append((received, a, b))
    return samples


def observed_moves(samples, interval):
    times = [s[0] for s in samples]
    last = None
    for i, (seen, a, b) in enumerate(samples):
        prior = bisect_right(times, seen - LOOKBACK * NS, hi=i) - 1
        if prior < 0 or seen - times[prior] > (LOOKBACK + interval) * NS:
            continue
        relevant_times = times[prior : i + 1]
        if any(
            y - x > 2 * interval * NS
            for x, y in zip(relevant_times, relevant_times[1:])
        ):
            continue
        _, prev_a, prev_b = samples[prior]
        diff_a, diff_b = midpoint(a) - midpoint(prev_a), midpoint(b) - midpoint(prev_b)
        if abs(diff_a) < 0.02 - SMALL or abs(diff_b) >= 0.01 - SMALL:
            continue
        if last is not None and seen - last < SIGNAL_SPACING * NS:
            continue
        last = seen
        yield i, prior, 1 if diff_a > 0 else -1


def print_evidence(venue, start, end, first, last, tape):
    if venue == "polymarket_us":
        lo, hi = first.get("cumulative_volume"), last.get("cumulative_volume")
        if lo is None or hi is None or hi < lo:
            return "volume_unknown"
        return "volume_increased" if hi > lo else "volume_unchanged"
    found, kalshi_covered = False, False
    for poll in tape:
        if poll["status"] != "ok" or poll["start"] > end or poll["end"] < start:
            continue
        if venue == "kalshi" and (
            poll.get("page_complete")
            and poll["start"] <= math.floor(start)
            and poll["end"] >= math.ceil(end) + 5
        ):
            kalshi_covered = True
        for trade in poll["trades"]:
            printed = trade["exchange_time"]
            at = printed if isinstance(printed, (int, float)) else timestamp(printed)
            if start < at <= end and not trade.get("block"):
                found = True
    if found:
        return "exchange_trade" if venue == "kalshi" else "onchain_print"
    if kalshi_covered:
        return "no_nonblock_trade_in_public_tape"
    return "print_coverage_unknown"


def executable_quote(first, last, sign, multiplier):
    if sign > 0:
        entry, exit = first["ask"], last["bid"]
        fillable = min(first["ask_size"], last["bid_size"]) >= 1
    else:
        entry, exit = complement(first["bid"]), complement(last["ask"])
        fillable = min(first["bid_size"], last["ask_size"]) >= 1
    if not fillable:
        return None, None
    gross = (exit - entry) * 100
    if multiplier is None:
        return gross, None
    fees = sum(math.ceil(multiplier * 7 * p * (1 - p) - SMALL) for p in (entry, exit))
    return gross, gross - fees


def outcomes(samples, interval, leader, follower, pair, tape):
    times = [s[0] for s in samples]
    for i, prior, sign in observed_moves(samples, interval):
        since, first, _ = samples[prior]
        seen, a, b = samples[i]
        evidence = print_evidence(leader, since / NS, seen / NS, first, a, tape)
        direction = "up" if sign > 0 else "down"
        moved_one_quote = (a["bid"] == first["bid"]) != (a["ask"] == first["ask"])
        base = {
            "game": pair["game"],
            "contract": pair["contract"],
            "family": pair["family"],
            "leader": leader,
            "follower": follower,
            "seen_ns": seen,
            "direction": direction,
            "evidence": evidence,
            "leader_moved_one_quote": moved_one_quote,
        }
        multiplier = (
            pair["venues"]["kalshi"].get("fee_multiplier")
            if follower == "kalshi"
            else None
        )
        for horizon in HORIZONS:
            target = seen + horizon * NS
            j = bisect_left(times, target, lo=i + 1)
            result = dict(base, horizon=horizon)
            if j < len(times) and times[j] - target <= interval * NS:
                _, a_later, b_later = samples[j]
                gross, net = executable_quote(b, b_later, sign, multiplier)
                result.update(
                    response_cents=round(
                        sign * (midpoint(b_later) - midpoint(b)) * 100, 6
                    ),
                    leader_markout_cents=round(
                        sign * (midpoint(a_later) - midpoint(a)) * 100, 6
                    ),
                    gross_quote_markout_cents=None
                    if gross is None
                    else round(gross, 6),
                    kalshi_net_estimated_cents=None if net is None else round(net, 6),
                )
            yield result


def game_mean(rows, metric):
    by_game = defaultdict(list)
    for row in rows:
        value = row.get(metric)
        if value is not None:
            by_game[row["game"]].append(value)
    return {
        "observations": sum(map(len, by_game.values())),
        "games": len(by_game),
        "mean_cents": round(mean(mean(xs) for xs in by_game.values()), 5)
        if by_game
        else None,
    }


def summarize(path):
    manifest = json.loads((path / "manifest.json").read_text())
    if manifest["schema"] != SCHEMA:
        raise ValueError("unrecognized capture schema")
    quotes = defaultdict(lambda: defaultdict(dict))
    counts = defaultdict(Counter)
    latencies = defaultdict(list)
    for row in file_rows(path / "quotes.jsonl"):
        quotes[row["contract"]][row["tick_ns"]][row["venue"]] = row
        counts[row["venue"]][row["status"]] += 1
        latencies[row["venue"]].append((row["received_ns"] - row["requested_ns"]) / 1e6)
    tape = defaultdict(list)
    print_counts = Counter()
    for row in file_rows(path / "tape.jsonl"):
        tape[row["contract"], row["venue"]].append(row)
        if row["status"] == "ok":
            print_counts[row["venue"]] += len(row["trades"])
    coverage, events = [], []
    for pair in manifest["contracts"]:
        contract = pair["contract"]
        for leader, follower in permutations(pair["venues"], 2):
            samples = aligned_rounds(
                quotes[contract], leader, follower, manifest["interval"]
            )
            signals = list(
                outcomes(
                    samples,
                    manifest["interval"],
                    leader,
                    follower,
                    pair,
                    tape[contract, leader],
                )
            )
            events.extend(signals)
            coverage.append(
                {
                    "family": pair["family"],
                    "contract": contract,
                    "leader": leader,
                    "follower": follower,
                    "aligned": len(samples),
                    "isolated_moves": sum(r["horizon"] == HORIZONS[0] for r in signals),
                }
            )
    groups = defaultdict(list)
    for row in events:
        groups[row["family"], row["leader"], row["follower"], row["horizon"]].append(
            row
        )
    metrics = [
        dict(
            family=key[0],
            leader=key[1],
            follower=key[2],
            horizon=key[3],
            evidence=dict(Counter(row["evidence"] for row in group)),
            follower_response=game_mean(group, "response_cents"),
            leader_markout=game_mean(group, "leader_markout_cents"),
            gross_quote_markout=game_mean(group, "gross_quote_markout_cents"),
            net_kalshi_estimate=game_mean(group, "kalshi_net_estimated_cents"),
        )
        for key, group in sorted(groups.items())
    ]
    return {
        "schema": SCHEMA,
        "started_at": manifest["started_at"],
        "interval_seconds": manifest["interval"],
        "contract_count": len(manifest["contracts"]),
        "quote_status": {v: dict(c) for v, c in counts.items()},
        "quote_mean_latency_ms": {v: round(mean(ms), 1) for v, ms in latencies.items()},
        "public_prints": dict(print_counts),
        "coverage": coverage,
        "lead_lag": metrics,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.capture), indent=2))


if __name__ == "__main__":
    main()
