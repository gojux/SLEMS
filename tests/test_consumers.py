"""Tests for consumer state and the resting of consumers with a cycling thermostat."""

import time

import pytest
from dataclasses import replace
from types import SimpleNamespace

from custom_components.slems.const import ConsumerType, ControlMode
from custom_components.slems.consumers import ConsumerConfig, ConsumerState, RuntimeTracker, read_consumer_state
from custom_components.slems.controller import RealTimeController


def consumer(block_entity: str | None = None, cycles: bool = False) -> ConsumerConfig:
    return ConsumerConfig(
        subentry_id="rod",
        name="Heating rod",
        consumer_type=ConsumerType.HEATING_ROD,
        power_entity_id="sensor.rod_power",
        energy_entity_id="sensor.rod_energy",
        included_in_meter=True,
        control_mode=ControlMode.POWER,
        control_entity_id="number.rod_power",
        nominal_power_w=None,
        min_power_w=0,
        max_power_w=3000,
        block_entity_id=block_entity,
        priority=1,
        thermostat_cycles=cycles,
    )


def wallbox(**changes) -> ConsumerConfig:
    config = ConsumerConfig(
        subentry_id="wallbox",
        name="Wallbox",
        consumer_type=ConsumerType.WALLBOX,
        power_entity_id="sensor.wallbox_power",
        energy_entity_id="sensor.wallbox_energy",
        included_in_meter=True,
        control_mode=ControlMode.CURRENT,
        control_entity_id="number.wallbox_current",
        nominal_power_w=None,
        min_power_w=None,
        max_power_w=None,
        block_entity_id=None,
        priority=5,
    ).with_phases(3)
    return replace(config, **changes)


def hass_with(states: dict[str, str]):
    return SimpleNamespace(
        states=SimpleNamespace(
            get=lambda entity_id: (
                SimpleNamespace(state=states[entity_id], attributes={})
                if entity_id in states
                else None
            )
        )
    )


def test_water_heater_is_blocked_in_mode_off() -> None:
    config = consumer("water_heater.rod")
    assert read_consumer_state(hass_with({"water_heater.rod": "off"}), config).blocked
    assert not read_consumer_state(hass_with({"water_heater.rod": "electric"}), config).blocked
    switch = consumer("switch.rod_lock")
    assert read_consumer_state(hass_with({"switch.rod_lock": "on"}), switch).blocked


def test_resting_instead_of_saturation() -> None:
    controller = RealTimeController.__new__(RealTimeController)
    controller._consumer_commands = {"rod": (2000.0, 0.0)}
    controller._low_since = {}
    controller._resting = set()
    controller._saturated_until = {}
    controller.consumer_response = {}

    def snapshot(power_w: float):
        return SimpleNamespace(consumers={"rod": ConsumerState(power_w=power_w)})

    controller._check_resting("rod", snapshot(0), 100.0)
    assert "rod" not in controller.resting  # just stopped
    controller._check_resting("rod", snapshot(0), 131.0)  # > 2 x default response time
    assert "rod" in controller.resting
    assert not controller.saturated
    controller._check_resting("rod", snapshot(1900), 140.0)
    assert "rod" not in controller.resting


def test_resting_consumer_is_seen_at_its_command() -> None:
    controller = RealTimeController.__new__(RealTimeController)
    controller._consumer_commands = {"rod": (2000.0, 0.0)}
    controller._consumer_before = {"rod": 2000.0}
    controller._resting = set()
    controller.consumer_response = {}
    controller.consumer_grid_response = {}
    controller.battery_response = SimpleNamespace(value=5.0)
    assert controller.consumer_power_seen("rod", 0.0, 200.0) == 0.0
    # Resting: a restart the grid meter shows before the rod's own sensor
    # is no new house load.
    controller._resting = {"rod"}
    assert controller.consumer_power_seen("rod", 0.0, 200.0) == 2000.0


def test_command_kept_for_the_learners_while_saturated() -> None:
    controller = RealTimeController.__new__(RealTimeController)
    controller._consumer_commands = {"rod": (2000.0, 0.0)}
    controller._device_commands = {"rod": 2000.0}
    controller._saturated_until = {}
    controller.consumer_response = {}
    # The thermostat switched off: saturated, the next command is planned anew,
    # but the set point stays on the device.
    snapshot = SimpleNamespace(consumers={"rod": ConsumerState(power_w=0.0)})
    controller._check_saturation("rod", snapshot, time.monotonic())
    assert "rod" in controller.saturated
    assert "rod" not in controller._consumer_commands
    assert controller.consumer_command("rod") == 2000.0


def test_no_saturation_while_the_device_starts() -> None:
    from custom_components.slems.response import DirectionalResponse

    controller = RealTimeController.__new__(RealTimeController)
    controller._saturated_until = {}
    learner = DirectionalResponse(10.0, 100)
    learner.on.response_s = 120.0  # learned start delay of 2 minutes
    learner.off.response_s = 3.0
    controller.consumer_response = {"rod": learner}
    now = time.monotonic()
    snapshot = SimpleNamespace(consumers={"rod": ConsumerState(power_w=0.0)})
    # 90 s after switching on it still starts: not saturated.
    controller._consumer_commands = {"rod": (300.0, now - 90)}
    controller._check_saturation("rod", snapshot, now)
    assert "rod" not in controller.saturated
    # After 1.5 x the start delay it counts as saturated.
    controller._consumer_commands = {"rod": (300.0, now - 190)}
    controller._check_saturation("rod", snapshot, now)
    assert "rod" in controller.saturated


def test_avoid_cycling_starts_only_with_lasting_surplus_and_bridges_dips() -> None:
    from custom_components.slems.consumers import AVOID_CYCLING_BRIDGE_S, cycling_holds

    def surplus(value: float):
        return lambda seconds: value

    # Off: the forecast surplus of the next run decides.
    assert cycling_holds(False, 300, 0.0, None, 500, surplus(250), 1800)[1] is True
    assert cycling_holds(False, 300, 0.0, None, 500, surplus(400), 1800)[1] is False
    # Running with enough surplus: nothing to hold.
    assert cycling_holds(True, 300, 0.0, None, 450, None, 1800) == (False, False, None)
    # A dip: kept on, remembered since when.
    keep_on, _, since = cycling_holds(True, 300, 100.0, None, 120, None, 1800)
    assert keep_on and since == 100.0
    keep_on, _, since = cycling_holds(True, 300, 100.0 + AVOID_CYCLING_BRIDGE_S - 1, since, 120, None, 1800)
    assert keep_on
    # Longer than the bridge: let go.
    keep_on, _, _ = cycling_holds(True, 300, 100.0 + AVOID_CYCLING_BRIDGE_S + 1, since, 120, None, 1800)
    assert not keep_on
    # Drawing nothing (a release whose heat pump finished its run): no run to
    # keep. Held, it was saturated and, with the source "surplus only", let go
    # again every 50 s until the bridge ended.
    keep_on, _, since = cycling_holds(True, 2800, 100.0, None, 1100, None, 1800, drawing=False)
    assert not keep_on and since == 100.0


