"""Tests for charging the batteries from the grid (made-up prices)."""

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.grid_charge import HOUR, QUARTER, ChargeBattery, half_hour_means
from custom_components.slems.grid_charge import plan_grid_charge as plan_periods


def plan_grid_charge(*args, **kwargs):
    """Hourly periods unless given (the cases below are worked out by the hour)."""
    return plan_periods(*args, **{"period": HOUR, **kwargs})


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def night() -> datetime:
    return datetime(2026, 11, 3, 0, 0, tzinfo=dt_util.get_default_time_zone())


def battery(stored: float = 500.0, wear: float = 1.0) -> ChargeBattery:
    return ChargeBattery(
        capacity_wh=5000, stored_wh=stored, floor_wh=500, grid_max_wh=4500,
        max_charge_w=2000, max_discharge_w=2000, efficiency=0.95, wear_ct=wear,
    )


def hours(count: int) -> list[datetime]:
    return [night() + timedelta(hours=i) for i in range(count)]


def test_charges_in_cheap_hours_for_expensive_ones() -> None:
    h = hours(8)
    # Cheap night (10 ct), expensive morning (40 ct); 500 Wh deficit per hour.
    prices = dict(zip(h, [10.0] * 5 + [40.0] * 3))
    deficits = {hour: 500.0 for hour in h}
    plan = plan_grid_charge(night(), battery(), deficits, prices, night() + timedelta(hours=8), 2.0)
    assert plan is not None
    charged = sum(plan.charge_w.values())
    # About the morning deficit (1.5 kWh) plus the losses, charged in the night.
    assert 1500 / 0.95**2 - 200 < charged < 1500 / 0.95**2 + 200
    assert all(hour < h[5] for hour in plan.charge_w)
    # Charged as late as possible: in the last cheap hour(s).
    assert h[4] in plan.charge_w and h[0] not in plan.charge_w
    assert plan.saving_ct > 0


def test_no_charge_when_the_difference_does_not_pay() -> None:
    h = hours(8)
    # 10 ct → 13 ct: after losses (≈11.1 ct), wear 1 ct and minimum gain 2 ct not worth it.
    prices = dict(zip(h, [10.0] * 5 + [13.0] * 3))
    deficits = {hour: 500.0 for hour in h}
    assert plan_grid_charge(night(), battery(), deficits, prices, night() + timedelta(hours=8), 2.0) is None


def test_grid_charging_stops_at_its_maximum_and_respects_the_import_limit() -> None:
    h = hours(6)
    prices = dict(zip(h, [5.0, 5.0, 5.0, 50.0, 50.0, 50.0]))
    deficits = {hour: 2000.0 for hour in h}
    plan = plan_grid_charge(
        night(), battery(stored=4000), deficits, prices, night() + timedelta(hours=6), 2.0,
        import_limit_w=2500,
    )
    assert plan is not None
    # From 4.0 kWh up to at most 4.5 kWh stored; at most 500 W next to the 2 kW deficit.
    assert sum(plan.charge_w.values()) * 0.95 <= 500 + 100
    assert all(power <= 500 + 1 for power in plan.charge_w.values())


def test_import_the_batteries_do_not_cover_counts_against_the_limit() -> None:
    h = hours(6)
    prices = dict(zip(h, [5.0, 5.0, 5.0, 50.0, 50.0, 50.0]))
    deficits = {hour: 1000.0 for hour in h}
    # A forced run of 1 kW from the grid in the cheap hours: 500 W left below 2.5 kW.
    plan = plan_grid_charge(
        night(), battery(), deficits, prices, night() + timedelta(hours=6), 2.0,
        import_limit_w=2500, grid_loads={hour: 1000.0 for hour in h[:3]},
    )
    assert plan is not None
    assert all(power <= 500 + 1 for power in plan.charge_w.values())
    assert plan.charge_w


