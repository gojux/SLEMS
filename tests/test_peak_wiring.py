"""Tests for peak shaving with a power price in the coordinator: how the pure
parts (peak_shaving, peak_charge, charge_targets, power_peak) are put together."""

from datetime import datetime, timedelta
from types import MethodType, SimpleNamespace

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.allocation import BatteryGroup
from custom_components.slems.const import PeakShavingMode
from custom_components.slems.consumer_targets import TargetMode
from custom_components.slems.coordinator import SlemsCoordinator
from custom_components.slems.grid_quarters import SLOT_S, GridQuarters
from custom_components.slems.peak_shaving import PeakProfile, ThresholdHold
from custom_components.slems.power_peak import peak_state, power_price
from custom_components.slems.tariff import Group, Role, Side, Tariff, TariffItem, Unit

LIMIT_W = 4000.0


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def profile(peak_days: tuple[int, ...]) -> PeakProfile:
    """Ten days at 500 W; on ``peak_days`` 6000 W for 10 minutes at 19:00."""
    means = {}
    for day in range(1, 11):
        for hour in range(24):
            for minute in range(0, 60, 5):
                peak = day in peak_days and hour == 19 and minute < 10
                means[at(day, hour, minute)] = 6000.0 if peak else 500.0
    return PeakProfile.from_means(means)


def coordinator(peak_days: tuple[int, ...] = (10,)) -> SlemsCoordinator:
    """Power price 3 € per kW and month, at least 2 kW, nothing recorded this
    month: importing up to 1.8 kW is free."""
    tariff = Tariff(
        "Grid", Role.CURRENT,
        (TariffItem("Power", Side.IMPORT, Group.GRID, Unit.KW_MONTH, 3.0, min_kw=2.0),),
        {(Side.IMPORT, Group.GRID): 20.0},
    )
    price = power_price(tariff, at(10, 12).date())
    grid = GridQuarters()
    for slot in range(int(at(1, 0).timestamp()), int(at(10, 12).timestamp()), SLOT_S):
        grid.covered[slot] = SLOT_S
    state = peak_state(price, grid, at(10, 12).timestamp())
    result = SlemsCoordinator.__new__(SlemsCoordinator)
    result.forecaster = SimpleNamespace(peak_profile=profile(peak_days))
    result.peak_state = MethodType(lambda _self, now=None, tariff=None: state, result)
    result._current_power_price = MethodType(lambda _self, day, tariff=None: price, result)
    result._import_prices = MethodType(lambda _self, *args, **kwargs: {}, result)
    result._wear_ct = MethodType(lambda _self: 1.0, result)
    result.data = None
    result.full_charge_battery = None
    result._peak_charge_active = False
    result._peak_charge_planned = False
    result._economic_cache = None
    result._threshold_hold = ThresholdHold()
    result._run_logged = {}
    return result


def group(soc_pct: float) -> BatteryGroup:
    """15 kWh, charging 7.5 kW, discharging 11.25 kW, minimum 12 %, no losses:
    the cushion (10 minutes at the discharge power) is 1875 Wh (12.5 %)."""
    return BatteryGroup(soc_pct, 15000, 7500, 11250, 1.0, min_soc_pct=12.0)


def consumption(power_w: float) -> dict[datetime, float]:
    return {at(10, 0) + timedelta(hours=hour): power_w for hour in range(72)}


def charged_wh(plan: dict[datetime, float]) -> float:
    return sum(plan.values()) / 4


