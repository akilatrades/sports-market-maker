from research import cross_venue_capture as capture
from research import cross_venue_line_report as report


def test_inverted_us_book_swaps_prices_and_sizes():
    def get(*args):
        return {
            "marketData": {
                "marketSlug": "test",
                "state": "MARKET_STATE_OPEN",
                "bids": [{"px": {"value": "0.34"}, "qty": "24"}],
                "offers": [{"px": {"value": "0.36"}, "qty": "9.5"}],
                "stats": {"sharesTraded": "12"},
            }
        }

    result = capture.read_quote(
        "polymarket_us", {"instrument": "test", "invert": True}, get
    )
    assert result["status"] == "ok"
    assert (result["bid"], result["ask"]) == (0.64, 0.66)
    assert (result["bid_size"], result["ask_size"]) == (9.5, 24)
    assert result["cumulative_volume"] == 12


def test_move_requires_followup_at_target_and_crosses_spread_and_fees():
    def book(p, size=2, volume=0):
        return {
            "bid": p - 0.005,
            "ask": p + 0.005,
            "bid_size": size,
            "ask_size": size,
            "cumulative_volume": volume,
        }

    samples = [
        (
            t * report.NS,
            book(0.54 if t >= 10 else 0.50, volume=2 if t >= 10 else 0),
            book(0.55 if t >= 20 else 0.53),
        )
        for t in range(0, 21, 2)
    ]
    pair = {
        "contract": "x",
        "game": "g",
        "family": "nba-winner",
        "venues": {"kalshi": {"fee_multiplier": 1}},
    }
    events = list(report.outcomes(samples, 2, "polymarket_us", "kalshi", pair, []))
    assert len(events) == 4
    assert events[0]["evidence"] == "volume_increased"
    assert events[0]["response_cents"] == 2
    assert events[0]["gross_quote_markout_cents"] == 1
    assert events[0]["kalshi_net_estimated_cents"] == -3
    assert "response_cents" not in events[-1]
    assert report.executable_quote(book(0.5, size=0.5), book(0.6), 1, 1) == (
        None,
        None,
    )


def test_tape_outage_does_not_supply_zero_prints():
    make_poll = {"status": "ok", "start": 80, "end": 125, "trades": []}
    assert (
        report.print_evidence("kalshi", 100, 110, {}, {}, [make_poll])
        == "print_coverage_unknown"
    )
    make_poll["page_complete"] = True
    assert (
        report.print_evidence("kalshi", 100, 110, {}, {}, [make_poll])
        == "no_nonblock_trade_in_public_tape"
    )
    assert (
        report.print_evidence("polymarket_global", 100, 110, {}, {}, [make_poll])
        == "print_coverage_unknown"
    )
