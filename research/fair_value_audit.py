"""Score timestamped fair-value and execution evidence for the read-only audit."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from research.spread_forward_core import amount, instant
from research.spread_selectivity_shadow import SIDES, bootstrap, through_volume

CADENCE = timedelta(minutes=5)
HORIZONS = (5, 15)
MIN_MOVE = 0.01
QUOTE_LIFE = timedelta(minutes=65)
SIZE = 2
SOURCES = ("moneyline", "exact", "translated")


def source(row):
    benchmark = row.get("benchmark")
    return benchmark["source"] if benchmark else "unpriced"


def margin_bucket(row):
    """Classify the best side's after-fee edge without changing quote eligibility."""
    sides = ("no",) if row["family"] == "nba-props" else SIDES
    quotes = row["quotes"]
    edges = [quotes.get(side, {}).get("edge_cents_after_fee") for side in sides]
    observed = [edge for edge in edges if edge is not None]
    if not observed:
        return None
    best = max(observed)
    if best < 0:
        return "below_zero"
    if best < 1:
        return "zero_to_under_one_cent"
    if best < 2:
        return "one_to_under_two_cents"
    return "two_cents_or_more"


def moves(rows, tape=None):
    """One result per isolated move and horizon, with explicit missing coverage."""
    times = [instant(r["at"]) for r in rows]
    trade_times = (
        sorted(instant(t["created_time"]) for t in tape if not t.get("is_block_trade"))
        if tape is not None
        else None
    )
    for i, (previous, current) in enumerate(zip(rows, rows[1:]), 1):
        if times[i] - times[i - 1] > 2 * CADENCE:
            continue
        if source(previous) != source(current) or source(current) == "unpriced":
            continue
        if previous["mid"] is None or current["mid"] is None:
            continue
        prev_bench, curr_bench = previous["benchmark"], current["benchmark"]
        if curr_bench.get("source_lines") != prev_bench.get("source_lines"):
            continue
        if curr_bench["source"] == "moneyline" and {
            x["book"] for x in curr_bench["books"]
        } != {x["book"] for x in prev_bench["books"]}:
            continue
        book_move = curr_bench["p_yes"] - prev_bench["p_yes"]
        kalshi_move = current["mid"] - previous["mid"]
        one_quote = (previous["bid"] == current["bid"]) != (
            previous["ask"] == current["ask"]
        )
        if abs(book_move) >= MIN_MOVE - 1e-9 and abs(kalshi_move) < MIN_MOVE - 1e-9:
            leader, direction = "sportsbook", book_move
        elif abs(kalshi_move) >= MIN_MOVE - 1e-9 and abs(book_move) < MIN_MOVE - 1e-9:
            leader, direction = (
                "kalshi_one_quote" if one_quote else "kalshi",
                kalshi_move,
            )
        else:
            continue
        for horizon in HORIZONS:
            target_at = times[i] + timedelta(minutes=horizon)
            j = bisect_left(times, target_at, lo=i + 1)
            response = None
            if j < len(rows) and times[j] <= target_at + CADENCE:
                later = rows[j]
                if source(later) == source(current) and later["mid"] is not None:
                    response = (
                        later["mid"] - current["mid"]
                        if leader == "sportsbook"
                        else later["benchmark"]["p_yes"] - current["benchmark"]["p_yes"]
                    )
                    response *= 100 if direction > 0 else -100
            traded = (
                None
                if trade_times is None
                else (
                    bisect_right(trade_times, times[i])
                    > bisect_right(trade_times, times[i - 1])
                )
            )
            yield source(current), f"{leader}_{horizon}m", response, traded


def quote_result(row, side, tape, payout, threshold):
    if row is None:
        return 0.0, 0
    if tape is None:
        return None
    offer = row["quotes"][side]
    study_row = {
        "ticker": row["ticker"],
        "at": row["at"],
        "expires": (instant(row["at"]) + QUOTE_LIFE).isoformat(),
        "prices": {s: row["quotes"][s]["price"] for s in SIDES},
    }
    vol = amount(through_volume(study_row, tape)[side])
    queue = Decimal(str(offer["ahead"])) if threshold == 8 else Decimal(0)
    if vol < threshold + queue:
        return 0.0, 0
    if payout is None:
        return None
    side_value = payout if side == "yes" else 1 - payout
    return SIZE * (side_value - offer["price"]) - offer["fee"], SIZE


def game_comparison(values):
    clusters = defaultdict(list)
    for game, delta in values:
        clusters[game].append(delta)
    # Each game receives equal weight even if it has several prop contracts.
    means = [sum(group) / len(group) for group in clusters.values()]
    return {
        "games": len(means),
        "mean": round(sum(means) / len(means), 6) if means else None,
        "game_bootstrap_95": bootstrap(means),
    }