def test_keeping_the_energy_does_not_raise_the_months_peak() -> None:
    h = hours(6)
    # Three cheap hours with 3 kWh deficit each, then three expensive ones with 1 kWh.
    prices = dict(zip(h, [10.0, 10.0, 10.0, 40.0, 40.0, 40.0]))
    deficits = dict(zip(h, [3000.0, 3000.0, 3000.0, 1000.0, 1000.0, 1000.0]))
    # 2.85 kWh usable, less than the expensive hours need; no charging from the grid.
    full = replace(battery(stored=3500), max_discharge_w=3000, grid_charge_w=0.0)
    until = night() + timedelta(hours=6)
    # Without a power price the batteries keep their energy in the cheap hours.
    free = plan_grid_charge(night(), full, deficits, prices, until, 2.0)
    assert free is not None and free.limits_w[h[0]] == pytest.approx(0, abs=1)
    # This month's peak at 2.5 kW: they cover at least 500 W there.
    capped = plan_grid_charge(night(), full, deficits, prices, until, 2.0, hold_limit_w=2500)
    assert capped is not None
    assert all(capped.limits_w.get(hour, 3000) >= 500 - 1 for hour in h[:3])


def test_energy_below_the_floor_is_not_planned_for_the_house() -> None:
    h = hours(8)
    prices = dict(zip(h, [10.0] * 5 + [40.0] * 3))
    deficits = {hour: 500.0 for hour in h}
    until = night() + timedelta(hours=8)
    # 2 kWh stored, the minimum at 500 Wh: the expensive morning (1.5 kWh) is covered, no charge needed.
    assert not (plan_grid_charge(night(), battery(stored=2100), deficits, prices, until, 2.0) or no_plan()).charge_w
    # The peak shaving threshold at 2 kWh: that energy is not for the house, the morning is charged for.
    held = replace(battery(stored=2100), floor_wh=2000)
    plan = plan_grid_charge(night(), held, deficits, prices, until, 2.0)
    assert plan is not None and sum(plan.charge_w.values()) > 1000


def no_plan() -> object:
    from types import SimpleNamespace

    return SimpleNamespace(charge_w={})


def test_import_limit_above_the_months_peak_only_where_it_pays() -> None:
    from custom_components.slems.grid_charge import GridChargePlan, choose_import_limit

    # Saving of a day's plan (ct) by import limit: hardly any below 3 kW, most of it from 4 kW on.
    asked: list[float] = []

    def plan_for(limit_w: float) -> GridChargePlan | None:
        asked.append(limit_w)
        saving = 2.0 if limit_w < 3000 else 30.0 if limit_w < 4000 else 100.0
        return GridChargePlan({}, {}, night() + timedelta(days=1), saving)

    def extra_cost(limit_w: float) -> float:
        return (limit_w - 2200) / 1000 * 2.4

    def choose(days_left: float, highest_w: float = float("inf")) -> GridChargePlan | None:
        asked.clear()
        # The month's peak at 2.2 kW, the batteries add up to 4.5 kW.
        return choose_import_limit(plan_for, night(), 2200.0, highest_w, extra_cost, days_left, 4500.0)

    # 20 days left, half of them count: 4.45 kW gains 10 × 0.98 € − 5.40 € = 4.40 €, more than the others.
    plan = choose(20)
    assert plan.raised_limit_w == pytest.approx(4450)
    assert plan.raised_gain == pytest.approx(10 * (1.00 - 0.02) - 2.25 * 2.4)
    # The steps are shares of what the batteries add: closer together at the low end.
    assert asked == pytest.approx([2200, 2875, 3550, 4450, 5575, 6700])
    # Three days before the end of the month it no longer pays: the plan below the month's peak.
    plan = choose(3)
    assert plan.raised_limit_w is None and plan.saving_ct == 2.0
    # Not above the limit of peak shaving or of the connection.
    plan = choose(20, highest_w=3550.0)
    assert plan.raised_limit_w is None
    assert asked == pytest.approx([2200, 2875, 3550])