def test_saturation_ends_when_the_consumer_draws_again() -> None:
    controller = RealTimeController.__new__(RealTimeController)
    controller._device_commands = {"rod": 2000.0}
    controller._saturated_until = {"rod": time.monotonic() + 900}
    requested = []
    controller.request = lambda: requested.append(True)

    def snapshot(power_w: float):
        return SimpleNamespace(consumers={"rod": ConsumerState(power_w=power_w)})

    controller._check_drawing_again("rod", snapshot(300.0))
    assert "rod" in controller.saturated
    # The thermostat switched on again: controlled again at once.
    controller._check_drawing_again("rod", snapshot(1900.0))
    assert "rod" not in controller.saturated
    assert requested


def test_observed_thermostat_cycling_applies_without_learned_values() -> None:
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.learning import ConsumerLearner

    learner = ConsumerLearner.from_dict({"powers": [2500] * 40, "cycles": 2})
    coordinator = SimpleNamespace(consumer_learners={"rod": learner}, consumer_learning=set())
    effective = SlemsCoordinator.effective_consumer(coordinator, consumer())
    assert effective.thermostat_cycles
    # The learned power is used only with the learned values switched on, and
    # only for planning: the commanded maximum stays as configured.
    assert effective.nominal_power_w is None
    assert SlemsCoordinator._full_power_w(effective) == 3000
    coordinator.consumer_learning = {"rod"}
    effective = SlemsCoordinator.effective_consumer(coordinator, consumer())
    assert effective.max_power_w == 3000
    assert SlemsCoordinator._full_power_w(effective) == 2500


def test_nothing_is_planned_for_a_consumer_with_its_control_off() -> None:
    from datetime import datetime

    from homeassistant.util import dt as dt_util

    from custom_components.slems.consumer_targets import TargetSettings, TargetType
    from custom_components.slems.coordinator import SlemsCoordinator

    coordinator = SimpleNamespace(
        consumers=[consumer()],
        effective_consumer=lambda c: c,
        consumer_targets={"rod": TargetSettings(type=TargetType.TEMPERATURE)},
        target_energy_estimate={"rod": 6000.0},
        consumer_control_disabled={"rod"},
        settings=SimpleNamespace(feed_in_cap=False),
    )
    snapshot = SimpleNamespace(consumption_forecast=None, consumers={})
    SlemsCoordinator._target_states(coordinator, snapshot, None, None, None, datetime(2026, 10, 4, 9, 0, tzinfo=dt_util.UTC))
    assert coordinator.target_states == {}
    assert coordinator.target_load == {}
    assert coordinator.target_demands == []


def test_release_is_published_without_a_service_call() -> None:
    import asyncio

    release = ConsumerConfig(
        subentry_id="boiler",
        name="Boiler",
        consumer_type=ConsumerType.OTHER,
        power_entity_id="sensor.boiler_power",
        energy_entity_id="sensor.boiler_energy",
        included_in_meter=True,
        control_mode=ControlMode.RELEASE,
        control_entity_id=None,
        nominal_power_w=1500,
        min_power_w=None,
        max_power_w=None,
        block_entity_id=None,
        priority=1,
    )
    controller = RealTimeController.__new__(RealTimeController)
    controller._coordinator = SimpleNamespace(consumers=[release], effective_consumer=lambda c: c)
    controller._consumer_commands = {}
    controller._consumer_before = {}
    controller._device_commands = {}
    controller._low_since = {}
    controller._resting = set()
    controller._saturated_until = {}
    controller._drawing_since = {}
    controller._running_on_its_own = set()
    controller.consumer_response = {}
    controller.consumer_grid_response = {}
    controller.battery_response = SimpleNamespace(value=5.0)
    controller._last_grid_w = 0.0

    async def no_call(*args, **kwargs):
        raise AssertionError("a release calls no service")

    controller._call = no_call
    controller._hass = None
    snapshot = SimpleNamespace(
        allocation=SimpleNamespace(consumer_power_w={"boiler": 1500.0}),
        consumers={"boiler": ConsumerState()},
        saturated=frozenset(),
        is_controllable_now=lambda subentry_id: True,
    )
    asyncio.run(controller._async_apply_consumers(snapshot))
    assert controller.consumer_command("boiler") == 1500


def test_heat_pump_power_counts_for_the_control_only_in_hot_water_mode() -> None:
    from dataclasses import replace

    heat_pump = replace(
        consumer(),
        consumer_type=ConsumerType.HEAT_PUMP,
        power_entity_id="sensor.hp_power",
        control_mode=ControlMode.RELEASE,
        control_entity_id=None,
        mode_entity_id="sensor.hp_status",
        hot_water_states=("hot_water",),
    )
    assert heat_pump.hot_water_release
    heating = read_consumer_state(hass_with({"sensor.hp_power": "1800", "sensor.hp_status": "heating_mode"}), heat_pump)
    assert heating.power_w == 0
    assert heating.total_power_w == 1800
    hot_water = read_consumer_state(hass_with({"sensor.hp_power": "2400", "sensor.hp_status": "hot_water"}), heat_pump)
    assert hot_water.power_w == hot_water.total_power_w == 2400
    # Without a mode it is not known to heat hot water.
    unknown = read_consumer_state(hass_with({"sensor.hp_power": "2400"}), heat_pump)
    assert unknown.power_w == 0


def test_water_heater_as_storage_temperature() -> None:
    from custom_components.slems.consumers import storage_temperature_c

    def hass(attributes: dict, unit: str = "°C"):
        heater = SimpleNamespace(state="heat_pump", attributes=attributes)
        return SimpleNamespace(
            states=SimpleNamespace(get=lambda entity_id: heater if entity_id == "water_heater.dhw" else None),
            config=SimpleNamespace(units=SimpleNamespace(temperature_unit=unit)),
        )

    assert storage_temperature_c(hass({"current_temperature": 48.5}), "water_heater.dhw") == 48.5
    assert storage_temperature_c(hass({"current_temperature": 68}, "°F"), "water_heater.dhw") == 20
    for attributes in ({}, {"current_temperature": None}, {"current_temperature": float("nan")}):
        assert storage_temperature_c(hass(attributes), "water_heater.dhw") is None
    assert storage_temperature_c(hass({}), "water_heater.other") is None


