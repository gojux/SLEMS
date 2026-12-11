"""Tests for the automatic peak shaving import limit."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.peak_shaving import (
    THRESHOLD_HOLD,
    PeakProfile,
    ThresholdHold,
    auto_limit,
    auto_threshold,
    cushion_wh,
    day_surplus_wh,
    deficit_hours,
    displaced_wh,
    economic_limit,
    first_block,
    hours_until_refill,
    largest_block,
    needed_wh,
    within_a_day,
)


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 6, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def profile_with_peak() -> PeakProfile:
    """Two days: 500 W all the time, at 19:00-19:10 a 3000 W peak."""
    means = {}
    for day in (1, 2):
        for hour in range(24):
            for minute in range(0, 60, 5):
                power = 3000.0 if hour == 19 and minute < 10 else 500.0
                means[at(day, hour, minute)] = power
    return PeakProfile.from_means(means)


def test_block_a_threshold_covers() -> None:
    """Day 1 has the higher power at 19:00, day 2 more energy at 19:00 to 21:00:
    the block of the worst day names day 2, its energy and its highest power."""
    means = {}
    for day in (1, 2):
        for hour in range(24):
            for minute in range(0, 60, 5):
                power = 500.0
                if day == 1 and hour == 19 and minute < 10:
                    power = 5000.0
                if day == 2 and hour in (19, 20):
                    power = 2500.0
                means[at(day, hour, minute)] = power
    profile = PeakProfile.from_means(means)
    hours = [(19, 1.0), (20, 1.0), (21, 1.0)]
    block = profile.with_worst_day().block(hours, 1500)
    assert block.hours == (19, 20, 21)
    assert block.day == at(2, 19).date()
    assert block.energy_wh == pytest.approx(2000)
    assert block.highest_w == pytest.approx(2500)
    # The mean of the days: no single day, the highest power of all.
    block = profile.block(hours, 1500)
    assert block.day is None and block.highest_w == pytest.approx(5000)
    assert block.energy_wh == pytest.approx((3500 * 10 / 60 + 2000) / 2)
    assert profile.block([], 1500) is None


def test_energy_above_uses_the_5_minute_peaks() -> None:
    profile = profile_with_peak()
    # 10 minutes 2500 W above 500 W per day: about 417 Wh.
    assert profile.energy_above(19, 500) == pytest.approx(2500 * 10 / 60)
    assert profile.energy_above(19, 3000) == 0
    assert profile.energy_above(3, 0) == pytest.approx(500)


def test_auto_limit_fits_the_usable_energy() -> None:
    profile = profile_with_peak()
    hours = [(h, 1.0) for h in (18, 19, 20)]
    # Enough energy for everything: no import needed.
    assert auto_limit(profile, hours, 10_000, 0.0) == 0
    # Only the peak above the base load fits: limit at the base load.
    assert auto_limit(profile, hours, 2500 * 10 / 60 + 10, 0.0) == pytest.approx(500, abs=60)
    # Less energy: the limit rises into the peak.
    assert 500 < auto_limit(profile, hours, 200, 0.0) < 3000
    # The reserve keeps energy back: a higher limit.
    assert auto_limit(profile, hours, 500, 0.5) > auto_limit(profile, hours, 500, 0.0)


def forecasts(pv_by_hour) -> tuple[dict, dict]:
    pv, consumption = {}, {}
    for day in (1, 2):
        for hour in range(24):
            start = at(day, hour)
            pv[start] = pv_by_hour(hour)
            consumption[start] = 500.0
    return pv, consumption


def test_hours_until_refill() -> None:
    pv, consumption = forecasts(lambda hour: 2000.0 if 8 <= hour < 17 else 0.0)
    hours = hours_until_refill(at(1, 20, 30), pv, consumption, 1000)
    assert hours[0] == (20, 0.5)
    assert hours[-1] == (7, 1.0)  # the 1.5 kWh surplus at 08:00 refills
    assert len(hours) == 12
    # During a surplus the following evening and night count.
    during_surplus = hours_until_refill(at(1, 12, 0), pv, consumption, 1000)
    assert during_surplus[0] == (17, 1.0)
    assert during_surplus[-1] == (7, 1.0)


def test_small_surplus_on_a_rainy_day_does_not_refill() -> None:
    # Only 12:00-14:00 slightly above the consumption: 2 x 100 Wh.
    pv, consumption = forecasts(lambda hour: 600.0 if 12 <= hour < 14 else 100.0)
    hours = hours_until_refill(at(1, 8, 0), pv, consumption, 1000)
    covered = {h for h, _ in hours}
    assert 11 in covered and 15 in covered  # continues after the small surplus
    assert 12 not in covered  # the batteries charge a little then
    assert len(hours) == 36 - 4  # never refilled: the whole horizon without surplus hours


def test_refill_with_own_pv_counts_only_what_the_batteries_can_take() -> None:
    pv, consumption = forecasts(lambda hour: 2000.0 if 8 <= hour < 17 else 0.0)
    # 1.5 kWh surplus per hour refills 3 kWh the next morning; if only 300 W
    # can charge (9 h x 300 Wh), the evening and night after count as well.
    hours = hours_until_refill(at(1, 20, 30), pv, consumption, 3000)
    assert hours[-1] == (7, 1.0)
    limited = hours_until_refill(at(1, 20, 30), pv, consumption, 3000, lambda hour: 300.0)
    assert limited[: len(hours)] == hours and (17, 1.0) in limited[len(hours):]


def test_auto_threshold_keeps_the_energy_for_the_peaks_above_the_limit() -> None:
    profile = profile_with_peak()
    # One evening until the refill: 2500 W for 10 minutes above 500 W.
    hours = [(19, 1.0)]
    threshold, full = auto_threshold(profile, lambda *_: hours, 500, 10, 100, 10000, 1.0, 0.0, 20)
    assert threshold == pytest.approx(10 + 2500 * 10 / 60 / 10000 * 100)
    assert not full
    # With a reserve and losses the threshold rises; at the highest SoC it says so.
    higher, _ = auto_threshold(profile, lambda *_: hours, 500, 10, 100, 10000, 0.9, 0.2, 20)
    assert higher > threshold
    capped, full = auto_threshold(profile, lambda *_: hours * 100, 500, 10, 50, 10000, 1.0, 0.0, 20)
    assert capped == 50 and full


def economic(spread: float, max_discharge_w: float = 5000, floor_w: float = 0) -> object:
    """3 € per kW of the limit, 10 days left, one evening hour until the refill."""
    return economic_limit(
        profile_with_peak(), lambda *_: [(19, 1.0)], lambda limit: 3.0 * limit / 1000, floor_w,
        10, spread, max_discharge_w, 10, 100, 10000, 1.0, 0.2, 20,
    )


def test_economic_limit_weighs_power_price_against_energy_held_back() -> None:
    # Cheap energy held back: the lowest limit (the batteries cover the whole hour).
    cheap = economic(0.2)
    assert cheap.limit_w == 0
    assert cheap.threshold_pct > 10
    # Energy held back very expensive: the highest peak, nothing held back.
    dear = economic(50.0)
    assert dear.limit_w == pytest.approx(3000)
    assert dear.threshold_pct == 10
    # Not below what the month already costs.
    assert economic(0.2, floor_w=1200).limit_w == pytest.approx(1200)


def test_economic_limit_only_what_the_batteries_can_hold() -> None:
    # 1000 W discharge power: a 3000 W peak needs a limit of at least 2000 W.
    assert economic(0.2, max_discharge_w=1000).limit_w == pytest.approx(2000)


def test_quantile_plans_for_a_bad_day() -> None:
    """Nine days 500 W, one day a 3000 W peak for 10 minutes at 19:00."""
    means = {}
    for day in range(1, 11):
        for minute in range(0, 60, 5):
            means[at(day, 19, minute)] = 3000.0 if day == 10 and minute < 10 else 500.0
    profile = PeakProfile.from_means(means)
    # Mean: a tenth of the peak day; the 90 % quantile: the second worst day (no peak).
    assert profile.energy_above(19, 500) == pytest.approx(2500 * 10 / 60 / 10)
    assert profile.with_quantile().energy_above(19, 500) == 0
    # Two peak days: the second worst has one.
    means[at(9, 19, 0)] = means[at(9, 19, 5)] = 3000.0
    bad = PeakProfile.from_means(means).with_quantile()
    assert bad.energy_above(19, 500) == pytest.approx(2500 * 10 / 60)
    assert bad.energy_above(19, 3000) == 0


def test_first_block_ends_after_two_quiet_hours() -> None:
    profile = profile_with_peak()
    hours = [(hour % 24, 1.0) for hour in range(18, 18 + 30)]
    block = first_block(profile, hours, 500)
    # 18:00 before the peak, the peak at 19:00, 20:00 quiet; the second quiet hour (21:00) ends it.
    assert [hour for hour, _ in block] == [18, 19, 20]
    assert first_block(profile, hours, 3000) == hours


def test_largest_block_of_the_next_day() -> None:
    means = {}
    for day in range(1, 11):
        for hour in range(24):
            for minute in range(0, 60, 5):
                # A small peak in the evening, a large one at noon.
                power = 1500.0 if hour == 19 and minute < 10 else 3000.0 if hour == 12 and minute < 30 else 500.0
                means[at(day, hour, minute)] = power
    profile = PeakProfile.from_means(means)
    # From 18:00: the evening block comes first, the one at noon needs more.
    hours = [(hour % 24, 1.0) for hour in range(18, 18 + 36)]
    assert [hour for hour, _ in first_block(profile, hours, 500)] == [18, 19, 20]
    block = largest_block(profile, hours, 500)
    assert 12 in [hour for hour, _ in block] and 19 not in [hour for hour, _ in block]
    # Right after noon the same block of tomorrow: nothing changes with the time of day.
    after = largest_block(profile, [(hour % 24, 1.0) for hour in range(14, 14 + 36)], 500)
    assert profile.energy_in(after, 500) == pytest.approx(profile.energy_in(block, 500))
    # Without any peak above the limit: all of the day.
    assert largest_block(profile, hours, 5000) == hours[:24]


def test_within_a_day_ends_at_the_first_repeated_hour() -> None:
    hours = [(19, 1.0), *((hour % 24, 1.0) for hour in range(20, 20 + 30))]
    assert within_a_day(hours) == hours[:24]
    # Hours with a PV surplus are left out of the list.
    assert within_a_day([(22, 1.0), (23, 1.0), (22, 1.0)]) == [(22, 1.0), (23, 1.0)]


def test_the_energy_above_a_limit_of_each_day() -> None:
    means = {
        at(day, hour, minute): 7000.0 if day == 2 and hour in (8, 19) and minute < 30 else 800.0
        for day in (1, 2)
        for hour in range(24)
        for minute in range(0, 60, 5)
    }
    energies = PeakProfile.from_means(means).day_energies(6000)
    # Day 2: two half hours 1 kW above the limit.
    assert energies == {at(1, 0).date(): 0.0, at(2, 0).date(): pytest.approx(1000.0)}


def test_the_running_hour_counts_with_its_part_of_tomorrow() -> None:
    # 18:36: 0.4 of the hour are left, 0.6 of it lie in the day from now on.
    rest = [(hour % 24, 1.0) for hour in range(19, 19 + 23)]
    assert within_a_day([(18, 0.4), *rest, (18, 0.6)]) == [(18, 1.0), *rest]
    # Tomorrow the PV covers half of that hour.
    assert within_a_day([(18, 0.4), *rest, (18, 0.3)]) == [(18, pytest.approx(0.7)), *rest]
    # Never more than the whole hour.
    assert within_a_day([(18, 0.4), *rest, (18, 1.0)])[0] == (18, 1.0)
    # Another hour that comes again only ends the day.
    assert within_a_day([(18, 0.4), (19, 1.0), (19, 1.0)]) == [(18, 0.4), (19, 1.0)]


def test_hours_until_refill_within_a_day() -> None:
    pv, consumption = forecasts(lambda hour: 0.0)
    hours = hours_until_refill(at(1, 12, 36), pv, consumption, 1000, None, timedelta(days=1))
    assert hours[0] == (12, pytest.approx(0.4))
    assert hours[-1] == (12, pytest.approx(0.6))
    assert len(hours) == 25
    # At the full hour the day ends with the hour before.
    hours = hours_until_refill(at(1, 12, 0), pv, consumption, 1000, None, timedelta(days=1))
    assert hours[0] == (12, 1.0) and hours[-1] == (11, 1.0) and len(hours) == 24


def test_the_need_of_the_peak_hour_stays_while_it_passes() -> None:
    # A peak of 500 Wh above the limit in the hour from 12:00, every day.
    means = {
        at(day, hour, minute): 7000.0 if hour == 12 and minute < 30 else 800.0
        for day in (1, 2)
        for hour in range(24)
        for minute in range(0, 60, 5)
    }
    profile = PeakProfile.from_means(means).with_worst_day()
    pv, consumption = forecasts(lambda hour: 0.0)
    needs = []
    for minute in (0, 15, 36, 59):
        hours = hours_until_refill(at(3, 12, minute), pv, consumption, 1000, None, timedelta(days=1))
        needs.append(profile.energy_in(largest_block(profile, hours, 6000), 6000))
    assert needs == [pytest.approx(500.0)] * 4


def test_threshold_hold_falls_only_after_a_while() -> None:
    hold = ThresholdHold()
    start = at(1, 0)
    assert hold.apply(start, 38.0) == 38.0
    # Lower values of new forecasts do not lower it, a higher one raises it at once.
    assert hold.apply(start + timedelta(hours=3), 28.0) == 38.0
    assert hold.apply(start + timedelta(hours=4), 39.0) == 39.0
    assert hold.apply(start + timedelta(hours=5), 31.0) == 39.0
    # After the time without a higher value: the highest of that time.
    assert hold.apply(start + timedelta(hours=4) + THRESHOLD_HOLD, 27.0) == 31.0
    assert hold.apply(start + timedelta(hours=5) + THRESHOLD_HOLD, 27.0) == 27.0
    # Other settings start over.
    assert hold.apply(start + timedelta(hours=12), 20.0, key="manual") == 20.0
    hold.apply(start + timedelta(hours=12), 30.0, key="manual")
    hold.reset()
    assert hold.apply(start + timedelta(hours=12), 22.0, key="manual") == 22.0


def test_day_surplus_counts_the_next_24_hours() -> None:
    pv, consumption = forecasts(lambda hour: 2000.0 if 8 <= hour < 17 else 0.0)
    # From 12:00: today 12:00-17:00 and tomorrow 8:00-12:00, 1.5 kWh each hour.
    assert day_surplus_wh(at(1, 12), pv, consumption) == pytest.approx(9 * 1500)
    # From 12:30 until 12:30 tomorrow, two half hours; the charge power caps each hour.
    assert day_surplus_wh(at(1, 12, 30), pv, consumption, lambda hour: 1000.0) == pytest.approx(9 * 1000)
    no_pv, consumption = forecasts(lambda hour: 0.0)
    assert day_surplus_wh(at(1, 12), no_pv, consumption) == 0


def test_energy_held_back_only_costs_where_the_surplus_no_longer_fits() -> None:
    # 9 kWh room above the minimum, 4 kWh held back.
    assert displaced_wh(4000, None, 9000, 1.0) == 4000
    # Winter: 1 kWh surplus still fits above what is held back.
    assert displaced_wh(4000, 1000, 9000, 1.0) == 0
    # 7 kWh fit 5 kWh, 2 kWh are fed in instead.
    assert displaced_wh(4000, 7000, 9000, 1.0) == pytest.approx(2000)
    # Summer: the batteries would be full anyway, all of it is lost.
    assert displaced_wh(4000, 20000, 9000, 1.0) == pytest.approx(4000)
    # Charge losses: 10 kWh AC store 9 kWh.
    assert displaced_wh(4000, 10000, 9000, 0.9) == pytest.approx(4000)


def test_economic_limit_without_pv_surplus_holds_energy_back() -> None:
    # Energy held back very expensive, but no surplus it would take room from: the lowest limit.
    without = economic_limit(
        profile_with_peak(), lambda *_: [(19, 1.0)], lambda limit: 3.0 * limit / 1000, 0,
        10, 50.0, 5000, 10, 100, 10000, 1.0, 0.2, 20, surplus_wh=0.0,
    )
    assert without.limit_w == 0
    assert economic(50.0).limit_w == pytest.approx(3000)


def test_cushion_for_an_unexpected_peak() -> None:
    # 7.5 kW for two thirds of a quarter hour.
    assert cushion_wh(7500, 900) == pytest.approx(1250)
    # On top of the threshold: 1875 Wh in 10 kWh are 18.75 % more.
    hours = [(19, 1.0)]
    plain, _ = auto_threshold(profile_with_peak(), lambda *_: hours, 500, 10, 100, 10000, 1.0, 0.0, 20)
    kept, _ = auto_threshold(profile_with_peak(), lambda *_: hours, 500, 10, 100, 10000, 1.0, 0.0, 20, 1875)
    assert kept == pytest.approx(plain + 18.75)


def test_economic_limit_keeps_the_cushion_with_every_limit() -> None:
    def limit(cushion: float, surplus: float | None) -> object:
        return economic_limit(
            profile_with_peak(), lambda *_: [(19, 1.0)], lambda limit: 3.0 * limit / 1000, 0,
            10, 50.0, 5000, 10, 100, 10000, 1.0, 0.2, 20, surplus_wh=surplus, cushion_wh=cushion,
        )

    # Energy held back very expensive: the highest peak, but with the cushion above the minimum.
    dear = limit(1000, None)
    assert dear.limit_w == pytest.approx(3000)
    assert dear.threshold_pct == pytest.approx(20)
    # The cushion costs every limit the same: the choice does not change.
    assert limit(1000, 0.0).limit_w == limit(0, 0.0).limit_w == 0
    assert limit(1000, 0.0).threshold_pct == pytest.approx(limit(0, 0.0).threshold_pct + 10)


def test_threshold_covers_the_worst_day() -> None:
    """Nine days 500 W, one day a 3000 W peak for 10 minutes at 19:00."""
    means = {}
    for day in range(1, 11):
        for minute in range(0, 60, 5):
            means[at(day, 19, minute)] = 3000.0 if day == 10 and minute < 10 else 500.0
    profile = PeakProfile.from_means(means)
    bad, worst = profile.with_quantile(), profile.with_quantile(1.0)
    hours = [(19, 1.0)]
    # The bad day (second worst) has no peak, the worst day 2500 W for 10 minutes.
    assert worst.energy_above(19, 500) == pytest.approx(2500 * 10 / 60)
    result = economic_limit(
        bad, lambda *_: hours, lambda limit: 3.0 * limit / 1000, 0,
        10, 0.0, 5000, 10, 100, 10000, 1.0, 0.0, 20, worst=worst,
    )
    # No energy held back costs anything (spread 0): the lowest limit, the threshold for the worst day.
    assert result.limit_w == 0
    assert result.threshold_pct == pytest.approx(
        auto_threshold(worst, lambda *_: hours, 0, 10, 100, 10000, 1.0, 0.0, 20)[0]
    )
    assert result.threshold_pct > auto_threshold(bad, lambda *_: hours, 0, 10, 100, 10000, 1.0, 0.0, 20)[0]


def test_economic_limit_counts_the_charge_losses() -> None:
    # Charging back each day costs more than the power price saves: a higher limit.
    free = economic(0.2)
    costly = economic_limit(
        profile_with_peak(), lambda *_: [(19, 1.0)], lambda limit: 3.0 * limit / 1000, 0,
        10, 0.2, 5000, 10, 100, 10000, 1.0, 0.2, 20, cycle_cost=10.0,
    )
    assert costly.limit_w > free.limit_w


def test_charge_losses_count_one_day() -> None:
    profile = profile_with_peak()
    # 36 hours until the refill: the evening peak twice.
    hours = [(hour % 24, 1.0) for hour in range(18, 18 + 36)]
    result = economic_limit(
        profile, lambda *_: hours, lambda limit: 0.0, 0,
        10, 0.0, 5000, 10, 100, 100000, 1.0, 0.0, 20, cycle_cost=1.0,
    )
    cost = dict((limit, cost) for limit, _, cost in result.candidates)
    # At 500 W only the evening peak counts: 2500 W for 10 minutes, once a day for 10 days.
    assert cost[500] == pytest.approx(10 * 2500 * 10 / 60 / 1000)


def test_worst_day_is_one_real_day() -> None:
    """Day 1 a 3000 W peak for 10 minutes at 18:00, day 2 the same at 19:00, else 500 W."""
    means = {}
    for day in range(1, 11):
        for hour in (18, 19):
            for minute in range(0, 60, 5):
                peak = (day, hour) in ((1, 18), (2, 19)) and minute < 10
                means[at(day, hour, minute)] = 3000.0 if peak else 500.0
    profile = PeakProfile.from_means(means)
    hours = [(18, 1.0), (19, 1.0)]
    one_peak = 2500 * 10 / 60
    # Each hour's worst value added up mixes the days: two peaks.
    assert needed_wh(profile.with_quantile(1.0), hours, 500) == pytest.approx(2 * one_peak)
    # The worst single day had one.
    worst = profile.with_worst_day()
    assert needed_wh(worst, hours, 500) == pytest.approx(one_peak)
    # Per hour a peak is expected in both (the block of peaks, the deadline).
    assert worst.energy_above(18, 500) == worst.energy_above(19, 500) == pytest.approx(one_peak)


def test_block_of_peaks_follows_the_limit() -> None:
    profile = profile_with_peak()
    hours = [(hour % 24, 1.0) for hour in range(18, 18 + 30)]
    seen = []

    def hours_for(_level: float, limit_w: float) -> list[tuple[int, float]]:
        seen.append(limit_w)
        return first_block(profile, hours, limit_w)

    auto_threshold(profile, hours_for, 1200, 10, 100, 10000, 1.0, 0.0, 20)
    assert set(seen) == {1200}


def test_without_grid_charging_only_what_the_batteries_have() -> None:
    def limit(available_pct: float | None) -> object:
        return economic_limit(
            profile_with_peak(), lambda *_: [(19, 1.0)], lambda limit: 3.0 * limit / 1000, 0,
            10, 0.0, 5000, 10, 100, 10000, 1.0, 0.0, 20, surplus_wh=0.0, available_pct=available_pct,
        )

    # Topped up from the grid: the lowest limit, the whole hour (917 Wh) from the batteries.
    assert limit(None).limit_w == 0
    assert limit(None).threshold_pct == pytest.approx(10 + (500 * 50 + 3000 * 10) / 60 / 100)
    # Enough in the batteries: the same.
    assert limit(20).limit_w == 0
    # 12.2 %: 220 Wh above the minimum (and the tolerance of 0.5 %): 1600 W above the limit for 10 minutes.
    assert limit(12.2).limit_w == pytest.approx(1400)
    # Empty and no surplus: only what the tolerance covers below the highest expected peak.
    assert limit(10).limit_w == pytest.approx(2700)


def test_deficit_hours_leave_out_the_pv_surplus() -> None:
    pv, consumption = forecasts(lambda hour: 2000.0 if 8 <= hour < 17 else 0.0)
    hours = deficit_hours(at(1, 12, 30), pv, consumption)
    # From 12:30 for 24 hours: 17:00 to 8:00, nothing of the surplus hours.
    assert [hour for hour, _ in hours] == [*range(17, 24), *range(8)]
    assert all(share == 1.0 for _, share in hours)
    no_pv, consumption = forecasts(lambda hour: 0.0)
    hours = deficit_hours(at(1, 12, 30), no_pv, consumption)
    assert len(hours) == 25 and hours[0] == (12, 0.5) and hours[-1] == (12, 0.5)


def test_charge_losses_only_in_hours_without_pv_surplus() -> None:
    def cost(daily_hours: list[tuple[int, float]] | None) -> float:
        result = economic_limit(
            profile_with_peak(), lambda *_: [(19, 1.0)], lambda limit: 0.0, 0,
            10, 0.0, 5000, 10, 100, 100000, 1.0, 0.0, 20, cycle_cost=1.0, daily_hours=daily_hours,
        )
        return dict((limit, cost) for limit, _, cost in result.candidates)[500]

    assert cost(None) == pytest.approx(10 * 2500 * 10 / 60 / 1000)
    # The peak at 19:00 falls into a PV surplus: nothing to charge back.
    assert cost([(hour, 1.0) for hour in range(20, 24)]) == 0


def test_economic_limit_keeps_the_limit_in_effect() -> None:
    def limit(keep_w: float | None, price: float = 3.0) -> float:
        return economic_limit(
            profile_with_peak(), lambda *_: [(19, 1.0)], lambda limit: 100.0 + price * limit / 1000, 0,
            10, 50.0, 5000, 10, 100, 10000, 1.0, 0.2, 20, keep_w=keep_w,
        ).limit_w

    # Energy held back is expensive: the highest peak (3000 W) is the cheapest.
    assert limit(None) == pytest.approx(3000)
    # 2900 W in effect costs within 2 % of it: kept.
    assert limit(2900) == pytest.approx(2900)
    # A limit that costs clearly more is not, nor one that is no candidate any more.
    assert limit(1000) == pytest.approx(3000)
    assert limit(2940) == pytest.approx(2900)
    assert limit(5000) == pytest.approx(3000)


def test_economic_limit_prefers_no_new_peak_at_about_the_same_cost() -> None:
    """The evening of 2026-12-05: 4.5 kW was the cheapest limit at a month's
    peak of 4.30 kW, with the costs from 4.1 to 4.5 kW within 1 %."""
    def limit(floor_w: float, price: float, keep_w: float | None = None) -> float:
        return economic_limit(
            profile_with_peak(), lambda *_: [(19, 1.0)], lambda limit: 100.0 + price * limit / 1000, floor_w,
            10, 50.0, 5000, 10, 100, 10000, 1.0, 0.2, 20, keep_w=keep_w,
        ).limit_w

    # The highest peak (3000 W) is the cheapest, the floor of 2900 W costs 1.6 % more: the floor.
    assert limit(2900, 3.0) == pytest.approx(2900)
    # Also against a higher limit in effect.
    assert limit(2900, 3.0, keep_w=3000) == pytest.approx(2900)
    # A floor that costs clearly more (2800 W: 3.3 %) does not win.
    assert limit(2800, 3.0) == pytest.approx(3000)


def test_an_hour_the_pv_nearly_covers_counts_with_the_rest_only() -> None:
    """The morning of 2026-12-02: 2055 Wh of PV against 1909 Wh of consumption
    forecast for 9 to 10 h. A new forecast a little above the PV made the
    whole hour count (the threshold rose from 25 to 30 %, the batteries
    charged from the grid half an hour before the PV surplus began)."""
    from custom_components.slems.peak_shaving import uncovered_share

    def morning(consumption_at_9: float) -> tuple[dict, dict]:
        pv_by_hour = {8: 644.0, 9: 2055.0, 10: 3222.0, 11: 3642.0, 12: 3667.0, 13: 2907.0}
        pv, consumption = forecasts(lambda hour: pv_by_hour.get(hour, 0.0))
        consumption = {start: 1900.0 for start in consumption}
        consumption[at(1, 9)] = consumption_at_9
        return pv, consumption

    # A little below the PV: the period starts when the surplus ends (as before).
    assert hours_until_refill(at(1, 9, 0), *morning(1909.0), 2000)[0] == (14, 1.0)
    # A little above: the hour counts with the 3 % the PV leaves, not whole.
    hours = hours_until_refill(at(1, 9, 0), *morning(2109.0), 2000)
    assert hours == [(9, pytest.approx(1 - 2055 / 2109))]
    # An hour before: the rest of an hour the PV covers by a third, then that hour.
    hours = hours_until_refill(at(1, 8, 30), *morning(2109.0), 2000)
    assert hours == [(8, pytest.approx(0.5 * (1 - 644 / 1900))), (9, pytest.approx(1 - 2055 / 2109))]
    # The hours of a day in which peaks take energy: the same shares.
    assert (9, pytest.approx(1 - 2055 / 2109)) in deficit_hours(at(1, 8, 0), *morning(2109.0))
    # Without PV or without a consumption forecast an hour counts whole.
    assert uncovered_share(0.0, 1900.0) == 1.0
    assert uncovered_share(0.0, 0.0) == 1.0
    assert uncovered_share(950.0, 1900.0) == pytest.approx(0.5)
