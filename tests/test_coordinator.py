"""Tests for the energy balance in the system snapshot."""

import inspect
import re
from types import SimpleNamespace

import pytest

from custom_components.slems.const import ConsumerType, ControlMode, ReleaseState
from custom_components.slems.consumers import ConsumerConfig, ConsumerState
from custom_components.slems.coordinator import SlemsCoordinator, SystemSnapshot
from custom_components.slems.drivers.base import BatteryTelemetry


def test_house_power_balance() -> None:
    snapshot = SystemSnapshot(
        grid_power_w=-500,  # exporting 500 W
        pv_power_w=3000,
        batteries={
            "a": BatteryTelemetry(soc_pct=50, power_w=1500),  # charging
            "b": BatteryTelemetry(soc_pct=80, power_w=None),
        },
    )
    assert snapshot.battery_power_w == 1500
    # 3000 W PV = 500 W export + 1500 W battery + 1000 W house
    assert snapshot.house_power_w == 1000


def test_house_power_unknown_without_grid() -> None:
    assert SystemSnapshot(pv_power_w=1000).house_power_w is None


def _consumer(subentry_id: str, included: bool) -> ConsumerConfig:
    return ConsumerConfig(
        subentry_id=subentry_id,
        name=subentry_id,
        consumer_type=ConsumerType.OTHER,
        power_entity_id="sensor.power",
        energy_entity_id="sensor.energy",
        included_in_meter=included,
        control_mode=ControlMode.NONE,
        control_entity_id=None,
        nominal_power_w=None,
        min_power_w=None,
        max_power_w=None,
        block_entity_id=None,
        priority=5,
    )


def test_consumers_inside_and_outside_meter() -> None:
    snapshot = SystemSnapshot(
        grid_power_w=2500,
        pv_power_w=0,
        consumer_configs={
            "heat_pump": _consumer("heat_pump", included=True),
            "garage": _consumer("garage", included=False),
        },
        consumers={
            "heat_pump": ConsumerState(power_w=1800),
            "garage": ConsumerState(power_w=400),
        },
    )
    assert snapshot.house_power_w == 2500
    assert snapshot.base_load_w == 700
    assert snapshot.total_consumption_w == 2900


def test_negative_house_power_keeps_the_last_valid_value() -> None:
    from custom_components.slems.coordinator import HousePowerHold

    hold = HousePowerHold()

    def snapshot(grid: float) -> SystemSnapshot:
        return SystemSnapshot(
            grid_power_w=grid,
            pv_power_w=3000,
            batteries={"a": BatteryTelemetry(soc_pct=50, power_w=1000)},
        )

    ok = snapshot(-1500)  # house 500 W
    hold.check(ok, 0)
    assert ok.house_power_w == 500
    late_meter = snapshot(-2500)  # PV rose, the meter has not caught up: -500 W
    hold.check(late_meter, 5)
    assert late_meter.raw_house_power_w == -500
    assert late_meter.house_power_w == 500
    stale = snapshot(-2500)
    hold.check(stale, 5 + HousePowerHold.HOLD_S)
    assert stale.house_power_w is None  # unknown


def _unread_battery(
    battery_id: str,
    *,
    enabled: bool = True,
    controllable: bool = True,
    release_state: ReleaseState = ReleaseState.STANDBY,
) -> SimpleNamespace:
    return SimpleNamespace(
        subentry_id=battery_id,
        enabled=enabled,
        driver=SimpleNamespace(
            capabilities=SimpleNamespace(controllable=controllable), release_state=release_state
        ),
        measured_power_w=-800.0,
        measured_at=100.0,
        measured_pv_w=None,
        leaving_until=None,
        release_pending_since=None,
        communication_paused=False,
    )


def _unread_coordinator(*batteries: SimpleNamespace) -> SimpleNamespace:
    from custom_components.slems.coordinator import SlemsCoordinator

    coordinator = SimpleNamespace(batteries=list(batteries), controls=lambda _battery: False)
    coordinator.disabled_and_released = lambda b: SlemsCoordinator.disabled_and_released(coordinator, b)
    coordinator.communicating_twin = lambda _battery: None
    return coordinator


def test_unread_battery_keeps_its_last_power_then_house_power_unknown() -> None:
    from custom_components.slems.coordinator import UNREAD_BATTERY_HOLD_S, SlemsCoordinator

    coordinator = _unread_coordinator(
        _unread_battery("a"),
        _unread_battery("b"),
        _unread_battery("off", enabled=False),
        _unread_battery("ro", controllable=False),
    )
    snapshot = SystemSnapshot(
        grid_power_w=200,
        pv_power_w=0,
        batteries={"a": BatteryTelemetry(soc_pct=50, power_w=-500)},
    )
    unread = SlemsCoordinator._unread_battery_power_w
    snapshot.unread_battery_power_w = unread(coordinator, snapshot, 100 + UNREAD_BATTERY_HOLD_S)
    # b still discharges with its last 800 W; a released disabled battery and
    # read-only batteries do not count.
    assert snapshot.unread_battery_power_w == -800
    assert snapshot.battery_power_w == -1300
    assert snapshot.house_power_w == 1500
    snapshot.unread_battery_power_w = unread(coordinator, snapshot, 101 + UNREAD_BATTERY_HOLD_S)
    assert snapshot.battery_power_w is None
    assert snapshot.house_power_w is None
    assert snapshot.base_load_w is None
    assert snapshot.total_consumption_w is None
    # Never read since the start: unknown at once.
    coordinator.batteries[1].measured_at = None
    assert unread(coordinator, snapshot, 100) is None