def test_the_cushion_charges_at_once_below_the_months_peak() -> None:
    control = coordinator()
    free_w = control.peak_state().limit_w
    assert free_w == pytest.approx(1800, abs=10)
    # Empty, threshold 30 %: 2700 Wh missing, of them the cushion of 1875 Wh; the house 1 kW.
    plan, limits, eager = control._peak_charge(
        group(12), at(10, 12), None, consumption(1000), 30.0, LIMIT_W, expected_pct=0.0, live=True
    )
    assert charged_wh(plan) == pytest.approx(2700, abs=1)
    # From now on with all the room below the month's peak; the rest right before the peak at 19:00.
    assert plan[at(10, 12)] == pytest.approx(free_w - 1000)
    assert plan[at(10, 18, 45)] == pytest.approx(free_w - 1000)
    assert at(10, 16) not in plan
    # Nothing above the month's peak: the bad day needs nothing.
    assert all(limit == pytest.approx(free_w) for limit in limits.values())
    # The control may use all the room until the peak.
    assert at(10, 12) in eager and at(10, 16) in eager and at(10, 19) not in eager
    assert control._peak_charge_active


def test_charging_starts_with_the_hysteresis_and_a_simulation_leaves_it_alone() -> None:
    control = coordinator()
    # 100 Wh missing to 30 %: less than the hysteresis of 150 Wh.
    nearly = group(30 - 100 / 150)
    args = (nearly, at(10, 12), None, consumption(1000), 30.0, LIMIT_W)
    plan, _, eager = control._peak_charge(*args, expected_pct=0.0, live=True)
    assert plan == {} and eager == set()
    assert not control._peak_charge_active
    # Once started it goes on up to the threshold.
    control._peak_charge_active = True
    plan, _, _ = control._peak_charge(*args, expected_pct=0.0, live=True)
    assert charged_wh(plan) == pytest.approx(100, abs=1)
    # A simulation neither uses nor changes that.
    plan, _, _ = control._peak_charge(*args, expected_pct=0.0)
    assert plan == {}
    assert control._peak_charge_active
    control._peak_charge(group(12), *args[1:], expected_pct=0.0)
    control._peak_charge_active = False
    control._peak_charge(group(12), *args[1:], expected_pct=0.0)
    assert not control._peak_charge_active


def test_a_few_wh_are_no_charge() -> None:
    """The morning of 2026-12-02: with next to nothing left to charge the plan
    held 1 W in one quarter hour and came and went every few seconds."""
    control = coordinator()
    control._peak_charge_active = True
    # 5 Wh missing to 30 % while charging goes on.
    args = (group(30 - 5 / 150), at(10, 12), None, consumption(1000), 30.0, LIMIT_W)
    plan, limits, eager = control._peak_charge(*args, expected_pct=0.0, live=True)
    assert plan == {} and limits == {} and eager == set()
    # The charging has ended with it: the next few Wh do not start it again.
    assert not control._peak_charge_active
    args = (group(30 - 20 / 150), *args[1:])
    plan, _, _ = control._peak_charge(*args, expected_pct=0.0, live=True)
    assert plan == {}
    # While it goes on, 20 Wh are charged.
    control._peak_charge_active = True
    plan, _, _ = control._peak_charge(*args, expected_pct=0.0, live=True)
    assert charged_wh(plan) == pytest.approx(20, abs=1)


def test_only_the_bad_days_need_charges_above_the_months_peak() -> None:
    # A peak on two days: the bad day (second worst) expects it at 19:00 too.
    control = coordinator(peak_days=(9, 10))
    free_w = control.peak_state().limit_w
    # The cushion is there (24.5 %), 825 Wh missing to 30 %; the house leaves 10 W below the month's peak.
    args = (group(24.5), at(10, 12), None, consumption(free_w - 10), 30.0, LIMIT_W)
    # The bad day needs 5 % (750 Wh) of it: 70 Wh fit below the month's peak, 680 Wh go above.
    plan, limits, _ = control._peak_charge(*args, expected_pct=5.0, live=True)
    assert charged_wh(plan) == pytest.approx(750, abs=2)
    above = [start for start, limit in limits.items() if limit == LIMIT_W]
    assert above and max(above) == at(10, 18, 45)
    # It needs nothing: only the 70 Wh below the month's peak.
    control = coordinator(peak_days=(9, 10))
    plan, limits, _ = control._peak_charge(*args, expected_pct=0.0, live=True)
    assert charged_wh(plan) == pytest.approx(70, abs=2)
    assert LIMIT_W not in limits.values()