def test_share_of_the_days_is_learned_from_the_prices() -> None:
    from custom_components.slems.grid_charge import RAISE_DAY_SHARE, day_value, raise_day_share

    flat = [30.0] * 24
    spread = [20.0] * 4 + [30.0] * 16 + [45.0] * 4
    # 45 ct against 20 ct after the losses of both ways (90 % each), less 3 ct of wear and minimum gain.
    assert day_value(spread, 0.9, 3.0) == pytest.approx(45 - 20 / 0.81 - 3)
    # A flat day gains nothing.
    assert day_value(flat, 0.9, 3.0) == 0
    # Half of the last days were like today: its saving counts for half of the days left.
    assert raise_day_share([spread] * 10 + [flat] * 10, spread, 0.9, 3.0) == pytest.approx(0.5)
    # A day like every other: for all of them; never more than that on a weak day.
    assert raise_day_share([spread] * 20, spread, 0.9, 3.0) == pytest.approx(1.0)
    weak = [25.0] * 4 + [30.0] * 16 + [40.0] * 4
    assert raise_day_share([spread] * 20, weak, 0.9, 3.0) == 1.0
    # An unusually good day counts for little.
    wide = [10.0] * 4 + [30.0] * 16 + [80.0] * 4
    assert raise_day_share([spread] * 20, wide, 0.9, 3.0) < 0.35
    # Too few days of prices, or nothing to gain today: the default.
    assert raise_day_share([spread] * 5, spread, 0.9, 3.0) == RAISE_DAY_SHARE
    assert raise_day_share([spread] * 20, flat, 0.9, 3.0) == RAISE_DAY_SHARE


def test_decision_of_a_quarter_hour_is_kept() -> None:
    from custom_components.slems.grid_charge import QuarterDecision

    decision = QuarterDecision()
    start = night()
    # The first decision of the quarter hour: charge 2 kW.
    assert decision.keep(start, "a", (None, 2000.0)) == (None, 2000.0)
    # The plan made again for the rest of it wants more power, then to keep the energy: no change.
    assert decision.keep(start + timedelta(minutes=5), "a", (None, 2400.0)) == (None, 2000.0)
    assert decision.keep(start + timedelta(minutes=13), "a", (0.0, 0.0)) == (None, 2000.0)
    # The next quarter hour decides anew.
    assert decision.keep(start + timedelta(minutes=15), "a", (0.0, 0.0)) == (0.0, 0.0)
    # New prices or settings: at once.
    assert decision.keep(start + timedelta(minutes=16), "b", (None, 0.0)) == (None, 0.0)


def test_shown_charge_keeps_the_running_quarter_hour() -> None:
    from custom_components.slems.grid_charge import GridChargePlan, shown_charge_w

    start = night()
    later = start + timedelta(hours=3)
    # The plan made for the last minutes has dropped the running quarter hour.
    plan = GridChargePlan({later: 2000.0}, {}, start + timedelta(days=1), 10.0)
    assert list(shown_charge_w(plan, (start, 1400.0)).items()) == [(start, 1400.0), (later, 2000.0)]
    # The plan still charges in it: its own power.
    plan = GridChargePlan({start: 1800.0, later: 2000.0}, {}, start + timedelta(days=1), 10.0)
    assert shown_charge_w(plan, (start, 1400.0)) == {start: 1800.0, later: 2000.0}
    # Not charging, and no plan left at all.
    assert shown_charge_w(plan, None) == {start: 1800.0, later: 2000.0}
    assert shown_charge_w(None, (start, 1400.0)) == {start: 1400.0}
    assert shown_charge_w(None, None) == {}


def test_no_plan_without_prices() -> None:
    assert plan_grid_charge(night(), battery(), {}, {}, None, 2.0) is None


def test_holds_in_cheap_hours_without_charging_and_covers_small_deficits() -> None:
    h = hours(6)
    # 15 kWh, 1.5 kWh usable; 300 Wh per hour (less than a few steps): the
    # cheap hours 2–3 are held, the expensive ones covered.
    big = ChargeBattery(
        capacity_wh=15000, stored_wh=3000, floor_wh=1500, grid_max_wh=13500,
        max_charge_w=2000, max_discharge_w=2000, efficiency=0.95, wear_ct=1.0,
    )
    prices = dict(zip(h, [38.0, 36.0, 20.0, 23.0, 36.0, 35.0]))
    deficits = {hour: 300.0 for hour in h}
    plan = plan_grid_charge(night(), big, deficits, prices, None, 2.0)
    assert plan is not None and not plan.charge_w
    assert plan.limit_w(h[0]) is None and plan.limit_w(h[1]) is None
    # 1.425 kWh: the four expensive hours take 1.2 kWh, the rest goes to 3:00
    # (23 ct), not to 2:00 (20 ct, more than the minimum gain below it).
    assert plan.limit_w(h[2]) == 0
    assert 0 < plan.limit_w(h[3]) < 300