def _twin_coordinator(*batteries: SimpleNamespace):
    """Batteries by (name, host, paused) in a coordinator with their subentries."""
    from homeassistant.util import dt as dt_util

    from custom_components.slems.coordinator import SlemsCoordinator

    coordinator = SlemsCoordinator.__new__(SlemsCoordinator)
    coordinator.batteries = list(batteries)
    coordinator.config_entry = SimpleNamespace(
        subentries={
            b.subentry_id: SimpleNamespace(data={"host": b.host, "port": 502, "unit_id": 1} if b.host else {})
            for b in batteries
        }
    )
    coordinator.settings = SimpleNamespace(communication_pause_min=30)
    coordinator._store = SimpleNamespace(async_delay_save=lambda *_: None)
    coordinator._data_to_store = None
    now = dt_util.utcnow().timestamp()
    for b in batteries:
        b.name = b.subentry_id
        b.paused_until = now + 60 if b.paused else None
        b.communication_paused = b.paused
    return coordinator


def test_a_paused_battery_has_a_twin_while_another_at_its_address_communicates() -> None:
    venus = SimpleNamespace(subentry_id="venus", host="192.168.0.104", paused=True)
    profile = SimpleNamespace(subentry_id="profile", host="192.168.0.104", paused=False)
    other = SimpleNamespace(subentry_id="other", host="192.168.0.105", paused=False)
    entities = SimpleNamespace(subentry_id="entities", host=None, paused=False)
    coordinator = _twin_coordinator(venus, profile, other, entities)
    assert coordinator.communicating_twin(venus) is profile
    # The communicating one has no twin while the other is paused.
    assert coordinator.communicating_twin(profile) is None
    assert coordinator.communicating_twin(other) is None and coordinator.communicating_twin(entities) is None
    profile.communication_paused = True
    assert coordinator.communicating_twin(venus) is None


async def test_a_pause_goes_on_while_the_twin_communicates() -> None:
    from homeassistant.util import dt as dt_util

    from custom_components.slems.coordinator import SlemsCoordinator

    venus = SimpleNamespace(subentry_id="venus", host="192.168.0.104", paused=True)
    profile = SimpleNamespace(subentry_id="profile", host="192.168.0.104", paused=False)
    coordinator = _twin_coordinator(venus, profile)
    # The pause ran out by the clock.
    now = dt_util.utcnow().timestamp()
    venus.paused_until = now - 1
    venus.communication_paused = False
    assert await SlemsCoordinator._async_read_battery(coordinator, venus, 0.0) is None
    assert venus.paused_until >= now + 30 * 60 - 1


def test_a_paused_battery_read_by_its_twin_counts_zero() -> None:
    from custom_components.slems.coordinator import UNREAD_BATTERY_HOLD_S, SlemsCoordinator

    paused = _unread_battery("venus")
    paused.communication_paused = True
    coordinator = _unread_coordinator(paused)
    snapshot = SystemSnapshot(grid_power_w=200, pv_power_w=0, batteries={})
    unread = SlemsCoordinator._unread_battery_power_w
    # Without a twin a paused battery is unknown once its last power is too old.
    assert unread(coordinator, snapshot, 101 + UNREAD_BATTERY_HOLD_S) is None
    coordinator.communicating_twin = lambda _battery: SimpleNamespace(name="profile")
    assert unread(coordinator, snapshot, 101 + UNREAD_BATTERY_HOLD_S) == 0.0
    assert unread(coordinator, snapshot, 100) == 0.0


async def test_a_pause_is_not_lifted_by_hand_while_the_twin_communicates() -> None:
    from homeassistant.exceptions import ServiceValidationError

    from custom_components.slems.switch import CommunicationPauseSwitch

    switch = CommunicationPauseSwitch.__new__(CommunicationPauseSwitch)
    resumed = []
    switch.coordinator = SimpleNamespace(
        communicating_twin=lambda _battery: SimpleNamespace(name="Venus E 3.0 Profil"),
        resume_communication=resumed.append,
    )
    switch.battery = SimpleNamespace(name="Venus E 3.0 Nr 3")
    with pytest.raises(ServiceValidationError) as err:
        await switch.async_turn_off()
    assert err.value.translation_key == "communication_address_in_use"
    assert err.value.translation_placeholders == {"battery": "Venus E 3.0 Profil"}
    assert not resumed


def test_unread_disabled_battery_in_standby_counts_zero() -> None:
    from custom_components.slems.coordinator import UNREAD_BATTERY_HOLD_S, SlemsCoordinator

    off = _unread_battery("off", enabled=False)
    coordinator = _unread_coordinator(off)
    snapshot = SystemSnapshot(grid_power_w=200, pv_power_w=0)
    # Released in standby it stands at 0 W, also right after its last reading.
    for now in (110.0, 1000 + UNREAD_BATTERY_HOLD_S):
        snapshot.unread_battery_power_w = SlemsCoordinator._unread_battery_power_w(coordinator, snapshot, now)
        assert snapshot.unread_battery_power_w == 0
        assert snapshot.house_power_w == 200
    assert not SlemsCoordinator.unread_power_unknown(coordinator, off)


def test_unread_disabled_battery_keeps_its_power_until_released() -> None:
    from custom_components.slems.coordinator import UNREAD_BATTERY_HOLD_S, SlemsCoordinator

    off = _unread_battery("off", enabled=False, release_state=ReleaseState.AUTO)
    off.release_pending_since = 150.0
    coordinator = _unread_coordinator(off)
    snapshot = SystemSnapshot(grid_power_w=200, pv_power_w=0)
    unread = SlemsCoordinator._unread_battery_power_w
    # It may still discharge with its last set point, also after the hold time
    # of an enabled battery; the house power stays known.
    for now in (110.0, 1000 + UNREAD_BATTERY_HOLD_S):
        snapshot.unread_battery_power_w = unread(coordinator, snapshot, now)
        assert snapshot.unread_battery_power_w == -800
        assert snapshot.house_power_w == 1000
    assert not SlemsCoordinator.unread_power_unknown(coordinator, off)
    # Never read since the start: nothing to keep, but never unknown.
    off.measured_at = None
    off.measured_power_w = None
    assert unread(coordinator, snapshot, 100) == 0
    # Still ramping out (not released yet): the same.
    off.release_pending_since = None
    off.leaving_until = 120.0
    off.measured_power_w = -300.0
    assert unread(coordinator, snapshot, 110) == -300
    # Released: 0 W.
    off.leaving_until = None
    assert unread(coordinator, snapshot, 110) == 0


