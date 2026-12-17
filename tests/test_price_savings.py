"""Tests for the measured saving of the price aware control."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.price_savings import PriceSavings


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def test_only_runs_with_an_action_are_kept() -> None:
    savings = PriceSavings()
    savings.observe(at(3, 18, 5), True, 3000.0, False)
    assert not savings.observe(at(4, 8, 0), False, 1000.0, False)  # no action: dropped
    assert not savings.pending
    savings.observe(at(4, 18, 5), True, 3000.0, False)
    savings.observe(at(4, 22, 0), True, 2500.0, True)
    assert savings.observe(at(5, 8, 10), False, 900.0, False)
    run = savings.pending[0]
    assert run.start == at(4, 18) and run.end == at(5, 8) and run.start_wh == 3000.0
    assert run.end_wh == 900.0
    assert savings.due(at(5, 8, 30), timedelta(hours=1)) == []
    assert savings.due(at(5, 9, 30), timedelta(hours=1)) == [run]


def test_a_run_keeps_what_was_charged_for_peaks_while_it_ran() -> None:
    savings = PriceSavings()
    savings.observe(at(3, 17), False, 3000.0, False, None, 400.0)
    savings.observe(at(3, 18), True, 3000.0, True, "price_hold", 500.0)  # charged before the run
    savings.observe(at(3, 23, 59), True, 3000.0, True, "price_hold", 800.0)
    savings.observe(at(4, 0), True, 3000.0, True, "price_hold", 10.0)  # a new day counts from zero
    savings = PriceSavings.from_dict(savings.as_dict())
    savings.observe(at(4, 1), True, 3000.0, True, "price_hold", 50.0)  # first one after a restart
    savings.observe(at(4, 2), True, 3000.0, True, "price_hold", 70.0)
    assert savings.observe(at(4, 8), False, 3000.0, False, None, 70.0)
    savings.observe(at(4, 9), False, 3000.0, False, None, 200.0)
    assert savings.pending[0].peak_charged_wh == {"2026-11-03": 300.0, "2026-11-04": 30.0}


def test_monthly_total_and_round_trip() -> None:
    savings = PriceSavings()
    savings.observe(at(29, 18), True, 3000.0, True)
    savings.observe(at(30, 8), False, None, False)
    # The battery was not read at the end: the last known energy.
    assert savings.pending[0].end_wh is None
    assert PriceSavings.from_dict(savings.as_dict()).pending == savings.pending
    savings.add(savings.pending[0], 0.42)
    assert savings.total_now(at(30, 12)) == pytest.approx(0.42) and savings.runs == 1
    assert savings.total_now(datetime(2026, 12, 1, 12, tzinfo=dt_util.get_default_time_zone())) == 0.0
    restored = PriceSavings.from_dict(savings.as_dict())
    assert restored.total_eur == pytest.approx(0.42) and restored.last["saving_eur"] == 0.42
    # A long run (winter without PV) is cut after 24 hours.
    savings.observe(at(1, 0), True, 3000.0, True)
    assert savings.observe(at(2, 0), True, 2000.0, True)
    assert savings.run is not None and savings.run.start == at(2, 0)
