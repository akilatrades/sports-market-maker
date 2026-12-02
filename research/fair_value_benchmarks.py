"""Point-in-time inputs for the fair-value audit."""

from datetime import timedelta

from kalshi import spread_books
from research.spread_forward_core import EvidenceError, instant


def moneyline_benchmark(team, opponent, start, events, at):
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
    prices = []
    for key, (updated, book) in sorted(fresh.items()):
        result = spread_books.h2h_consensus({"bookmakers": [book]}).get(name)
        if result is not None:
            prices.append(
                {"book": key, "p_yes": result[0], "updated_at": updated.isoformat()}
            )
    if len(prices) < 2:
        return None
    return {
        "p_yes": round(sum(p["p_yes"] for p in prices) / len(prices), 6),
        "source": "moneyline",
        "books": prices,
        "updated_at": min(instant(p["updated_at"]) for p in prices).isoformat(),
    }


def nba_benchmark(market, books, at, per_book=None):
    """Price a fixed Kalshi threshold with earlier odds for this same game."""
    import pandas as pd

    from kalshi.line_translation import MAX_GAP, translate
    from markets.nba.market import espn_team

    def same_game(frame):
        try:
            return frame[
                frame.player_key.eq(market["player_key"])
                & frame.stat.eq(market["stat"])
                & (
                    pd.to_datetime(frame.commence_utc, utc=True, errors="coerce")
                    - instant(market["tip_utc"])
                )
                .abs()
                .le(timedelta(minutes=15))
            ]
        except AttributeError:
            return pd.DataFrame()

    def fresh(frame):
        seen = pd.to_datetime(frame.snapshot_utc, utc=True, errors="coerce")
        updated = pd.to_datetime(frame.updated_utc, utc=True, errors="coerce")
        # The source records timestamps at minute precision. Treat the
        # observation as available only once that minute has ended.
        return frame.assign(_seen=seen, _updated=updated)[
            (seen + timedelta(minutes=1) <= at)
            & (updated <= at)
            & (at - updated <= timedelta(minutes=20))
        ]

    q = same_game(books)
    if q.empty:
        return None
    q = fresh(q)
    q = q[
        q.home.map(espn_team).eq(market["home_espn"])
        & q.away.map(espn_team).eq(market["away_espn"])
    ]
    q = q[
        q.book_n.ge(2)
        & q.p_book.between(0, 1)
        & q.line.sub(market["line"]).abs().le(MAX_GAP[market["stat"]])
    ]
    if q.empty or q.event_id.nunique() != 1:
        return None
    q = q.sort_values(["_seen", "_updated"])
    last = q.groupby("line")._seen.transform("max")
    q = q[q["_seen"].eq(last)].drop_duplicates(
        ["line", "p_book", "book_n", "updated_utc"]
    )
    if q.line.duplicated().any():
        return None
    same = q[q.line.eq(market["line"])]
    source = "exact" if len(same) else "translated"
    used = same if len(same) else q
    fair = (
        float(same.p_book.iloc[0])
        if len(same)
        else translate(q, market["line"], market["stat"])[0]
    )
    if fair is None:
        return None
    prices = None
    if per_book is not None:
        raw = same_game(per_book)
        raw = raw[raw.event_id.eq(used.event_id.iloc[0])] if len(raw) else raw
        if len(raw):
            raw = fresh(raw)
            matches = used[["line", "_seen"]]
            raw = raw.merge(matches, on=["line", "_seen"], how="inner")
            prices = [
                {
                    "book": r.book,
                    "line": float(r.line),
                    "p_yes": float(r.p_over),
                    "observed_at": r.snapshot_utc,
                    "updated_at": r.updated_utc,
                }
                for r in raw.itertuples()
                if 0 <= r.p_over <= 1 and pd.notna(r.book)
            ]
    return {
        "p_yes": fair,
        "source": source,
        "books": prices,
        "updated_at": min(instant(s) for s in used.updated_utc).isoformat(),
        "observed_at": (
            max(instant(s) for s in used.snapshot_utc) + timedelta(minutes=1)
        ).isoformat(),
        "source_lines": sorted(float(s) for s in used.line),
    }