def test_unread_disabled_battery_on_its_own_logic_counts_zero_with_hint() -> None:
    from custom_components.slems.coordinator import UNREAD_BATTERY_HOLD_S, SlemsCoordinator

    off = _unread_battery("off", enabled=False, release_state=ReleaseState.AUTO)
    coordinator = _unread_coordinator(off)
    snapshot = SystemSnapshot(grid_power_w=200, pv_power_w=0)
    unread = SlemsCoordinator._unread_battery_power_w
    # A short gap: it likely goes on like before.
    snapshot.unread_battery_power_w = unread(coordinator, snapshot, 100 + UNREAD_BATTERY_HOLD_S)
    assert snapshot.unread_battery_power_w == -800
    assert snapshot.house_power_w == 1000
    # Afterwards 0 W, but never unknown.
    snapshot.unread_battery_power_w = unread(coordinator, snapshot, 101 + UNREAD_BATTERY_HOLD_S)
    assert snapshot.unread_battery_power_w == 0
    assert snapshot.house_power_w == 200
    off.measured_at = None
    assert unread(coordinator, snapshot, 100) == 0
    off.measured_at = 100.0
    # It regulates on its own: its power is unknown (repair issue, see test_problems).
    assert SlemsCoordinator.unread_power_unknown(coordinator, off)
    off.release_pending_since = 150.0
    assert not SlemsCoordinator.unread_power_unknown(coordinator, off)
    off.release_pending_since = None
    off.enabled = True
    assert not SlemsCoordinator.unread_power_unknown(coordinator, off)


def test_planning_powers_of_a_full_or_blocked_battery() -> None:
    from types import SimpleNamespace

    from custom_components.slems.battery_limits import PowerLimits
    from custom_components.slems.coordinator import SlemsCoordinator

    def battery(battery_id: str) -> SimpleNamespace:
        return SimpleNamespace(
            subentry_id=battery_id,
            plannable=True,
            capacity_wh=5000.0,
            driver=SimpleNamespace(capabilities=SimpleNamespace(controllable=True)),
            limits=SimpleNamespace(min_soc_pct=10.0, max_soc_pct=100.0),
            efficiency=SimpleNamespace(one_way=0.95),
            delivery=SimpleNamespace(bms_full=False),
            # Right now: the full one takes nothing, the other is blocked by its SoC window.
            power_limits=PowerLimits(charge_w=0.0, discharge_w=2500.0),
        )

    coordinator = SlemsCoordinator.__new__(SlemsCoordinator)
    coordinator.batteries = [battery("full"), battery("blocked")]
    coordinator.full_charge_battery = None
    coordinator._power_limits = lambda battery, telemetry, use_soc_window=True, plan=False: (
        PowerLimits(charge_w=0.0, discharge_w=2500.0) if use_soc_window else PowerLimits(2500.0, 2500.0)
    )
    snapshot = SimpleNamespace(
        batteries={"full": SimpleNamespace(soc_pct=100.0), "blocked": SimpleNamespace(soc_pct=95.0)}
    )
    now = coordinator._battery_group(snapshot)
    planning = coordinator._battery_group(snapshot, planning=True)
    assert now.max_charge_w == 0.0
    assert planning.max_charge_w == 5000.0 and planning.max_discharge_w == 5000.0
    assert planning.soc_pct == now.soc_pct and planning.all_full == now.all_full


def test_grid_target_samples_the_target_aimed_at() -> None:
    from types import SimpleNamespace

    from custom_components.slems.allocation import Allocation, Strategy
    from custom_components.slems.const import OperatingMode
    from custom_components.slems.controller import ControlStatus
    from custom_components.slems.coordinator import ControlSettings, SlemsCoordinator
    from custom_components.slems.learning import GridTargetLearner

    coordinator = SlemsCoordinator.__new__(SlemsCoordinator)
    coordinator.grid_targets = GridTargetLearner()
    coordinator.controller = SimpleNamespace(status=ControlStatus.ACTIVE)
    settings = ControlSettings(operating_mode=OperatingMode.ACTIVE, discharge_grid_target_w=50.0)
    battery = SimpleNamespace(max_charge_w=2500.0, max_discharge_w=2500.0)
    # The filtered grid power counts (a short load pulse in the raw value does not).
    snapshot = SimpleNamespace(grid_power_w=900.0, grid_power_filtered_w=0.0)

    # Discharging with the maximum grid export at 0 W: the batteries aim at
    # 0 W, the grid at 0 W is no deviation.
    discharge = Allocation(strategy=Strategy.SELF_CONSUMPTION, battery_power_w=-500.0)
    coordinator._learn_grid_target(snapshot, discharge, battery, settings, 0.0)
    assert list(coordinator.grid_targets.discharge) == [0.0]
    coordinator._learn_grid_target(snapshot, discharge, battery, settings, 5000.0)
    assert list(coordinator.grid_targets.discharge) == [0.0, 50.0]

    # Grid friendly charging holds the batteries back on purpose.
    charge = Allocation(strategy=Strategy.GRID_FRIENDLY, battery_power_w=500.0)
    coordinator._learn_grid_target(snapshot, charge, battery, settings, 5000.0)
    assert not coordinator.grid_targets.charge

    # Without a filtered grid power: nothing.
    coordinator._learn_grid_target(SimpleNamespace(grid_power_w=0.0, grid_power_filtered_w=None), discharge, battery, settings, 5000.0)
    assert len(coordinator.grid_targets.discharge) == 2


