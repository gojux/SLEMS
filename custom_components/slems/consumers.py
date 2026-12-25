"""Configured consumers and their measured state.

A consumer with current control (A) is planned in watts like a power
controlled one: its power range is the current range × voltage × the active
phases (fixed, or from a phases entity, e.g. of a wallbox or an evcc
loadpoint that switches between one and three phases itself). The planned
power is sent as whole amperes, rounded down so the charging stays within
the power planned for it, to a number entity or a select with ampere
options (the maximum current of an evcc loadpoint in ha-evcc).

A wallbox may know the car: its state of charge and battery capacity, and
whether a car is plugged in. Without a car it is not controlled and nothing
is planned for it, like a blocked consumer.

A heat pump with a hot water release (control mode release with an
operating mode entity) is controlled only while it heats hot water: its
power counts for the control only in the hot water states of its mode, the
heating stays an uncontrolled load (``total_power_w`` keeps the whole
measurement).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
import math
from typing import Any

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State

from .const import (
    CONF_BLOCK_ENTITY,
    CONF_CONSUMER_TYPE,
    CONF_CONTROL_ENTITY,
    CONF_CONTROL_MODE,
    CONF_ENERGY_ENTITY,
    CONF_HOT_WATER_STATES,
    CONF_INCLUDED_IN_METER,
    CONF_MAX_CURRENT_A,
    CONF_MAX_POWER_W,
    CONF_MODE_ENTITY,
    CONF_MIN_CURRENT_A,
    CONF_MIN_OFF_MINUTES,
    CONF_MIN_ON_MINUTES,
    CONF_MIN_POWER_W,
    CONF_NOMINAL_POWER_W,
    CONF_PHASES,
    CONF_PHASES_ENTITY,
    CONF_PLUGGED_ENTITY,
    CONF_PLUGGED_STATES,
    CONF_POWER_ENTITY,
    CONF_PRIORITY,
    CONF_SHOW_IN_FLOW,
    CONF_START_ENTITY,
    CONF_START_OFF,
    CONF_START_ON,
    CONF_SWITCH_DIFF_K,
    CONF_TEMPERATURE_2_ENTITY,
    CONF_TEMPERATURE_ENTITY,
    CONF_THERMOSTAT_CYCLES,
    CONF_AVOID_CYCLING,
    CONF_VEHICLE_CAPACITY_KWH,
    CONF_VEHICLE_SOC_ENTITY,
    CONF_VOLTAGE_V,
    DEFAULT_MAX_CURRENT_A,
    DEFAULT_MIN_CURRENT_A,
    DEFAULT_PHASES,
    DEFAULT_PRIORITY,
    DEFAULT_VOLTAGE_V,
    ConsumerType,
    ControlMode,
)
from .util import state_as_float, state_as_kwh, state_as_watts


@dataclass(frozen=True)
class ConsumerConfig:
    """Static configuration of one consumer (from its subentry)."""

    subentry_id: str
    name: str
    consumer_type: ConsumerType
    power_entity_id: str
    energy_entity_id: str
    # True if the consumer is behind the smart meter, i.e. already part of the
    # measured grid power.
    included_in_meter: bool
    control_mode: ControlMode
    control_entity_id: str | None
    # Switch consumers: power while on. Power consumers: set point range.
    nominal_power_w: int | None
    min_power_w: int | None
    max_power_w: int | None
    # The consumer must not be controlled while this entity is "on" (a
    # water heater: while its operation mode is "off").
    block_entity_id: str | None
    # 1 = highest priority.
    priority: int
    # Optional minimum runtime and minimum pause in seconds (0 = none).
    min_on_s: float = 0.0
    min_off_s: float = 0.0
    # Its own thermostat switches it on and off while it is commanded (e.g. a
    # heating rod that measures at the element): pauses are no saturation.
    thermostat_cycles: bool = False
    # Avoid short runs (see coordinator): start only when the expected surplus
    # lasts for a run, keep running through short dips.
    avoid_cycling: bool = False
    # Optional temperature sensors of its storage (a boiler); their mean is
    # used to learn how much energy it can still take (ThermalLearner).
    temperature_entity_ids: tuple[str, ...] = ()
    # Shown as a box in the energy flow of the dashboard.
    show_in_flow: bool = True
    # Current control: range (A), phases (fixed or from an entity), voltage.
    min_current_a: float = DEFAULT_MIN_CURRENT_A
    max_current_a: float = DEFAULT_MAX_CURRENT_A
    phases: int = DEFAULT_PHASES
    phases_entity_id: str | None = None
    voltage_v: float = DEFAULT_VOLTAGE_V
    # Optional start/stop entity (switch, or select with the on / off option).
    start_entity_id: str | None = None
    start_on: str | None = None
    start_off: str | None = None
    # Heat pump with a hot water release: operating mode and its hot water states.
    mode_entity_id: str | None = None
    hot_water_states: tuple[str, ...] = ()
    # Release with temperature sensors: switching differential (K) of its own
    # control (see consumer_targets), 0: none.
    switch_diff_k: float = 0.0
    # Wallbox: the car's state of charge (%) and battery capacity, and whether
    # one is plugged in (a binary sensor, or the states of a sensor / select
    # that mean plugged in).
    vehicle_soc_entity_id: str | None = None
    vehicle_capacity_kwh: float | None = None
    plugged_entity_id: str | None = None
    plugged_states: tuple[str, ...] = ()

    @property
    def controllable(self) -> bool:
        if self.control_mode is ControlMode.RELEASE:
            return True
        return self.control_mode is not ControlMode.NONE and bool(self.control_entity_id)

    @property
    def hot_water_release(self) -> bool:
        """A heat pump released only for its hot water charge."""
        return self.control_mode is ControlMode.RELEASE and self.mode_entity_id is not None

    def with_phases(self, phases: int) -> ConsumerConfig:
        """A current controlled consumer with ``phases`` active: its power range follows."""
        if self.control_mode is not ControlMode.CURRENT:
            return self
        return replace(
            self,
            phases=phases,
            min_power_w=round(self.min_current_a * self.voltage_v * phases),
            max_power_w=round(self.max_current_a * self.voltage_v * phases),
        )

    @classmethod
    def from_subentry(
        cls, subentry_id: str, title: str, data: Mapping[str, Any]
    ) -> ConsumerConfig:
        return cls(
            subentry_id=subentry_id,
            name=title,
            consumer_type=ConsumerType(data[CONF_CONSUMER_TYPE]),
            power_entity_id=data[CONF_POWER_ENTITY],
            energy_entity_id=data[CONF_ENERGY_ENTITY],
            included_in_meter=data[CONF_INCLUDED_IN_METER],
            control_mode=ControlMode(data[CONF_CONTROL_MODE]),
            control_entity_id=data.get(CONF_CONTROL_ENTITY),
            nominal_power_w=data.get(CONF_NOMINAL_POWER_W),
            min_power_w=data.get(CONF_MIN_POWER_W),
            max_power_w=data.get(CONF_MAX_POWER_W),
            block_entity_id=data.get(CONF_BLOCK_ENTITY),
            priority=data.get(CONF_PRIORITY, DEFAULT_PRIORITY),
            min_on_s=(data.get(CONF_MIN_ON_MINUTES) or 0) * 60,
            min_off_s=(data.get(CONF_MIN_OFF_MINUTES) or 0) * 60,
            thermostat_cycles=data.get(CONF_THERMOSTAT_CYCLES, False),
            avoid_cycling=data.get(CONF_AVOID_CYCLING, False),
            show_in_flow=data.get(CONF_SHOW_IN_FLOW, True),
            temperature_entity_ids=tuple(
                entity_id
                for entity_id in (data.get(CONF_TEMPERATURE_ENTITY), data.get(CONF_TEMPERATURE_2_ENTITY))
                if entity_id
            ),
            min_current_a=data.get(CONF_MIN_CURRENT_A, DEFAULT_MIN_CURRENT_A),
            max_current_a=data.get(CONF_MAX_CURRENT_A, DEFAULT_MAX_CURRENT_A),
            phases=int(data.get(CONF_PHASES, DEFAULT_PHASES)),
            phases_entity_id=data.get(CONF_PHASES_ENTITY),
            voltage_v=data.get(CONF_VOLTAGE_V, DEFAULT_VOLTAGE_V),
            start_entity_id=data.get(CONF_START_ENTITY),
            start_on=data.get(CONF_START_ON),
            start_off=data.get(CONF_START_OFF),
            mode_entity_id=(
                data.get(CONF_MODE_ENTITY) if data[CONF_CONTROL_MODE] == ControlMode.RELEASE else None
            ),
            hot_water_states=tuple(data.get(CONF_HOT_WATER_STATES) or ()),
            switch_diff_k=(
                float(data.get(CONF_SWITCH_DIFF_K) or 0.0)
                if data[CONF_CONTROL_MODE] == ControlMode.RELEASE
                and (data.get(CONF_TEMPERATURE_ENTITY) or data.get(CONF_TEMPERATURE_2_ENTITY))
                else 0.0
            ),
            vehicle_soc_entity_id=data.get(CONF_VEHICLE_SOC_ENTITY),
            vehicle_capacity_kwh=data.get(CONF_VEHICLE_CAPACITY_KWH),
            plugged_entity_id=data.get(CONF_PLUGGED_ENTITY),
            plugged_states=tuple(data.get(CONF_PLUGGED_STATES) or ()),
        ).with_phases(int(data.get(CONF_PHASES, DEFAULT_PHASES)))


def amps_for(power_w: float, voltage_v: float, phases: int) -> int:
    """Whole amperes for ``power_w``, rounded down (never above the planned power)."""
    if power_w <= 0 or voltage_v <= 0 or phases <= 0:
        return 0
    return math.floor(power_w / (voltage_v * phases) + 1e-6)


def current_option(state: State, amps: float) -> str | None:
    """Option of a select with ampere options: the highest not above ``amps``,
    else the lowest (None without numeric options)."""
    options: list[tuple[float, str]] = []
    for option in state.attributes.get("options", []):
        try:
            options.append((float(option), option))
        except (TypeError, ValueError):
            continue
    if not options:
        return None
    options.sort()
    below = [option for value, option in options if value <= amps + 1e-6]
    return below[-1] if below else options[0][1]


def active_phases(hass: HomeAssistant, consumer: ConsumerConfig) -> int:
    """Phases in use: from the phases entity (1-3), otherwise the configured number."""
    if consumer.phases_entity_id:
        value = state_as_float(hass.states.get(consumer.phases_entity_id))
        if value is not None and 1 <= round(value) <= 3:
            return round(value)
    return consumer.phases


@dataclass
class ConsumerState:
    """Measured state of one consumer. Unknown values are None."""

    power_w: float | None = None
    energy_kwh: float | None = None
    blocked: bool = False
    # Mean of its temperature sensors (°C); None without sensors or if one is unknown.
    temperature_c: float | None = None
    # Each sensor in the order of the configuration (None if unknown).
    temperatures_c: tuple[float | None, ...] = ()
    # The whole measured power; differs from ``power_w`` (the power that
    # counts for the control) only for a heat pump with a hot water release.
    total_power_w: float | None = None
    # Wallbox: the car's state of charge (%), and whether one is plugged in
    # (None without the entity or while it is unknown).
    vehicle_soc_pct: float | None = None
    plugged: bool | None = None

    @property
    def unplugged(self) -> bool:
        """No car at the wallbox: not controlled, nothing planned."""
        return self.plugged is False

    def __post_init__(self) -> None:
        if self.total_power_w is None:
            self.total_power_w = self.power_w


def read_consumer_state(hass: HomeAssistant, consumer: ConsumerConfig) -> ConsumerState:
    """Read the current state of a consumer from its entities."""
    blocked = False
    if consumer.block_entity_id:
        block_state = hass.states.get(consumer.block_entity_id)
        if block_state is None:
            blocked = False
        elif consumer.block_entity_id.startswith("water_heater."):
            blocked = block_state.state == STATE_OFF
        else:
            blocked = block_state.state == STATE_ON
    temperatures = [storage_temperature_c(hass, e) for e in consumer.temperature_entity_ids]
    measured = state_as_watts(hass.states.get(consumer.power_entity_id))
    power = measured
    if consumer.hot_water_release and measured is not None:
        mode = hass.states.get(consumer.mode_entity_id)
        if mode is None or mode.state not in consumer.hot_water_states:
            power = 0.0
    return ConsumerState(
        power_w=power,
        total_power_w=measured,
        energy_kwh=state_as_kwh(hass.states.get(consumer.energy_entity_id)),
        blocked=blocked,
        temperature_c=(
            sum(temperatures) / len(temperatures)
            if temperatures and None not in temperatures
            else None
        ),
        temperatures_c=tuple(temperatures),
        vehicle_soc_pct=vehicle_soc_pct(hass.states.get(consumer.vehicle_soc_entity_id))
        if consumer.vehicle_soc_entity_id
        else None,
        plugged=plugged_in(hass.states.get(consumer.plugged_entity_id), consumer.plugged_states)
        if consumer.plugged_entity_id
        else None,
    )


def vehicle_soc_pct(state: State | None) -> float | None:
    """State of charge of a car (above 0, up to 100 %); None if unknown or out
    of range. 0 counts as unknown: evcc (from 0.319.1) clears the state of
    charge to 0 when the car is unplugged, until it read the next car's."""
    value = state_as_float(state)
    return value if value is not None and 0 < value <= 100 else None