def test_nothing_charges_above_the_months_peak_while_the_peak_is_expected() -> None:
    control = coordinator(peak_days=(9, 10))
    free_w = control.peak_state().limit_w
    plan, limits, _ = control._peak_charge(
        group(24.5), at(10, 19, 5), None, consumption(free_w - 10), 30.0, LIMIT_W, expected_pct=5.0, live=True
    )
    assert LIMIT_W not in limits.values()
    assert all(power <= 10 + 1e-6 for power in plan.values())


def runtime(battery_id: str, soc_pct: float) -> tuple[SimpleNamespace, SimpleNamespace]:
    battery = SimpleNamespace(
        subentry_id=battery_id,
        capacity_wh=5000,
        participating=True,
        plannable=True,
        leaving_until=None,
        limits=SimpleNamespace(min_soc_pct=12.0, max_soc_pct=95.0),
        driver=SimpleNamespace(capabilities=SimpleNamespace(max_discharge_power_w=2500)),
        efficiency=SimpleNamespace(one_way=1.0),
        power_limits=SimpleNamespace(charge_w=2500.0, discharge_w=2500.0, min_charge_w=0.0),
        loss_curve=SimpleNamespace(model=lambda default: default),
        delivery=SimpleNamespace(bms_stop_soc=None),
    )
    return battery, SimpleNamespace(soc_pct=soc_pct)


def test_charge_targets_reach_the_distribution() -> None:
    control = coordinator()
    pairs = [runtime("a", 15.0), runtime("b", 15.0), runtime("c", 60.0)]
    control.batteries = [battery for battery, _ in pairs]
    control.full_charge_battery = "c"
    control._full_charge_rest = set()
    control.controller = SimpleNamespace(battery_responses=SimpleNamespace(learned=lambda _id: None))
    snapshot = SimpleNamespace(batteries={battery.subentry_id: telemetry for battery, telemetry in pairs})
    # Threshold 52 %: 6 kWh above the minimum; the highest peak is 2 kW above the limit.
    targets = control._charge_targets(snapshot, 52.0, LIMIT_W, 900.0)
    assert control.charge_targets is targets
    # The battery due for its full charge covers the whole peak: beyond the cushions all of the
    # rest, up to full (it may exceed its maximum of 95 % once).
    assert targets["c"].target_pct == pytest.approx(100)
    assert targets["a"].target_pct == pytest.approx(targets["b"].target_pct)
    assert targets["a"].target_pct < 52 < targets["c"].target_pct
    stored = sum((targets[key].target_pct - 12) / 100 * 5000 for key in "abc")
    assert stored == pytest.approx(6000)
    units = {unit.battery_id: unit for unit in control._battery_units(snapshot, targets)}
    assert units["a"].base_pct == 20 and units["a"].target_pct == pytest.approx(targets["a"].target_pct)
    assert units["c"].target_pct == pytest.approx(100)
    # Without peak shaving with a power price only the base.
    plain = control._charge_targets(snapshot, None, LIMIT_W, 900.0)
    assert plain["a"].base_pct == 20 and plain["a"].target_pct == 12
    # Without targets the units are ranked by their state of charge as before.
    assert control._battery_units(snapshot)[0].base_pct is None


def settings(grid_charge: bool) -> SimpleNamespace:
    return SimpleNamespace(
        peak_shaving_soc_threshold_pct=20.0,
        peak_shaving_grid_limit_w=2000.0,
        peak_shaving_mode=PeakShavingMode.ECONOMIC,
        peak_grid_charge=grid_charge,
        peak_shaving_reserve_pct=0.0,
    )


