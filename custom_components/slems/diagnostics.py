"""Diagnostics download (Settings → Devices & services → SLEMS → ⋮).

Besides the configuration and the current measurements it contains internal
states that no entity shows, e.g. the counters and timers of a cell balancing
run or of the top cell delta measurement. Times of the monotonic clock are
given as seconds before (negative: after) the download. IP addresses, MAC
addresses and the serial numbers of the device information are redacted.
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time as clock_time
from enum import Enum
import math
import time
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.util import dt as dt_util

from .const import CONF_GRID_MODBUS_HOST, CONF_HOST, DOMAIN
from .coordinator import BatteryRuntime, SlemsConfigEntry, SlemsCoordinator

TO_REDACT = {CONF_HOST, CONF_GRID_MODBUS_HOST, "mac_address"}
TRIAL_TO_REDACT = {*TO_REDACT, "device"}
# Days of the record of the controls that are included (daily values).
CONTROL_HISTORY_DAYS = 35


def _device_info(info: dict) -> dict:
    """Device information (keys named by the profile) without MAC address and serial numbers."""
    return {
        key: REDACTED if key in TO_REDACT or "serial" in str(key).lower() else value for key, value in info.items()
    }


def _plain(value: Any) -> Any:
    """JSON friendly copy of settings, plans and telemetry."""
    if is_dataclass(value) and not isinstance(value, type):
        return _plain(asdict(value))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime | date | clock_time):
        return value.isoformat()
    if isinstance(value, dict):
        return {
            (k.isoformat() if isinstance(k, datetime | date) else str(k)): _plain(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [_plain(v) for v in value]
    if isinstance(value, float):
        return round(value, 3)
    return value


def _peak_shaving(coordinator: SlemsCoordinator) -> dict:
    """Peak shaving in effect: the month's peak with a power price, the
    budget of the running interval, the economic choice and the charging plan."""
    data = coordinator.data
    peak = coordinator.peak_state()
    economic = coordinator.economic_peak
    return {
        "limit_w": data.peak_shaving_limit_w if data else None,
        "threshold_pct": data.peak_threshold_pct if data else None,
        "threshold_full": data.peak_threshold_full if data else None,
        "economic_fallback": data.peak_economic_fallback if data else None,
        # Infinite outside the time window of the power price.
        "allowed_w": (
            data.peak_shaving_allowed_w
            if data and data.peak_shaving_allowed_w is not None and math.isfinite(data.peak_shaving_allowed_w)
            else None
        ),
        "peak": None if peak is None else {**_plain(peak), "limit_w": round(peak.limit_w), "mean_kw": round(peak.mean_kw, 3)},
        "economic": _plain(economic),
        # What the threshold covers (see PeakProfile.block); without the day it is from.
        "block": (
            None
            if (block := coordinator.peak_block) is None
            else {"hours": list(block.hours), "energy_wh": round(block.energy_wh), "highest_w": round(block.highest_w)}
        ),
        "charge_w": _plain(data.peak_charge) if data else None,
        "charge_limit_w": _plain(data.peak_charge_limit_w) if data else None,
        # Price plan above this month's peak (see grid_charge.choose_import_limit):
        # the share of the days left a day's saving counts for, and the
        # choice of the running quarter hour (limit W, expected gain).
        "raise_day_share": coordinator._raise_share[1] if coordinator._raise_share else None,
        "raise_choice": list(coordinator._raise_choice[1:]) if coordinator._raise_choice else None,
    }


def _ago(moment: float | None, now: float) -> float | None:
    return None if moment is None else round(now - moment, 1)


def _battery(coordinator: SlemsCoordinator, battery: BatteryRuntime) -> dict:
    now = time.monotonic()
    data = coordinator.data
    telemetry = data.batteries.get(battery.subentry_id) if data else None
    caps = battery.driver.capabilities
    monitor = battery.cell_monitor
    balancer = battery.balancer
    command = coordinator.controller.command_state(battery.subentry_id)
    distribution = data.distribution if data else None
    return {
        "name": battery.name,
        "capabilities": _plain(caps),
        "enabled": battery.enabled,
        "participating": battery.participating,
        "plannable": battery.plannable,
        "leaving_in_s": None if battery.leaving_until is None else round(battery.leaving_until - now, 1),
        "unreadable_for_s": _ago(battery.unreadable_since, now),
        "telemetry_read_s": battery.telemetry_read_s,
        "communication_paused": battery.communication_paused,
        "paused_until": battery.paused_until,
        "pause_reason": battery.pause_reason,
        "device_info": _device_info(battery.device_info),
        "limits": _plain(battery.limits),
        "soc_window": {
            "charge_blocked": battery.soc_window.charge_blocked,
            "discharge_blocked": battery.soc_window.discharge_blocked,
        },
        "power_limits": _plain(battery.power_limits),
        "own_pv": battery.driver.own_pv_diagnostics(),
        "telemetry": _plain(telemetry),
        "planned_power_w": distribution.power_w.get(battery.subentry_id) if distribution else None,
        # Order of charging (see charge_targets).
        "charge_target": _plain(coordinator.charge_targets.get(battery.subentry_id)),
        "last_command": None
        if command is None
        else {"power_w": command[0], "seconds_ago": _ago(command[1], now)},
        "efficiency": {
            "mode": _plain(battery.efficiency.mode),
            "round_trip": round(battery.efficiency.round_trip, 4),
            "learned": battery.efficiency.is_learned,
        },
        "loss_curve": _plain(battery.loss_curve.as_dict()),
        "delivery": {
            "fail_count": battery.delivery.fail_count,
            "reason": battery.delivery.reason,
            "excluded_for_s": None
            if battery.delivery.excluded_until is None
            else round(battery.delivery.excluded_until - now, 1),
            "bms_stop_soc": battery.delivery.bms_stop_soc,
            "bms_limit_w": battery.delivery.bms_limit_w,
            "bms_full_soc": battery.delivery.bms_full_soc,
        },
        "cell_monitor": {
            "last": _plain(monitor.last),
            "last_full": monitor.last_full,
            "at_top": monitor._at_top,
            "top_reached": monitor._top_reached,
            "armed": monitor._armed,
            "resting_for_s": _ago(monitor._rest_since, now),
        },
        "balancing": None
        if balancer is None
        else {
            **_plain(balancer.as_dict()),
            "phase_shown": _plain(battery.balancing_phase),
            "error": balancer.error,
            "rejections": balancer._rejections,
            "leg_for_s": _ago(balancer._leg_started, now),
            "measuring_for_s": _ago(balancer._measure_since, now),
            "power_w": battery.balancing_power_w,
        },
        "balancing_result": battery.balancing_result,
        "self_test": None
        if battery.self_test is None
        else {**_plain(battery.self_test.as_dict()), "power_w": battery.self_test_power_w},
        "self_test_pending": battery.self_test_pending,
        "self_test_last": battery.self_test_last,
        # Probe step (see response_probe): the running one and the stored result.
        "probe": None if battery.probe is None else battery.probe.as_dict(),
        "probe_record": battery.probe_record.as_dict(),
        # Minimum power (see min_power): setting, learned small-power losses,
        # thresholds (charge, discharge) of the last controller cycle that used them.
        "min_power": {
            "mode": str(battery.limits.min_power_mode),
            "manual_w": battery.limits.min_power_w,
            "low_loss": battery.low_loss.as_dict(),
            "thresholds_w": coordinator.min_power_thresholds.get(battery.subentry_id),
        },
        "trial": _trial(battery),
        "learn_capacity": battery.learn_capacity,
        "capacity_in_use_wh": battery.capacity_wh,
        "capacity_learner": battery.capacity_learner.as_dict(),
    }


def _response_samples(coordinator: SlemsCoordinator) -> dict[str, dict[str, list[float]]]:
    """Kept response measurements per battery name and kind (step, reversal, start)."""
    names = {battery.subentry_id: battery.name for battery in coordinator.batteries}
    samples: dict[str, dict[str, list[float]]] = {}
    for kind, by_battery in coordinator.controller.battery_responses.samples_as_dict().items():
        for battery_id, values in by_battery.items():
            samples.setdefault(names.get(battery_id, battery_id), {})[kind] = [round(v, 2) for v in values]
    return samples


def _trial(battery: BatteryRuntime) -> dict | None:
    """The trial of a battery from a profile; posted in an issue to verify a shipped
    profile, so its device (host, port and unit), MAC address and serial numbers are redacted as well."""
    if battery.trial is None:
        return None
    trial = battery.trial.as_dict()
    return async_redact_data(
        {
            **trial,
            "device_info": _device_info(trial["device_info"]),
            "firmware_change": _device_info(trial["firmware_change"]),
            "in_trial": battery.in_trial,
            "device_info_checked": battery.device_info_checked,
            "register_reads": battery.self_test.register_reads() if battery.self_test is not None else None,
        },
        TRIAL_TO_REDACT,
    )


def _system(coordinator: SlemsCoordinator) -> dict:
    data = coordinator.data
    controller = coordinator.controller
    forecast = coordinator.forecaster.forecast
    snapshot = None
    if data is not None:
        snapshot = {
            "grid_power_w": data.grid_power_w,
            "grid_power_filtered_w": data.grid_power_filtered_w,
            "grid_without_batteries_filtered_w": data.grid_without_batteries_filtered_w,
            "pv_power_w": data.pv_power_w,
            "own_pv_power_w": data.own_pv_power_w,
            "own_pv_curtail_w": data.own_pv_curtail_w,
            "house_power_w": data.house_power_w,
            "battery_power_w": data.battery_power_w,
            "available_power_w": data.available_power_w,
            "expected_surplus_wh": data.expected_surplus_wh,
            "pv_correction": data.pv_correction,
            "feed_in_limit_w": data.feed_in_limit_w,
            "feed_in_limit_reason": data.feed_in_limit_reason,
            "peak_shaving_limit_w": data.peak_shaving_limit_w,
            "night_discharge": data.night_discharge,
            "feed_in_cap": data.feed_in_cap,
            "feed_in_cap_buffer": {
                "pct": data.feed_in_cap_buffer_pct,
                "source": data.feed_in_cap_buffer_source,
                "days": data.feed_in_cap_buffer_days,
            },
            "allocation": data.allocation,
            "distribution": data.distribution,
            "consumers": data.consumers,
            "saturated": data.saturated,
            "resting": data.resting,
            "running_on_its_own": data.running_on_its_own,
            "control_disabled": data.control_disabled,
            "day_plan": data.day_plan,
            "day_plan_tomorrow": data.day_plan_tomorrow,
        }
    quarters = coordinator.grid_quarters
    market = coordinator.market_prices
    return {
        "settings": _plain(coordinator.settings),
        "peak_shaving": _peak_shaving(coordinator),
        # Peak shaving per day (raw values of the last weeks, see peak_history).
        "peak_history": coordinator.peak_history.summary(quarters),
        # How the controls worked per day (daily values of the last weeks, see control_history).
        "control_history": {
            day: values
            for day, values in sorted(coordinator.control_history.as_dict()["days"].items())[-CONTROL_HISTORY_DAYS:]
        },
        # Mean hot water energy (Wh) per hour of the day of the heat pumps (see hot_water_history).
        "hot_water_profile": {
            subentry_id: {str(hour): round(wh) for hour, wh in sorted(profile.items())}
            for subentry_id, profile in coordinator.hot_water_profile.items()
        },
        "grid_quarters": {
            "recorded": len(quarters.covered),
            "complete": sum(1 for slot in quarters.covered if quarters.complete(slot)),
            "first": dt_util.utc_from_timestamp(min(quarters.covered)).isoformat() if quarters.covered else None,
        },
        "market_prices": {
            "enabled": market.enabled,
            "source": market.source.value,
            "quarter_hours": len(market.prices),
            "last_update": market.last_update.isoformat() if market.last_update else None,
            "error": market.last_error,
            # Official monthly market values the tariffs use: months per market.
            "references": {name: len(values) for name, values in market.references.items()},
            "references_update": market.references_update.isoformat() if market.references_update else None,
        },
        # Duration of the price plans (quarter hours) since the start.
        "price_plan_timing": coordinator.grid_charge_timing.as_dict(),
        # How often the price plans changed their decision, per day.
        "price_plan_changes": coordinator.plan_changes.as_dict(),
        "controller": {
            "status": _plain(controller.status),
            "gain": controller.gain,
            "meter_interval_s": controller.meter.interval_s,
            "battery_response_s": controller.battery_response.response_s,
            "grid_source": coordinator.grid_source,
            "support_budget_wh": coordinator.support_budget.budget_wh,
            "support_budget_used_up": coordinator.support_budget.used_up,
            "battery_support": {
                consumer.name: coordinator.support_of(consumer.subentry_id).value
                for consumer in coordinator.consumers
            },
            "unsupported": [
                consumer.name
                for consumer in coordinator.consumers
                if consumer.subentry_id in coordinator.unsupported
            ],
            "grid_meter": coordinator.grid_meter.diagnostics(time.monotonic())
            if coordinator.grid_meter
            else coordinator.grid_meter_error,
            "battery_response_by_battery_s": {
                battery.name: controller.battery_responses.learned(battery.subentry_id)
                for battery in coordinator.batteries
            },
            # Steps that reverse the direction (charging <-> discharging), learned
            # apart until the new direction shows.
            "battery_reversal_response_s": controller.battery_reversal_response.response_s,
            "battery_reversal_response_by_battery_s": {
                battery.name: controller.battery_responses.learned_reversal(battery.subentry_id)
                for battery in coordinator.batteries
            },
            # Steps out of standby (from 0 W), learned apart.
            "battery_start_response_by_battery_s": {
                battery.name: controller.battery_responses.learned_start(battery.subentry_id)
                for battery in coordinator.batteries
            },
            # Starts out of standby per day, and restarts within 60 s / 300 s after a stop.
            "battery_starts_by_battery": {
                battery.name: controller.battery_starts.days.get(battery.subentry_id, {})
                for battery in coordinator.batteries
            },
            # The measurements behind the learned times (their medians above), by battery and kind.
            "battery_response_samples_s": _response_samples(coordinator),
            # Times the control expects (learned, else the driver's or the general value).
            "battery_times_in_use_s": {
                battery.name: {
                    "step": round(controller.battery_response_s(battery.subentry_id), 2),
                    "start": round(controller.battery_start_response_s(battery.subentry_id), 2),
                    "reversal": round(controller.battery_reversal_response_s(battery.subentry_id), 2),
                    # Earlier the grid cannot follow a command (response measurements moving before are dropped).
                    "earliest_step": round(controller.earliest_response_s(battery.subentry_id, "step"), 2),
                }
                for battery in coordinator.batteries
            },
        },
        "cap_exceeded_for_s": _ago(coordinator.cap_exceeded_since, time.monotonic()),
        "snapshot": _plain(snapshot),
        "consumption_forecast": None
        if forecast is None
        else {"created": _plain(forecast.created), "hours": len(forecast.total), "nowcast_w": forecast.nowcast_w},
        "pv_accuracy_days": _plain(coordinator.pv_accuracy.days),
        # Hourly forecasts and production (see pv_forecast_log), about 3 kB per day.
        "pv_forecast_log": coordinator.pv_forecast_log.as_dict(),
        "consumers": [_plain(consumer) for consumer in coordinator.consumers],
        # Daily targets right now: settings, mode and what the plan counts with.
        "consumer_targets": {
            consumer.subentry_id: {
                "settings": _plain(coordinator.consumer_targets[consumer.subentry_id]),
                "state": _plain(coordinator.target_states.get(consumer.subentry_id)),
                "released": coordinator.consumer_released(consumer.subentry_id),
                "energy_wh": coordinator.target_energy_wh.get(consumer.subentry_id),
                "forecast_c": coordinator.target_forecast_c.get(consumer.subentry_id),
                "surplus_window": _plain(coordinator.surplus_windows.get(consumer.subentry_id)),
                "start_below_c": coordinator.target_start_below_c.get(consumer.subentry_id),
                "release_lowest_c": coordinator._release_lowest_c.get(consumer.subentry_id),
                "charge_target_c": coordinator.consumer_charge_target_c(consumer.subentry_id, dt_util.now()),
            }
            for consumer in coordinator.consumers
            if consumer.subentry_id in coordinator.consumer_targets
        },
        "consumer_learning": {
            consumer.subentry_id: {
                "in_use": consumer.subentry_id in coordinator.consumer_learning,
                "nominal_w": coordinator.consumer_learners[consumer.subentry_id].nominal_w,
                "thermostat_pauses": coordinator.consumer_learners[consumer.subentry_id].cycles,
            }
            for consumer in coordinator.consumers
        },
        "thermal_storage": {
            subentry_id: learner.as_dict()
            | {"capacity_wh": coordinator.thermal_capacity(subentry_id)}
            for subentry_id, learner in coordinator.thermal_learners.items()
        },
        "learned": {
            "pv_overestimate": coordinator.pv_overestimate,
            "consumption_underestimate": coordinator.consumption_underestimate,
            "charge_grid_target_w": coordinator.grid_targets.target_w(True),
            "discharge_grid_target_w": coordinator.grid_targets.target_w(False),
            "grid_target_samples": [len(coordinator.grid_targets.charge), len(coordinator.grid_targets.discharge)],
            "timing": coordinator.learned_timing,
            "control_interval_s": coordinator.control_interval_s,
            "grid_hold_s": coordinator.grid_hold_s,
            "morning_gap": coordinator.morning_gap.as_dict(),
            "battery_priority": coordinator.battery_priority_day.as_dict(),
            "vacation_days": coordinator.vacation_days.as_list(),
            "outdoor_power": {
                subentry_id: {**learner.as_dict(), "model": learner.model()}
                for subentry_id, learner in coordinator.outdoor_power.items()
            },
            "consumption_excluded_days": sorted(day.isoformat() for day in coordinator.forecaster.excluded_days),
            "night_reserve_pct": coordinator.night_reserve_pct(coordinator.settings),
            "average_window_s": coordinator.average_window_s,
        },
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SlemsConfigEntry
) -> dict[str, Any]:
    """Configuration, internal state of the system and of every battery."""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
            "subentries": [
                {
                    "type": subentry.subentry_type,
                    "title": subentry.title,
                    "data": async_redact_data(dict(subentry.data), TO_REDACT),
                }
                for subentry in entry.subentries.values()
            ],
        },
        **_system(coordinator),
        "batteries": [_battery(coordinator, battery) for battery in coordinator.batteries],
        "phases": _phases(coordinator),
    }


def _phases(coordinator: SlemsCoordinator) -> dict[str, Any] | None:
    """Learning the phases (see phases): statistics per device, by name, and the history taken."""
    if not coordinator.phases_measured:
        return None
    state = coordinator.phase_model.diagnostics()
    names = coordinator.phase_devices
    state["devices"] = {names.get(device, device): values for device, values in state["devices"].items()}
    return {**state, "history": coordinator.phase_history_status}


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: SlemsConfigEntry, device: DeviceEntry
) -> dict[str, Any]:
    """A battery device: its internal state; other devices: the whole entry."""
    coordinator = entry.runtime_data
    ids = {identifier for domain, identifier in device.identifiers if domain == DOMAIN}
    for battery in coordinator.batteries:
        if battery.subentry_id in ids:
            subentry = entry.subentries.get(battery.subentry_id)
            return {
                "subentry": async_redact_data(dict(subentry.data), TO_REDACT) if subentry else None,
                "settings": _plain(coordinator.settings),
                "battery": _battery(coordinator, battery),
            }
    return await async_get_config_entry_diagnostics(hass, entry)