def test_run_costs_follow_the_outdoor_temperature_and_the_surplus() -> None:
    from datetime import datetime, timedelta
    from types import SimpleNamespace

    import pytest
    from homeassistant.util import dt as dt_util

    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.learning import OutdoorPowerLearner
    from custom_components.slems.tariff import Side

    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))
    now = datetime(2026, 10, 10, 10, 0, tzinfo=dt_util.get_default_time_zone())
    end = now + timedelta(hours=6)
    quarters = [now + timedelta(minutes=15 * i) for i in range(24)]
    # Air source heat pump: 3000 W at −5 °C, 2000 W at 15 °C.
    learner = OutdoorPowerLearner(runs=[(t, 2750.0 - 50 * t) for t in (-5, 0, 5, 10, 15, 15)])

    def prices(wall_now, until, side=Side.IMPORT, **_):
        return {q: 30.0 if side is Side.IMPORT else 8.0 for q in quarters}

    fake = SimpleNamespace(
        _import_prices=prices,
        outdoor_power={"hp": learner},
        forecaster=SimpleNamespace(
            forecast_temperatures={now + timedelta(hours=h): (0.0 if h < 3 else 10.0) for h in range(6)}
        ),
    )
    consumer = SimpleNamespace(subentry_id="hp")
    # 15:00: a forecast surplus of 1000 W (consumption below the PV).
    consumption = SimpleNamespace(total={now + timedelta(hours=h): (-1000.0 if h == 5 else 500.0) for h in range(6)})
    costs = SlemsCoordinator._run_prices(fake, consumer, 2500.0, now, end, None, consumption)
    assert costs[now] == pytest.approx(30 * 2750 / 2500)  # cold morning: more power
    assert costs[now + timedelta(hours=3)] == pytest.approx(30 * 2250 / 2500)  # warmer afternoon
    # The surplus covers 1000 W at the feed-in credit.
    assert costs[now + timedelta(hours=5)] == pytest.approx((1250 * 30 + 1000 * 8) / 2500)
    # A weather forecast without the hour that runs: the next one counts for
    # it, so it is not compared at the nominal power with the others.
    del fake.forecaster.forecast_temperatures[now]
    costs = SlemsCoordinator._run_prices(fake, consumer, 2500.0, now, end, None, consumption)
    assert costs[now] == costs[now + timedelta(hours=1)] == pytest.approx(30 * 2750 / 2500)
    # Without a learned dependency the nominal power counts.
    fake.outdoor_power = {}
    assert SlemsCoordinator._run_prices(fake, consumer, 2500.0, now, end, None, consumption)[now] == pytest.approx(30)


def test_spot_credit_of_a_given_tariff() -> None:
    from types import SimpleNamespace

    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.tariff import Group, Role, Side, Tariff, TariffItem, Unit

    def tariff(unit: Unit) -> Tariff:
        return Tariff("T", Role.CURRENT, (TariffItem("Feed-in", Side.EXPORT, Group.ENERGY, unit, 0.0),), {})

    effective = SlemsCoordinator.battery_export_effective
    assert effective(SimpleNamespace(), tariff(Unit.SPOT))
    assert not effective(SimpleNamespace(), tariff(Unit.KWH))


def test_price_plan_in_the_executor_starts_a_control_cycle() -> None:
    import asyncio
    from functools import partial
    from types import MethodType, SimpleNamespace

    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.grid_charge import PlanTiming

    requests = []

    async def executor(job):
        return job()

    coordinator = SimpleNamespace(
        hass=SimpleNamespace(async_add_executor_job=executor),
        grid_charge_timing=PlanTiming(),
        _grid_charge_cache={},
        _grid_charge_last=None,
        _grid_charge_task=object(),
        controller=SimpleNamespace(request=lambda: requests.append(True)),
    )
    coordinator._store_grid_charge = MethodType(SlemsCoordinator._store_grid_charge, coordinator)
    plan = object()
    asyncio.run(SlemsCoordinator._async_grid_charge(coordinator, ("key",), partial(lambda: plan), 96))
    assert coordinator._grid_charge_last is plan
    assert coordinator._grid_charge_cache[("key",)][1] is plan
    assert coordinator._grid_charge_task is None
    assert coordinator.grid_charge_timing.plans == 1 and coordinator.grid_charge_timing.periods == 96
    assert requests == [True]


def test_price_plan_is_kept_while_the_learned_efficiency_moves_in_its_last_digits() -> None:
    from dataclasses import replace

    from custom_components.slems.coordinator import _plan_key_battery
    from custom_components.slems.grid_charge import ChargeBattery

    battery = ChargeBattery(15360, 3640.0, 1843.2, 15360, 7500, 7500, 0.91466, 1.0)
    key = _plan_key_battery(battery, 153.6)
    # The next reading of the energy counters and a little less stored energy.
    assert _plan_key_battery(replace(battery, stored_wh=3625.0, efficiency=0.91471), 153.6) == key
    # A step of the stored energy or another efficiency: a new plan.
    assert _plan_key_battery(replace(battery, stored_wh=3500.0), 153.6) != key
    assert _plan_key_battery(replace(battery, efficiency=0.90), 153.6) != key


def test_release_leaves_a_paused_battery_alone() -> None:
    import asyncio
    from types import SimpleNamespace

    from custom_components.slems.coordinator import SlemsCoordinator

    released = []

    async def release_control() -> None:
        released.append(True)

    battery = SimpleNamespace(
        name="Venus",
        driver=SimpleNamespace(capabilities=SimpleNamespace(controllable=True), release_control=release_control),
        communication_paused=True,
        release_pending_since=None,
        trial=None,
    )
    coordinator = SlemsCoordinator.__new__(SlemsCoordinator)
    # E.g. switching to "Observe only" while the battery is paused: no connection.
    assert asyncio.run(coordinator.async_release_battery(battery)) is True
    assert released == []
    assert battery.release_pending_since is None
    battery.communication_paused = False
    assert asyncio.run(coordinator.async_release_battery(battery)) is True
    assert released == [True]