def test_saturation_ends_when_the_target_is_met_or_waiting() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetState
    from custom_components.slems.consumers import RuntimeTracker
    from custom_components.slems.coordinator import SlemsCoordinator

    ended: list[str] = []
    runtime = RuntimeTracker()
    config = replace(consumer(), min_on_s=5400.0)
    runtime.update("rod", True, 0.0)
    coordinator = SimpleNamespace(
        consumers=[config],
        controller=SimpleNamespace(saturated=frozenset({"rod"}), end_saturation=ended.append),
        _runtime=runtime,
        target_states={},
        _waits_without_surplus=lambda consumer, available_w: False,
    )
    end = SlemsCoordinator._end_needless_saturation
    for mode in (TargetMode.SURPLUS, TargetMode.FORCED, TargetMode.NONE):
        coordinator.target_states = {"rod": TargetState(mode)}
        end(coordinator, 6000.0)
    assert ended == []
    # Met, but still within its minimum runtime.
    coordinator.target_states = {"rod": TargetState(TargetMode.DONE)}
    end(coordinator, 5000.0)
    assert ended == []
    end(coordinator, 6000.0)
    coordinator.target_states = {"rod": TargetState(TargetMode.WAITING)}
    end(coordinator, 6000.0)
    assert ended == ["rod", "rod"]


def test_end_saturation_controls_the_consumer_again() -> None:
    controller = RealTimeController.__new__(RealTimeController)
    controller._saturated_until = {"rod": time.monotonic() + 900}
    requested: list[bool] = []
    controller.request = lambda: requested.append(True)
    assert controller.saturated == frozenset({"rod"})
    controller.end_saturation("rod")
    assert controller.saturated == frozenset()
    controller.end_saturation("rod")
    assert requested == [True]


def _release_coordinator(settings, mode=None):
    from custom_components.slems.consumer_targets import TargetMode, TargetProgress, TargetState
    from custom_components.slems.consumers import RuntimeTracker

    runtime = RuntimeTracker()
    return SimpleNamespace(
        consumer_targets={"rod": settings},
        target_progress={"rod": TargetProgress()},
        target_states={"rod": TargetState(mode or TargetMode.SURPLUS)},
        target_energy_wh={},
        _runtime=runtime,
        _short_since={},
        _full_power_w=lambda consumer: 1200.0,
    )


def test_release_window_keeps_the_release_open() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetSettings
    from custom_components.slems.coordinator import SlemsCoordinator

    release = replace(consumer(), control_mode=ControlMode.RELEASE)
    coordinator = _release_coordinator(TargetSettings(release_window_min=150))
    holds = SlemsCoordinator._window_holds
    # Off: nothing to hold.
    assert not holds(coordinator, release, 0.0, TargetMode.SURPLUS)
    coordinator._runtime.update("rod", True, 0.0)
    assert holds(coordinator, release, 8000.0, TargetMode.SURPLUS)
    assert holds(coordinator, release, 8000.0, TargetMode.NONE)
    assert not holds(coordinator, release, 9000.0, TargetMode.SURPLUS)
    # Met or waiting for its period: no longer held.
    assert not holds(coordinator, release, 60.0, TargetMode.DONE)
    assert not holds(coordinator, release, 60.0, TargetMode.WAITING)
    # Only for a release, and only with a window.
    assert not holds(coordinator, consumer(), 60.0, TargetMode.SURPLUS)
    coordinator.consumer_targets["rod"].release_window_min = 0
    assert not holds(coordinator, release, 60.0, TargetMode.SURPLUS)


def test_minimum_runtime_of_a_release_counts_from_the_start_of_its_device() -> None:
    release = replace(consumer(), control_mode=ControlMode.RELEASE, min_on_s=3600.0)
    tracker = RuntimeTracker()
    tracker.update("rod", True, 0.0)
    # Not started: only for the time its start needs, not a whole minimum runtime.
    tracker.note_running("rod", False, 300.0)
    assert tracker.must_stay_on(release, 300.0)
    assert not tracker.must_stay_on(release, 600.0)
    # A short minimum runtime limits that time.
    assert not tracker.must_stay_on(replace(release, min_on_s=120.0), 300.0)
    # Started late: the whole minimum runtime from then on.
    tracker.note_running("rod", True, 900.0)
    tracker.note_running("rod", False, 1000.0)
    tracker.note_running("rod", True, 1100.0)
    assert tracker.must_stay_on(release, 4400.0)
    assert not tracker.must_stay_on(release, 4500.0)
    # Closed and opened again: a new start counts.
    tracker.update("rod", False, 5000.0)
    tracker.note_running("rod", True, 5100.0)
    tracker.update("rod", True, 6000.0)
    assert tracker.must_stay_on(release, 6500.0)
    assert not tracker.must_stay_on(release, 6600.0)
    # Other consumers count from when SLEMS switched them on.
    switched = replace(consumer(), min_on_s=3600.0)
    assert tracker.must_stay_on(switched, 9500.0)
    assert not tracker.must_stay_on(switched, 9600.0)


def test_release_window_with_surplus_only_keeps_a_run_but_starts_none() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetSettings, TargetSource
    from custom_components.slems.coordinator import SlemsCoordinator

    release = replace(consumer(), control_mode=ControlMode.RELEASE)
    coordinator = _release_coordinator(TargetSettings(release_window_min=150, source=TargetSource.SURPLUS))
    coordinator._runtime.update("rod", True, 0.0)
    holds = SlemsCoordinator._window_holds
    # Running: kept. Not started yet: not held, it closes without surplus.
    assert holds(coordinator, release, 60.0, TargetMode.SURPLUS, 800.0)
    assert not holds(coordinator, release, 60.0, TargetMode.SURPLUS, 0.0)
    # Power unknown: kept; without a target it has no source to follow.
    assert holds(coordinator, release, 60.0, TargetMode.SURPLUS, None)
    assert holds(coordinator, release, 60.0, TargetMode.NONE, 0.0)
    # With a source beyond the surplus it waits.
    coordinator.consumer_targets["rod"].source = TargetSource.GRID
    assert holds(coordinator, release, 60.0, TargetMode.SURPLUS, 0.0)


def test_saturated_release_with_surplus_only_closes_without_surplus() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetSettings, TargetSource, TargetState
    from custom_components.slems.coordinator import SlemsCoordinator

    release = replace(consumer(), control_mode=ControlMode.RELEASE, nominal_power_w=2000)

    def ended(source: TargetSource, available_w: float | None) -> list[str]:
        calls: list[str] = []
        coordinator = SimpleNamespace(
            consumers=[release],
            target_states={"rod": TargetState(TargetMode.SURPLUS)},
            controller=SimpleNamespace(saturated=frozenset({"rod"}), end_saturation=calls.append),
            consumer_targets={"rod": TargetSettings(source=source)},
            effective_consumer=lambda c: c,
            _full_power_w=SlemsCoordinator._full_power_w,
            _runtime=RuntimeTracker(),
        )
        coordinator._waits_without_surplus = lambda c, w: SlemsCoordinator._waits_without_surplus(coordinator, c, w)
        SlemsCoordinator._end_needless_saturation(coordinator, 0.0, available_w)
        return calls

    assert ended(TargetSource.SURPLUS, 1000.0) == ["rod"]
    # Enough surplus, or not known, or allowed to wait without it: still waiting.
    assert ended(TargetSource.SURPLUS, 2500.0) == []
    assert ended(TargetSource.SURPLUS, None) == []
    assert ended(TargetSource.GRID, 1000.0) == []


