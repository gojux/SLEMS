"""Select platform: global operating mode; battery support, role in the feed-in cap and daily target of each consumer."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .battery_support import BatterySupport
from .const import (
    LEGACY_CAP_MODES,
    CapMode,
    ControlMode,
    OperatingMode,
    PeakShavingMode,
    SurplusWindow,
    TargetSensor,
    TargetSource,
    TargetType,
)
from .consumers import ConsumerConfig
from .coordinator import BatteryRuntime, SlemsConfigEntry, SlemsCoordinator
from .entity import SlemsBatteryEntity, SlemsConsumerEntity, SlemsSystemEntity
from .market_prices import PriceSource
from .min_power import MinPowerMode

# Selecting an option only stores it in the coordinator; the control writes to the devices.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SlemsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the operating mode and the options of the consumers."""
    coordinator = entry.runtime_data
    async_add_entities(
        [OperatingModeSelect(coordinator), PriceSourceSelect(coordinator), PeakShavingModeSelect(coordinator)]
    )
    for battery in coordinator.batteries:
        if battery.driver.capabilities.controllable:
            async_add_entities(
                [BatteryMinPowerModeSelect(coordinator, battery)], config_subentry_id=battery.subentry_id
            )
    for consumer in coordinator.consumers:
        # The batteries can only cover consumers behind the smart meter.
        if consumer.included_in_meter:
            async_add_entities(
                [ConsumerBatterySupportSelect(coordinator, consumer)],
                config_subentry_id=consumer.subentry_id,
            )
        if consumer.controllable:
            async_add_entities(
                [
                    ConsumerCapModeSelect(coordinator, consumer),
                    ConsumerTargetTypeSelect(coordinator, consumer),
                    ConsumerTargetSourceSelect(coordinator, consumer),
                    *(
                        [ConsumerTargetSensorSelect(coordinator, consumer)]
                        if len(consumer.temperature_entity_ids) >= 2
                        else []
                    ),
                    *(
                        [SurplusWindowSelect(coordinator, consumer)]
                        if consumer.control_mode is ControlMode.RELEASE
                        else []
                    ),
                ],
                config_subentry_id=consumer.subentry_id,
            )


class OperatingModeSelect(SlemsSystemEntity, SelectEntity, RestoreEntity):
    """Off / observe only / active."""

    _attr_options = [mode.value for mode in OperatingMode]

    def __init__(self, coordinator: SlemsCoordinator) -> None:
        super().__init__(coordinator, "operating_mode")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self._attr_options:
            self.coordinator.settings.operating_mode = OperatingMode(last_state.state)

    @property
    def current_option(self) -> str:
        return self.coordinator.settings.operating_mode.value

    async def async_select_option(self, option: str) -> None:
        mode = OperatingMode(option)
        settings = self.coordinator.settings
        previous = settings.operating_mode
        settings.operating_mode = mode
        if previous is OperatingMode.ACTIVE and mode is not OperatingMode.ACTIVE:
            await self.coordinator.controller.async_release(self.coordinator.batteries)
        self.coordinator.controller.request()
        # Also refresh the other entities (control status, plans) right away.
        self.coordinator.async_update_listeners()


class PriceSourceSelect(SlemsSystemEntity, SelectEntity, RestoreEntity):
    """Where the day-ahead prices come from (default by the country of Home Assistant)."""

    _attr_options = [source.value for source in PriceSource]
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:database-arrow-down"

    def __init__(self, coordinator: SlemsCoordinator) -> None:
        super().__init__(coordinator, "price_source")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self._attr_options:
            self.coordinator.market_prices.set_source(PriceSource(last_state.state))

    @property
    def current_option(self) -> str:
        return self.coordinator.market_prices.source.value

    async def async_select_option(self, option: str) -> None:
        self.coordinator.market_prices.set_source(PriceSource(option))
        self.async_write_ha_state()


class PeakShavingModeSelect(SlemsSystemEntity, SelectEntity, RestoreEntity):
    """What peak shaving calculates: the threshold, the limit or nothing (see peak_shaving)."""

    _attr_options = [mode.value for mode in PeakShavingMode]
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:chart-bell-curve-cumulative"

    def __init__(self, coordinator: SlemsCoordinator) -> None:
        super().__init__(coordinator, "peak_shaving_mode")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        settings = self.coordinator.settings
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self._attr_options:
            settings.peak_shaving_mode = PeakShavingMode(last_state.state)
        elif self.coordinator.legacy_peak_shaving_auto is not None:
            # The removed switch: on was the automatic limit, off the fixed one.
            settings.peak_shaving_mode = (
                PeakShavingMode.AUTO_LIMIT if self.coordinator.legacy_peak_shaving_auto else PeakShavingMode.MANUAL
            )

    @property
    def current_option(self) -> str:
        return self.coordinator.settings.peak_shaving_mode.value

    async def async_select_option(self, option: str) -> None:
        self.coordinator.settings.peak_shaving_mode = PeakShavingMode(option)
        self.async_write_ha_state()


