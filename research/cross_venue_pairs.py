"""Discover point-in-time NBA research pairs from public event details."""

from datetime import UTC, datetime
from itertools import permutations
import json
import math
import re

from live.compare_polymarket_us import east_date, normalize_name
from markets.nba.kalshi import SERIES

KALSHI = "https://external-api.kalshi.com/trade-api/v2"
POLY_US = "https://gateway.polymarket.us"
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
POLY_TAPE = "https://data-api.polymarket.com"
STATS = ("points", "rebounds", "assists", "threes")
TEAM_ALIASES = {
    "gsw": "gs",
    "nyk": "ny",
    "nop": "no",
    "sas": "sa",
    "uta": "ut",
    "was": "wsh",
}


def values(field):
    return json.loads(field) if isinstance(field, str) else field


def timestamp(field):
    dt = datetime.fromisoformat(field.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timezone required")
    return dt.timestamp()


def game_identity(event):
    market_by_team = {
        m["ticker"].rsplit("-", 1)[-1].lower(): m for m in event.get("markets", [])
    }
    day_and_codes = re.fullmatch(
        r"KXNBAGAME-(\d\d[A-Z]{3}\d\d)([A-Z]+)", event["event_ticker"]
    )
    if not day_and_codes or len(market_by_team) != 2:
        return None
    date = datetime.strptime(day_and_codes[1], "%y%b%d").date().isoformat()
    for order in permutations(market_by_team):
        if "".join(order) == day_and_codes[2].lower():
            return date, order, market_by_team[order[0]]
    return None


def poly_winner(event, date, index, market_type):
    if east_date(event.get("startTime")) != date:
        return None
    matches = [
        m
        for m in event.get("markets", [])
        if m.get("sportsMarketType") == market_type and not m.get("closed")
    ]
    if len(matches) != 1:
        return None
    market = matches[0]
    outcomes = values(market.get("outcomes") or [])
    titles = re.split(r" vs\.? ", event.get("title", ""), maxsplit=1, flags=re.I)
    if len(outcomes) != 2 or len(titles) != 2:
        return None
    if not all(
        re.search(r"(?<!\w)" + re.escape(outcome) + r"(?!\w)", title, re.I)
        for outcome, title in zip(outcomes, titles)
    ):
        return None
    if not re.search(r"\b(win|wins|winner)\b", market.get("description", ""), re.I):
        return None
    return market, outcomes[index]


def find_reference(get, venue, date, order):
    path = (
        POLY_US + "/v1/events/slug/"
        if venue == "polymarket_us"
        else GAMMA + "/events/slug/"
    )
    kind = (
        "basketball_team_full_game_winner" if venue == "polymarket_us" else "moneyline"
    )
    aliases = tuple(TEAM_ALIASES.get(team, team) for team in order)
    for codes in dict.fromkeys((aliases, order)):
        for index, teams in enumerate((codes, codes[::-1])):
            slug = f"nba-{'-'.join(teams)}-{date}"
            response = get(path + slug, missing_ok=True)
            if response is None:
                continue
            event = response.get("event", response)
            winner = poly_winner(event, date, index, kind)
            if winner:
                return event, index, winner
    return None


def venue_contract(venue, market, index=0):
    if venue == "kalshi":
        return {
            "instrument": market["ticker"],
            "event": market["event_ticker"],
            "rules": market.get("rules_primary", "")
            + "\n"
            + market.get("rules_secondary", ""),
        }
    contract = {
        "instrument": market["slug"],
        "invert": index == 1,
        "rules": market.get("description", ""),
    }
    if venue == "polymarket_global":
        contract["token"] = values(market["clobTokenIds"])[index]
        contract["condition"] = market["conditionId"]
    return contract


def prop_key(title, pattern):
    hit = re.fullmatch(pattern, title or "")
    if hit:
        return normalize_name(hit[1]), int(hit[2])


def nba_props(get, event, us_event, count):
    if count == 0:
        return []
    picks = []
    for series, stat in SERIES.items():
        if stat not in STATS:
            continue
        slug = event.replace("KXNBAGAME", series, 1)
        query = {"event_ticker": slug, "status": "open", "limit": 200}
        listed = get(KALSHI + "/markets", query)
        if listed.get("cursor"):
            continue  # refuse to pick from an incomplete contract ladder
        k_markets = {}
        for m in listed["markets"]:
            key = prop_key(m.get("title"), r"(.+?): (\d+)\+.*")
            if (
                key
                and "takes the court" in m.get("rules_secondary", "")
                and "fair price" in m["rules_secondary"]
            ):
                k_markets.setdefault(key, []).append(m)

        candidates = {}
        for market in us_event["markets"]:
            if market.get(
                "sportsMarketType"
            ) != "basketball_player_" + stat or market.get("closed"):
                continue
            key = prop_key(market.get("title"), r"(.+?) (\d+)\+ .+")
            if (
                not key
                or len(k_markets.get(key, [])) != 1
                or market.get("line") != key[1]
            ):
                continue
            rules = market.get("description", "").lower()
            if (
                values(market.get("outcomes")) != ["Yes", "No"]
                or not re.search(rf"\brecords {key[1]} or more\b", rules)
                or "taking the court" not in rules
                or "last fair market price" not in rules
            ):
                continue
            k = k_markets[key][0]
            bid, ask = float(k["yes_bid_dollars"]), float(k["yes_ask_dollars"])
            if 0 < bid < ask < 1:
                candidates.setdefault(k["ticker"], []).append((k, market))
        unique = {
            ticker: matches[0]
            for ticker, matches in candidates.items()
            if len(matches) == 1
        }
        if unique:
            kalshi, poly = unique[min(unique)]
            picks.append(
                {
                    "contract": kalshi["ticker"],
                    "family": "nba-prop",
                    "game": event,
                    "outcome": kalshi["title"],
                    "venues": {
                        "kalshi": venue_contract("kalshi", kalshi),
                        "polymarket_us": venue_contract("polymarket_us", poly),
                    },
                }
            )
        if len(picks) >= count:
            break
    return picks


def discover(get, max_games, props_per_game, now):
    query = {
        "series_ticker": "KXNBAGAME",
        "status": "open",
        "with_nested_markets": "true",
        "limit": 200,
    }
    events = get(KALSHI + "/events", query)["events"]
    identities = []
    for event in events:
        game = game_identity(event)
        if game:
            day = datetime.fromisoformat(game[0]).date()
            delta = (day - datetime.fromtimestamp(now, UTC).date()).days
            if -1 <= delta <= 1:
                identities.append((game, event["event_ticker"]))
    contracts = []
    for (day, order, kalshi), event in sorted(
        identities, key=lambda row: (row[0][0], row[1])
    ):
        us = find_reference(get, "polymarket_us", day, order)
        if not us:
            continue
        us_event, index, (us_market, outcome) = us
        start = timestamp(us_event["startTime"])
        if not now + 300 < start <= now + 36 * 3600:
            continue
        if kalshi.get("status") != "active" or "wins " not in kalshi.get(
            "rules_primary", ""
        ):
            continue
        venues = {
            "kalshi": venue_contract("kalshi", kalshi),
            "polymarket_us": venue_contract("polymarket_us", us_market, index),
        }
        global_reference = find_reference(get, "polymarket_global", day, order)
        if global_reference:
            g_event, g_index, (g_market, _) = global_reference
            if abs(timestamp(g_event["startTime"]) - start) <= 15 * 60:
                venues["polymarket_global"] = venue_contract(
                    "polymarket_global", g_market, g_index
                )
        winner = {
            "contract": kalshi["ticker"],
            "family": "nba-winner",
            "game": event,
            "outcome": outcome,
            "venues": venues,
        }
        contracts.extend(
            dict(pair, starts_at=start)
            for pair in (winner, *nba_props(get, event, us_event, props_per_game))
        )
        if sum(pair["family"] == "nba-winner" for pair in contracts) >= max_games:
            break
    series_fees, event_fees = {}, {}
    for contract in contracts:
        k = contract["venues"]["kalshi"]
        series, event = k["event"].split("-", 1)[0], k["event"]
        if series not in series_fees:
            series_fees[series] = get(KALSHI + "/series/" + series)["series"]
        if event not in event_fees:
            event_fees[event] = get(KALSHI + "/events/" + event)["event"]
        s, e = series_fees[series], event_fees[event]
        fee_type = e.get("fee_type_override") or s.get("fee_type")
        multiplier = e.get("fee_multiplier_override")
        if multiplier is None:
            multiplier = s.get("fee_multiplier")
        if (
            s.get("ticker") == series
            and e.get("event_ticker") == event
            and fee_type in ("quadratic", "quadratic_with_maker_fees")
            and isinstance(multiplier, (int, float))
            and math.isfinite(multiplier)
            and multiplier >= 0
        ):
            k["fee_multiplier"] = multiplier
    return contracts