def test_avoiding_short_runs_with_a_temperature_target_needs_the_charge_only() -> None:
    from custom_components.slems.const import TargetType
    from custom_components.slems.consumer_targets import TargetMode, TargetSettings
    from custom_components.slems.coordinator import SlemsCoordinator

    config = replace(consumer(), control_mode=ControlMode.RELEASE, avoid_cycling=True, min_on_s=5400.0)
    coordinator = _release_coordinator(TargetSettings(type=TargetType.TEMPERATURE))
    runs: list[float] = []

    def run_surplus(run_s: float) -> float:
        runs.append(run_s)
        return 2000.0

    holds = SlemsCoordinator._cycling_holds
    # Energy to the target not known: the minimum runtime.
    holds(coordinator, config, 0.0, TargetMode.SURPLUS, 0.0, run_surplus)
    # 1.2 kWh at 1200 W: one hour.
    coordinator.target_energy_wh["rod"] = 1200.0
    holds(coordinator, config, 0.0, TargetMode.SURPLUS, 0.0, run_surplus)
    # More than the minimum runtime: the minimum runtime.
    coordinator.target_energy_wh["rod"] = 3000.0
    holds(coordinator, config, 0.0, TargetMode.SURPLUS, 0.0, run_surplus)
    assert runs == [5400.0, 3600.0, 5400.0]
    # The window before the forced run opens without surplus.
    assert holds(coordinator, config, 0.0, TargetMode.WINDOW, 0.0, run_surplus) == (False, False)


def test_surplus_window_is_kept_once_open_and_releases() -> None:
    from datetime import datetime, timedelta

    from homeassistant.util import dt as dt_util

    from custom_components.slems.const import SurplusWindow, TargetSource, TargetType
    from custom_components.slems.consumer_targets import TargetMode, TargetSettings, TargetState
    from custom_components.slems.coordinator import SlemsCoordinator

    zone = dt_util.get_default_time_zone()
    day = datetime(2026, 10, 12, tzinfo=zone)
    release = replace(consumer(), control_mode=ControlMode.RELEASE)
    settings = TargetSettings(
        type=TargetType.TEMPERATURE,
        source=TargetSource.GRID,
        surplus_window=SurplusWindow.RELEASE,
        release_window_min=120,
    )
    coordinator = SimpleNamespace(surplus_windows={}, _surplus_window_cover={}, target_energy_wh={"rod": 2800.0})
    state = TargetState(TargetMode.SURPLUS, end=day.replace(hour=15, minute=30))
    plan = SlemsCoordinator._surplus_window
    surplus = {day.replace(hour=12): 3000.0}

    def at(hour: int, minute: int = 0, forecast=surplus, current=settings):
        return plan(
            coordinator, release, current, state, day.replace(hour=hour, minute=minute),
            hourly_surplus=forecast, power_w=2800.0,
        )

    # Planned 11:00–13:00, before it the mode unchanged.
    assert at(9).mode is TargetMode.SURPLUS
    assert coordinator.surplus_windows["rod"][:2] == (day.replace(hour=11), day.replace(hour=13))
    # Open from 11:00; kept while open although the forecast moved.
    assert at(10, 45).mode is TargetMode.SURPLUS
    assert at(11, 15).mode is TargetMode.PLANNED
    later = {day.replace(hour=14): 3000.0}
    assert at(12, forecast=later).mode is TargetMode.PLANNED
    assert coordinator.surplus_windows["rod"][0] == day.replace(hour=11)
    # The source "surplus only": shown, not released without surplus.
    assert at(11, 15, current=replace(settings, source=TargetSource.SURPLUS)).mode is TargetMode.SURPLUS
    assert coordinator.surplus_windows["rod"][0] == day.replace(hour=11)
    # Off: no window.
    assert at(12, current=replace(settings, surplus_window=SurplusWindow.OFF)).mode is TargetMode.SURPLUS
    assert "rod" not in coordinator.surplus_windows


def test_surplus_window_counts_what_runs_on_after_it_closes() -> None:
    from datetime import datetime

    from homeassistant.util import dt as dt_util

    from custom_components.slems.const import SurplusWindow, TargetType
    from custom_components.slems.consumer_targets import TargetMode, TargetSettings, TargetState
    from custom_components.slems.coordinator import SlemsCoordinator

    day = datetime(2026, 10, 12, tzinfo=dt_util.get_default_time_zone())
    settings = TargetSettings(type=TargetType.TEMPERATURE, surplus_window=SurplusWindow.RELEASE, release_window_min=120)
    state = TargetState(TargetMode.SURPLUS, end=day.replace(hour=15, minute=30))
    # A run of 2 h at 2.8 kW, with the surplus only from 10:00 to 12:00.
    surplus = {day.replace(hour=10): 3000.0, day.replace(hour=11): 3000.0}

    def planned(config):
        coordinator = SimpleNamespace(surplus_windows={}, _surplus_window_cover={}, target_energy_wh={"rod": 5600.0})
        SlemsCoordinator._surplus_window(
            coordinator, config, settings, state, day.replace(hour=9), hourly_surplus=surplus, power_w=2800.0
        )
        return tuple(moment.hour + moment.minute / 60 for moment in coordinator.surplus_windows["rod"][:2])

    release = replace(consumer(), control_mode=ControlMode.RELEASE)
    # Without a minimum runtime it ends with the window.
    assert planned(release) == (10, 12)
    assert planned(replace(release, min_on_s=3600.0)) == (9.5, 11.5)
    # A hot water charge goes on until it ends.
    assert planned(replace(release, mode_entity_id="sensor.status")) == (9, 11)


def test_consumer_found_running_after_a_start_counts_as_on() -> None:
    tracker = RuntimeTracker()
    tracker.adopt_running("pump", 100.0)
    assert tracker.is_on("pump")
    assert tracker.on_for("pump", 160.0) == 60.0
    # A state SLEMS knows is kept: switched off by SLEMS stays off.
    tracker.update("rod", False, 100.0)
    tracker.adopt_running("rod", 200.0)
    assert not tracker.is_on("rod")


def running_on_its_own_controller(command: tuple[float, float] | None) -> RealTimeController:
    controller = RealTimeController.__new__(RealTimeController)
    controller._consumer_commands = {"rod": command} if command is not None else {}
    controller._device_commands = {"rod": 0.0}
    controller._drawing_since = {}
    controller._running_on_its_own = set()
    controller._consumer_before = {}
    controller.consumer_response = {}
    controller.consumer_grid_response = {}
    controller.request = lambda: None
    return controller


def drawing(power_w: float | None):
    return SimpleNamespace(consumers={"rod": ConsumerState(power_w=power_w)})