class BatteryMinPowerModeSelect(SlemsBatteryEntity, SelectEntity, RestoreEntity):
    """How the minimum power of the battery is set (see min_power)."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [mode.value for mode in MinPowerMode]
    # The thresholds in effect follow the prices: not recorded.
    _unrecorded_attributes = frozenset({"charge_threshold_w", "discharge_threshold_w", "losses_learned"})

    def __init__(self, coordinator: SlemsCoordinator, battery: BatteryRuntime) -> None:
        super().__init__(coordinator, battery, "min_power_mode")

    @property
    def extra_state_attributes(self) -> dict:
        """The charge and discharge threshold in effect (None: none)."""
        charge, discharge = self.coordinator.min_power_thresholds_now(self.battery)
        return {
            "charge_threshold_w": None if charge is None else round(charge),
            "discharge_threshold_w": None if discharge is None else round(discharge),
            # The automatic modes need the losses at small power (see LowLossTable).
            "losses_learned": bool(self.battery.low_loss.points("charge")),
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self._attr_options:
            self.battery.limits.min_power_mode = MinPowerMode(last_state.state)

    @property
    def current_option(self) -> str:
        return MinPowerMode(self.battery.limits.min_power_mode).value

    async def async_select_option(self, option: str) -> None:
        self.battery.limits.min_power_mode = MinPowerMode(option)
        self.async_write_ha_state()


class ConsumerCapModeSelect(SlemsConsumerEntity, SelectEntity, RestoreEntity):
    """Part of the consumer in the feed-in cap: supporting, normal or never."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [mode.value for mode in CapMode]

    def __init__(self, coordinator: SlemsCoordinator, consumer: ConsumerConfig) -> None:
        super().__init__(coordinator, consumer, "cap_mode")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is None:
            return
        mode = LEGACY_CAP_MODES.get(last_state.state)
        if mode is None and last_state.state in self._attr_options:
            mode = CapMode(last_state.state)
        if mode is not None:
            self.coordinator.consumer_cap_modes[self.consumer.subentry_id] = mode

    @property
    def current_option(self) -> str:
        return self.coordinator.cap_mode(self.consumer.subentry_id).value

    async def async_select_option(self, option: str) -> None:
        self.coordinator.consumer_cap_modes[self.consumer.subentry_id] = CapMode(option)
        self.async_write_ha_state()


class ConsumerBatterySupportSelect(SlemsConsumerEntity, SelectEntity, RestoreEntity):
    """How far the batteries may cover the consumer (see battery_support)."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [support.value for support in BatterySupport]

    def __init__(self, coordinator: SlemsCoordinator, consumer: ConsumerConfig) -> None:
        super().__init__(coordinator, consumer, "battery_support")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self._attr_options:
            self.coordinator.battery_support[self.consumer.subentry_id] = BatterySupport(
                last_state.state
            )

    @property
    def current_option(self) -> str:
        return self.coordinator.support_of(self.consumer.subentry_id).value

    @property
    def extra_state_attributes(self) -> dict:
        budget = self.coordinator.support_budget.budget_wh
        return {
            # The batteries may cover the consumer right now.
            "battery_covers": self.consumer.subentry_id not in self.coordinator.unsupported,
            "budget_kwh": None if budget is None else round(budget / 1000, 2),
        }

    async def async_select_option(self, option: str) -> None:
        self.coordinator.battery_support[self.consumer.subentry_id] = BatterySupport(option)
        self.coordinator.controller.request()
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()


class _TargetSelect(SlemsConsumerEntity, SelectEntity, RestoreEntity):
    """Option of a consumer's daily target (see consumer_targets), restored."""

    _attr_entity_category = EntityCategory.CONFIG
    _attribute: str
    _enum: type

    @property
    def _settings(self):
        return self.coordinator.consumer_targets[self.consumer.subentry_id]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self.options:
            setattr(self._settings, self._attribute, self._enum(last_state.state))

    @property
    def current_option(self) -> str:
        return getattr(self._settings, self._attribute).value

    async def async_select_option(self, option: str) -> None:
        setattr(self._settings, self._attribute, self._enum(option))
        self.async_write_ha_state()
        self.coordinator.async_update_listeners()


class ConsumerTargetTypeSelect(_TargetSelect):
    """Kind of daily target; the temperature target needs temperature sensors,
    the state of charge target the car's sensor and battery capacity."""

    _attribute = "type"
    _enum = TargetType

    def __init__(self, coordinator: SlemsCoordinator, consumer: ConsumerConfig) -> None:
        super().__init__(coordinator, consumer, "target_type")
        available = {
            TargetType.TEMPERATURE: bool(consumer.temperature_entity_ids),
            TargetType.SOC: bool(consumer.vehicle_soc_entity_id and consumer.vehicle_capacity_kwh),
        }
        self._attr_options = [t.value for t in TargetType if available.get(t, True)]


class ConsumerTargetSourceSelect(_TargetSelect):
    """What may cover the rest of the daily target in time."""

    _attribute = "source"
    _enum = TargetSource
    _attr_options = [s.value for s in TargetSource]

    def __init__(self, coordinator: SlemsCoordinator, consumer: ConsumerConfig) -> None:
        super().__init__(coordinator, consumer, "target_source")


class ConsumerTargetSensorSelect(_TargetSelect):
    """Temperature sensor (or the mean) the temperature target applies to."""

    _attribute = "sensor"
    _enum = TargetSensor
    _attr_options = [s.value for s in TargetSensor]

    def __init__(self, coordinator: SlemsCoordinator, consumer: ConsumerConfig) -> None:
        super().__init__(coordinator, consumer, "target_sensor")


class SurplusWindowSelect(_TargetSelect):
    """Planned window of a release consumer for its run from the surplus."""

    _attribute = "surplus_window"
    _enum = SurplusWindow
    _attr_options = [s.value for s in SurplusWindow]

    def __init__(self, coordinator: SlemsCoordinator, consumer: ConsumerConfig) -> None:
        super().__init__(coordinator, consumer, "surplus_window")
