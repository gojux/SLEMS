"""Tests for keeping the stored energy for the expensive hours (made-up prices)."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.grid_charge import HOUR
from custom_components.slems.price_hold import cheapest_start as cheapest_in_periods
from custom_components.slems.price_hold import plan_cheapest_start
from custom_components.slems.price_hold import plan_price_hold as hold_in_periods


def plan_price_hold(*args, **kwargs):
    """Hourly periods (the cases below are worked out by the hour)."""
    return hold_in_periods(*args, **{"period": HOUR, **kwargs})


def cheapest_start(*args, **kwargs):
    return cheapest_in_periods(*args, **{"period": HOUR, **kwargs})


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def evening() -> datetime:
    return datetime(2026, 11, 3, 18, 0, tzinfo=dt_util.get_default_time_zone())


def hours(start: datetime, count: int) -> list[datetime]:
    return [start + timedelta(hours=i) for i in range(count)]


def test_energy_goes_to_the_expensive_hours() -> None:
    now = evening()
    night = hours(now, 6)  # 18–24
    deficits = {hour: 1000.0 for hour in night}
    prices = dict(zip(night, [30.0, 32.0, 25.0, 20.0, 18.0, 18.0]))
    plan = plan_price_hold(now, 2500.0, deficits, prices, now + timedelta(hours=6), 2.0)
    assert plan is not None
    # 2.5 kWh: 19:00 (32 ct), 18:00 (30 ct), part of 20:00 (25 ct) – held: 21–24.
    assert plan.hold_slots == frozenset(night[3:])
    assert plan.covered_from_ct == 25.0 and plan.held_up_to_ct == 20.0
    assert plan.holds(now + timedelta(hours=3, minutes=10))
    assert not plan.holds(now + timedelta(minutes=10))


def test_no_hold_when_the_energy_suffices_or_prices_are_flat_or_missing() -> None:
    now = evening()
    night = hours(now, 4)
    deficits = {hour: 1000.0 for hour in night}
    prices = dict(zip(night, [30.0, 29.0, 29.0, 28.5]))
    until = now + timedelta(hours=4)
    assert plan_price_hold(now, 5000.0, deficits, prices, until, 2.0) is None
    # Cheaper by less than the minimum gain: not worth it.
    assert plan_price_hold(now, 1500.0, deficits, prices, until, 2.0) is None
    assert plan_price_hold(now, 1500.0, deficits, {**prices, night[2]: None}, until, 2.0) is None
    assert plan_price_hold(now, 1500.0, deficits, prices, None, 2.0) is None


def test_current_hour_counts_with_its_remaining_part() -> None:
    now = evening() + timedelta(minutes=30)
    night = hours(evening(), 3)
    deficits = {hour: 1000.0 for hour in night}
    prices = dict(zip(night, [10.0, 30.0, 30.0]))
    # 500 Wh left of this hour + 2 × 1000 Wh; 2 kWh usable: the cheap current hour is held.
    plan = plan_price_hold(now, 2000.0, deficits, prices, evening() + timedelta(hours=3), 2.0)
    assert plan is not None and plan.hold_slots == frozenset({night[0]})
    assert plan.holds(now)


def test_partly_covered_hour_is_limited_before_a_more_expensive_one() -> None:
    now = evening()
    night = hours(now, 4)
    deficits = {hour: 1000.0 for hour in night}
    # 18: 30 ct, 19: 20 ct (cheap, held), 20: 25 ct (partly), 21: 40 ct.
    prices = dict(zip(night, [30.0, 20.0, 25.0, 40.0]))
    plan = plan_price_hold(now, 2400.0, deficits, prices, now + timedelta(hours=4), 2.0)
    assert plan is not None
    assert plan.hold_slots == frozenset({night[1]})
    # 21 and 18 take 2 kWh; 20:00 gets the remaining 400 Wh, limited for 21:00 after it.
    assert plan.limit_w(night[2]) == pytest.approx(400.0)
    assert plan.limit_w(night[3]) is None
    prices = dict(zip(night, [30.0, 20.0, 35.0, 40.0]))
    plan = plan_price_hold(now, 2400.0, deficits, prices, now + timedelta(hours=4), 2.0)
    # 21 (40) and 20 (35) first, 18:00 (30) partly with 400 Wh before them.
    assert plan.limit_w(night[0]) == pytest.approx(400.0)
    assert plan.limit_w(night[1]) == 0.0


def test_cheapest_start_of_a_forced_run() -> None:
    now = evening()  # 18:00
    prices = dict(zip(hours(now, 6), [40.0, 35.0, 20.0, 22.0, 30.0, 38.0]))
    two_hours = timedelta(hours=2)
    latest = now + timedelta(hours=4)  # 22:00–24:00 would cost 34 ct on average
    start = cheapest_start(prices, now, latest, two_hours, 2.0)
    assert start == now + timedelta(hours=2)  # 20:00–22:00: 21 ct
    # Not cheaper by the minimum gain: stays at the latest start.
    assert cheapest_start(prices, now, latest, two_hours, 15.0) is None
    # A missing price on the way: that start is not possible.
    gap = {**prices, now + timedelta(hours=3): None}
    # 19:00–21:00 (27.5 ct) is the cheapest run ending before the gap.
    assert cheapest_start(gap, now, latest, two_hours, 2.0) == now + timedelta(hours=1)
    assert cheapest_start(prices, latest, latest, two_hours, 2.0) is None


def test_cheapest_start_keeps_the_chosen_one() -> None:
    now = evening()  # 18:00
    two_hours = timedelta(hours=2)
    latest = now + timedelta(hours=4)
    # 20:00–22:00 costs 21 ct, 21:00–23:00 21.3 ct, the latest start 29.3 ct.
    prices = dict(zip(hours(now, 6), [40.0, 35.0, 20.0, 22.0, 20.6, 38.0]))
    assert cheapest_start(prices, now, latest, two_hours, 2.0) == now + timedelta(hours=2)
    # Chosen before and about as cheap: it stays.
    kept = now + timedelta(hours=3)
    assert cheapest_start(prices, now, latest, two_hours, 2.0, keep=kept) == kept
    # With it what it costs, the cheapest start and the latest one.
    start, *costs = plan_cheapest_start(prices, now, latest, two_hours, 2.0, HOUR, keep=kept)
    assert start == kept and costs == pytest.approx([21.3, 21.0, 29.3])
    # Clearly more expensive (19:00–21:00: 27.5 ct): the cheapest one.
    assert cheapest_start(prices, now, latest, two_hours, 2.0, keep=now + timedelta(hours=1)) == now + timedelta(hours=2)
    # A start that has passed goes on from now, here far more expensive.
    assert cheapest_start(prices, now, latest, two_hours, 2.0, keep=now - timedelta(hours=1)) == now + timedelta(hours=2)
    # The gain just missed (8.3 ct): no start anew, but a chosen one stays.
    assert cheapest_start(prices, now, latest, two_hours, 8.5) is None
    best = now + timedelta(hours=2)
    assert cheapest_start(prices, now, latest, two_hours, 8.5, keep=best) == best
    assert cheapest_start(prices, now, latest, two_hours, 9.5, keep=best) is None


def test_holds_in_cheap_quarter_hours() -> None:
    from custom_components.slems.grid_charge import QUARTER

    now = evening()
    starts = [now + QUARTER * i for i in range(8)]
    # 18:00–20:00 per quarter; the two quarters at 19:00 and 19:15 are expensive.
    prices = dict(zip(starts, [20.0, 20.0, 20.0, 20.0, 40.0, 40.0, 20.0, 20.0]))
    deficits = {start: 150.0 for start in starts}
    plan = hold_in_periods(now, 300.0, deficits, prices, now + timedelta(hours=2), 2.0)
    assert plan is not None
    assert plan.hold_slots == frozenset(starts[:4] + starts[6:])
    assert plan.limit_w(now + timedelta(minutes=20)) == 0.0
    assert plan.limit_w(starts[4]) is None
    # Hourly: nothing in the first hour, half of the deficit (600 W) in the second.
    assert plan.hourly_limits_w == {now: 0.0, starts[4]: pytest.approx(300.0)}


def test_energy_delivered_after_a_moment() -> None:
    now = evening()
    night = hours(now, 6)
    deficits = {hour: 1000.0 for hour in night}
    prices = dict(zip(night, [30.0, 32.0, 25.0, 20.0, 18.0, 18.0]))
    plan = plan_price_hold(now, 2500.0, deficits, prices, now + timedelta(hours=6), 2.0)
    # 18:00 and 19:00 whole, 20:00 half.
    assert plan.delivered_from(now) == pytest.approx(2500)
    assert plan.delivered_from(night[1]) == pytest.approx(1500)
    assert plan.delivered_from(night[3]) == 0