def test_consumer_switched_off_that_keeps_drawing_runs_on_its_own() -> None:
    # Released heat pump started by hand after its release closed long ago.
    controller = running_on_its_own_controller((0.0, 0.0))
    assert not controller._check_running_on_its_own("rod", 0.0, drawing(1200.0), 5000.0)
    assert not controller._check_running_on_its_own("rod", 0.0, drawing(1200.0), 5009.0)
    assert controller._check_running_on_its_own("rod", 0.0, drawing(1200.0), 5011.0)
    assert "rod" in controller.running_on_its_own


def test_running_on_its_own_waits_until_switching_off_shows_at_the_meter() -> None:
    from custom_components.slems.response import DirectionalResponse

    controller = running_on_its_own_controller((0.0, 1000.0))
    learner = DirectionalResponse(10.0)
    learner.off.response_s = 60.0
    controller.consumer_grid_response = {"rod": learner}
    # Just switched off: still stopping (1.5 x the learned 60 s at the meter).
    controller._check_running_on_its_own("rod", 0.0, drawing(1200.0), 1000.0)
    assert not controller._check_running_on_its_own("rod", 0.0, drawing(1200.0), 1080.0)
    assert controller._check_running_on_its_own("rod", 0.0, drawing(1200.0), 1091.0)


def test_no_running_on_its_own_while_commanded_or_drawing_little() -> None:
    controller = running_on_its_own_controller((2000.0, 0.0))
    controller._check_running_on_its_own("rod", 2000.0, drawing(1200.0), 5000.0)
    assert not controller._check_running_on_its_own("rod", 2000.0, drawing(1200.0), 6000.0)
    controller = running_on_its_own_controller((0.0, 0.0))
    controller._check_running_on_its_own("rod", 0.0, drawing(50.0), 5000.0)
    assert not controller._check_running_on_its_own("rod", 0.0, drawing(50.0), 6000.0)
    # Planned on now: drawing is expected.
    controller._check_running_on_its_own("rod", 1500.0, drawing(1200.0), 5000.0)
    assert not controller._check_running_on_its_own("rod", 1500.0, drawing(1200.0), 6000.0)
    assert not controller.running_on_its_own


def test_switch_found_off_without_command_can_run_on_its_own() -> None:
    controller = running_on_its_own_controller(None)
    controller._check_running_on_its_own("rod", 0.0, drawing(1200.0), 5000.0)
    assert controller._check_running_on_its_own("rod", 0.0, drawing(1200.0), 5011.0)


def test_consumer_counts_at_most_with_its_command_when_switched_off_or_turned_down() -> None:
    # Switched off, still stopping or started by hand: house load.
    controller = running_on_its_own_controller((0.0, 1000.0))
    controller._consumer_before = {"rod": 1200.0}
    assert controller.consumer_power_counted("rod", 1200.0) == 0.0
    controller._consumer_before = {"rod": 0.0}
    assert controller.consumer_power_counted("rod", 1200.0) == 0.0
    # Turned down: counted at its command until it draws less.
    controller = running_on_its_own_controller((1000.0, 1000.0))
    controller._consumer_before = {"rod": 3000.0}
    assert controller.consumer_power_counted("rod", 3000.0) == 1000.0
    assert controller.consumer_power_counted("rod", 800.0) == 800.0
    # Turned up: as the meter shows it (the start still on its way).
    controller._consumer_before = {"rod": 500.0}
    assert controller.consumer_power_counted("rod", 500.0) == 500.0
    assert controller.consumer_power_counted("rod", 1100.0) == 1100.0
    # A switch found off gets no command, only its set point.
    controller = running_on_its_own_controller(None)
    assert controller.consumer_power_counted("rod", 1200.0) == 0.0
    controller._device_commands = {}
    assert controller.consumer_power_counted("rod", 1200.0) == 1200.0


def test_running_on_its_own_ends_when_the_consumer_draws_less() -> None:
    controller = running_on_its_own_controller((0.0, 0.0))
    controller._running_on_its_own = {"rod"}
    controller._check_stopped("rod", drawing(1100.0))
    assert "rod" in controller.running_on_its_own
    controller._check_stopped("rod", drawing(20.0))
    assert not controller.running_on_its_own


def test_consumer_running_on_its_own_is_not_controllable() -> None:
    from custom_components.slems.coordinator import SystemSnapshot

    snapshot = SystemSnapshot(
        consumer_configs={"rod": consumer()},
        consumers={"rod": ConsumerState(power_w=1200.0)},
    )
    assert snapshot.is_controllable_now("rod")
    assert snapshot.controlled_consumer_power_w() == 1200.0
    snapshot = replace(snapshot, running_on_its_own=frozenset({"rod"}))
    assert not snapshot.is_controllable_now("rod")
    assert snapshot.controlled_consumer_power_w() == 0.0


def test_wallbox_reads_the_car() -> None:
    config = wallbox(vehicle_soc_entity_id="sensor.car_soc", plugged_entity_id="binary_sensor.car_connected")
    state = read_consumer_state(hass_with({"sensor.car_soc": "62.4", "binary_sensor.car_connected": "on"}), config)
    assert state.vehicle_soc_pct == 62.4 and state.plugged and not state.unplugged
    state = read_consumer_state(hass_with({"sensor.car_soc": "unknown", "binary_sensor.car_connected": "off"}), config)
    assert state.vehicle_soc_pct is None and state.unplugged
    # Unknown or out of range: neither plugged in nor unplugged.
    state = read_consumer_state(hass_with({"sensor.car_soc": "180", "binary_sensor.car_connected": "unavailable"}), config)
    assert state.vehicle_soc_pct is None and state.plugged is None and not state.unplugged
    # The car state of a wallbox with the states that mean plugged in.
    car_state = wallbox(plugged_entity_id="sensor.goe_car", plugged_states=("Charging", "WaitCar", "Complete"))
    assert read_consumer_state(hass_with({"sensor.goe_car": "Complete"}), car_state).plugged
    assert read_consumer_state(hass_with({"sensor.goe_car": "Idle"}), car_state).unplugged
    # Without the entities nothing is known.
    assert read_consumer_state(hass_with({}), wallbox()).plugged is None


def test_wallbox_config_from_its_subentry() -> None:
    config = ConsumerConfig.from_subentry(
        "wallbox",
        "Wallbox",
        {
            "consumer_type": "wallbox",
            "power_entity": "sensor.wallbox_power",
            "energy_entity": "sensor.wallbox_energy",
            "included_in_meter": True,
            "control_mode": "current",
            "control_entity": "number.wallbox_current",
            "vehicle_soc_entity": "sensor.car_soc",
            "vehicle_capacity_kwh": 60.0,
            "plugged_entity": "sensor.goe_car",
            "plugged_states": ["Charging", "Complete"],
        },
    )
    assert config.vehicle_soc_entity_id == "sensor.car_soc" and config.vehicle_capacity_kwh == 60.0
    assert config.plugged_entity_id == "sensor.goe_car" and config.plugged_states == ("Charging", "Complete")