def test_economic_limit_without_grid_charging_needs_the_energy() -> None:
    hours = consumption(1000)
    no_pv = {start: 0.0 for start in hours}
    # Half full: the lowest limit (what the month costs anyway), the threshold
    # for the worst day and the cushion.
    control = coordinator()
    floor = control.peak_state().limit_w
    threshold, limit, full, fallback, expected = control._peak_shaving(
        group(60), at(10, 12), no_pv, hours, settings(False), live=True
    )
    assert limit == pytest.approx(floor)
    assert 12 + 12.5 < threshold < 60
    assert not full and fallback is None
    # The bad day has no peak: nothing may charge above the month's peak.
    assert expected == pytest.approx(0)
    assert control._economic_cache is not None
    # Empty and no PV: only limits close to the highest peak are left.
    control = coordinator()
    _, limit, _, _, _ = control._peak_shaving(group(12), at(10, 12), no_pv, hours, settings(False), live=True)
    assert 5000 < limit <= 6000
    # Topped up from the grid the energy is charged: the lowest limit again.
    control = coordinator()
    _, limit, _, _, _ = control._peak_shaving(group(12), at(10, 12), no_pv, hours, settings(True), live=True)
    assert limit == pytest.approx(floor)


def test_a_simulation_leaves_the_economic_limit_of_the_control_alone() -> None:
    hours = consumption(1000)
    no_pv = {start: 0.0 for start in hours}
    control = coordinator()
    control._peak_shaving(group(60), at(10, 12), no_pv, hours, settings(False))
    assert control._economic_cache is None
    control._peak_shaving(group(60), at(10, 12), no_pv, hours, settings(False), live=True)
    kept = control._economic_cache
    control._peak_shaving(group(12), at(10, 12), no_pv, hours, settings(False))
    assert control._economic_cache is kept


def test_threshold_falls_only_after_a_while_unless_it_takes_room_from_the_pv() -> None:
    control = coordinator(peak_days=(1,))
    battery = group(40)
    # Winter, no PV surplus: a lower value of a new forecast does not lower the threshold.
    assert control._held_threshold(at(10, 12), 38.0, battery, settings(True), 0.0) == 38.0
    assert control._held_threshold(at(10, 13), 28.0, battery, settings(True), 0.0) == 38.0
    # A surplus that fits above it changes nothing: 15 kWh × 62 % of room.
    assert control._held_threshold(at(10, 14), 28.0, battery, settings(True), 5000.0) == 38.0
    # A surplus that no longer fits above the kept energy: the computed value at once.
    assert control._held_threshold(at(10, 15), 28.0, battery, settings(True), 12000.0) == 28.0
    assert control._held_threshold(at(10, 16), 26.0, battery, settings(True), 0.0) == 28.0


def test_a_run_starting_up_counts_with_its_full_power() -> None:
    """The hot water run of 2026-12-06: starting up the heat pump drew about
    1 kW, and 2.6 hours were left of a run of 45 minutes."""
    consumer = SimpleNamespace(subentry_id="boiler", included_in_meter=True)
    control = SimpleNamespace(
        consumers=[consumer],
        effective_consumer=lambda consumer: consumer,
        target_states={"boiler": SimpleNamespace(mode=TargetMode.FORCED, latest_start=at(6, 14, 37))},
        target_energy_wh={"boiler": 2800.0},
        _full_power_w=lambda consumer: 3980.0,
    )

    def runs(drawn_w: float) -> list[tuple[float, float, float]]:
        snapshot = SimpleNamespace(consumers={"boiler": SimpleNamespace(power_w=drawn_w)})
        return SlemsCoordinator._due_runs(control, snapshot)

    assert runs(1060.0) == [(3980.0, 2800.0, 1060.0)]
    # Above its full power the run counts as it draws; not running yet as before.
    assert runs(4200.0) == [(4200.0, 2800.0, 4200.0)]
    assert runs(0.0) == [(3980.0, 2800.0, 0.0)]
