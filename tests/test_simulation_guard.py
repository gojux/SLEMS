"""The simulation plans the daily targets with other settings on the real
coordinator: afterwards nothing the control plans with may have changed."""

import logging
from dataclasses import fields, is_dataclass, replace
from datetime import datetime, time as clock, timedelta
from enum import Enum
from typing import Any
from unittest.mock import MagicMock, Mock

from homeassistant.util import dt as dt_util

from custom_components.slems.const import ControlMode, SurplusWindow, TargetSource
from custom_components.slems.consumer_targets import TargetProgress, TargetSettings, TargetType
from custom_components.slems.consumers import ConsumerState
from custom_components.slems.coordinator import SlemsCoordinator, SystemSnapshot
from custom_components.slems.forecast import ConsumptionForecast

from test_consumers import consumer

PLAIN = (str, int, float, bool, type(None), datetime, timedelta, clock)


def plain(value: Any, seen: frozenset[int] = frozenset()) -> Any:
    """``value`` as nested plain data that compares by content: the state of
    objects without an equality of their own counts too. Mocks and functions
    (stand-ins of this test) and loggers are left out, like an object already
    seen on the way (``seen``: the coordinator its parts refer back to)."""
    if isinstance(value, Enum):
        return repr(value)
    if isinstance(value, PLAIN):
        return value
    if isinstance(value, (Mock, logging.Logger)) or callable(value) or id(value) in seen:
        return None
    seen = seen | {id(value)}
    if isinstance(value, dict):
        return {repr(key): plain(item, seen) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item, seen) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(repr(item) for item in value)
    if is_dataclass(value):
        return {field.name: plain(getattr(value, field.name), seen) for field in fields(value)}
    if hasattr(value, "__dict__"):
        return {name: plain(item, seen) for name, item in vars(value).items()}
    if hasattr(value, "__slots__"):
        return {name: plain(getattr(value, name, None), seen) for name in value.__slots__}
    return repr(value)


def state_of(coordinator: SlemsCoordinator) -> dict[str, Any]:
    """Every attribute of the coordinator by name, so a difference names the
    one that changed."""
    own = frozenset({id(coordinator)})
    return {name: plain(value, own) for name, value in vars(coordinator).items()}


def storage(temperature_c: float) -> ConsumerState:
    return ConsumerState(power_w=0.0, temperature_c=temperature_c, temperatures_c=(temperature_c,))


def test_simulated_targets_leave_the_state_of_the_control() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))
    zone = dt_util.get_default_time_zone()
    now = datetime(2026, 10, 4, 8, 0, tzinfo=zone)
    release = replace(
        consumer(), control_mode=ControlMode.RELEASE, control_entity_id=None, nominal_power_w=2000, max_power_w=None
    )
    # A storage with a switching differential: its control starts a charge
    # only 5 K below the charge target.
    boiler = replace(
        release,
        subentry_id="boiler",
        name="Boiler",
        nominal_power_w=2800,
        temperature_entity_ids=("sensor.boiler",),
        switch_diff_k=5.0,
    )
    coordinator = SlemsCoordinator(MagicMock(), MagicMock(), [], [release, boiler], "device")
    coordinator.settings = replace(coordinator.settings, price_control=True, price_min_gain_ct=1.0)
    coordinator.consumer_targets["rod"] = TargetSettings(
        type=TargetType.ENERGY,
        energy_kwh=2.0,
        deadline=clock(16, 0),
        source=TargetSource.GRID,
        surplus_window=SurplusWindow.RELEASE,
        release_window_min=150.0,
        window_before_forced=True,
    )
    coordinator.target_progress["rod"] = TargetProgress(end=now.replace(hour=16))
    coordinator.consumer_targets["boiler"] = TargetSettings(
        type=TargetType.TEMPERATURE,
        min_temp_c=40.0,
        target_temp_c=48.0,
        deadline=clock(9, 0),
        source=TargetSource.GRID,
        release_window_min=150.0,
        window_before_forced=True,
    )
    coordinator.target_progress["boiler"] = TargetProgress(end=now.replace(hour=9))
    # Released already: the lowest temperature since then is kept.
    coordinator._runtime.update("boiler", True, 0.0)
    # Cheap at 13:00–14:00, so a cheaper start is chosen for the forced run.
    coordinator._import_prices = lambda wall_now, until, *args, **kwargs: {
        now.replace(hour=hour, minute=minute): 10.0 if hour == 13 else 30.0
        for hour in range(8, 16)
        for minute in (0, 15, 30, 45)
    }
    hours = [now.replace(hour=hour) for hour in range(8, 17)]
    pv = dict(zip(hours, [0.0, 300.0, 600.0, 900.0, 800.0, 600.0, 300.0, 0.0, 0.0]))
    snapshot = SystemSnapshot(
        consumption_forecast=ConsumptionForecast(total={hour: 400.0 for hour in hours}, heat_pump={}),
        consumers={"rod": ConsumerState(power_w=0.0), "boiler": storage(38.0)},
        pv_forecast=pv,
    )

    coordinator._target_states(snapshot, None, pv, None, now)
    assert coordinator.surplus_windows["rod"], "a surplus window is planned"
    assert coordinator._price_starts["rod"], "a cheaper start is chosen"
    # Forced for the minimum, but 2 K below it the storage's control does not start.
    assert coordinator.target_states["boiler"].awaits_start
    assert coordinator._release_lowest_c == {"boiler": 38.0}
    before = state_of(coordinator)

    # Other settings, another forecast and a colder storage, which would
    # start: the simulation plans differently.
    simulated = replace(
        snapshot,
        pv_forecast={hour: wh * 3 for hour, wh in pv.items()},
        consumers={**snapshot.consumers, "boiler": storage(34.0)},
    )
    control = replace(coordinator.settings, price_control=False)
    with coordinator.simulated_targets(simulated, None, None, now + timedelta(minutes=1), control, None):
        assert state_of(coordinator) != before, "the simulation plans something else"

    after = state_of(coordinator)
    changed = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    assert changed == []