def test_wallbox_without_a_car_is_not_controllable() -> None:
    from custom_components.slems.coordinator import SystemSnapshot

    snapshot = SystemSnapshot(
        consumer_configs={"wallbox": wallbox()},
        consumers={"wallbox": ConsumerState(power_w=0.0, plugged=False)},
    )
    assert not snapshot.is_controllable_now("wallbox")
    snapshot = replace(snapshot, consumers={"wallbox": ConsumerState(power_w=0.0, plugged=True)})
    assert snapshot.is_controllable_now("wallbox")


def test_nothing_is_planned_for_a_wallbox_without_a_car() -> None:
    from datetime import datetime, time as clock

    from homeassistant.util import dt as dt_util

    from custom_components.slems.consumer_targets import TargetProgress, TargetSettings, TargetSource, TargetType
    from custom_components.slems.coordinator import SlemsCoordinator

    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))
    now = datetime(2026, 10, 4, 5, 0, tzinfo=dt_util.get_default_time_zone())
    config = wallbox()

    def plan(plugged: bool):
        coordinator = SimpleNamespace(
            consumers=[config],
            effective_consumer=lambda c: c,
            consumer_targets={
                "wallbox": TargetSettings(type=TargetType.ENERGY, energy_kwh=20.0, deadline=clock(7, 0), source=TargetSource.GRID)
            },
            target_progress={"wallbox": TargetProgress()},
            target_energy_estimate={"wallbox": 8000.0},
            consumer_control_disabled=set(),
            charge_now=set(),
            settings=SimpleNamespace(feed_in_cap=False),
            thermal_learners={},
            cooling_learners={},
            _full_power_w=lambda c: 11000.0,
            _target_wh_per_k=lambda settings, thermal: None,
            _price_window=lambda consumer, settings, state, wall_now, **kwargs: state,
            _surplus_window=lambda consumer, settings, state, wall_now, **kwargs: state,
            _log_target=lambda consumer, state, temperature: None,
            _room_below_limit=lambda consumer, control, consumption, pv_forecast: None,
            _warn_target_limit=lambda consumer, state, battery, idle: None,
            _keep_forced=lambda consumer, state, local_now, **kwargs: state,
            _await_start=lambda consumer, settings, state, temperature, local_now, **kwargs: (state, True),
        )
        snapshot = SimpleNamespace(
            consumption_forecast=None, consumers={"wallbox": ConsumerState(power_w=0.0, plugged=plugged)}
        )
        SlemsCoordinator._target_states(coordinator, snapshot, None, None, None, now)
        return coordinator

    plugged = plan(True)
    assert plugged.target_load and plugged.target_demands
    unplugged = plan(False)
    # The target is still shown, but nothing is planned for it.
    assert "wallbox" in unplugged.target_states
    assert unplugged.target_load == {} and unplugged.target_demands == []


def test_a_wallbox_run_is_planned_below_the_import_limit() -> None:
    from datetime import datetime, time as clock, timedelta

    from homeassistant.util import dt as dt_util

    from custom_components.slems.consumer_targets import TargetProgress, TargetSettings, TargetSource, TargetType
    from custom_components.slems.coordinator import SlemsCoordinator

    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))
    now = datetime(2026, 10, 4, 18, 0, tzinfo=dt_util.get_default_time_zone())
    deadline = now.replace(day=5, hour=7)
    config = wallbox()
    # The house draws 500 W all night.
    forecast = SimpleNamespace(total={now + timedelta(hours=hour): 500.0 for hour in range(14)}, heat_pump={})

    def plan(peak_shaving: bool, limit_in_effect: float | None = None):
        coordinator = SimpleNamespace(
            consumers=[config],
            effective_consumer=lambda c: c,
            consumer_targets={
                "wallbox": TargetSettings(type=TargetType.ENERGY, energy_kwh=20.0, deadline=clock(7, 0), source=TargetSource.GRID)
            },
            target_progress={"wallbox": TargetProgress(end=deadline)},
            target_energy_estimate={},
            consumer_control_disabled=set(),
            charge_now=set(),
            settings=SimpleNamespace(feed_in_cap=False, peak_shaving=peak_shaving, peak_shaving_grid_limit_w=6000.0),
            data=None if limit_in_effect is None else SimpleNamespace(peak_shaving_limit_w=limit_in_effect),
            thermal_learners={},
            cooling_learners={},
            _full_power_w=lambda c: 11000.0,
            _target_wh_per_k=lambda settings, thermal: None,
            _price_window=lambda consumer, settings, state, wall_now, **kwargs: state,
            _surplus_window=lambda consumer, settings, state, wall_now, **kwargs: state,
            _log_target=lambda consumer, state, temperature: None,
            _warn_target_limit=lambda consumer, state, battery, idle: None,
            _keep_forced=lambda consumer, state, local_now, **kwargs: state,
            _await_start=lambda consumer, settings, state, temperature, local_now, **kwargs: (state, True),
        )
        for name in ("_with_target_load", "_planning_peak_limit_w", "_room_below_limit"):
            setattr(coordinator, name, getattr(SlemsCoordinator, name).__get__(coordinator))
        snapshot = SimpleNamespace(
            consumption_forecast=forecast, consumers={"wallbox": ConsumerState(power_w=0.0, plugged=True)}
        )
        SlemsCoordinator._target_states(coordinator, snapshot, None, None, None, now)
        return coordinator

    # Without peak shaving: 20 kWh at 11 kW × 1.2 and 10 minutes before 07:00.
    free = plan(False)
    assert not free.target_states["wallbox"].limited
    assert free.target_states["wallbox"].latest_start == deadline - timedelta(hours=20 / 11 * 1.2, minutes=10)
    assert max(free.target_load.values()) == pytest.approx(11000.0)
    # A limit of 6 kW leaves 5.5 kW: the run starts earlier and is planned with that.
    limited = plan(True)
    target = limited.target_states["wallbox"]
    assert target.limited and target.short_wh == 0
    assert target.latest_start < free.target_states["wallbox"].latest_start - timedelta(hours=2)
    assert max(limited.target_load.values()) == pytest.approx(5500.0)
    assert sum(limited.target_load.values()) == pytest.approx(20000.0)
    # The limit in effect in the last plan counts, not the set one: 12 kW leave the full power.
    assert not plan(True, limit_in_effect=12000.0).target_states["wallbox"].limited


