"""Base entities for SLEMS."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .consumers import ConsumerConfig
from .coordinator import BatteryRuntime, SlemsCoordinator


class SlemsSystemEntity(CoordinatorEntity[SlemsCoordinator]):
    """Entity belonging to the central SLEMS system device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SlemsCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="SLEMS",
            manufacturer=MANUFACTURER,
            model="Energy manager",
        )


class SlemsBatteryEntity(CoordinatorEntity[SlemsCoordinator]):
    """Entity belonging to one battery device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: SlemsCoordinator, battery: BatteryRuntime, key: str
    ) -> None:
        super().__init__(coordinator)
        self.battery = battery
        self._attr_translation_key = key
        self._attr_unique_id = f"{battery.subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, battery.subentry_id)},
            name=battery.name,
            manufacturer=MANUFACTURER,
            model=battery.driver.model_name,
            via_device_id=coordinator.system_device_id,
        )

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.battery.subentry_id in self.coordinator.data.batteries
        )


# Entities of a consumer's daily target, release and control; for a heat pump with a
# hot water release they are named after the hot water ("hot_water_" keys).
HOT_WATER_KEYS = frozenset(
    {
        "target_type",
        "target_source",
        "target_sensor",
        "target_priority",
        "target_earliest_enabled",
        "target_hours",
        "target_energy",
        "target_min_temperature",
        "target_max_temperature",
        "target_min_again",
        "target_deadline",
        "target_earliest",
        "release",
        "forced",
        "release_window",
        "window_before_forced",
        "compensate_switch_diff",
        "force_to_target",
        "surplus_window",
        "latest_start",
        "charge_target",
        "consumer_control",
    }
)


class SlemsConsumerEntity(CoordinatorEntity[SlemsCoordinator]):
    """Entity belonging to one consumer device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: SlemsCoordinator, consumer: ConsumerConfig, key: str
    ) -> None:
        super().__init__(coordinator)
        self.consumer = consumer
        hot_water = consumer.hot_water_release and key in HOT_WATER_KEYS
        self._attr_translation_key = f"hot_water_{key}" if hot_water else key
        # The same id in both namings: switching the control mode keeps the history.
        self._attr_unique_id = f"{consumer.subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, consumer.subentry_id)},
            name=consumer.name,
            manufacturer=MANUFACTURER,
            model="Consumer",
            via_device_id=coordinator.system_device_id,
        )


class SlemsTargetEntity(SlemsConsumerEntity):
    """Entity of a setting of a consumer's daily target (see consumer_targets)."""

    @property
    def _settings(self):
        return self.coordinator.consumer_targets[self.consumer.subentry_id]
