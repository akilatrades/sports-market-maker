from contextlib import closing
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from research import fair_value_audit as audit
from research import fair_value_recorder as recorder
from research.fair_value_benchmarks import nba_benchmark
from research.spread_forward_recorder import Store

AT = datetime(2026, 12, 2, 17, tzinfo=UTC)
TIP = AT + timedelta(hours=4)
EVENT = "KXNCAAMBGAME-26DEC02GONZUCLA"
TICKER = EVENT + "-GONZ"
META = {
    "ticker": TICKER,
    "event_ticker": EVENT,
    "game": EVENT,
    "tip_utc": TIP.isoformat(),
    "close_time": TIP.isoformat(),
}
FEES = {"fee_type": "quadratic", "fee_multiplier": 1}
TIGHT = {
    "orderbook_fp": {"yes_dollars": [["0.53", "5"]], "no_dollars": [["0.46", "8"]]}
}


def benchmark(p):
    return {
        "p_yes": p,
        "source": "moneyline",
        "books": [
            {"book": "a", "p_yes": p - 0.01},
            {"book": "b", "p_yes": p + 0.01},
        ],
    }


def test_nba_threshold_source_and_future_observations():
    market = {
        "player_key": "test player",
        "stat": "points",
        "line": 24.5,
        "tip_utc": TIP.isoformat(),
        "home_espn": "NY",
        "away_espn": "BKN",
    }
    base = {
        "player_key": market["player_key"],
        "stat": "points",
        "commence_utc": (TIP + timedelta(minutes=10)).isoformat(),
        "home": "NYK",
        "away": "BKN",
        "event_id": "e1",
        "book_n": 2,
        "updated_utc": (AT - timedelta(minutes=3)).isoformat(),
        "snapshot_utc": (AT - timedelta(minutes=2)).isoformat(),
    }
    rows = [
        {**base, "line": 23.5, "p_book": 0.57},
        {**base, "line": 25.5, "p_book": 0.47},
        {**base, "line": 24.5, "p_book": 0.52, "snapshot_utc": AT.isoformat()},
    ]
    assert nba_benchmark(market, pd.DataFrame(rows), AT)["source"] == "translated"
    value = nba_benchmark(market, pd.DataFrame(rows), AT + timedelta(minutes=1))
    assert value["source"] == "exact"
    assert value["p_yes"] == 0.52
    assert value["books"] is None


def test_tight_join_requires_queue_in_primary_scenario():
    row = recorder.snapshot(
        "ncaa-winners", META, TIGHT, benchmark(0.60), AT, AT, FEES, {}
    )
    assert row["reason"] == "qualified"
    assert row["quotes"]["yes"]["price"] == 0.53
    assert row["quotes"]["yes"]["ahead"] == 5
    trade = {
        "ticker": TICKER,
        "is_block_trade": False,
        "taker_outcome_side": "no",
        "created_time": (AT + timedelta(minutes=1)).isoformat(),
        "yes_price_dollars": "0.52",
        "no_price_dollars": "0.48",
        "count_fp": "8",
    }
    assert audit.quote_result(row, "yes", [trade], 1, 8) == (0, 0)
    assert audit.quote_result(row, "yes", [trade], 1, 2)[0] == pytest.approx(0.94)
    assert audit.quote_result(row, "yes", None, 1, 2) is None


def test_report_groups_calibration_and_observed_lead_lag():
    rows = []
    for i, p in enumerate((0.54, 0.58, 0.58)):
        observed = AT + timedelta(minutes=5 * i)
        book = (
            TIGHT
            if i < 2
            else {
                "orderbook_fp": {
                    "yes_dollars": [["0.55", "5"]],
                    "no_dollars": [["0.44", "8"]],
                }
            }
        )
        rows.append(
            recorder.snapshot(
                "ncaa-winners", META, book, benchmark(p), observed, observed, FEES, {}
            )
        )
    result = audit.summarize(
        rows, {TICKER: {"payout_yes": 1, "binary": True, "trades": []}}
    )
    response = result["line_movement_cents"]
    assert response["ncaa-winners / moneyline / sportsbook_5m"]["response"]["mean"] == 2
    assert (
        response["ncaa-winners / moneyline / sportsbook_15m"]["observed_targets"] == 0
    )
    assert result["calibration"]["ncaa-winners / moneyline"]["contracts"] == 1
    assert (
        result["execution_simulated"]["ncaa-winners / moneyline / yes / 8"][
            "scored_contracts"
        ]
        == 1
    )