def test_keeping_charged_energy_over_many_hours_counts_the_minimum_gain_once() -> None:
    h = hours(12)
    # 28 ct in the first hour, 30 ct for nine hours, then 38 ct: a kWh charged
    # at 28 ct costs 28 / 0.95² + (1 + 2) / 0.95 = 34.2 ct, at 30 ct 36.4 ct.
    # Kept from the first hour on the house draws 2.7 kWh from the grid
    # meanwhile; the minimum gain counts for the energy charged, not for that.
    prices = dict(zip(h, [28.0] + [30.0] * 9 + [38.0] * 2))
    deficits = {hour: 300.0 for hour in h}
    plan = plan_grid_charge(night(), battery(), deficits, prices, night() + timedelta(hours=12), 2.0)
    assert plan is not None
    assert list(plan.charge_w) == [h[0]]
    assert 600 / 0.95**2 - 100 < plan.charge_w[h[0]] < 600 / 0.95**2 + 100
    assert all(plan.limit_w(hour) == 0 for hour in h[:10])
    assert plan.limit_w(h[10]) is None and plan.limit_w(h[11]) is None
    # 34 ct in the evening does not cover it.
    prices = dict(zip(h, [28.0] + [30.0] * 9 + [34.0] * 2))
    assert plan_grid_charge(night(), battery(), deficits, prices, night() + timedelta(hours=12), 2.0) is None


def test_feeds_in_at_a_high_credit_above_the_reserve() -> None:
    h = hours(6)
    prices = dict(zip(h, [30.0] * 6))
    # Spot feed-in: 60 ct at 1:00 (price peak), else 5 ct.
    credit = dict(zip(h, [5.0, 60.0, 5.0, 5.0, 5.0, 5.0]))
    deficits = {hour: 300.0 for hour in h}
    plan = plan_grid_charge(
        night(), battery(stored=4000), deficits, prices, None, 2.0,
        export_prices=credit, export_floor_wh=2000, export_max_w=1500,
    )
    assert plan is not None
    assert set(plan.export_w) == {h[1]}
    # At most the export power, and the reserve stays.
    assert plan.export_w[h[1]] <= 1500 + 1
    assert plan.export_w[h[1]] / 0.95 <= 4000 - 2000 - 300 / 0.95 + 1
    # Without a better credit than the later import value nothing is fed in.
    flat = plan_grid_charge(
        night(), battery(stored=4000), deficits, prices, None, 2.0,
        export_prices=dict(zip(h, [8.0] * 6)), export_floor_wh=2000,
    )
    assert flat is None or not flat.export_w


def test_feeding_in_pays_the_wear() -> None:
    h = hours(6)
    prices = dict(zip(h, [30.0] * 6))
    deficits = {hour: 100.0 for hour in h}
    refill = h[-1] + timedelta(hours=1)

    def exported(credit: float, wear: float) -> float:
        plan = plan_grid_charge(
            night(), battery(stored=4000, wear=wear), deficits, prices, refill, 1.0,
            export_prices={hour: credit if hour == h[1] else 0.0 for hour in h}, export_floor_wh=1000,
        )
        return sum(plan.export_w.values()) if plan is not None else 0.0

    # The energy is not needed until the PV refill: worth nothing later.
    assert exported(3.0, wear=0.0) > 0
    assert exported(3.0, wear=3.0) == 0
    assert exported(6.0, wear=3.0) > 0


def day_from(hour: int) -> datetime:
    return datetime(2026, 5, 10, hour, 0, tzinfo=dt_util.get_default_time_zone())


def test_room_kept_for_the_pv_surplus_of_negative_hours() -> None:
    # 9–12: surplus 2 kWh/h at +8 ct feed-in; 12–15: surplus 2 kWh/h at −5 ct.
    h = [day_from(9) + timedelta(hours=i) for i in range(6)]
    nets = {hour: -2000.0 for hour in h}
    credit = dict(zip(h, [8.0, 8.0, 8.0, -5.0, -5.0, -5.0]))
    prices = {hour: 30.0 for hour in h}
    empty = ChargeBattery(
        capacity_wh=5000, stored_wh=500, floor_wh=500, grid_max_wh=4500,
        max_charge_w=2500, max_discharge_w=2500, efficiency=0.95, wear_ct=1.0,
        grid_charge_w=0.0,
    )
    plan = plan_grid_charge(day_from(9), empty, nets, prices, None, 2.0, export_prices=credit)
    assert plan is not None
    # The morning surplus is fed in (at +8 ct) instead of filling the battery …
    assert all(plan.charge_cap_at(hour) is not None for hour in h[:3])
    assert sum(plan.charge_caps_w.get(hour, 0.0) for hour in h[:3]) < 1000
    # … so it takes the surplus of the negative hours.
    assert all(plan.charge_cap_at(hour) is None for hour in h[3:])
    assert plan.saving_ct > 0


