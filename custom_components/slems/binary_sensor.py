"""Binary sensor platform."""

from __future__ import annotations

import time

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import ControlMode, OperatingMode
from .consumer_targets import TargetMode
from .consumers import ConsumerConfig
from .coordinator import BatteryRuntime, SlemsConfigEntry, SlemsCoordinator
from .entity import SlemsBatteryEntity, SlemsConsumerEntity, SlemsSystemEntity

# All values come from the coordinator: no entity fetches data on its own.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SlemsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    coordinator = entry.runtime_data
    async_add_entities([ChargeSecuredSensor(coordinator)])
    for battery in coordinator.batteries:
        if battery.driver.capabilities.controllable:
            async_add_entities(
                [NotRespondingSensor(coordinator, battery)],
                config_subentry_id=battery.subentry_id,
            )
    for consumer in coordinator.consumers:
        if consumer.control_mode is ControlMode.RELEASE:
            async_add_entities(
                [ReleaseSensor(coordinator, consumer), ForcedSensor(coordinator, consumer)],
                config_subentry_id=consumer.subentry_id,
            )


class ChargeSecuredSensor(SlemsSystemEntity, BinarySensorEntity):
    """On when the expected PV surplus will fill the batteries."""

    def __init__(self, coordinator: SlemsCoordinator) -> None:
        super().__init__(coordinator, "charge_secured")

    @property
    def is_on(self) -> bool | None:
        allocation = self.coordinator.data.allocation
        return None if allocation is None else allocation.charge_secured


class ReleaseSensor(SlemsConsumerEntity, BinarySensorEntity):
    """On while SLEMS would switch the consumer on; the user's automation starts it."""

    def __init__(
        self, coordinator: SlemsCoordinator, consumer: ConsumerConfig, key: str = "release"
    ) -> None:
        super().__init__(coordinator, consumer, key)

    @property
    def is_on(self) -> bool:
        coordinator = self.coordinator
        if coordinator.settings.operating_mode is not OperatingMode.ACTIVE:
            return False
        command = coordinator.controller.consumer_command(self.consumer.subentry_id)
        return command is not None and command > 0


class ForcedSensor(ReleaseSensor):
    """On while released from the latest start of the daily target on, regardless
    of the surplus: the automation starts the consumer at once."""

    def __init__(self, coordinator: SlemsCoordinator, consumer: ConsumerConfig) -> None:
        super().__init__(coordinator, consumer, "forced")

    @property
    def is_on(self) -> bool:
        target = self.coordinator.target_states.get(self.consumer.subentry_id)
        return super().is_on and target is not None and target.mode is TargetMode.FORCED


class NotRespondingSensor(SlemsBatteryEntity, BinarySensorEntity):
    """On while the battery is excluded because it did not deliver the commanded power."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: SlemsCoordinator, battery: BatteryRuntime) -> None:
        super().__init__(coordinator, battery, "not_responding")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool:
        return self.battery.not_responding

    @property
    def extra_state_attributes(self) -> dict:
        delivery = self.battery.delivery
        retry_at = None
        if self.battery.not_responding and delivery.excluded_until is not None:
            remaining = delivery.excluded_until - time.monotonic()
            # Whole seconds: computed from two clocks, it differs by microseconds in every
            # cycle of the control, each of them a row in the recorder.
            retry_at = dt_util.utc_from_timestamp(round(dt_util.utcnow().timestamp() + remaining)).isoformat()
        return {
            # charge_not_delivered / discharge_not_delivered / write_failed
            "reason": delivery.reason,
            "failures": delivery.fail_count,
            "retry_at": retry_at,
            # SoC (%) at which the BMS ended the charge below full, None otherwise.
            "bms_full_soc": delivery.bms_full_soc,
            # SoC (%) at which the BMS blocked discharging, None otherwise.
            "bms_empty_soc": delivery.bms_stop_soc if delivery.bms_limit_w == 0 else None,
        }