def test_battery_with_own_pv_counts_its_modules_as_pv() -> None:
    from custom_components.slems.coordinator import SlemsCoordinator

    coordinator = SimpleNamespace(_pv_power_w=lambda: 2000.0)
    snapshot = SystemSnapshot(
        grid_power_w=-300,
        batteries={
            # 600 W from the modules, 200 W into the house: charging 400 W.
            "plug_in": BatteryTelemetry(soc_pct=50, power_w=400, ac_power_w=400, pv_w=600, output_w=200),
            "venus": BatteryTelemetry(soc_pct=50, power_w=1000),
        },
    )
    SlemsCoordinator._set_pv_power(coordinator, snapshot)
    assert snapshot.pv_power_w == 2600
    assert snapshot.own_pv_power_w == 600
    # house = grid + other PV + output - other batteries
    assert snapshot.house_power_w == -300 + 2000 + 200 - 1000
    assert snapshot.batteries["plug_in"].connection_power_w == -200
    assert snapshot.batteries["venus"].connection_power_w == 1000


def test_pv_unknown_without_pv_systems_and_own_pv() -> None:
    from custom_components.slems.coordinator import SlemsCoordinator

    snapshot = SystemSnapshot(batteries={"venus": BatteryTelemetry(soc_pct=50, power_w=0)})
    SlemsCoordinator._set_pv_power(SimpleNamespace(_pv_power_w=lambda: None), snapshot)
    assert snapshot.pv_power_w is None
    snapshot.batteries["plug_in"] = BatteryTelemetry(soc_pct=50, ac_power_w=0, pv_w=0, output_w=0)
    SlemsCoordinator._set_pv_power(SimpleNamespace(_pv_power_w=lambda: None), snapshot)
    assert snapshot.pv_power_w == 0


def test_unread_battery_with_own_pv_keeps_only_its_output() -> None:
    from custom_components.slems.coordinator import SlemsCoordinator

    battery = _unread_battery("plug_in")
    # Last read: 600 W PV, 200 W output (charging 400 W).
    battery.measured_power_w, battery.measured_pv_w = 400.0, 600.0
    snapshot = SystemSnapshot(grid_power_w=100, pv_power_w=0)
    snapshot.unread_battery_power_w = SlemsCoordinator._unread_battery_power_w(
        _unread_coordinator(battery), snapshot, 100
    )
    # Its PV is missing from the PV sum, so only the output counts.
    assert snapshot.unread_battery_power_w == -200
    assert snapshot.house_power_w == 300


def _plug_in(subentry_id: str, *, passes_pv_through: bool = False, controls_output: bool = True) -> SimpleNamespace:
    from custom_components.slems.battery_limits import PowerLimits
    from custom_components.slems.drivers.base import BatteryCapabilities

    states = []
    driver = SimpleNamespace(
        capabilities=BatteryCapabilities(
            capacity_wh=2240,
            max_charge_power_w=1800,
            max_discharge_power_w=800,
            controllable=True,
            own_pv=True,
            ac_charge=False,
            max_output_w=800,
            passes_pv_through=passes_pv_through,
            controls_output=controls_output,
        ),
        set_own_pv_state=lambda **kw: states.append(kw),
        own_pv_available_w=lambda pv_w: pv_w,
        states=states,
    )
    return SimpleNamespace(
        subentry_id=subentry_id,
        participating=True,
        driver=driver,
        delivery=SimpleNamespace(bms_full=False),
        power_limits=PowerLimits(600, 200),
    )


def test_batteries_with_own_pv_curtail_for_the_feed_in_cap() -> None:
    from custom_components.slems.allocation import Allocation, CapControl, Strategy
    from custom_components.slems.battery_distribution import Distribution
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.own_pv import CurtailControl

    first, full = _plug_in("first"), _plug_in("full", passes_pv_through=True)
    coordinator = SimpleNamespace(
        batteries=[first, full],
        _curtail=CurtailControl(),
        _own_pv_at_top=SlemsCoordinator._own_pv_at_top,
    )
    snapshot = SystemSnapshot(
        grid_power_filtered_w=-1100,
        batteries={
            "first": BatteryTelemetry(soc_pct=60, ac_power_w=200, pv_w=600, output_w=400),
            # Full and passing its PV through: it cannot curtail.
            "full": BatteryTelemetry(soc_pct=100, ac_power_w=0, pv_w=500, output_w=500),
        },
    )
    snapshot.distribution = Distribution({"first": 200.0, "full": 0.0}, ())
    allocation = Allocation(Strategy.FEED_IN_CAP, cap_excess_w=500)
    cap = CapControl(limit_w=700, margin_w=100)
    SlemsCoordinator._own_pv_control(coordinator, snapshot, allocation, cap, controller_cycle=True)
    # A fifth of the export above 600 W, within the 400 W the first one can curtail.
    assert snapshot.own_pv_curtail_w == pytest.approx(100)
    assert first.driver.states[-1] == {"at_top": False, "curtail_w": pytest.approx(100)}
    assert full.driver.states[-1] == {"at_top": True, "curtail_w": 0}
    # A slow update keeps the curtailment of the controller.
    SlemsCoordinator._own_pv_control(coordinator, snapshot, Allocation(Strategy.IDLE), None, controller_cycle=False)
    assert snapshot.own_pv_curtail_w == pytest.approx(100)


def test_a_hybrid_inverter_controlled_at_its_battery_does_not_curtail() -> None:
    from custom_components.slems.allocation import Allocation, CapControl, Strategy
    from custom_components.slems.battery_distribution import Distribution
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.own_pv import CurtailControl

    hybrid = _plug_in("hybrid", passes_pv_through=True, controls_output=False)
    coordinator = SimpleNamespace(
        batteries=[hybrid],
        _curtail=CurtailControl(),
        _own_pv_at_top=SlemsCoordinator._own_pv_at_top,
    )
    snapshot = SystemSnapshot(
        grid_power_filtered_w=-1100,
        batteries={"hybrid": BatteryTelemetry(soc_pct=60, ac_power_w=200, pv_w=600, output_w=400)},
    )
    snapshot.distribution = Distribution({"hybrid": 200.0}, ())
    allocation = Allocation(Strategy.FEED_IN_CAP, cap_excess_w=500)
    SlemsCoordinator._own_pv_control(
        coordinator, snapshot, allocation, CapControl(limit_w=700, margin_w=100), controller_cycle=True
    )
    # Its set point is the battery: the PV is not counted as curtailable.
    assert snapshot.own_pv_curtail_w == 0
    assert hybrid.driver.states[-1] == {"at_top": False, "curtail_w": 0}