def test_room_kept_for_the_surplus_of_hours_with_a_lower_credit() -> None:
    # Without grid charging and feeding in from the batteries: 9–12 surplus at
    # 12 ct feed-in, 12–15 at 2 ct; the battery fills either way.
    h = [day_from(9) + timedelta(hours=i) for i in range(6)]
    nets = {hour: -2000.0 for hour in h}
    credit = dict(zip(h, [12.0, 12.0, 12.0, 2.0, 2.0, 2.0]))
    prices = {hour: 30.0 for hour in h}
    empty = ChargeBattery(
        capacity_wh=5000, stored_wh=500, floor_wh=500, grid_max_wh=4500,
        max_charge_w=2500, max_discharge_w=2500, efficiency=0.95, wear_ct=1.0,
        grid_charge_w=0.0,
    )
    plan = plan_grid_charge(
        day_from(9), empty, nets, prices, None, 1.0, export_prices=credit, battery_export=False
    )
    assert plan is not None
    assert not plan.charge_w and not plan.export_w
    assert sum(plan.charge_caps_w.get(hour, 0.0) for hour in h[:3]) < 1000
    assert all(plan.charge_cap_at(hour) is None for hour in h[3:])


def test_grid_charging_on_top_of_the_surplus_at_a_negative_import_price() -> None:
    h = [day_from(12) + timedelta(hours=i) for i in range(3)]
    nets = {hour: -500.0 for hour in h}
    # Import price incl. fees negative at 12:00.
    prices = dict(zip(h, [-4.0, 25.0, 25.0]))
    credit = dict(zip(h, [-15.0, 5.0, 5.0]))
    battery_ = ChargeBattery(
        capacity_wh=5000, stored_wh=1000, floor_wh=500, grid_max_wh=4500,
        max_charge_w=2500, max_discharge_w=2500, efficiency=0.95, wear_ct=1.0,
        grid_charge_w=1500.0,
    )
    plan = plan_grid_charge(day_from(12), battery_, nets, prices, None, 2.0, export_prices=credit, import_limit_w=1200)
    assert plan is not None
    # The 500 W surplus plus at most 1200 W import (the import limit).
    assert 500 < plan.charge_at(h[0]) <= 500 + 1200 + 1
    # Without grid charging only the surplus is taken.
    no_grid = replace(battery_, grid_charge_w=0.0)
    plan = plan_grid_charge(day_from(12), no_grid, nets, prices, None, 2.0, export_prices=credit)
    assert plan is None or plan.charge_at(h[0]) == 0


def test_quarter_hours_use_a_cheap_quarter_within_an_hour() -> None:
    # One hour at 40 ct with a single cheap quarter (10 ct) at 01:15, then two
    # expensive hours; 100 Wh deficit per quarter, battery nearly empty.
    starts = [night() + QUARTER * i for i in range(12)]
    prices = {start: 40.0 for start in starts}
    prices[night() + timedelta(minutes=15)] = 10.0
    deficits = {start: 100.0 for start in starts}
    plan = plan_periods(night(), battery(), deficits, prices, night() + timedelta(hours=3), 2.0)
    assert plan is not None and plan.period == QUARTER
    cheap = night() + timedelta(minutes=15)
    assert set(plan.charge_w) == {cheap}
    assert plan.charge_at(cheap + timedelta(minutes=10)) == pytest.approx(plan.charge_w[cheap])
    assert plan.charge_at(night()) == 0.0
    # Hourly for the SoC projection: the quarter's power over the whole hour.
    assert plan.hourly_charge_w[night()] == pytest.approx(plan.charge_w[cheap] / 4)


def test_hourly_means_over_the_planned_periods() -> None:
    from custom_components.slems.grid_charge import hourly_means

    starts = [night() + timedelta(minutes=30), night() + timedelta(minutes=45), night() + timedelta(hours=1)]
    # The first hour starts at 00:30 (planned from then on): mean of two quarters.
    means = hourly_means({starts[0]: 400.0}, starts, {starts[1]: 200.0})
    assert means == {night(): pytest.approx(300.0)}