def test_recorder_keeps_game_after_first_unpriced_observation(tmp_path, monkeypatch):
    times = iter([AT] * 6 + [AT + timedelta(minutes=5)] * 6)
    market = dict(META, yes_sub_title="Gonzaga")
    monkeypatch.setattr(recorder, "ncaa_panel", lambda now, get: [(market, "UCLA")])

    def get(path, params):
        if path.startswith("/series"):
            return {"series": {**FEES, "ticker": "KXNCAAMBGAME"}}
        if path.startswith("/events"):
            return {"event": {"event_ticker": EVENT}}
        return TIGHT

    answers = iter([None, benchmark(0.60)])
    monkeypatch.setattr(recorder, "moneyline_benchmark", lambda *args: next(answers))
    store = Store(tmp_path / "audit.sqlite3")
    with closing(store.db):
        for _ in range(2):
            recorder.collect(
                store, "ncaa-winners", get, odds=lambda: [], clock=lambda: next(times)
            )
        assert [row["reason"] for row in store.values("snapshot")] == [
            "benchmark_missing",
            "qualified",
        ]


def test_finalization_preserves_settlement_if_tape_request_fails(tmp_path):
    row = recorder.snapshot(
        "ncaa-winners", META, TIGHT, benchmark(0.60), AT, AT, FEES, {}
    )
    later = TIP + timedelta(minutes=10)
    store = Store(tmp_path / "audit.sqlite3")
    with closing(store.db):
        store.put("snapshot", TICKER, row, AT)
        store.meta("manifest", {"drain_end": (later + timedelta(days=1)).isoformat()})

        def get(path, params):
            if path == "/markets/" + TICKER:
                return {
                    "market": {
                        "ticker": TICKER,
                        "status": "finalized",
                        "result": "scalar",
                        "settlement_value_dollars": ".45",
                    },
                }
            raise OSError("tape unavailable")

        recorder.follow_up(store, get, lambda: later)
        assert store.values("outcome")[0]["payout_yes"] == 0.45
        assert not store.values("settlement")
        report = recorder.report(store)
        assert not report["calibration"]
        assert (
            report["execution_simulated"]["ncaa-winners / moneyline / yes / 8"][
                "missing_evidence"
            ]
            == 1
        )


def test_margin_buckets_explain_skips_without_lowering_the_hurdle():
    expected = {
        0.535: "zero_to_under_one_cent",
        0.545: "one_to_under_two_cents",
        0.55: "two_cents_or_more",
    }
    for fair, bucket in expected.items():
        row = recorder.snapshot(
            "ncaa-winners", META, TIGHT, benchmark(fair), AT, AT, FEES, {}
        )
        assert audit.margin_bucket(row) == bucket
        assert row["quotes"]["yes"]["qualifies"] == (fair >= 0.55)
    unpriced = recorder.snapshot("ncaa-winners", META, TIGHT, None, AT, AT, FEES, {})
    assert audit.margin_bucket(unpriced) is None


@pytest.mark.parametrize(
    ("unit_user", "expected"),
    [
        ("pmbot", "Pass the full sports-market-maker commit SHA"),
        ("trader", "This console does not match the research droplet"),
    ],
)
def test_installer_identifies_research_host_by_services(
    tmp_path, monkeypatch, unit_user, expected
):
    import os
    import subprocess
    from pathlib import Path

    repo = Path(__file__).resolve().parents[1]
    scripts = {
        "id": '#!/bin/sh\nif [ "$1" = "-u" ]; then echo 0; fi\n',
        "hostname": "#!/bin/sh\necho generic-digitalocean-hostname\n",
        "systemctl": """#!/bin/sh
case "$2" in
    --property=LoadState) echo loaded ;;
    --property=User) echo "$UNIT_USER" ;;
    --property=WorkingDirectory)
        case "$4" in
            pm-recorder.service) echo /opt/pm-recorder/app ;;
            nba-collector.service) echo /opt/pm-recorder/sports ;;
        esac ;;
esac
""",
    }
    for name, contents in scripts.items():
        file = tmp_path / name
        file.write_text(contents)
        file.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("UNIT_USER", unit_user)
    # With no revision the installer must exit before it can create files.
    result = subprocess.run(
        ["bash", str(repo / "research/install_fair_value_audit.sh")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert expected in result.stderr
