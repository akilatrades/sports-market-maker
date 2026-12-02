from datetime import UTC, datetime, timedelta

from research import spread_selectivity_shadow as shadow

AT = datetime(2026, 12, 2, 16, tzinfo=UTC)
START = AT + timedelta(hours=4)
EVENT = shadow.SERIES + "-26DEC02GONZUCLA"
TICKER = EVENT + "-GONZ"
MARKET = {
    "ticker": TICKER,
    "event_ticker": EVENT,
    "close_time": START.isoformat(),
    "status": "active",
    "market_type": "binary",
    "yes_sub_title": "Gonzaga",
    "rules_primary": "If Gonzaga wins the men's college basketball game",
}
SERIES = {"ticker": shadow.SERIES, "fee_type": "quadratic", "fee_multiplier": 1}
BOOK = {"orderbook_fp": {"yes_dollars": [["0.42", "2"]], "no_dollars": [["0.45", "3"]]}}


def feed():
    return {
        "home_team": "Gonzaga Bulldogs",
        "away_team": "UCLA Bruins",
        "commence_time": START.isoformat(),
        "bookmakers": [
            {
                "key": f"book-{i}",
                "last_update": AT.isoformat(),
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Gonzaga Bulldogs", "price": -200},
                            {"name": "UCLA Bruins", "price": 170},
                        ],
                    }
                ],
            }
            for i in range(2)
        ],
    }


def test_benchmark_requires_two_fresh_books_and_both_teams():
    event = feed()
    assert 0.64 < shadow.fair_yes("Gonzaga", "UCLA", START, [event], AT) < 0.65
    assert shadow.fair_yes("Gonzaga", "Stanford", START, [event], AT) is None
    assert shadow.fair_yes("Gonzaga", "UCLA", START, [event, event], AT) is None
    event["bookmakers"][1]["key"] = event["bookmakers"][0]["key"]
    assert shadow.fair_yes("Gonzaga", "UCLA", START, [event], AT) is None
    assert (
        shadow.fair_yes("Gonzaga", "UCLA", START, [feed()], AT + timedelta(minutes=21))
        is None
    )


def test_floor_comparison_and_no_evidence_accounting():
    row = shadow.opportunity(MARKET, BOOK, START, 0.65, AT, SERIES, {})
    assert row["prices"] == {"yes": "0.43", "no": "0.46"}
    assert row["policies"] == {
        "baseline": ["no"],
        "fair_old_floors": [],
        "fair_relaxed": ["yes"],
    }
    assert shadow.score(row, "baseline", 8) is None
    assert shadow.score(row, "fair_old_floors", 8) == (0, 0)
    row["volume"] = {"yes": "8", "no": "0"}
    assert shadow.score(row, "baseline", 8) == (0, 0)
    assert shadow.score(row, "fair_relaxed", 8) is None
    row["payout_yes"] = 0.5
    assert round(shadow.score(row, "fair_relaxed", 8)[0], 2) == 0.14


def test_cycle_records_once_and_settles_using_only_public_reads(tmp_path, monkeypatch):
    second = {**MARKET, "ticker": EVENT + "-UCLA", "yes_sub_title": "UCLA"}
    trades = [
        {
            "ticker": TICKER,
            "created_time": (AT + timedelta(minutes=10)).isoformat(),
            "trade_id": str(i),
            "taker_outcome_side": "no",
            "yes_price_dollars": price,
            "no_price_dollars": str(complement),
            "count_fp": "8",
            "is_block_trade": blocked,
        }
        for i, (price, complement, blocked) in enumerate(
            [("0.42", "0.58", False), ("0.43", "0.57", False), ("0.41", "0.59", True)]
        )
    ]
    payloads = {
        "/markets": {"markets": [second, MARKET]},
        "/milestones": {
            "milestones": [
                {
                    "type": "basketball_game",
                    "start_date": START.isoformat(),
                    "related_event_tickers": [EVENT],
                }
            ]
        },
        "/events/" + EVENT: {"event": {"event_ticker": EVENT}},
        "/series/" + shadow.SERIES: {"series": SERIES},
        "/markets/" + TICKER + "/orderbook": BOOK,
        "/historical/cutoff": {
            "trades_created_ts": (AT - timedelta(days=30)).isoformat()
        },
        "/markets/trades": {"trades": trades},
        "/markets/" + TICKER: {
            "market": {"ticker": TICKER, "status": "finalized", "result": "yes"}
        },
    }
    monkeypatch.setattr(shadow, "utcnow", lambda: AT)

    def get(path, params):
        return payloads[path]

    for _ in range(2):
        assert shadow.cycle(tmp_path, get, lambda: [feed()])["opportunities"] == 1
    monkeypatch.setattr(shadow, "utcnow", lambda: AT + timedelta(hours=5))
    result = shadow.cycle(tmp_path, get)["scenarios"]["8"]
    assert result["paired"] == 1
    assert result["policies"]["baseline"]["net_dollars"] == 0
    assert result["policies"]["fair_relaxed"]["net_dollars"] == 1.14
    assert result["comparisons"]["relax_floors"]["verdict"] == "inconclusive"