def test_plan_timing() -> None:
    from custom_components.slems.grid_charge import PlanTiming

    timing = PlanTiming()
    assert timing.as_dict() == {"plans": 0, "last_s": None, "mean_s": None, "max_s": 0.0, "periods": 0}
    timing.add(0.1, 144)
    timing.add(0.3, 140)
    assert timing.as_dict() == {"plans": 2, "last_s": 0.3, "mean_s": 0.2, "max_s": 0.3, "periods": 140}


def test_plan_changes_per_day() -> None:
    from custom_components.slems.grid_charge import PlanChanges, price_decision

    assert price_decision(None, 0.0, 0.0, None) == "normal"
    assert price_decision(0.0, 0.0, 0.0, None) == "hold"
    assert price_decision(300.0, 0.0, 0.0, None) == "limit"
    assert price_decision(None, 2000.0, 0.0, None) == "charge"
    assert price_decision(None, 0.0, 800.0, None) == "export"
    assert price_decision(None, 0.0, 0.0, 500.0) == "room"
    changes = PlanChanges()
    start = datetime(2026, 10, 4, 19, 0, tzinfo=dt_util.get_default_time_zone())
    # Back and forth within the quarter hour 19:00, then a change at 19:15.
    for minute, decision in ((0, "hold"), (3, "normal"), (6, "hold"), (10, "hold"), (15, "normal"), (20, "normal")):
        changes.add(start + timedelta(minutes=minute), decision)
    day = changes.as_dict()["2026-10-04"]
    assert day == {"within_quarter": 2, "at_new_quarter": 1, "planned_quarters": 1}
    assert PlanChanges.from_dict(changes.as_dict()).as_dict() == changes.as_dict()
    # Only the last days are kept.
    for days in range(20):
        changes.add(start + timedelta(days=days), "hold")
    assert len(changes.days) == 14


def test_energy_the_plan_needs_later() -> None:
    h = hours(8)
    # Expensive at first and at the end, cheap in between: the end needs energy kept.
    prices = dict(zip(h, [40.0] + [10.0] * 4 + [40.0] * 3))
    deficits = {hour: 500.0 for hour in h}
    plan = plan_grid_charge(night(), battery(stored=2500), deficits, prices, night() + timedelta(hours=8), 2.0)
    assert plan is not None
    # Before the expensive end the plan needs about its 1.5 kWh (plus losses) above the minimum.
    assert plan.kept_wh(h[5]) == pytest.approx(500 + 1500 / 0.95, abs=60)
    # At the end nothing more is needed.
    assert plan.kept_wh(h[7]) == pytest.approx(500 + 500 / 0.95, abs=60)
    assert plan.kept_wh(night() + timedelta(hours=9)) is None


def test_surplus_hours_are_part_of_the_plan() -> None:
    h = hours(24)
    # A dull afternoon (small surplus) between a cheap midday and an expensive evening.
    prices = {hour: (20.0 if 10 <= hour.hour < 15 else 32.0 if hour.hour >= 17 else 30.0) for hour in h}
    deficits = {hour: (-300.0 if 15 <= hour.hour < 17 else 500.0) for hour in h}
    start = night() + timedelta(hours=10)
    plan = plan_grid_charge(start, battery(stored=500), deficits, prices, None, 2.0)
    assert plan is not None
    # Charged at midday for the evening, less the small surplus taken in the afternoon.
    charged = sum(plan.charge_w.values())
    assert 0 < charged < 7 * 500 / 0.95**2
    assert all(10 <= hour.hour < 15 for hour in plan.charge_w)


def test_the_plan_names_from_when_it_acts() -> None:
    """The tile says "imports now" only in a period the plan charges or keeps
    the energy in, otherwise from when (the plan looks far ahead)."""
    from custom_components.slems.grid_charge import GridChargePlan

    start = night()
    plan = GridChargePlan(
        {start + 2 * HOUR: 800.0, start + 3 * HOUR: 0.0}, {start + 5 * HOUR: 0.0}, start + timedelta(days=1), 10.0
    )
    assert plan.acts_from(start) == start + 2 * HOUR
    # Within the period it acts in: its start, so it acts now.
    assert plan.acts_from(start + 2 * HOUR + timedelta(minutes=7)) == start + 2 * HOUR
    # A period without charge power does not count, keeping the energy does.
    assert plan.acts_from(start + 2 * HOUR + QUARTER) == start + 5 * HOUR
    assert plan.acts_from(start + 6 * HOUR) is None