def test_a_run_planned_with_the_import_limit_takes_what_is_left_below_it() -> None:
    from custom_components.slems.const import CapMode, TargetSource
    from custom_components.slems.consumer_targets import TargetMode, TargetSettings, TargetState
    from custom_components.slems.coordinator import SlemsCoordinator

    config = replace(wallbox(), min_power_w=4140.0, max_power_w=11040.0)

    def forced_max_w(target: TargetState, available_w: float | None, limit_w: float | None = 5000.0):
        coordinator = SimpleNamespace(
            target_states={"wallbox": target},
            charge_now=set(),
            consumer_targets={"wallbox": TargetSettings(source=TargetSource.GRID)},
            cap_mode=lambda subentry_id: CapMode.NORMAL,
            _cycling_holds=lambda *args: (False, False),
            _window_holds=lambda *args: False,
            _runtime=SimpleNamespace(
                must_stay_on=lambda consumer, now: False,
                must_stay_off=lambda consumer, now: False,
                is_on=lambda subentry_id: True,
            ),
            _forced_limit_w=limit_w,
        )
        request = SlemsCoordinator._request(coordinator, config, 0.0, None, available_w)
        assert request.forced == (target.mode is TargetMode.FORCED)
        return request.forced_max_w

    planned = TargetState(TargetMode.FORCED, 12000.0, within_limit=True)
    # The house imports 600 W without the wallbox: 4.4 kW are left below 5 kW.
    assert forced_max_w(planned, -600.0) == pytest.approx(4400.0)
    # With 2 kW of PV surplus 7 kW are left.
    assert forced_max_w(planned, 2000.0) == pytest.approx(7000.0)
    # Less than its minimum power left: the minimum, which gives way in the allocation.
    assert forced_max_w(planned, -3000.0) == pytest.approx(4140.0)
    # Not planned with the limit, peak shaving off, or not forced: no cap.
    assert forced_max_w(TargetState(TargetMode.FORCED, 12000.0), -600.0) is None
    assert forced_max_w(planned, -600.0, limit_w=None) is None
    assert forced_max_w(TargetState(TargetMode.SURPLUS, 12000.0, within_limit=True), -600.0) is None


def test_a_forced_run_that_has_begun_stays_forced() -> None:
    from datetime import datetime, timedelta

    from homeassistant.util import dt as dt_util

    from custom_components.slems.consumer_targets import TargetMode, TargetState
    from custom_components.slems.coordinator import SlemsCoordinator

    now = datetime(2026, 10, 5, 4, 30, tzinfo=dt_util.UTC)
    end = now.replace(hour=7, minute=0)
    coordinator = SimpleNamespace(_forced_runs={})

    def keep(state, moment=now, can_force=True, idle=False, real=True):
        return SlemsCoordinator._keep_forced(
            coordinator, wallbox(), state, moment, can_force=can_force, idle=idle, real=real
        )

    def state(mode, missing=10000.0, latest=now, until=end):
        return TargetState(mode, missing, latest, until)

    # Not begun yet: the surplus stays the surplus.
    later = now + timedelta(minutes=20)
    assert keep(state(TargetMode.SURPLUS, latest=later)).mode is TargetMode.SURPLUS
    # Begun at 04:30. Charging moves the latest start later faster than the clock: still forced,
    # shown with the time it began.
    assert keep(state(TargetMode.FORCED)).mode is TargetMode.FORCED
    kept = keep(state(TargetMode.SURPLUS, missing=8000.0, latest=later), now + timedelta(minutes=10))
    assert kept.mode is TargetMode.FORCED and kept.latest_start == now
    # The simulation reads it without changing it.
    assert keep(state(TargetMode.SURPLUS, latest=later), real=False).mode is TargetMode.FORCED
    # The batteries cannot deliver right now: not forced, but again once they can.
    assert keep(state(TargetMode.SURPLUS, latest=later), can_force=False).mode is TargetMode.SURPLUS
    assert keep(state(TargetMode.BOOST, latest=later)).mode is TargetMode.FORCED
    # Reached: over, also for what comes after in the period.
    assert keep(state(TargetMode.DONE, missing=0.0)).mode is TargetMode.DONE
    assert keep(state(TargetMode.SURPLUS, latest=later)).mode is TargetMode.SURPLUS
    # The car is unplugged, or the next period has begun: over as well.
    keep(state(TargetMode.FORCED))
    assert keep(state(TargetMode.SURPLUS, latest=later), idle=True).mode is TargetMode.SURPLUS
    assert coordinator._forced_runs == {}
    keep(state(TargetMode.FORCED))
    next_end = end + timedelta(days=1)
    assert keep(state(TargetMode.SURPLUS, latest=later, until=next_end)).mode is TargetMode.SURPLUS
    assert coordinator._forced_runs == {}


def test_a_target_that_does_not_fit_below_the_import_limit_is_notified_once() -> None:
    from datetime import datetime

    from homeassistant.util import dt as dt_util

    from custom_components.slems.consumer_targets import TargetMode, TargetState
    from custom_components.slems.coordinator import SlemsCoordinator

    end = datetime(2026, 10, 5, 7, 0, tzinfo=dt_util.UTC)
    calls = []
    coordinator = SimpleNamespace(
        _limit_warned={},
        settings=SimpleNamespace(peak_shaving=True, peak_shaving_grid_limit_w=6000.0),
        data=None,
        hass=None,
        problems=SimpleNamespace(
            dismiss_target_limit=lambda subentry_id: calls.append("dismissed"),
            async_notify_target_limit=lambda subentry_id, name, short_wh, limit_w, deadline: (short_wh, limit_w),
        ),
        config_entry=SimpleNamespace(async_create_background_task=lambda hass, notified, name: calls.append(notified)),
    )
    coordinator._planning_peak_limit_w = SlemsCoordinator._planning_peak_limit_w.__get__(coordinator)

    def warn(state, battery=None, idle=False):
        SlemsCoordinator._warn_target_limit(coordinator, wallbox(), state, battery, idle)

    short = TargetState(TargetMode.FORCED, 22000.0, end, end, limited=True, short_wh=5440.0)
    battery = SimpleNamespace(soc_pct=60.0, min_soc_pct=10.0, capacity_wh=10000.0, charge_efficiency=0.9)
    # The batteries hold 4.5 kWh: less than 10 % of the rest is missing, nothing is said.
    warn(short, battery)
    assert calls == []
    warn(short)
    warn(short)
    assert calls == [(5440.0, 6000.0)]
    # It fits again (the batteries hold more than is short): dismissed.
    warn(short, SimpleNamespace(**{**vars(battery), "soc_pct": 90.0}))
    assert calls == [(5440.0, 6000.0), "dismissed"]
    # Short again, then the car is unplugged.
    warn(short)
    warn(short, idle=True)
    assert calls[2:] == [(5440.0, 6000.0), "dismissed"]
    # Nothing short: nothing is said, nothing to dismiss.
    warn(TargetState(TargetMode.SURPLUS, 22000.0, end, end, limited=True))
    assert len(calls) == 4