def test_delivery_counts_only_what_the_pv_read_allows() -> None:
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.const import OperatingMode

    battery = _plug_in("plug_in")
    observed = []
    battery.delivery = SimpleNamespace(
        tick=lambda now: None,
        observe=lambda now, commanded, *args: observed.append(commanded),
    )
    battery.leaving_until = None
    coordinator = SimpleNamespace(
        settings=SimpleNamespace(operating_mode=OperatingMode.ACTIVE),
        controller=SimpleNamespace(command_state=lambda battery_id: (500.0, 0.0)),
    )
    # A cloud: 500 W commanded, only 120 W of PV left.
    telemetry = BatteryTelemetry(soc_pct=50, ac_power_w=120, pv_w=120, output_w=0)
    SlemsCoordinator._check_delivery(coordinator, battery, telemetry, 100.0)
    assert observed == [120]


def test_pv_correction_counts_own_pv_only_with_a_forecast() -> None:
    from custom_components.slems.coordinator import SlemsCoordinator

    coordinator = SimpleNamespace(
        batteries=[
            SimpleNamespace(subentry_id="with", own_pv_forecast_entry="forecast"),
            SimpleNamespace(subentry_id="without", own_pv_forecast_entry=None),
        ]
    )
    snapshot = SystemSnapshot(
        pv_power_w=3000,
        batteries={
            "with": BatteryTelemetry(soc_pct=50, ac_power_w=0, pv_w=400, output_w=400),
            "without": BatteryTelemetry(soc_pct=50, ac_power_w=0, pv_w=600, output_w=600),
        },
    )
    assert SlemsCoordinator._forecast_pv_power_w(coordinator, snapshot) == 2400


def _probe_coordinator(battery):
    from types import SimpleNamespace

    from custom_components.slems.const import OperatingMode
    from custom_components.slems.controller import ControlStatus
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.response import BatteryResponses
    from custom_components.slems.response_probe import QuietWatch

    coordinator = SlemsCoordinator.__new__(SlemsCoordinator)
    coordinator.batteries = [battery]
    coordinator.settings = SimpleNamespace(operating_mode=OperatingMode.ACTIVE, feed_in_cap=False)
    coordinator.controller = SimpleNamespace(
        status=ControlStatus.ACTIVE,
        battery_responses=BatteryResponses(),
        latest_command=lambda _id: 800.0,
        last_battery_change=lambda: None,
        last_consumer_command=lambda: None,
        request=lambda: None,
        meter=SimpleNamespace(interval_s=0.48),
    )
    coordinator._probe_quiet = QuietWatch()
    coordinator._store = SimpleNamespace(async_delay_save=lambda *_args: None)
    coordinator.phase_model = SimpleNamespace(devices=())
    return coordinator


def _probe_battery():
    from types import SimpleNamespace

    from custom_components.slems.battery_limits import PowerLimits
    from custom_components.slems.response_probe import ProbeHints, ProbeRecord

    return SimpleNamespace(
        subentry_id="a",
        name="Venus",
        driver=SimpleNamespace(capabilities=SimpleNamespace(controllable=True), min_command_interval_s=0.0),
        plannable=True,
        leaving_until=None,
        self_test=None,
        balancing_requested=False,
        delivery=SimpleNamespace(bms_full=False, bms_stop_soc=None),
        power_limits=PowerLimits(2500.0, 2500.0),
        probe=None,
        probe_record=ProbeRecord(),
        probe_hints=ProbeHints(),
    )


def test_probe_step_starts_when_due_and_begins_once_the_grid_is_quiet() -> None:
    from custom_components.slems.response_probe import Stage

    battery = _probe_battery()
    coordinator = _probe_coordinator(battery)
    coordinator._update_probes(0.0)
    assert battery.probe is None
    battery.probe_record.check({"config": {"key": "a"}})
    # Due, but the battery stands still: no probe step that waits for it (it
    # would keep those of the other batteries from starting).
    running = coordinator.controller.latest_command
    for command in (None, 0.0):
        coordinator.controller.latest_command = lambda _id, command=command: command
        coordinator._update_probes(0.0)
        assert battery.probe is None
    coordinator.controller.latest_command = running
    coordinator._update_probes(0.0)
    assert battery.probe is not None and battery.probe.reason == "new"
    # Not quiet yet: nothing held.
    coordinator._advance_probe(battery, 1.0, -900.0)
    assert battery.probe.stage is Stage.WAIT and not coordinator.measurement_holds
    for k in range(25):
        coordinator._probe_quiet.add(k * 0.5, -900.0)
    coordinator._advance_probe(battery, 12.0, -900.0)
    # Surplus: 500 W more charging, the others held.
    assert battery.probe.stage is Stage.SETTLE and battery.probe.offset_w == 500.0
    assert coordinator.measurement_holds
    # Switched to simulation meanwhile: stopped, tried again after an hour.
    from custom_components.slems.const import OperatingMode

    coordinator.settings.operating_mode = OperatingMode.SIMULATION
    coordinator._advance_probe(battery, 12.5, None)
    assert battery.probe is None and battery.probe_record.failed == "not_active"
    assert battery.probe_record.due(battery.probe_record.tried_at + 10) is None