def summarize(snapshots, evidence):
    paths = defaultdict(list)
    for row in snapshots:
        paths[row["ticker"]].append(row)
    observations = Counter()
    benchmark_evidence = Counter()
    margin_buckets = Counter()
    calibration = defaultdict(list)
    direction = defaultdict(list)
    p_and_l = defaultdict(dict)
    for ticker, path in paths.items():
        path.sort(key=lambda row: instant(row["at"]))
        game, family = path[0]["game"], path[0]["family"]
        final = evidence.get(ticker, {})
        payout, tape = final.get("payout_yes"), final.get("trades")
        observations.update((family, row["reason"]) for row in path)
        for row in path:
            bucket = margin_bucket(row)
            if bucket:
                margin_buckets[(family, source(row), bucket)] += 1
            if row["benchmark"] is not None:
                tag = (
                    "per_book_available"
                    if row["benchmark"]["books"]
                    else "per_book_missing"
                )
                benchmark_evidence[(family, source(row), tag)] += 1
        for kind, label, result, traded in moves(path, tape):
            direction[(family, kind, label)].append((game, result, traded))
        for kind in SOURCES:
            comparable = [
                row for row in path if source(row) == kind and row["mid"] is not None
            ]
            if not comparable:
                continue
            first = comparable[0]
            book = first["benchmark"]["p_yes"]
            if final.get("binary"):
                calibration[(family, kind)].append(
                    (game, (book - payout) ** 2, (first["mid"] - payout) ** 2)
                )
        # Each side is an independent quote policy. NBA v9 is not part of this audit.
        for side in ("no",) if family == "nba-props" else SIDES:
            quotable = [row for row in path if row["quotes"]]
            if not quotable:
                continue
            base = quotable[0]
            for kind in SOURCES:
                if (family == "nba-props") == (kind == "moneyline"):
                    continue
                same = [row for row in quotable if source(row) == kind]
                selected = next(
                    (r for r in same if r["quotes"][side]["qualifies"]), None
                )
                for threshold in (8, 2):
                    key = (family, kind, side, threshold)
                    b = quote_result(base, side, tape, payout, threshold)
                    f = quote_result(selected, side, tape, payout, threshold)
                    p_and_l[key][ticker] = (
                        game,
                        bool(same),
                        selected is not None,
                        b,
                        f,
                    )
    output = {
        "snapshot_reasons": {" / ".join(k): v for k, v in observations.items()},
        "benchmark_evidence": {" / ".join(k): v for k, v in benchmark_evidence.items()},
        "best_edge_buckets": {" / ".join(k): v for k, v in margin_buckets.items()},
        "calibration": {},
        "line_movement_cents": {},
        "execution_simulated": {},
    }
    for key, rows in calibration.items():
        output["calibration"][" / ".join(key)] = {
            "contracts": len(rows),
            "book_brier": sum(a for _, a, _ in rows) / len(rows),
            "kalshi_brier": sum(b for _, _, b in rows) / len(rows),
            "book_minus_kalshi": game_comparison((g, a - b) for g, a, b in rows),
        }
    for key, rows in direction.items():
        output["line_movement_cents"][" / ".join(key)] = {
            "signals": len(rows),
            "observed_targets": sum(v is not None for _, v, _ in rows),
            "lead_windows_with_tape": sum(t is not None for _, _, t in rows),
            "lead_windows_with_trade": sum(t is True for _, _, t in rows),
            "response": game_comparison((g, v) for g, v, _ in rows if v is not None),
        }
    for key, values in p_and_l.items():
        rows = list(values.values())
        paired = [
            (g, b, f) for g, _, _, b, f in rows if b is not None and f is not None
        ]
        output["execution_simulated"][" / ".join(map(str, key))] = {
            "eligible_contracts": len(rows),
            "benchmark_observed": sum(same for _, same, _, _, _ in rows),
            "filtered_quotes": sum(selected for _, _, selected, _, _ in rows),
            "scored_contracts": len(paired),
            "missing_evidence": len(rows) - len(paired),
            "baseline_filled": sum(b[1] for _, b, _ in paired),
            "filtered_filled": sum(f[1] for _, _, f in paired),
            "baseline_net_per_contract_opportunity": (
                sum(b[0] for _, b, _ in paired) / len(paired) if paired else None
            ),
            "filtered_net_per_contract_opportunity": (
                sum(f[0] for _, _, f in paired) / len(paired) if paired else None
            ),
            "filtered_minus_baseline_per_game": game_comparison(
                (g, f[0] - b[0]) for g, b, f in paired
            ),
        }
    return output