def test_with_an_import_limit_a_cheap_block_without_pv_charges_early() -> None:
    """Replayed with a night tariff and two real houses: charging at the end
    of the cheap block, nothing was left to make up for a quarter hour the
    house drew more in (up to 2.5 kWh a day missing in the morning)."""
    h = hours(8)
    prices = dict(zip(h, [10.0] * 5 + [40.0] * 3))
    deficits = {hour: 500.0 for hour in h}
    until = night() + timedelta(hours=8)
    late = plan_grid_charge(night(), battery(), deficits, prices, until, 2.0)
    assert h[4] in late.charge_w and h[0] not in late.charge_w
    # A limit of 1.5 kW: 1 kW fits beside the house per hour, 1.66 kWh are needed.
    early = plan_grid_charge(night(), battery(), deficits, prices, until, 2.0, import_limit_w=1500)
    assert h[0] in early.charge_w and h[4] not in early.charge_w
    assert sum(early.charge_w.values()) == pytest.approx(sum(late.charge_w.values()), rel=0.1)
    # A PV surplus in the cheap block: late as before, the plan then sees what the PV delivered.
    sunny = {**deficits, h[2]: -200.0}
    plan = plan_grid_charge(night(), battery(), sunny, prices, until, 2.0, import_limit_w=1500)
    assert h[0] not in plan.charge_w and h[4] in plan.charge_w


def test_the_control_fills_up_to_the_import_limit_within_what_the_plan_still_charges() -> None:
    from custom_components.slems.grid_charge import GridChargePlan, filled_charge_w

    start = night()
    plan = GridChargePlan(
        {start: 800.0, start + QUARTER: 800.0, start + 3 * QUARTER: 800.0}, {}, start + timedelta(days=1), 10.0
    )
    # Two quarter hours without a break: 400 Wh; the third comes after a break.
    assert plan.charge_left_wh(start + timedelta(minutes=5)) == pytest.approx(400)
    assert plan.charge_left_wh(start + 2 * QUARTER) == 0
    # All the batteries take (the control keeps the limit), at most the 400 Wh within one quarter hour.
    assert filled_charge_w(800, 400, 7500) == pytest.approx(1600)
    assert filled_charge_w(800, 5000, 7500) == 7500
    # Never less than planned; nothing where the plan does not charge.
    assert filled_charge_w(800, 100, 7500) == 800
    assert filled_charge_w(0, 400, 7500) == 0


def test_charging_in_single_quarter_hours_is_kept_per_half_hour() -> None:
    quarters = [night() + QUARTER * index for index in range(8)]
    # 0:45 and 1:45: the second half of each hour, at half the power.
    means = half_hour_means({quarters[3]: 4000.0, quarters[7]: 4000.0}, quarters)
    half = timedelta(minutes=30)
    assert means == {night(): 0.0, night() + half: 2000.0, night() + 2 * half: 0.0, night() + 3 * half: 2000.0}
    # A quarter hour in each half: the hour's mean says it all.
    assert half_hour_means({quarters[1]: 4000.0, quarters[3]: 4000.0}, quarters) == {}
    # The running hour from 0:15 on: the first half is the mean of what is left of it.
    assert half_hour_means({quarters[1]: 4000.0}, quarters[1:4]) == {night(): 4000.0, night() + half: 0.0}
    # A plan by quarter hours has them, one by hours none.
    prices = dict.fromkeys(quarters, 40.0) | {quarters[3]: 10.0}
    deficits = dict.fromkeys(quarters, 250.0)
    plan = plan_periods(night(), battery(), deficits, prices, quarters[-1] + QUARTER, 2.0)
    assert plan is not None and list(plan.charge_w) == [quarters[3]]
    assert plan.half_charge_w == {night(): 0.0, night() + half: plan.charge_w[quarters[3]] / 2}
    hourly = plan_grid_charge(night(), battery(), {night(): 1000.0}, {night(): 10.0}, None, 2.0)
    assert hourly is None or not hourly.half_charge_w