def plugged_in(state: State | None, plugged_states: tuple[str, ...]) -> bool | None:
    """Whether a car is plugged in: a binary sensor or switch on, or one of
    ``plugged_states``; None while the entity is unknown."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    if plugged_states:
        return state.state in plugged_states
    return state.state == STATE_ON


def temperature_c_of(state) -> float | None:
    """Temperature in °C (sensors in °F are converted)."""
    value = state_as_float(state)
    if value is None:
        return None
    return _celsius(value, state.attributes.get("unit_of_measurement"))


def storage_temperature_c(hass: HomeAssistant, entity_id: str) -> float | None:
    """Temperature of a storage sensor in °C; of a water heater its current
    temperature, which Home Assistant gives in the unit of the unit system."""
    state = hass.states.get(entity_id)
    if not entity_id.startswith("water_heater."):
        return temperature_c_of(state)
    if state is None:
        return None
    try:
        value = float(state.attributes.get("current_temperature"))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return _celsius(value, hass.config.units.temperature_unit)


def _celsius(value: float, unit: str | None) -> float:
    return (value - 32) * 5 / 9 if unit == "°F" else value


# A release waiting for its device to start stays open this long with a minimum
# runtime: its automation may wait for minutes, and the power sensor of e.g. a
# heat pump shows a start up to 2-3 minutes late.
RELEASE_START_GRACE_S = 600.0


class RuntimeTracker:
    """Tracks when SLEMS switched a consumer on or off.

    Enforces the optional minimum runtime and minimum pause. The tracked state
    is the one commanded by SLEMS (in simulation mode the virtual one). The
    minimum runtime of a release counts from when its device runs, as the
    release alone does not start it.
    """

    def __init__(self) -> None:
        # subentry id -> (is on, monotonic time of the last change)
        self._states: dict[str, tuple[bool, float]] = {}
        # subentry id -> monotonic time its device was first seen running while on
        self._running_since: dict[str, float] = {}

    def update(self, subentry_id: str, is_on: bool, now: float) -> None:
        previous = self._states.get(subentry_id)
        if previous is None and not is_on:
            # Off since before the start: no pause to wait for.
            self._states[subentry_id] = (False, -math.inf)
        elif previous is None or previous[0] != is_on:
            self._states[subentry_id] = (is_on, now)
            self._running_since.pop(subentry_id, None)

    def note_running(self, subentry_id: str, running: bool, now: float) -> None:
        """The device of a consumer switched on draws power."""
        if running and self.is_on(subentry_id):
            self._running_since.setdefault(subentry_id, now)

    def adopt_running(self, subentry_id: str, now: float) -> None:
        """A consumer found running whose state is not known yet (after a
        start of SLEMS) counts as switched on from now: it is in a run, e.g.
        a released heat pump charging hot water, that switching it off would
        not end."""
        if subentry_id not in self._states:
            self._states[subentry_id] = (True, now)
            self._running_since[subentry_id] = now

    def is_on(self, subentry_id: str) -> bool:
        """Switched on by SLEMS (or virtually, in simulation mode)."""
        state = self._states.get(subentry_id)
        return state is not None and state[0]

    def on_for(self, subentry_id: str, now: float) -> float | None:
        """Seconds since SLEMS switched the consumer on, None while off."""
        state = self._states.get(subentry_id)
        return now - state[1] if state is not None and state[0] else None

    def must_stay_on(self, consumer: ConsumerConfig, now: float) -> bool:
        state = self._states.get(consumer.subentry_id)
        if state is None or not state[0]:
            return False
        if consumer.control_mode is not ControlMode.RELEASE:
            return now - state[1] < consumer.min_on_s
        running_since = self._running_since.get(consumer.subentry_id)
        if running_since is not None:
            return now - running_since < consumer.min_on_s
        return now - state[1] < min(consumer.min_on_s, RELEASE_START_GRACE_S)

    def must_stay_off(self, consumer: ConsumerConfig, now: float) -> bool:
        state = self._states.get(consumer.subentry_id)
        return state is not None and not state[0] and now - state[1] < consumer.min_off_s


# An on/off consumer drawing this share of its nominal power when SLEMS
# starts is taken as running (see RuntimeTracker.adopt_running).
RUNNING_AT_START_RATIO = 0.1

# Avoid short runs (consumer option): dips of the surplus bridged at most this
# long, and the run that must fit into the forecast surplus without a minimum runtime.
AVOID_CYCLING_BRIDGE_S = 300.0
AVOID_CYCLING_RUN_S = 900.0


def cycling_holds(
    running: bool,
    power_w: float,
    now: float,
    short_since: float | None,
    available_w: float | None,
    run_surplus_w: Callable[[float], float] | None,
    run_s: float,
    drawing: bool = True,
) -> tuple[bool, bool, float | None]:
    """(keep on, keep off, short since) of a consumer that avoids short runs.

    Running: kept on while the surplus (``available_w``, including its own
    power) is short for less than ``AVOID_CYCLING_BRIDGE_S``; the batteries or
    the grid bridge the dip. Not while it draws nothing (``drawing``): there
    is no run to keep, e.g. a release whose device finished. Off: only started
    when the mean forecast surplus of the next ``run_s`` (``run_surplus_w``)
    covers its power.
    """
    if running:
        if available_w is not None and available_w < power_w:
            since = now if short_since is None else short_since
            return drawing and now - since < AVOID_CYCLING_BRIDGE_S, False, since
        return False, False, None
    if run_surplus_w is None or power_w <= 0:
        return False, False, None
    return False, run_surplus_w(run_s) < power_w, None