def test_a_heat_pump_charge_counts_once_in_the_expected_surplus() -> None:
    from datetime import datetime, time as clock

    from homeassistant.util import dt as dt_util

    from custom_components.slems.consumer_targets import TargetMode, TargetProgress, TargetSettings, TargetType
    from custom_components.slems.coordinator import SlemsCoordinator

    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))
    now = datetime(2026, 10, 4, 10, 0, tzinfo=dt_util.get_default_time_zone())
    noon = now.replace(hour=11)
    forecast = SimpleNamespace(total={noon: 2000.0}, heat_pump={noon: 2000.0})

    def mode(consumer_type: ConsumerType) -> TargetMode:
        config = replace(consumer(), consumer_type=consumer_type)
        coordinator = SimpleNamespace(
            consumers=[config],
            effective_consumer=lambda c: c,
            consumer_targets={
                "rod": TargetSettings(type=TargetType.ENERGY, energy_kwh=2.0, deadline=clock(16, 0), priority=True)
            },
            target_progress={"rod": TargetProgress(end=now.replace(hour=16))},
            target_energy_estimate={},
            consumer_control_disabled=set(),
            charge_now=set(),
            settings=SimpleNamespace(feed_in_cap=False),
            thermal_learners={},
            cooling_learners={},
            _full_power_w=lambda c: 2000.0,
            _target_wh_per_k=lambda settings, thermal: None,
            _price_window=lambda consumer, settings, state, wall_now, **kwargs: state,
            _surplus_window=lambda consumer, settings, state, wall_now, **kwargs: state,
            _log_target=lambda consumer, state, temperature: None,
            _room_below_limit=lambda consumer, control, consumption, pv_forecast: None,
            _warn_target_limit=lambda consumer, state, battery, idle: None,
            _keep_forced=lambda consumer, state, local_now, **kwargs: state,
            _await_start=lambda consumer, settings, state, temperature, local_now, **kwargs: (state, True),
        )
        snapshot = SimpleNamespace(consumption_forecast=forecast, consumers={"rod": ConsumerState(power_w=0.0)})
        SlemsCoordinator._target_states(coordinator, snapshot, None, {noon: 3000.0}, None, now)
        return coordinator.target_states["rod"].mode

    # 3 kWh PV: the 2 kWh of the heat pump forecast are the charge to plan, which fits.
    assert mode(ConsumerType.HEAT_PUMP) is TargetMode.SURPLUS
    # Another consumer's target comes on top of that consumption: 1 kWh is short.
    assert mode(ConsumerType.HEATING_ROD) is TargetMode.BOOST


def test_charging_now_ends_when_the_car_is_unplugged_or_charged() -> None:
    from custom_components.slems.consumer_targets import TargetSettings
    from custom_components.slems.coordinator import SlemsCoordinator

    config = wallbox()
    coordinator = SimpleNamespace(
        charge_now={"wallbox"},
        _charge_now_plugged=set(),
        consumer_targets={"wallbox": TargetSettings(charge_now_soc_pct=90.0)},
    )
    update = SlemsCoordinator._update_charge_now
    # Switched on before the car arrives: it waits for one.
    update(coordinator, config, ConsumerState(plugged=False))
    assert coordinator.charge_now == {"wallbox"}
    update(coordinator, config, ConsumerState(plugged=True, vehicle_soc_pct=60.0))
    assert coordinator.charge_now == {"wallbox"}
    # The car that was plugged in is unplugged.
    update(coordinator, config, ConsumerState(plugged=False))
    assert coordinator.charge_now == set() and coordinator._charge_now_plugged == set()
    # At the state of charge for it.
    coordinator.charge_now.add("wallbox")
    update(coordinator, config, ConsumerState(plugged=True, vehicle_soc_pct=90.0))
    assert coordinator.charge_now == set()


def test_charging_now_runs_at_full_power_also_with_a_met_target() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetSettings, TargetState
    from custom_components.slems.consumers import RuntimeTracker
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.const import CapMode

    config = wallbox(avoid_cycling=True)
    coordinator = SimpleNamespace(
        charge_now=set(),
        consumer_targets={"wallbox": TargetSettings()},
        target_states={"wallbox": TargetState(TargetMode.DONE)},
        _runtime=RuntimeTracker(),
        _cycling_holds=lambda *args: (False, False),
        _window_holds=lambda *args: False,
        cap_mode=lambda subentry_id: CapMode.NORMAL,
    )
    request = SlemsCoordinator._request
    assert request(coordinator, config, 0.0, None).must_stay_off
    coordinator.charge_now.add("wallbox")
    charging = request(coordinator, config, 0.0, SimpleNamespace(max_discharge_w=2000.0))
    assert charging.forced and not charging.must_stay_off and charging.forced_max_w is None


def test_charging_now_is_planned_up_to_its_state_of_charge() -> None:
    from datetime import datetime

    from homeassistant.util import dt as dt_util

    from custom_components.slems.consumer_targets import TargetSettings
    from custom_components.slems.coordinator import SlemsCoordinator

    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))
    now = datetime(2026, 10, 4, 18, 0, tzinfo=dt_util.get_default_time_zone())
    config = wallbox(vehicle_soc_entity_id="sensor.car_soc", vehicle_capacity_kwh=60.0)
    coordinator = SimpleNamespace(
        consumers=[config],
        effective_consumer=lambda c: c,
        consumer_targets={"wallbox": TargetSettings(charge_now_soc_pct=80.0)},
        target_energy_estimate={},
        consumer_control_disabled=set(),
        charge_now={"wallbox"},
        settings=SimpleNamespace(feed_in_cap=False),
        _full_power_w=lambda c: 11000.0,
    )
    snapshot = SimpleNamespace(
        consumption_forecast=None,
        consumers={"wallbox": ConsumerState(power_w=0.0, plugged=True, vehicle_soc_pct=50.0)},
    )
    SlemsCoordinator._target_states(coordinator, snapshot, None, None, None, now)
    # 30 % of 60 kWh with the charging losses: 20 kWh at 11 kW from 18:00.
    assert sum(coordinator.target_load.values()) == pytest.approx(20000.0)
    assert coordinator.target_load[now] == pytest.approx(11000.0)
    # Without a car nothing is planned.
    snapshot.consumers["wallbox"] = ConsumerState(power_w=0.0, plugged=False, vehicle_soc_pct=50.0)
    SlemsCoordinator._target_states(coordinator, snapshot, None, None, None, now)
    assert coordinator.target_load == {}


def test_vehicle_soc_of_zero_is_unknown() -> None:
    from homeassistant.core import State

    from custom_components.slems.consumers import vehicle_soc_pct

    assert vehicle_soc_pct(State("sensor.evcc_garage_vehicle_soc", "35.2")) == 35.2
    assert vehicle_soc_pct(State("sensor.evcc_garage_vehicle_soc", "100")) == 100
    # evcc clears it to 0 while the next car's is not read yet.
    assert vehicle_soc_pct(State("sensor.evcc_garage_vehicle_soc", "0")) is None
    assert vehicle_soc_pct(State("sensor.evcc_garage_vehicle_soc", "unknown")) is None