def test_finished_probe_step_feeds_the_learner_and_moved_too_early_asks_again() -> None:
    from custom_components.slems.response import OUTCOMES_KEPT
    from custom_components.slems.response_probe import ResponseProbe, Stage

    battery = _probe_battery()
    coordinator = _probe_coordinator(battery)
    probe = battery.probe = ResponseProbe("manual", 0.0)
    probe.measurements = [
        {"change_w": 500, "dead_s": 0.48, "arrived_s": 0.96},
        {"change_w": -500, "dead_s": 0.5, "arrived_s": 1.0},
        {"change_w": 500, "reason": "jump"},
    ]
    probe.result = "ok"
    probe.stage = Stage.DONE
    coordinator._advance_probe(battery, 50.0, None)
    assert battery.probe is None
    assert battery.probe_record.dead_time_s == 0.49
    assert coordinator.probe_dead_time_s("a") == 0.49
    assert coordinator.controller.battery_responses.learned("a") == 0.98
    assert battery.probe_record.arrived_s == 0.98 and battery.probe_record.meter_interval_s == 0.48
    # More than half of the last measurements dropped as too early: due again.
    responses = coordinator.controller.battery_responses
    responses._outcomes["a"].extend(["learned"] * (OUTCOMES_KEPT // 2 - 1) + ["early"] * (OUTCOMES_KEPT // 2 + 1))
    coordinator._update_probes(60.0)
    assert battery.probe is not None and battery.probe.reason == "early"
    assert responses.early_share("a") is None


def test_changed_firmware_drops_the_learned_response_times() -> None:
    from types import MethodType, SimpleNamespace

    from custom_components.slems.const import CONF_GRID_POWER_ENTITY

    battery = _probe_battery()
    battery.config_key = "k"
    battery.control_entity = None
    battery.device_info = {"ems_version": "148"}
    coordinator = _probe_coordinator(battery)
    coordinator.config_entry = SimpleNamespace(options={CONF_GRID_POWER_ENTITY: "sensor.grid"}, data={})
    coordinator._entity_versions = MethodType(lambda _self, _entity: {"sw_version": "1.0"}, coordinator)
    responses = coordinator.controller.battery_responses
    responses.add("step", "a", 0.9)
    coordinator._check_probe_fingerprint(battery)
    # The first fingerprint: a probe step is due, the learned times stay.
    assert battery.probe_record.requested == "new" and responses.learned("a") == 0.9
    battery.probe_record.requested = None
    coordinator._check_probe_fingerprint(battery)
    assert battery.probe_record.requested is None
    battery.device_info = {"ems_version": "150"}
    coordinator._check_probe_fingerprint(battery)
    assert battery.probe_record.requested == "firmware" and responses.learned("a") is None


def test_minimum_power_holds_back_a_small_charge_and_shows_it() -> None:
    from datetime import datetime, timezone
    from types import MethodType, SimpleNamespace

    from custom_components.slems.allocation import Allocation, Strategy
    from custom_components.slems.battery_distribution import BatteryDistributor, BatteryUnit
    from custom_components.slems.battery_limits import BatteryLimitSettings
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.min_power import LOW_MIN_SAMPLES, LowLossTable, MinPowerGate, Prices

    table = LowLossTable()
    for power, loss in {45: 38.0, 75: 40.0, 125: 42.0, 175: 44.0}.items():
        for _ in range(LOW_MIN_SAMPLES + 1):
            table.add(power, power - loss)
    battery = SimpleNamespace(
        subentry_id="a",
        self_test=None,
        probe=None,
        low_loss=table,
        limits=BatteryLimitSettings(),
        efficiency=SimpleNamespace(one_way=0.93),
    )
    coordinator = SlemsCoordinator.__new__(SlemsCoordinator)
    coordinator.batteries = [battery]
    coordinator.full_charge_battery = None
    coordinator._distributor = BatteryDistributor()
    coordinator._min_power_gate = MinPowerGate()
    coordinator.min_power_thresholds = {}
    coordinator.controller = SimpleNamespace(battery_start_response_s=lambda _id: 2.7)
    coordinator._prices_now = MethodType(lambda _self, _now: Prices(19.8, 7.0), coordinator)
    units = [BatteryUnit(battery_id="a", soc_pct=50.0, max_charge_w=2500.0, max_discharge_w=2500.0)]
    settings = SimpleNamespace(grid_targets_no_import=True)
    now = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)

    allocation = Allocation(strategy=Strategy.BATTERY_PRIORITY, battery_power_w=50.0)
    gate = coordinator._apply_min_power(allocation, units, 0.0, settings, now, 0.0)
    assert gate.suppressed and allocation.battery_power_w == 0
    assert allocation.strategy is Strategy.BELOW_MIN_POWER
    charge_w, discharge_w = coordinator.min_power_thresholds["a"]
    assert 55 <= charge_w <= 75 and discharge_w is None  # no import wanted
    # Strategies that set their power themselves are not held back.
    allocation = Allocation(strategy=Strategy.FEED_IN_CAP, battery_power_w=50.0)
    assert coordinator._apply_min_power(allocation, units, 0.0, settings, now, 0.0) is None
    assert allocation.battery_power_w == 50
    # Mode off: no threshold.
    battery.limits.min_power_mode = "off"
    allocation = Allocation(strategy=Strategy.BATTERY_PRIORITY, battery_power_w=50.0)
    assert not coordinator._apply_min_power(allocation, units, 0.0, settings, now, 0.0).suppressed


def test_the_diagnostics_show_the_response_measurements() -> None:
    from custom_components.slems.diagnostics import _response_samples
    from custom_components.slems.response import BatteryResponses

    responses = BatteryResponses()
    responses.restore_samples({"step": {"v3": [14.97, 15.123, 14.8]}, "reversal": {"v1": [1.76]}})
    coordinator = SimpleNamespace(
        batteries=[SimpleNamespace(subentry_id="v1", name="Venus 1"), SimpleNamespace(subentry_id="v3", name="Venus 3")],
        controller=SimpleNamespace(battery_responses=responses),
    )
    assert _response_samples(coordinator) == {
        "Venus 3": {"step": [14.97, 15.12, 14.8]},
        "Venus 1": {"reversal": [1.76]},
    }


def test_saves_requested_every_cycle_do_not_postpone_the_pending_save(monkeypatch) -> None:
    from custom_components.slems import coordinator as module
    from custom_components.slems.coordinator import SlemsCoordinator

    clock = [1000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])
    calls: list[float] = []
    coordinator = SlemsCoordinator.__new__(SlemsCoordinator)
    coordinator._save_due = None
    coordinator._store = SimpleNamespace(async_delay_save=lambda _func, delay: calls.append(delay))

    coordinator._schedule_save(600)
    for _ in range(5):
        clock[0] += 1
        coordinator._schedule_save(600)
    assert calls == [600]
    # A sooner save replaces the pending one.
    coordinator._schedule_save(5)
    assert calls == [600, 5]
    clock[0] += 3
    coordinator._schedule_save(600)
    assert calls == [600, 5]
    # Once the pending save is done, the next request schedules a new one.
    clock[0] += 3
    coordinator._schedule_save(600)
    assert calls == [600, 5, 600]


