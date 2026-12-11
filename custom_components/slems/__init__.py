"""SLEMS - energy management for batteries and consumers in Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping
import json
import logging
from typing import Any

from homeassistant.const import STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.restore_state import StoredState, async_get as async_get_restore_state

from .battery_profiles import ProfileError, bundled_profiles, profile_of
from .battery_wear import wear_cost
from .const import (
    CONF_EFFICIENCY_MODE,
    CONF_ROUND_TRIP_EFFICIENCY_PCT,
    CONF_CAPACITY_WH,
    CONF_PURCHASE_PRICE_EUR,
    CONF_RATED_CYCLES,
    CONF_OWN_PV_ENTITY,
    CONF_OWN_PV_FORECAST_ENTRY,
    CONF_MODEL,
    CONF_SELF_TEST_ON_SETUP,
    DEFAULT_ROUND_TRIP_EFFICIENCY_PCT,
    DOMAIN,
    MANUFACTURER,
    REMOVED_SETTINGS,
    SUBENTRY_TYPE_BATTERY,
    SUBENTRY_TYPE_CONSUMER,
    SUBENTRY_TYPE_TARIFF,
    BatteryModel,
    EfficiencyMode,
)
from .consumers import ConsumerConfig
from .coordinator import (
    BatteryRuntime,
    SlemsConfigEntry,
    SlemsCoordinator,
    async_remove_stores,
)
from .drivers import BatteryDriver, create_driver
from .efficiency import EfficiencyTracker
from .panel import async_register_panel, async_unregister_panel
from .problems import async_remove_issues
from .response_probe import CONFIG_KEYS, CONTROL_ENTITY_KEYS, digest
from .simulation import async_register_websocket
from .price_chart import async_register_websocket as async_register_price_websocket
from .tariff_comparison import async_register_websocket as async_register_tariff_websocket
from .hardware_comparison import async_register_websocket as async_register_hardware_websocket
from .assistant import async_register_websocket as async_register_assistant_websocket
from .history_report import async_register_websocket as async_register_history_websocket
from .tariff_updates import async_check_tariff_updates

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]


async def async_setup_entry(hass: HomeAssistant, entry: SlemsConfigEntry) -> bool:
    """Set up SLEMS from a config entry."""
    # Options changes and added/removed/edited subentries all reload the entry.
    # Registered first so changes made while this setup is running are not lost.
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    system_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="SLEMS",
        manufacturer=MANUFACTURER,
        model="Energy manager",
    )
    batteries = []
    profiles = None
    # Batteries left out because their profile cannot be used: subentry id -> repair placeholders.
    unusable: dict[str, dict[str, str]] = {}
    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_BATTERY:
            continue
        profile = None
        if subentry.data.get(CONF_MODEL) == BatteryModel.MODBUS_PROFILE:
            if profiles is None:
                profiles = await hass.async_add_executor_job(bundled_profiles)
            try:
                profile = profile_of(subentry.data, profiles)
            except ProfileError as err:
                # E.g. an own profile a newer SLEMS checks more strictly: only this battery is left out.
                _LOGGER.warning("Battery %s left out, its profile cannot be used: %s", subentry.title, err)
                unusable[subentry.subentry_id] = {"name": subentry.title, "error": str(err)}
                continue
        driver = create_driver(hass, subentry.data, entry, profile)
        batteries.append(
            BatteryRuntime(
                subentry_id=subentry.subentry_id,
                name=subentry.title,
                driver=driver,
                efficiency=_efficiency_tracker(driver, subentry.data),
                wear=wear_cost(
                    subentry.data.get(CONF_PURCHASE_PRICE_EUR),
                    subentry.data.get(CONF_RATED_CYCLES),
                    subentry.data.get(CONF_CAPACITY_WH),
                ),
                self_test_pending=bool(subentry.data.get(CONF_SELF_TEST_ON_SETUP))
                and driver.capabilities.controllable,
                own_pv_entity=subentry.data.get(CONF_OWN_PV_ENTITY) if driver.capabilities.own_pv else None,
                own_pv_forecast_entry=subentry.data.get(CONF_OWN_PV_FORECAST_ENTRY)
                if driver.capabilities.own_pv
                else None,
                config_key=digest(subentry.data, CONFIG_KEYS),
                control_entity=next(
                    (subentry.data[key] for key in CONTROL_ENTITY_KEYS if subentry.data.get(key)), None
                ),
            )
        )
    consumers = [
        ConsumerConfig.from_subentry(subentry.subentry_id, subentry.title, subentry.data)
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_CONSUMER
    ]
    coordinator = SlemsCoordinator(hass, entry, batteries, consumers, system_device.id)
    coordinator.unusable_profiles = unusable
    _defaults_of_existing_installation(hass, entry, coordinator)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    _remove_old_settings(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_register_panel(hass, entry)
    async_register_websocket(hass)
    async_register_tariff_websocket(hass)
    async_register_hardware_websocket(hass)
    async_register_price_websocket(hass)
    async_register_assistant_websocket(hass)
    async_register_history_websocket(hass)
    # The switch and select restored consent and source when their platforms were set up.
    coordinator.market_prices.start()
    # Newer prices of the templates of a tariff: after the start and every morning.
    entry.async_create_background_task(hass, async_check_tariff_updates(hass, entry), "slems tariff updates")

    async def _check_tariffs(_now) -> None:
        await async_check_tariff_updates(hass, entry)

    entry.async_on_unload(async_track_time_change(hass, _check_tariffs, hour=6, minute=0, second=0))
    coordinator.setup_key = _setup_key(entry)
    return True


def _remove_old_settings(hass: HomeAssistant, entry: SlemsConfigEntry) -> None:
    """Remove the entities of settings that no longer exist."""
    registry = er.async_get(hass)
    for key in REMOVED_SETTINGS:
        if entity_id := registry.async_get_entity_id(Platform.NUMBER, DOMAIN, f"{entry.entry_id}_{key}"):
            registry.async_remove(entity_id)
    # The switch "automatic import limit" became the peak shaving mode: its
    # last state chooses the mode once (see PeakShavingModeSelect).
    if entity_id := registry.async_get_entity_id(Platform.SWITCH, DOMAIN, f"{entry.entry_id}_peak_shaving_auto"):
        last = _last_stored_state(hass, entity_id)
        if last is not None:
            entry.runtime_data.legacy_peak_shaving_auto = last.state.state == STATE_ON
        registry.async_remove(entity_id)


def _defaults_of_existing_installation(
    hass: HomeAssistant, entry: SlemsConfigEntry, coordinator: SlemsCoordinator
) -> None:
    """New settings that keep the behaviour of an installation from before them
    (they have no state to restore there): the automatic battery priority is
    off where the fixed threshold already existed."""
    registry = er.async_get(hass)
    if registry.async_get_entity_id(
        Platform.SWITCH, DOMAIN, f"{entry.entry_id}_battery_priority_auto"
    ) is None and registry.async_get_entity_id(Platform.NUMBER, DOMAIN, f"{entry.entry_id}_battery_priority_soc"):
        coordinator.settings.battery_priority_auto = False


def _last_stored_state(hass: HomeAssistant, entity_id: str) -> StoredState | None:
    """The state an entity had before the restart, or None. The store is internal
    to Home Assistant: from 2026.11 it has async_get_stored_state instead of the
    dict last_states. A further change only loses this state, never the setup."""
    try:
        restore = async_get_restore_state(hass)
        if hasattr(restore, "async_get_stored_state"):
            return restore.async_get_stored_state(entity_id)
        # Compat: Home Assistant < 2026.11 (no async_get_stored_state); remove once that is the minimum version.
        return restore.last_states.get(entity_id)
    except Exception:  # noqa: BLE001
        _LOGGER.warning("The last state of %s could not be read", entity_id, exc_info=True)
        return None


async def async_unload_entry(hass: HomeAssistant, entry: SlemsConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        async_unregister_panel(hass)
        await entry.runtime_data.async_shutdown()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: SlemsConfigEntry) -> None:
    """Remove the repair issues and the stored data of a removed SLEMS entry."""
    async_remove_issues(hass)
    await async_remove_stores(hass, entry.entry_id)


async def _async_reload_entry(hass: HomeAssistant, entry: SlemsConfigEntry) -> None:
    """Reload the entry after its configuration changed; a change of tariffs only
    needs no reload (they are read with every computation), just a refresh."""
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is not None and coordinator.setup_key == _setup_key(entry):
        coordinator.tariffs_changed()
        hass.async_create_task(async_check_tariff_updates(hass, entry))
        return
    hass.config_entries.async_schedule_reload(entry.entry_id)


def _setup_key(entry: SlemsConfigEntry) -> str:
    """Everything the setup depends on: the configuration without the tariffs."""
    subentries = sorted(
        (subentry.subentry_id, subentry.subentry_type, subentry.title, dict(subentry.data))
        for subentry in entry.subentries.values()
        if subentry.subentry_type != SUBENTRY_TYPE_TARIFF
    )
    return json.dumps([dict(entry.data), dict(entry.options), subentries], sort_keys=True, default=str)


def _efficiency_tracker(driver: BatteryDriver, data: Mapping[str, Any]) -> EfficiencyTracker:
    """Build the efficiency tracker; counters are preferred if the battery has them."""
    mode = data.get(CONF_EFFICIENCY_MODE)
    if mode is None:
        mode = (
            EfficiencyMode.BATTERY_COUNTERS
            if supports_energy_counters(driver)
            else EfficiencyMode.LEARNED
        )
    return EfficiencyTracker(
        EfficiencyMode(mode),
        data.get(CONF_ROUND_TRIP_EFFICIENCY_PCT, DEFAULT_ROUND_TRIP_EFFICIENCY_PCT),
        driver.capabilities.capacity_wh / 1000,
    )


def supports_energy_counters(driver: BatteryDriver) -> bool:
    """True if the driver reports lifetime charge/discharge counters."""
    return {"total_charging_energy", "total_discharging_energy"} <= driver.extra_telemetry_keys