def test_protection_charge_starts_well_below_the_minimum_and_ends_at_it() -> None:
    from custom_components.slems.coordinator import PROTECT_CHARGE_W, SlemsCoordinator

    def venus(subentry_id: str, ac_charge: bool = True) -> SimpleNamespace:
        return SimpleNamespace(
            subentry_id=subentry_id, name=subentry_id, participating=True, plannable=True,
            driver=SimpleNamespace(capabilities=SimpleNamespace(controllable=True, ac_charge=ac_charge)),
            limits=SimpleNamespace(min_soc_pct=12.0),
        )

    coordinator = SimpleNamespace(
        batteries=[venus("a"), venus("b"), venus("c", ac_charge=False)], protect_charging=frozenset()
    )

    def power(**socs: float) -> float:
        snapshot = SimpleNamespace(
            batteries={key: SimpleNamespace(soc_pct=soc) for key, soc in socs.items()}
        )
        return SlemsCoordinator._protect_charge_w(coordinator, snapshot)

    # Below the minimum, but not yet 3 % below: nothing.
    assert power(a=10.0, b=12.5, c=5.0) == 0
    assert coordinator.protect_charging == frozenset()
    assert power(a=9.0, b=12.5, c=5.0) == PROTECT_CHARGE_W
    assert coordinator.protect_charging == {"a"}
    # Goes on above the start until the minimum is reached.
    assert power(a=11.5, b=12.5, c=5.0) == PROTECT_CHARGE_W
    assert power(a=12.0, b=8.0, c=5.0) == PROTECT_CHARGE_W
    assert coordinator.protect_charging == {"b"}
    assert power(a=12.0, b=12.0, c=5.0) == 0


def test_debug_log_names_soc_and_states_only_when_they_change(caplog) -> None:
    from custom_components.slems.coordinator import SlemsCoordinator

    battery = SimpleNamespace(name="Venus", logged_state=None)

    def log(soc: float, power: float) -> None:
        telemetry = BatteryTelemetry(
            soc_pct=soc, power_w=power, extra={"bms_soc": 12, "inverter_state": "standby", "rs485_control": True}
        )
        SlemsCoordinator._log_battery_state(battery, telemetry)

    log(7.1, 0)
    assert battery.logged_state is None  # no debug log: nothing kept
    caplog.set_level("DEBUG", logger="custom_components.slems.coordinator")
    log(7.1, 0)
    log(7.1, -11)  # the power alone does not count
    log(7.0, -11)
    lines = [r.getMessage() for r in caplog.records]
    assert lines == [
        "Battery Venus: SoC 7.1 % (BMS register 12 %), inverter state standby, RS485 control True",
        "Battery Venus: SoC 7.0 % (BMS register 12 %), inverter state standby, RS485 control True",
    ]


def test_shutdown_releases_and_closes_once(monkeypatch) -> None:
    import asyncio

    from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

    from custom_components.slems.const import OperatingMode
    from custom_components.slems.coordinator import SlemsCoordinator

    async def nothing(*_args) -> None:
        return None

    calls: list[str] = []

    async def release(_batteries) -> None:
        calls.append("release")

    async def close() -> None:
        calls.append("close")

    monkeypatch.setattr(DataUpdateCoordinator, "async_shutdown", nothing)
    store = SimpleNamespace(async_save=nothing)
    coordinator = SlemsCoordinator.__new__(SlemsCoordinator)
    coordinator.__dict__.update(
        _shut_down=False,
        controller=SimpleNamespace(shutdown=lambda: None, async_release=release),
        market_prices=SimpleNamespace(async_stop=nothing),
        _quarters_store=store,
        _pv_forecast_log_store=store,
        _control_history_store=store,
        _store=store,
        _quarters_to_store=lambda: {},
        pv_forecast_log=SimpleNamespace(as_dict=lambda: {}),
        control_history=SimpleNamespace(as_dict=lambda: {}),
        _data_to_store=lambda: {},
        settings=SimpleNamespace(operating_mode=OperatingMode.ACTIVE),
        batteries=[SimpleNamespace(name="Venus", release_pending_since=None, driver=SimpleNamespace(close=close))],
    )

    async def unload() -> None:
        # The unload of the entry, then Home Assistant's own call.
        await coordinator.async_shutdown()
        await coordinator.async_shutdown()

    asyncio.run(unload())
    assert calls == ["release", "close"]


def test_the_update_keeps_all_the_controller_planned() -> None:
    """In active mode the update takes over what the controller's plan set in
    the snapshot, itself or in a method it hands the snapshot to: a value
    left out is empty until the next control cycle."""
    planned: set[str] = set()
    seen: set[str] = set()
    methods = ["plan"]
    while methods:
        name = methods.pop()
        if name in seen or not inspect.isfunction(method := getattr(SlemsCoordinator, name, None)):
            continue
        seen.add(name)
        source = inspect.getsource(method)
        planned.update(re.findall(r"snapshot\.(\w+) = ", source))
        methods += re.findall(r"self\.(\w+)\(\s*snapshot\b", source)
    update = inspect.getsource(SlemsCoordinator._async_update_data)
    kept = update[update.index("keep showing its latest result") : update.index("setattr(snapshot, name")]
    assert {"grid_charge", "own_pv_curtail_w"} <= planned
    assert planned <= set(re.findall(r'"(\w+)"', kept))
