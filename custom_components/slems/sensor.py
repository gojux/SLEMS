"""Sensor platform for SLEMS."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import math
import time

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .currency import currency_code, symbols
from .display_hold import STRATEGY_HOLD_S, DisplayHold
from .const import CONF_PV_FORECAST_ENTRIES, CONF_WEATHER_ENTITY, FEED_IN_CAP_MIN_BUFFER_PCT
from .coordinator import GRID_COST_SENSORS, SlemsConfigEntry, SlemsCoordinator, SystemSnapshot
from .drivers import BatteryTelemetry
from .allocation import Strategy
from .battery_distribution import LossModel
from .battery_flows import FLOWS
from .cell_balancing import TOP_ZONE_V, BalancingPhase, balance_status
from .controller import ControlStatus
from .entity import SlemsBatteryEntity, SlemsConsumerEntity, SlemsSystemEntity
from .phases import Phase
from .forecast.accuracy import Accuracy
from .full_charge import is_due
from .consumer_targets import RUNNING_W, target_fits, target_temperature, window_opens, window_start
from .const import ControlMode, TargetType
from .grid_charge import shown_charge_w
from .grid_friendly import correction_weight
from .learning import CONSUMPTION_MIN_DAYS, MORNING_MIN_DAYS, PV_MIN_DAYS, TARGET_MIN_SAMPLES
from .problems import CAP_EXCEEDED_AFTER_S
from .pv_forecast import energy_on_day
from .tariff import Role, Side
from .tariff_comparison import configured_tariffs
from .trial import TrialStatus

# All values come from the coordinator: no entity fetches data on its own.
PARALLEL_UPDATES = 0

ATTRIBUTES_INTERVAL_S = 60.0
# The running interval of the peak power: often enough to follow it on the overview.
POWER_PEAK_ATTRIBUTES_S = 10.0
# The energy counters of a battery keep their value while the device reports
# up to this much less.
ENERGY_COUNTER_MAX_DIP_KWH = 0.1


def whole_minute(moment: datetime | None) -> datetime | None:
    """A planned moment for a state or an attribute, without its seconds.

    The latest start of a daily target follows the forecast of the storage
    temperature and moves by milliseconds in every cycle of the control: as
    an attribute each of them was a row in the recorder with all attributes
    (1.5 million rows and 2.3 GB in ten days). Earlier, never later: an
    automation starting on it is not late.
    """
    return None if moment is None else moment.replace(second=0, microsecond=0)


def rounded_state(value, precision: int | None):
    """A numeric state rounded to the display precision.

    The control runs every half second; every change of a state, even in
    the tenth decimal, is a row in the recorder. -0.0 becomes 0.0 and with
    precision 0 the state is an int, so it does not switch between 0 and 0.0.
    """
    if precision is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    if not math.isfinite(value):
        return value
    if precision <= 0:
        return int(round(value))
    return round(float(value), precision) + 0.0


def without_small_dip(value, held: float | None, max_dip: float) -> float | None:
    """A counter value, or ``held`` while the value is at most ``max_dip`` below it.

    Some devices step their energy counters back a little (a Venus by
    0.01-0.04 kWh); Home Assistant then warns about a total that is not
    increasing. A larger drop passes: the counter was reset.
    """
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    if held is not None and held - max_dip <= value < held:
        return held
    return value


@dataclass(frozen=True, kw_only=True)
class SystemSensorDescription(SensorEntityDescription):
    """Describes a system level sensor."""

    value_fn: Callable[[SystemSnapshot, SlemsCoordinator], float | None]
    attributes_fn: Callable[[SystemSnapshot, SlemsCoordinator], dict] | None = None
    # Attributes computed anew at most this often (s) unless the settings
    # changed: every change of them is a row in the recorder, also of
    # attributes it does not record.
    attributes_interval_s: float | None = None


@dataclass(frozen=True, kw_only=True)
class BatterySensorDescription(SensorEntityDescription):
    """Describes a per battery sensor."""

    value_fn: Callable[[BatteryTelemetry], float | str | bool | None]
    # A counter that keeps its value while the device reports up to this much
    # less (see without_small_dip).
    max_dip: float | None = None


def _power(key: str, **kwargs) -> dict:
    return {
        "key": key,
        "translation_key": key,
        "device_class": SensorDeviceClass.POWER,
        "state_class": SensorStateClass.MEASUREMENT,
        "native_unit_of_measurement": UnitOfPower.WATT,
        "suggested_display_precision": 0,
        **kwargs,
    }


def _power_peak_attributes(snapshot: SystemSnapshot, coordinator: SlemsCoordinator) -> dict:
    """The month's peak with a power price (see power_peak) for the overview."""
    peak = coordinator.peak_state()
    if peak is None:
        return {}
    plan = snapshot.grid_charge
    raised = plan is not None and plan.raised_limit_w is not None
    raised_from = plan.acts_from(dt_util.now()) if raised else None
    return {
        # The price plan imports above this month's peak on purpose (see
        # grid_charge.choose_import_limit): up to this power, what that is
        # expected to gain until the end of the month, and from when the plan
        # acts (the running period: it does now; None: in no period left).
        "raised_limit_kw": round(plan.raised_limit_w / 1000, 2) if raised else None,
        "raised_gain": round(plan.raised_gain or 0.0, 2) if raised else None,
        "raised_from": raised_from.isoformat() if raised_from else None,
        "measured_kw": round(peak.measured_kw, 2),
        "peak_start": peak.peak_start.isoformat() if peak.peak_start else None,
        "min_kw": peak.min_kw,
        "free_kw": round(peak.free_kw, 2),
        "cost": round(peak.cost, 2),
        "extra_cost": round(peak.extra_cost, 2),
        "interval_start": peak.interval_start.isoformat(),
        "interval_min": peak.interval_s // 60,
        "interval_mean_kw": round(peak.mean_kw, 2),
        # Outside the time window of the power price the interval does not count.
        "interval_counted": peak.counted,
        # Import allowed for the rest of the interval while peak shaving is on.
        "allowed_w": (
            None
            if snapshot.peak_shaving_allowed_w is None or math.isinf(snapshot.peak_shaving_allowed_w)
            else round(snapshot.peak_shaving_allowed_w)
        ),
    }


def _average_soc(snapshot: SystemSnapshot, coordinator: SlemsCoordinator) -> float | None:
    """Capacity weighted SoC over all enabled, readable batteries."""
    energy = capacity = 0.0
    for battery in coordinator.batteries:
        telemetry = snapshot.batteries.get(battery.subentry_id)
        if not battery.plannable or telemetry is None or telemetry.soc_pct is None:
            continue
        battery_capacity = battery.capacity_wh
        energy += telemetry.soc_pct * battery_capacity
        capacity += battery_capacity
    return energy / capacity if capacity else None


def _soc_limit_total(attribute: str) -> Callable[[SystemSnapshot, SlemsCoordinator], float | None]:
    """Capacity weighted SoC limit (``min_soc_pct`` / ``max_soc_pct``) over the
    batteries of ``_average_soc``, for evcc's battery meter."""

    def value(snapshot: SystemSnapshot, coordinator: SlemsCoordinator) -> float | None:
        weighted = capacity = 0.0
        for battery in coordinator.batteries:
            telemetry = snapshot.batteries.get(battery.subentry_id)
            if not battery.plannable or telemetry is None or telemetry.soc_pct is None:
                continue
            weighted += getattr(battery.limits, attribute) * battery.capacity_wh
            capacity += battery.capacity_wh
        return weighted / capacity if capacity else None

    return value


def _stored_energy_kwh(snapshot: SystemSnapshot, coordinator: SlemsCoordinator) -> float | None:
    """Energy stored in all enabled, readable batteries (kWh)."""
    energy = None
    for battery in coordinator.batteries:
        telemetry = snapshot.batteries.get(battery.subentry_id)
        if not battery.plannable or telemetry is None or telemetry.soc_pct is None:
            continue
        stored = telemetry.soc_pct / 100 * battery.capacity_wh / 1000
        energy = (energy or 0.0) + stored
    return energy


def _capacity_kwh(snapshot: SystemSnapshot, coordinator: SlemsCoordinator) -> float | None:
    """Capacity of the batteries counted in the stored energy total (kWh)."""
    capacities = [
        battery.capacity_wh / 1000
        for battery in coordinator.batteries
        if battery.plannable
        and (telemetry := snapshot.batteries.get(battery.subentry_id)) is not None
        and telemetry.soc_pct is not None
    ]
    return round(sum(capacities), 2) if capacities else None


def _accuracy_value(accuracy: Accuracy | None) -> float | None:
    """Accuracy in %: 100 − mean daily error."""
    if accuracy is None or accuracy.daily_error is None:
        return None
    return round(max(0.0, 100 * (1 - accuracy.daily_error)), 1)


def _accuracy_attributes(accuracy: Accuracy | None, tomorrow_wh: float | None) -> dict:
    def pct(value: float | None) -> float | None:
        return None if value is None else round(100 * value, 1)

    tomorrow = dt_util.now().date() + timedelta(days=1)
    expected = accuracy.expected_error(tomorrow) if accuracy else None
    return {
        "evaluated_days": len(accuracy.days) if accuracy else 0,
        # Mean |error| of the daily energy and its signed mean (+: too high).
        "daily_error_pct": pct(accuracy.daily_error) if accuracy else None,
        "bias_pct": pct(accuracy.bias) if accuracy else None,
        "hourly_error_pct": pct(accuracy.hourly_error) if accuracy else None,
        "tomorrow_forecast_kwh": None if tomorrow_wh is None else round(tomorrow_wh / 1000, 2),
        "tomorrow_expected_error_kwh": (
            None
            if tomorrow_wh is None or expected is None
            else round(tomorrow_wh * expected / 1000, 2)
        ),
        "days": [
            {
                "date": d.day.isoformat(),
                "forecast_kwh": round(d.forecast_wh / 1000, 2),
                "actual_kwh": round(d.actual_wh / 1000, 2),
            }
            for d in (accuracy.days if accuracy else [])
        ],
    }


def _consumption_accuracy_attributes(s: SystemSnapshot, c: SlemsCoordinator) -> dict:
    accuracy = c.forecaster.accuracy
    tomorrow = dt_util.now().date() + timedelta(days=1)
    forecast = s.consumption_forecast
    attributes = _accuracy_attributes(
        accuracy, forecast.energy_on_day(tomorrow) if forecast else None
    )
    attributes["history_days"] = accuracy.history_days if accuracy else 0
    attributes["heat_pump_days"] = accuracy.heat_pump_days if accuracy else 0
    # Raised after a rise of the consumption (see forecast, NOWCAST_*).
    attributes["nowcast_w"] = forecast.nowcast_w if forecast else 0.0
    return attributes


def _kwh(wh: float) -> float:
    return round(wh / 1000, 2)


def _time(moment) -> str | None:
    """A moment of the feed-in cap as an attribute, without its seconds: the
    export starts "now" while it runs (see whole_minute)."""
    return whole_minute(moment).isoformat() if moment is not None else None


def _cap_absorb_kwh(s: SystemSnapshot, _: SlemsCoordinator) -> float | None:
    if s.feed_in_cap is None:
        return None
    return sum(block.absorbed_wh for block in s.feed_in_cap.day_blocks()) / 1000


def _cap_exceeded(c: SlemsCoordinator) -> bool:
    since = c.cap_exceeded_since
    return since is not None and time.monotonic() - since >= CAP_EXCEEDED_AFTER_S


def _cap_attributes(s: SystemSnapshot, c: SlemsCoordinator) -> dict:
    cap = s.feed_in_cap
    min_buffer = _kwh(c.settings.pv_peak_power_kwp * 1000 * FEED_IN_CAP_MIN_BUFFER_PCT / 100)
    if cap is None:
        return {
            "limit_w": round(c.settings.feed_in_cap_limit_w),
            "min_buffer_kwh": min_buffer,
            "limit_exceeded": _cap_exceeded(c),
        }
    day = cap.day_blocks()
    return {
        "limit_w": round(cap.limit_w),
        "min_buffer_kwh": min_buffer,
        "peak_start": _time(day[0].start) if day else None,
        "peak_end": _time(day[-1].end) if day else None,
        "excess_kwh": _kwh(sum(b.excess_wh for b in day)),
        "curtailed_kwh": _kwh(sum(b.curtailed_wh for b in day)),
        "required_space_kwh": _kwh(cap.required_space_wh),
        "free_now_kwh": _kwh(cap.free_now_wh),
        "export_needed_kwh": _kwh(cap.export_needed_wh),
        "export_possible_kwh": _kwh(cap.export_possible_wh),
        "export_start": _time(cap.export_start),
        "export_until": _time(cap.export_until),
        "export_power_w": round(cap.export_power_w),
        "hold_charging": cap.hold_charging,
        "buffer_pct": (
            None if s.feed_in_cap_buffer_pct is None else round(s.feed_in_cap_buffer_pct, 1)
        ),
        "buffer_source": s.feed_in_cap_buffer_source,
        "buffer_days": s.feed_in_cap_buffer_days,
        "peaks": [
            {
                "start": _time(b.start),
                "end": _time(b.end),
                "excess_kwh": _kwh(b.excess_wh),
                "absorbed_kwh": _kwh(b.absorbed_wh),
                "curtailed_kwh": _kwh(b.curtailed_wh),
            }
            for b in cap.blocks
        ],
        "problems": cap.problems,
        "buffer_short": cap.buffer_short,
        "takeover_kwh": _kwh(cap.takeover_wh),
        "takeover_consumers": c.takeover_consumers(s),
        "limit_exceeded": _cap_exceeded(c),
        "missing_batteries": [
            {"name": name, "reason": reason} for name, reason in c.missing_batteries(s)
        ],
    }


def _pct(share: float | None) -> float | None:
    return None if share is None else round(share * 100, 1)


def _learned_attributes(s: SystemSnapshot, c: SlemsCoordinator) -> dict:
    """Learned values and their basis (see learning); None: not enough data yet."""
    now = dt_util.now()
    pv_share, pv_days = c.pv_overestimate
    consumption_share, consumption_days = c.consumption_underestimate
    today_pv, today_consumption = c._rest_of_day_energy(s, now)
    next_pv, next_consumption = c._next_day_energy(s, now)
    both = pv_share is not None and consumption_share is not None
    timing = c.learned_timing
    # The part learned while the other one is not (see secured_buffer_wh).
    partial = None
    if not both and (pv_share is not None or consumption_share is not None):
        partial = (pv_share or 0.0) * today_pv + (consumption_share or 0.0) * today_consumption

    def kwh(wh: float | None) -> float | None:
        return None if wh is None else round(wh / 1000, 2)

    return {
        "pv_overestimate_pct": _pct(pv_share),
        "pv_days": pv_days,
        "consumption_underestimate_pct": _pct(consumption_share),
        "consumption_days": consumption_days,
        "grid_friendly_buffer_kwh": kwh(
            pv_share * today_pv + (consumption_share or 0.0) * c._consumption_while_pv_wh(s, now)
            if pv_share is not None
            else None
        ),
        "charge_secured_buffer_kwh": kwh(
            pv_share * today_pv + consumption_share * today_consumption if both else None
        ),
        "charge_secured_buffer_partial_kwh": kwh(partial),
        "night_buffer_kwh": kwh(
            pv_share * next_pv + consumption_share * next_consumption if both else None
        ),
        # What the night discharge keeps for the next day: learned, partly learned or set.
        "night_buffer_in_effect_kwh": kwh(c.secured_buffer_wh(c.settings, next_pv, next_consumption)),
        "charge_grid_target_w": c.grid_targets.target_w(True),
        "discharge_grid_target_w": c.grid_targets.target_w(False, c.settings.grid_targets_no_import),
        "grid_target_samples": [len(c.grid_targets.charge), len(c.grid_targets.discharge)],
        "control_interval_s": timing[0] if timing else None,
        "surplus_average_window_s": timing[1] if timing else None,
        "control_gain": round(c.controller.gain, 2),
        "night_reserve_pct": c.morning_gap.reserve_pct(c.settings.night_reserve_coverage_pct),
        # Automatic battery priority: the night consumption kept at the last
        # PV takeover, its day and the threshold from it (None until computed).
        "battery_priority_night_kwh": kwh(c.battery_priority_day.night_wh),
        "battery_priority_day": c.battery_priority_day.day.isoformat() if c.battery_priority_day.day else None,
        "battery_priority_soc_pct": _battery_priority_pct(s, c),
        "morning_days": len(c.morning_gap.days),
        # Data per basis of the learned values: [recorded, needed].
        "learning_progress": {
            "pv": [pv_days, PV_MIN_DAYS],
            "consumption": [consumption_days, CONSUMPTION_MIN_DAYS],
            "morning": [len(c.morning_gap.days), MORNING_MIN_DAYS],
            "grid_target_charge": [len(c.grid_targets.charge), TARGET_MIN_SAMPLES],
            "grid_target_discharge": [len(c.grid_targets.discharge), TARGET_MIN_SAMPLES],
        },
    }


def _battery_priority_pct(s: SystemSnapshot, c: SlemsCoordinator) -> float | None:
    battery = c._battery_group(s, planning=True)
    if battery is None or c.battery_priority_day.night_wh is None:
        return None
    return round(c.battery_priority_soc_pct(replace(c.settings, battery_priority_auto=True), battery), 1)


def _learned_in_use(s: SystemSnapshot, c: SlemsCoordinator) -> int:
    """Number of learned values in effect (switched on and enough data)."""
    settings = c.settings
    a = _learned_attributes(s, c)
    return sum(
        (
            settings.grid_friendly_buffer_auto and a["grid_friendly_buffer_kwh"] is not None,
            settings.charge_secured_buffer_auto and a["charge_secured_buffer_kwh"] is not None,
            settings.grid_targets_auto and a["charge_grid_target_w"] is not None,
            settings.grid_targets_auto and a["discharge_grid_target_w"] is not None,
            settings.timing_auto and a["control_interval_s"] is not None,
            settings.auto_gain,
            settings.night_reserve_auto and a["night_reserve_pct"] is not None,
        )
    ) + sum(1 for b in c.batteries if b.learn_capacity and b.capacity_learner.capacity_wh is not None)


def _pv_accuracy_attributes(s: SystemSnapshot, c: SlemsCoordinator) -> dict:
    tomorrow = dt_util.now().date() + timedelta(days=1)
    tomorrow_wh = energy_on_day(s.pv_forecast, tomorrow) if s.pv_forecast else None
    attributes = _accuracy_attributes(c.pv_accuracy.accuracy(), tomorrow_wh)
    attributes["recorded_days"] = len(c.pv_accuracy.days)
    return attributes


def _pv_forecast_kwh(day_offset: int) -> Callable[[SystemSnapshot, SlemsCoordinator], float | None]:
    def value(snapshot: SystemSnapshot, _: SlemsCoordinator) -> float | None:
        if snapshot.pv_forecast is None:
            return None
        day = dt_util.now().date() + timedelta(days=day_offset)
        return energy_on_day(snapshot.pv_forecast, day) / 1000

    return value


def _energy_forecast(key: str, day_offset: int) -> SystemSensorDescription:
    return SystemSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=_pv_forecast_kwh(day_offset),
    )


SYSTEM_SENSORS: tuple[SystemSensorDescription, ...] = (
    SystemSensorDescription(**_power("grid_power"), value_fn=lambda s, _: s.grid_power_w),
    SystemSensorDescription(**_power("pv_power"), value_fn=lambda s, _: s.pv_power_w),
    SystemSensorDescription(**_power("own_pv_curtailed"), value_fn=lambda s, _: s.own_pv_curtail_w),
    SystemSensorDescription(**_power("house_power"), value_fn=lambda s, _: s.house_power_w),
    SystemSensorDescription(**_power("base_load"), value_fn=lambda s, _: s.base_load_w),
    SystemSensorDescription(
        **_power("total_consumption"), value_fn=lambda s, _: s.total_consumption_w
    ),
    _energy_forecast("pv_forecast_today", 0),
    _energy_forecast("pv_forecast_tomorrow", 1),
    SystemSensorDescription(
        key="outdoor_temperature",
        translation_key="outdoor_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=lambda s, _: s.outdoor_temperature_c,
    ),
    SystemSensorDescription(
        **_power("grid_power_filtered"),
        entity_registry_enabled_default=False,
        value_fn=lambda s, _: s.grid_power_filtered_w,
    ),
    SystemSensorDescription(
        **_power("available_power"), value_fn=lambda s, _: s.available_power_w
    ),
    SystemSensorDescription(
        **_power("planned_battery_power"),
        value_fn=lambda s, _: s.allocation.battery_power_w if s.allocation else None,
    ),
    SystemSensorDescription(
        key="allocation_strategy",
        translation_key="allocation_strategy",
        device_class=SensorDeviceClass.ENUM,
        options=[strategy.value for strategy in Strategy],
        value_fn=lambda s, _: s.allocation.strategy.value if s.allocation else None,
        attributes_fn=lambda s, c: {
            # Length (min) of the periods of the price plan below.
            "price_plan_period_min": 15,
            "price_hold_slots": sorted(start.isoformat() for start in s.price_hold.hold_slots)
            if s.price_hold
            else [],
            "price_hold_until": s.price_hold.until.isoformat() if s.price_hold else None,
            "price_covered_from_ct": round(s.price_hold.covered_from_ct, 2) if s.price_hold else None,
            # Planned charging from the grid: W per local period start.
            "grid_charge": {
                start.isoformat(): round(w)
                for start, w in shown_charge_w(s.grid_charge, s.grid_charge_running).items()
            },
            "grid_charge_saving_ct": round(s.grid_charge.saving_ct) if s.grid_charge else None,
            # Planned feed-in from the batteries: W per local period start.
            "battery_export": {start.isoformat(): round(w) for start, w in s.grid_charge.export_w.items()}
            if s.grid_charge
            else {},
            # Surplus periods in which the batteries keep room for cheaper ones: W cap.
            "charge_caps": {start.isoformat(): round(w) for start, w in s.grid_charge.charge_caps_w.items()}
            if s.grid_charge
            else {},
            # Only a credit that changes over the day makes feeding in at the right time pay.
            "battery_export_effective": c.battery_export_effective(),
        },
    ),
    SystemSensorDescription(
        key="control_status",
        translation_key="control_status",
        device_class=SensorDeviceClass.ENUM,
        options=[status.value for status in ControlStatus],
        value_fn=lambda _, c: c.controller.status.value,
        attributes_fn=lambda _, c: {
            "control_interval_s": c.control_interval_s,
            "average_window_s": c.average_window_s,
            "timing_auto": c.settings.timing_auto,
            "gain_auto": c.settings.auto_gain,
            "gain_setting": c.settings.control_gain,
            "has_tariff": bool(configured_tariffs(c.config_entry)),
            # Prices of the current tariff follow the market: the price control can pay.
            "market_priced": any(
                tariff.role is Role.CURRENT and any(item.unit.dynamic for item in tariff.items)
                for tariff in configured_tariffs(c.config_entry).values()
            ),
        },
    ),
    SystemSensorDescription(
        key="control_gain_current",
        translation_key="control_gain_current",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _, c: c.controller.gain,
    ),
    SystemSensorDescription(
        key="meter_interval",
        translation_key="meter_interval",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _, c: c.controller.meter.interval_s,
        attributes_interval_s=ATTRIBUTES_INTERVAL_S,
        attributes_fn=lambda _, c: {
            "source": c.grid_source,
            "modbus": c.grid_meter.diagnostics(time.monotonic()) if c.grid_meter else None,
        },
    ),
    SystemSensorDescription(
        key="battery_response_time",
        translation_key="battery_response_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda _, c: c.controller.battery_response.response_s,
        attributes_fn=lambda _, c: {
            "per_battery": c.controller.battery_responses.as_dict(),
            # Last probe step per battery (see response_probe), shown under Details.
            "probes": {
                b.subentry_id: {
                    "at": b.probe_record.at,
                    "reason": b.probe_record.reason,
                    "dead_time_s": b.probe_record.dead_time_s,
                    "phase": b.probe_record.phase,
                    "failed": b.probe_record.failed,
                    "running": b.probe is not None,
                }
                for b in c.batteries
                if b.probe_record.at is not None or b.probe_record.failed is not None or b.probe is not None
            },
        },
    ),
    SystemSensorDescription(
        key="night_discharge_target_soc",
        translation_key="night_discharge_target_soc",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda s, _: (
            s.night_discharge.target_soc_pct if s.night_discharge else None
        ),
    ),
    SystemSensorDescription(
        **_power("night_discharge_power"),
        value_fn=lambda s, _: s.night_discharge.power_w if s.night_discharge else None,
    ),
    SystemSensorDescription(
        **_power("feed_in_limit"),
        value_fn=lambda s, _: s.feed_in_limit_w,
        attributes_interval_s=ATTRIBUTES_INTERVAL_S,
        attributes_fn=lambda s, c: {
            # disabled / no_forecast / not_enough_surplus; None with a limit
            "reason": s.feed_in_limit_reason,
            "day_plan": s.day_plan,
            "day_plan_tomorrow": s.day_plan_tomorrow,
            "exported_today_kwh": (
                None if c.exported_today_wh is None else _kwh(c.exported_today_wh)
            ),
        },
    ),
    SystemSensorDescription(
        key="pv_correction",
        translation_key="pv_correction",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda s, _: s.pv_correction * 100,
        attributes_fn=lambda s, _: {
            # Share of today's forecast energy passed and the weight of the
            # correction for the rest of the day (the next hours: more).
            "elapsed_share_pct": round(s.pv_elapsed_share * 100),
            "weight_rest_of_day_pct": round(correction_weight(s.pv_elapsed_share, 24) * 100),
            "weight_now_pct": round(correction_weight(s.pv_elapsed_share, 0) * 100),
        },
    ),
    SystemSensorDescription(
        key="expected_surplus_energy",
        translation_key="expected_surplus_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=lambda s, _: (
            None if s.expected_surplus_wh is None else s.expected_surplus_wh / 1000
        ),
    ),
    SystemSensorDescription(
        **_power("battery_power_total"), value_fn=lambda s, _: s.battery_power_w
    ),
    # The same with discharging positive, as evcc expects it for a battery.
    SystemSensorDescription(
        **_power("battery_power_discharge_positive"),
        value_fn=lambda s, _: None if s.battery_power_w is None else -s.battery_power_w,
    ),
    SystemSensorDescription(
        key="battery_soc_total",
        translation_key="battery_soc_total",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=_average_soc,
    ),
    *(
        SystemSensorDescription(
            key=f"battery_{limit}_soc_total",
            translation_key=f"battery_{limit}_soc_total",
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            suggested_display_precision=0,
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=_soc_limit_total(f"{limit}_soc_pct"),
        )
        for limit in ("min", "max")
    ),
    SystemSensorDescription(
        **_power("peak_shaving_limit"),
        value_fn=lambda s, _: s.peak_shaving_limit_w,
        attributes_fn=lambda s, c: {
            "mode": c.settings.peak_shaving_mode.value,
            # The threshold in effect (automatic with the mode auto_threshold).
            "threshold_pct": None if s.peak_threshold_pct is None else round(s.peak_threshold_pct, 1),
            "threshold_full": s.peak_threshold_full,
            # Why the economic mode works as the automatic limit (see ForecastPlan).
            "economic_fallback": s.peak_economic_fallback,
            # For the note on the energy left above the minimum SoC.
            "min_soc_pct": round(c.min_soc_pct, 1),
            "capacity_kwh": round(
                sum(b.capacity_wh for b in c.batteries if b.plannable) / 1000, 2
            ),
        },
    ),
    SystemSensorDescription(
        key="power_peak",
        translation_key="power_peak",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=2,
        value_fn=lambda s, c: None if (peak := c.peak_state()) is None else round(peak.billed_kw, 2),
        attributes_fn=_power_peak_attributes,
        attributes_interval_s=POWER_PEAK_ATTRIBUTES_S,
    ),
    SystemSensorDescription(
        key="feed_in_cap_energy",
        translation_key="feed_in_cap_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=_cap_absorb_kwh,
        attributes_fn=_cap_attributes,
        attributes_interval_s=ATTRIBUTES_INTERVAL_S,
    ),
    SystemSensorDescription(
        key="feed_in_cap_export",
        translation_key="feed_in_cap_export",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=lambda s, _: (
            None if s.feed_in_cap is None else s.feed_in_cap.export_needed_wh / 1000
        ),
    ),
    SystemSensorDescription(
        key="consumption_forecast_accuracy",
        translation_key="consumption_forecast_accuracy",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda _, c: _accuracy_value(c.forecaster.accuracy),
        attributes_fn=_consumption_accuracy_attributes,
    ),
    SystemSensorDescription(
        key="pv_forecast_accuracy",
        translation_key="pv_forecast_accuracy",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda _, c: _accuracy_value(c.pv_accuracy.accuracy()),
        attributes_fn=_pv_accuracy_attributes,
    ),
    SystemSensorDescription(
        key="learned_values",
        translation_key="learned_values",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_learned_in_use,
        attributes_fn=_learned_attributes,
    ),
    SystemSensorDescription(
        key="battery_energy_total",
        translation_key="battery_energy_total",
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=_stored_energy_kwh,
        attributes_fn=lambda s, c: {
            "capacity_kwh": _capacity_kwh(s, c),
            # Energy the batteries can spare for consumers on battery support
            # "automatic" (see battery_support).
            "support_budget_kwh": (
                None
                if c.support_budget.budget_wh is None
                else round(c.support_budget.budget_wh / 1000, 2)
            ),
        },
    ),
)

BATTERY_SENSORS: tuple[BatterySensorDescription, ...] = (
    BatterySensorDescription(
        key="battery_soc",
        translation_key="battery_soc",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda t: t.soc_pct,
    ),
    BatterySensorDescription(**_power("battery_power"), value_fn=lambda t: t.power_w),
)

# Optional sensors, created only if the driver reports the key.
BATTERY_EXTRA_SENSORS: tuple[BatterySensorDescription, ...] = (
    BatterySensorDescription(
        **_power("ac_power"),
        # Grid side power, +discharge / -charge: the convention of the Home
        # Assistant energy dashboard for battery power.
        value_fn=lambda t: -t.ac_power_w if t.ac_power_w is not None else None,
    ),
    BatterySensorDescription(**_power("own_pv_power"), value_fn=lambda t: t.pv_w),
    BatterySensorDescription(**_power("output_power"), value_fn=lambda t: t.output_w),
    BatterySensorDescription(**_power("input_power"), value_fn=lambda t: t.input_w),
    BatterySensorDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda t: t.extra.get("battery_voltage"),
    ),
    BatterySensorDescription(
        key="internal_temperature",
        translation_key="internal_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda t: t.extra.get("internal_temperature"),
    ),
    BatterySensorDescription(
        key="max_cell_voltage",
        translation_key="max_cell_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=3,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda t: t.extra.get("max_cell_voltage"),
    ),
    BatterySensorDescription(
        key="min_cell_voltage",
        translation_key="min_cell_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=3,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda t: t.extra.get("min_cell_voltage"),
    ),
    BatterySensorDescription(
        key="inverter_state",
        translation_key="inverter_state",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "sleep",
            "standby",
            "charge",
            "discharge",
            "backup",
            "ota_upgrade",
            "bypass",
            "unknown",
        ],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda t: t.extra.get("inverter_state"),
    ),
    BatterySensorDescription(
        key="cycle_count",
        translation_key="cycle_count",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda t: t.extra.get("cycle_count"),
    ),
    BatterySensorDescription(
        key="total_charging_energy",
        translation_key="total_charging_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda t: t.extra.get("total_charging_energy"),
        max_dip=ENERGY_COUNTER_MAX_DIP_KWH,
    ),
    BatterySensorDescription(
        key="total_discharging_energy",
        translation_key="total_discharging_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda t: t.extra.get("total_discharging_energy"),
        max_dip=ENERGY_COUNTER_MAX_DIP_KWH,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SlemsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up SLEMS sensors."""
    coordinator = entry.runtime_data
    config = entry.options or entry.data
    async_add_entities(
        (StrategySensor if description.key == "allocation_strategy" else SystemSensor)(
            coordinator, description
        )
        for description in SYSTEM_SENSORS
        if (config.get(CONF_PV_FORECAST_ENTRIES) or not description.key.startswith("pv_forecast"))
        and (config.get(CONF_WEATHER_ENTITY) or description.key != "outdoor_temperature")
        # Only with a battery that can curtail its own PV for the feed-in cap.
        and (
            description.key != "own_pv_curtailed"
            or any(b.driver.capabilities.own_pv and b.driver.capabilities.controllable for b in coordinator.batteries)
        )
    )
    async_add_entities(
        ConsumptionForecastSensor(coordinator, key, day_offset)
        for key, day_offset in (("consumption_forecast_today", 0), ("consumption_forecast_tomorrow", 1))
    )
    async_add_entities([MarketPriceSensor(coordinator), PriceSavingSensor(coordinator)])
    async_add_entities(
        [
            KwhPriceSensor(coordinator, "import_price", Side.IMPORT),
            KwhPriceSensor(coordinator, "export_price", Side.EXPORT),
            *(GridCostSensor(coordinator, side) for side in GRID_COST_SENSORS),
        ]
    )
    for battery in coordinator.batteries:
        extra_keys = battery.driver.extra_telemetry_keys
        descriptions = BATTERY_SENSORS + tuple(
            d for d in BATTERY_EXTRA_SENSORS if d.key in extra_keys
        )
        async_add_entities(
            [
                *(BatterySensor(coordinator, battery, d) for d in descriptions),
                StoredEnergySensor(coordinator, battery),
                *([FirmwareSensor(coordinator, battery)] if battery.driver.has_connection else []),
                EfficiencySensor(coordinator, battery),
                WearCostSensor(coordinator, battery),
                PlannedBatteryPowerSensor(coordinator, battery),
                LearnedCapacitySensor(coordinator, battery),
                *(FlowEnergySensor(coordinator, battery, flow) for flow in FLOWS),
                LastFullChargeSensor(coordinator, battery),
                *(
                    [
                        CellDeltaSensor(coordinator, battery),
                        TopCellDeltaSensor(coordinator, battery),
                        BalancingPhaseSensor(coordinator, battery),
                    ]
                    if battery.supports_balancing
                    else []
                ),
                *(
                    [
                        AllowedPowerSensor(coordinator, battery, charging=True),
                        AllowedPowerSensor(coordinator, battery, charging=False),
                        SelfTestSensor(coordinator, battery),
                    ]
                    if battery.driver.capabilities.controllable
                    else []
                ),
                *([TrialSensor(coordinator, battery)] if battery.trial is not None else []),
            ],
            config_subentry_id=battery.subentry_id,
        )
    if coordinator.phases_measured:
        for battery in coordinator.batteries:
            async_add_entities([BatteryPhaseSensor(coordinator, battery)], config_subentry_id=battery.subentry_id)
        for consumer in coordinator.consumers:
            if consumer.included_in_meter:
                async_add_entities(
                    [ConsumerPhaseSensor(coordinator, consumer)], config_subentry_id=consumer.subentry_id
                )
    for consumer in coordinator.consumers:
        if consumer.controllable:
            async_add_entities(
                [
                    PlannedConsumerPowerSensor(coordinator, consumer),
                    LearnedConsumerPowerSensor(coordinator, consumer),
                    *(
                        [StorageCapacitySensor(coordinator, consumer)]
                        if consumer.temperature_entity_ids
                        else []
                    ),
                    *(
                        [LatestStartSensor(coordinator, consumer)]
                        if consumer.control_mode is ControlMode.RELEASE
                        else []
                    ),
                    *(
                        [ChargeTargetSensor(coordinator, consumer)]
                        if consumer.control_mode is ControlMode.RELEASE and consumer.temperature_entity_ids
                        else []
                    ),
                ],
                config_subentry_id=consumer.subentry_id,
            )


class SystemSensor(SlemsSystemEntity, SensorEntity):
    """System level sensor."""

    entity_description: SystemSensorDescription
    # Large or changing with every sample (a new attributes row each time).
    _unrecorded_attributes = frozenset(
        {
            "day_plan",
            "day_plan_tomorrow",
            "days",
            "peaks",
            "exported_today_kwh",
            "modbus",
            "grid_target_samples",
            "learning_progress",
            # The running interval of the peak power, every POWER_PEAK_ATTRIBUTES_S.
            "interval_start",
            "interval_mean_kw",
            "allowed_w",
        }
    )

    def __init__(
        self, coordinator: SlemsCoordinator, description: SystemSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        # (monotonic time, settings, attributes) of the last computation.
        self._attributes: tuple[float, object, dict] | None = None

    @property
    def native_value(self) -> float | None:
        return rounded_state(
            self.entity_description.value_fn(self.coordinator.data, self.coordinator),
            self.suggested_display_precision,
        )

    @property
    def extra_state_attributes(self) -> dict | None:
        description = self.entity_description
        if description.attributes_fn is None:
            return None
        now = time.monotonic()
        settings = self.coordinator.settings
        cached = self._attributes
        if (
            description.attributes_interval_s is not None
            and cached is not None
            and now - cached[0] < description.attributes_interval_s
            and cached[1] == settings
        ):
            return cached[2]
        attributes = description.attributes_fn(self.coordinator.data, self.coordinator)
        # A copy: the settings are changed in place.
        self._attributes = (now, replace(settings), attributes)
        return attributes


class StrategySensor(SystemSensor):
    """Strategy of the allocation; shows a new strategy only once it lasted.

    The control switches the strategy for a second or two when a short load
    peak causes feed-in; such changes would fill the history and the logbook.
    """

    def __init__(
        self, coordinator: SlemsCoordinator, description: SystemSensorDescription
    ) -> None:
        super().__init__(coordinator, description)
        self._hold = DisplayHold(STRATEGY_HOLD_S)

    @property
    def native_value(self) -> str | None:
        return self._hold.update(super().native_value, time.monotonic())


class BatterySensor(SlemsBatteryEntity, SensorEntity):
    """Per battery sensor."""

    entity_description: BatterySensorDescription

    def __init__(self, coordinator, battery, description: BatterySensorDescription) -> None:
        super().__init__(coordinator, battery, description.key)
        self.entity_description = description
        self._held: float | None = None

    @property
    def native_value(self) -> float | str | bool | None:
        telemetry = self.coordinator.data.batteries.get(self.battery.subentry_id)
        if telemetry is None:
            return None
        value = self.entity_description.value_fn(telemetry)
        if (max_dip := self.entity_description.max_dip) is not None:
            value = without_small_dip(value, self._held, max_dip)
            if value is not None:
                self._held = value
        return rounded_state(value, self.suggested_display_precision)


class FirmwareSensor(SlemsBatteryEntity, SensorEntity):
    """EMS firmware version; all versions and device data as attributes."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "firmware")

    @property
    def available(self) -> bool:
        # Kept from the last read, also while the communication is paused.
        return self.coordinator.last_update_success and bool(self.battery.device_info)

    @property
    def native_value(self) -> str | None:
        return self.battery.device_info.get("ems_version")

    @property
    def extra_state_attributes(self) -> dict:
        return dict(self.battery.device_info)


class StoredEnergySensor(SlemsBatteryEntity, SensorEntity):
    """Energy stored in the battery (state of charge × capacity)."""

    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "stored_energy")

    @property
    def native_value(self) -> float | None:
        telemetry = self.coordinator.data.batteries.get(self.battery.subentry_id)
        if telemetry is None or telemetry.soc_pct is None:
            return None
        return rounded_state(
            telemetry.soc_pct / 100 * self.battery.capacity_wh / 1000, self.suggested_display_precision
        )

    @property
    def extra_state_attributes(self) -> dict:
        return {"capacity_kwh": round(self.battery.capacity_wh / 1000, 2)}


class EfficiencySensor(SlemsBatteryEntity, SensorEntity):
    """Round trip efficiency currently used for the battery."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_suggested_display_precision = 1
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "round_trip_efficiency")

    @property
    def available(self) -> bool:
        # Also meaningful while the battery is temporarily unreachable.
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> float:
        return rounded_state(self.battery.efficiency.round_trip * 100, self.suggested_display_precision)

    @property
    def extra_state_attributes(self) -> dict:
        efficiency = self.battery.efficiency
        return {"mode": efficiency.mode.value, "measured": efficiency.is_learned}


SELF_TEST_STATES = [
    "pending", "running", "ok", "unclear", "warning", "failed",
    "not_active", "paused", "grid_stale", "unreadable", "cancelled",
]


class SelfTestSensor(SlemsBatteryEntity, SensorEntity):
    """State of the self-test: asked for, running, or the result of the last one."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = SELF_TEST_STATES
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "self_test_result")

    @property
    def native_value(self) -> str | None:
        battery = self.battery
        if battery.self_test is not None:
            return "running"
        if battery.self_test_pending:
            return "pending"
        last = battery.self_test_last
        return last.get("result") if last else None

    @property
    def extra_state_attributes(self) -> dict:
        battery = self.battery
        test = battery.self_test
        data = test.as_dict() if test is not None else dict(battery.self_test_last or {})

        def iso(timestamp: float | None) -> str | None:
            return None if timestamp is None else dt_util.utc_from_timestamp(timestamp).isoformat()

        return {
            "phase": data.get("phase"),
            "phase_since": iso(
                None if test is None or test.phase_start is None
                else dt_util.utcnow().timestamp() - (time.monotonic() - test.phase_start)
            ),
            # Progress of a running test: the current phase as step of all.
            "step": None if test is None else test.current_step,
            "steps": None if test is None else len(test.plan()),
            # The state of charge the test makes room to before the other direction.
            "room_target_pct": None if test is None else test.room_target_pct,
            "power_w": battery.self_test_power_w,
            "charge_w": data.get("charge_w"),
            "discharge_w": data.get("discharge_w"),
            "started_at": iso(data.get("started_at")),
            "finished_at": iso(data.get("finished_at")),
            "checks": data.get("checks") or [],
            # The checks of the profile of a trial (see TrialSensor).
            "trial": data.get("trial"),
        }


TRIAL_STATES = ["waiting", "running", "unclear", "failed", "passed", "confirmed", "observing"]


class TrialSensor(SlemsBatteryEntity, SensorEntity):
    """Trial of a battery from a Modbus profile (see trial.py)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = TRIAL_STATES
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "profile_trial")

    @property
    def native_value(self) -> str | None:
        trial = self.battery.trial
        if trial is None:
            return None
        if trial.status is TrialStatus.TRIAL:
            return "running" if self.battery.self_test is not None else "waiting"
        return trial.status.value

    @property
    def extra_state_attributes(self) -> dict:
        trial = self.battery.trial
        if trial is None:
            return {}

        def iso(timestamp: float | None) -> str | None:
            return None if timestamp is None else dt_util.utc_from_timestamp(timestamp).isoformat()

        last = (self.battery.self_test_last or {}).get("trial") or {}
        return {
            "reason": trial.reason.value,
            "since": iso(trial.since),
            "retry_at": iso(trial.retry_at) if trial.status in (TrialStatus.TRIAL, TrialStatus.UNCLEAR) else None,
            "firmware_change": trial.firmware_change,
            "trial_result": last.get("result"),
            "self_test_result": last.get("self_test_result"),
            "trial_checks": last.get("checks") or [],
            "observation": trial.observation.as_dict() if trial.observation is not None else None,
        }


class WearCostSensor(SlemsBatteryEntity, SensorEntity):
    """Wear costs per kWh stored and delivered again (see battery_wear)."""

    _attr_suggested_display_precision = 1
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_unit_of_measurement(self) -> str:
        """Hundredths of the Home Assistant currency per kWh (e.g. ct/kWh)."""
        return f"{symbols(currency_code(self.coordinator.hass))[1]}/kWh"

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "wear_cost")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> float:
        return round(self.battery.wear.ct_per_kwh, 2)

    @property
    def extra_state_attributes(self) -> dict:
        return {"estimated": self.battery.wear.estimated}


class PlannedConsumerPowerSensor(SlemsConsumerEntity, SensorEntity):
    """Power SLEMS assigns to a consumer (commanded only in active mode)."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: SlemsCoordinator, consumer) -> None:
        super().__init__(coordinator, consumer, "planned_power")

    @property
    def native_value(self) -> float | None:
        data = self.coordinator.data
        subentry_id = self.consumer.subentry_id
        if subentry_id in data.saturated:
            # Not distributed meanwhile; the last command stays on the device.
            return rounded_state(
                self.coordinator.controller.consumer_command(subentry_id), self.suggested_display_precision
            )
        if data.allocation is None:
            return None
        # Blocked, resting, running on its own or with control off: nothing assigned.
        return rounded_state(
            data.allocation.consumer_power_w.get(subentry_id, 0.0), self.suggested_display_precision
        )

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data
        state = data.consumers.get(self.consumer.subentry_id)
        controller = self.coordinator.controller
        subentry_id = self.consumer.subentry_id
        planned = data.allocation.consumer_power_w.get(subentry_id) if data.allocation else None
        current = self.coordinator.consumer_current(self.consumer, planned or 0.0)
        return {
            # Current control: the planned power as amperes and the active phases.
            "current_a": current[0] if current else None,
            "phases": current[1] if current else None,
            "blocked": state.blocked if state else None,
            # Wallbox: the car's state of charge and whether one is plugged in
            # (None without the entity or while it is unknown).
            "vehicle_soc_pct": None if state is None or state.vehicle_soc_pct is None else round(state.vehicle_soc_pct, 1),
            "plugged": state.plugged if state else None,
            "charge_now": self.consumer.subentry_id in self.coordinator.charge_now,
            # A heat pump with a hot water release heats hot water right now.
            "hot_water_active": bool(
                self.consumer.hot_water_release and state and state.power_w is not None and state.power_w >= RUNNING_W
            ),
            "saturated": self.consumer.subentry_id in data.saturated,
            "resting": self.consumer.subentry_id in data.resting,
            "running_on_its_own": self.consumer.subentry_id in data.running_on_its_own,
            # Days in a row without power although switched on (daily target only).
            "no_power_days": watch.days if (watch := self.coordinator.no_power.get(subentry_id)) and watch.active else 0,
            # Command until the own sensor / the grid meter shows it, switching
            # on (with the start delay of the device) and off.
            "response_on_s": controller.consumer_response_s(subentry_id, on=True),
            "response_off_s": controller.consumer_response_s(subentry_id, on=False),
            "grid_response_on_s": rounded_state(controller.consumer_grid_response_s(subentry_id, on=True), 1),
            "grid_response_off_s": rounded_state(controller.consumer_grid_response_s(subentry_id, on=False), 1),
            # Of the sensor chosen for the daily target (the mean by default).
            "temperature_c": (
                None
                if state is None
                or (
                    temperature := target_temperature(
                        self.coordinator.consumer_targets[subentry_id],
                        state.temperature_c,
                        state.temperatures_c,
                    )
                )
                is None
                else round(temperature, 1)
            ),
            **self._target_attributes(state),
        }

    def _target_attributes(self, state) -> dict:
        """Daily target: mode, progress of the period, deadline and latest start."""
        coordinator = self.coordinator
        subentry_id = self.consumer.subentry_id
        settings = coordinator.consumer_targets[subentry_id]
        if settings.type is TargetType.NONE:
            return {"target_type": settings.type.value}
        progress = coordinator.target_progress[subentry_id]
        target = coordinator.target_states.get(subentry_id)
        goal, unit = coordinator.target_goal(settings)
        return {
            "target_type": settings.type.value,
            "target_mode": target.mode.value if target else None,
            "target_got": round(coordinator.target_got(settings, progress, state.vehicle_soc_pct if state else None), 2),
            "target_goal": goal,
            "target_unit": unit,
            "target_max_temperature_c": settings.target_temp_c,
            "target_temperature_c": (
                None
                if state is None
                or (temperature := target_temperature(settings, state.temperature_c, state.temperatures_c)) is None
                else round(temperature, 1)
            ),
            "target_done": progress.soc_done_for(settings) if settings.type is TargetType.SOC else progress.done_for(settings),
            "target_deadline": progress.end.isoformat() if progress.end else None,
            "target_earliest": (
                earliest.isoformat()
                if progress.end and (earliest := window_start(settings, progress.end))
                else None
            ),
            # The target does not fit into its window (earliest start to deadline).
            "target_fits": target_fits(settings, progress.end, coordinator.consumer_full_power_w(self.consumer))
            if progress.end
            else True,
            "target_latest_start": (
                whole_minute(target.latest_start).isoformat() if target and target.latest_start else None
            ),
            # Released from then on before the latest start (release window).
            "target_window_opens": (
                whole_minute(opens).isoformat()
                if target
                and target.latest_start
                and target.end
                and (opens := window_opens(settings, target.latest_start, target.end, net_since=target.net_since))
                else None
            ),
            # Safety net: below the minimum since, the minimum again by (the
            # latest start and window refer to it then), None while it does not apply.
            "target_net_since": target.net_since.isoformat() if target and target.net_since else None,
            "target_net_until": target.end.isoformat() if target and target.net_since and target.end else None,
            # The forced run starts early in a cheaper window (price aware control).
            "target_price_window": bool(target and target.price_window),
            # The forced run starts earlier and stays below the import limit of peak shaving.
            "target_limited": bool(target and target.limited),
            "target_last_result": progress.last_result,
            # Energy still needed for the target (Wh), None when not known.
            # The energy is estimated from the last days (energy per kelvin not learned yet).
            "target_energy_estimated": subentry_id in coordinator.target_energy_estimated,
            "target_energy_wh": (
                None
                if (energy := coordinator.target_energy_wh.get(subentry_id)) is None
                else round(energy)
            ),
            # Energy of this period so far (Wh), and for a reached target what
            # the coming period needs with its deadline.
            "target_period_energy_wh": round(progress.energy_wh),
            "target_energy_next_wh": (
                None
                if (following := coordinator.target_energy_next.get(subentry_id)) is None or following[0] is None
                else round(following[0])
            ),
            "target_energy_next_at": following[1].isoformat() if following else None,
            # Planned surplus window of a release consumer [opens, closes], None without one.
            "target_surplus_window": (
                [moment.isoformat() for moment in window[:2]]
                if (window := coordinator.surplus_windows.get(subentry_id))
                else None
            ),
            # Forecast temperature at the deadline without heating (°C), None
            # while the cooling of the storage is not learned.
            "target_forecast_c": (
                None
                if (forecast := coordinator.target_forecast_c.get(subentry_id)) is None
                else round(forecast, 1)
            ),
            # Release with a switching differential: its own control starts a
            # charge only below this temperature, None while it would start.
            "target_start_below_c": (
                round(below, 1)
                if target and target.awaits_start
                and (below := coordinator.target_start_below_c.get(subentry_id)) is not None
                else None
            ),
            # Time the rest takes at full power (s), None when not known.
            "target_run_s": (
                round(energy / power * 3600)
                if energy and (power := coordinator.consumer_full_power_w(self.consumer)) > 0
                else None
            ),
        }


class MarketPriceSensor(SlemsSystemEntity, SensorEntity):
    """Day-ahead price of the current quarter hour (ct/kWh, without fees and VAT)."""

    _attr_native_unit_of_measurement = "ct/kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: SlemsCoordinator) -> None:
        super().__init__(coordinator, "market_price")

    @property
    def attribution(self) -> str:
        return self.coordinator.market_prices.attribution

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.market_prices.enabled

    @property
    def native_value(self) -> float | None:
        price = self.coordinator.market_prices.price_at(dt_util.utcnow())
        return None if price is None else round(price / 10, 3)

    @property
    def extra_state_attributes(self) -> dict:
        prices = self.coordinator.market_prices
        return {
            "source": prices.source.value,
            "last_update": prices.last_update.isoformat() if prices.last_update else None,
            "error": prices.last_error,
        }


class PriceSavingSensor(SlemsSystemEntity, SensorEntity):
    """Measured saving of the price aware control this month (see price_savings)."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2

    @property
    def native_unit_of_measurement(self) -> str:
        """The Home Assistant currency (the tariffs are in it)."""
        return currency_code(self.coordinator.hass)

    def __init__(self, coordinator: SlemsCoordinator) -> None:
        super().__init__(coordinator, "price_saving")

    @property
    def native_value(self) -> float:
        return round(self.coordinator.price_savings.total_now(dt_util.now()), 2)

    @property
    def extra_state_attributes(self) -> dict:
        savings = self.coordinator.price_savings
        return {
            "month": savings.month,
            "runs": savings.runs,
            "last_run": savings.last,
            "pending_runs": len(savings.pending),
        }


class KwhPriceSensor(SlemsSystemEntity, SensorEntity):
    """What a kWh costs now with the current contract (export: what it earns),
    for the energy dashboard ("entity with the current price"): incl. VAT,
    without yearly items and the power price."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 4
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: SlemsCoordinator, key: str, side: Side) -> None:
        super().__init__(coordinator, key)
        self._side = side

    @property
    def native_unit_of_measurement(self) -> str:
        """The Home Assistant currency per kWh (the energy dashboard expects whole units)."""
        return f"{currency_code(self.coordinator.hass)}/kWh"

    @property
    def native_value(self) -> float | None:
        price = self.coordinator.kwh_price_now(self._side)
        return None if price is None else round(price / 100, 5)


class GridCostSensor(SlemsSystemEntity, SensorEntity):
    """Running costs of the grid import or credit of the feed-in (see grid_costs),
    for the energy dashboard ("entity tracking the total costs")."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: SlemsCoordinator, side: Side) -> None:
        super().__init__(coordinator, GRID_COST_SENSORS[side][0])
        self._side = side

    @property
    def native_unit_of_measurement(self) -> str:
        """The Home Assistant currency (the tariffs are in it)."""
        return currency_code(self.coordinator.hass)

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.grid_cost_ready(self._side)

    @property
    def native_value(self) -> float:
        return round(self.coordinator.grid_costs[self._side].total, 4)

    @property
    def extra_state_attributes(self) -> dict:
        return {"unpriced_kwh": round(self.coordinator.grid_costs[self._side].unpriced_kwh, 3)}


class ConsumptionForecastSensor(SlemsSystemEntity, SensorEntity):
    """Forecast consumption of a day; hourly values as attribute."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1
    _unrecorded_attributes = frozenset({"hourly"})

    def __init__(self, coordinator: SlemsCoordinator, key: str, day_offset: int) -> None:
        super().__init__(coordinator, key)
        self._day_offset = day_offset

    def _day(self):
        return dt_util.now().date() + timedelta(days=self._day_offset)

    @property
    def native_value(self) -> float | None:
        forecast = self.coordinator.data.consumption_forecast
        if forecast is None:
            return None
        energy = forecast.energy_on_day(self._day())
        return None if energy is None else rounded_state(energy / 1000, self.suggested_display_precision)

    @property
    def extra_state_attributes(self) -> dict | None:
        forecast = self.coordinator.data.consumption_forecast
        if forecast is None:
            return None
        day = self._day()
        return {
            "mean_temperature": forecast.temperature.get(day),
            "hourly": [
                {
                    "start": dt_util.as_local(start).isoformat(),
                    "total_wh": round(total),
                    "base_wh": round(forecast.base[start]),
                    "heat_pump_wh": round(forecast.heat_pump[start]),
                }
                for start, total in forecast.total.items()
                if dt_util.as_local(start).date() == day
            ],
        }


class PlannedBatteryPowerSensor(SlemsBatteryEntity, SensorEntity):
    """Power SLEMS assigns to one battery (commanded only in active mode)."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "planned_power")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> float | None:
        if self.battery.balancing_requested and not self.battery.participating:
            # Set point of the cell balancing run (None while it is paused).
            return rounded_state(self.battery.balancing_power_w, self.suggested_display_precision)
        distribution = self.coordinator.data.distribution
        if distribution is None or not self.battery.participating:
            return None
        return rounded_state(
            distribution.power_w.get(self.battery.subentry_id, 0.0), self.suggested_display_precision
        )

    @property
    def extra_state_attributes(self) -> dict:
        distribution = self.coordinator.data.distribution
        model = self.battery.loss_curve.model(LossModel())
        return {
            "selected": bool(
                distribution and self.battery.subentry_id in distribution.selected
            ),
            "loss_fixed_w": round(model.fixed_w, 1),
            "loss_linear": round(model.linear, 4),
            "loss_quadratic_per_w": model.quadratic_per_w,
        }


class CellDeltaSensor(SlemsBatteryEntity, SensorEntity):
    """Current spread between highest and lowest cell voltage.

    Only meaningful near the top of the charge; see TopCellDeltaSensor.
    """

    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfElectricPotential.MILLIVOLT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "cell_delta")

    @property
    def native_value(self) -> float | None:
        telemetry = self.coordinator.data.batteries.get(self.battery.subentry_id)
        if telemetry is None:
            return None
        high = telemetry.extra.get("max_cell_voltage")
        low = telemetry.extra.get("min_cell_voltage")
        if high is None or low is None:
            return None
        return round((high - low) * 1000, 1)

    @property
    def extra_state_attributes(self) -> dict:
        telemetry = self.coordinator.data.batteries.get(self.battery.subentry_id)
        high = telemetry.extra.get("max_cell_voltage") if telemetry else None
        return {"in_top_window": high is not None and high >= TOP_ZONE_V}


class TopCellDeltaSensor(SlemsBatteryEntity, SensorEntity):
    """Last settled cell delta measured near the top of the charge."""

    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_native_unit_of_measurement = UnitOfElectricPotential.MILLIVOLT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "top_cell_delta")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> float | None:
        last = self.battery.cell_monitor.last
        return last.delta_mv if last else None

    @property
    def extra_state_attributes(self) -> dict:
        monitor = self.battery.cell_monitor
        last = monitor.last
        return {
            "status": balance_status(last.delta_mv) if last else None,
            "measured_at": (
                dt_util.utc_from_timestamp(last.timestamp).isoformat() if last else None
            ),
            "source": last.source if last else None,
            "suggest_balancing": monitor.suggest_balancing,
        }


class LatestStartSensor(SlemsConsumerEntity, SensorEntity):
    """Latest start of the consumer's daily target (release: for the user's automation)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: SlemsCoordinator, consumer) -> None:
        super().__init__(coordinator, consumer, "latest_start")

    @property
    def native_value(self) -> datetime | None:
        target = self.coordinator.target_states.get(self.consumer.subentry_id)
        return whole_minute(target.latest_start) if target is not None else None


class ChargeTargetSensor(SlemsConsumerEntity, SensorEntity):
    """Temperature the user's automation heats the storage to while released;
    unknown while not released or without a temperature target."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: SlemsCoordinator, consumer) -> None:
        super().__init__(coordinator, consumer, "charge_target")

    @property
    def native_value(self) -> float | None:
        return rounded_state(
            self.coordinator.consumer_charge_target_c(self.consumer.subentry_id, dt_util.now()),
            self.suggested_display_precision,
        )


class LastFullChargeSensor(SlemsBatteryEntity, SensorEntity):
    """Moment the battery last became full (see CellMonitor.observe_full)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "last_full_charge")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> datetime | None:
        last_full = self.battery.cell_monitor.last_full
        return None if last_full is None else dt_util.utc_from_timestamp(last_full)

    @property
    def extra_state_attributes(self) -> dict:
        settings = self.coordinator.settings
        return {
            "due": settings.regular_full_charge
            and is_due(
                self.battery.cell_monitor.last_full,
                dt_util.utcnow().timestamp(),
                settings.full_charge_interval_days,
            ),
            # The battery charged first right now (one at a time).
            "preferred": self.coordinator.full_charge_battery == self.battery.subentry_id,
        }


class AllowedPowerSensor(SlemsBatteryEntity, SensorEntity):
    """Charge or discharge power SLEMS may use right now, with the limiting reason."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, battery, *, charging: bool) -> None:
        super().__init__(
            coordinator, battery, "allowed_charge_power" if charging else "allowed_discharge_power"
        )
        self._charging = charging

    @property
    def native_value(self) -> float | None:
        limits = self.battery.power_limits
        if limits is None:
            return None
        return rounded_state(
            limits.charge_w if self._charging else limits.discharge_w, self.suggested_display_precision
        )

    @property
    def extra_state_attributes(self) -> dict:
        limits = self.battery.power_limits
        if limits is None:
            return {"reason": None}
        # soc / power / temperature / top / bms, None when not limited
        return {"reason": limits.charge_reason if self._charging else limits.discharge_reason}


class BalancingPhaseSensor(SlemsBatteryEntity, SensorEntity):
    """Phase of the active cell balancing run."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [phase.value for phase in BalancingPhase]

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "balancing_phase")

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> str:
        return self.battery.balancing_phase.value

    @property
    def extra_state_attributes(self) -> dict:
        balancer = self.battery.balancer
        return {
            "last_delta_mv": balancer.last_delta_mv if balancer else None,
            "retry_voltage": balancer.retry_voltage if balancer else None,
            "started_at": (
                dt_util.utc_from_timestamp(balancer.started_at).isoformat() if balancer else None
            ),
            # done / cancelled / timeout / telemetry
            "last_result": self.battery.balancing_result,
        }


class LearnedCapacitySensor(SlemsBatteryEntity, SensorEntity):
    """Usable capacity learned from charge and discharge legs (see learning)."""

    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "learned_capacity")

    @property
    def native_value(self) -> float | None:
        learned = self.battery.capacity_learner.capacity_wh
        return None if learned is None else rounded_state(learned / 1000, self.suggested_display_precision)

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "estimates_kwh": [round(e / 1000, 2) for e in self.battery.capacity_learner.estimates],
            "configured_kwh": round(self.battery.driver.capabilities.capacity_wh / 1000, 2),
            "in_use": self.battery.learn_capacity and self.native_value is not None,
        }


class FlowEnergySensor(SlemsBatteryEntity, SensorEntity):
    """Energy of a battery in one direction (see battery_flows), for the energy
    dashboard ("charged from the grid", ...)."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: SlemsCoordinator, battery, flow: str) -> None:
        super().__init__(coordinator, battery, f"energy_{flow}")
        self._flow = flow

    @property
    def available(self) -> bool:
        """The total stays while the battery cannot be read."""
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> float:
        counter = self.coordinator.battery_flows[self.battery.subentry_id]
        return rounded_state(getattr(counter, self._flow), self.suggested_display_precision)


class LearnedConsumerPowerSensor(SlemsConsumerEntity, SensorEntity):
    """Power of a consumer while on and its thermostat pauses, learned (see learning).

    For a power controlled consumer this is its highest power.
    """

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, consumer) -> None:
        super().__init__(coordinator, consumer, "learned_power")
        if not consumer.control_mode.on_off:
            self._attr_translation_key = "learned_max_power"

    @property
    def _learner(self):
        return self.coordinator.consumer_learners[self.consumer.subentry_id]

    @property
    def native_value(self) -> float | None:
        return rounded_state(self._learner.nominal_w, self.suggested_display_precision)

    @property
    def extra_state_attributes(self) -> dict:
        attributes = {
            "thermostat_pauses": self._learner.cycles,
            "thermostat_cycles": self._learner.thermostat_cycles,
            "in_use": self.consumer.subentry_id in self.coordinator.consumer_learning,
        }
        if (outdoor := self.coordinator.outdoor_power.get(self.consumer.subentry_id)) is not None:
            model = outdoor.model()
            # Runs recorded and, with a clear dependency, the power at 0 °C and per kelvin.
            attributes["outdoor_runs"] = len(outdoor.runs)
            attributes["outdoor_power_0c_w"] = round(model[0]) if model else None
            attributes["outdoor_power_per_k_w"] = round(model[1], 1) if model else None
        return attributes


class StorageCapacitySensor(SlemsConsumerEntity, SensorEntity):
    """Energy the storage of a consumer can still take, from its temperatures (see learning)."""

    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SlemsCoordinator, consumer) -> None:
        super().__init__(coordinator, consumer, "storage_capacity")

    @property
    def _learner(self):
        return self.coordinator.thermal_learners[self.consumer.subentry_id]

    @property
    def native_value(self) -> float | None:
        capacity = self.coordinator.thermal_capacity(self.consumer.subentry_id)
        return None if capacity is None else round(capacity[1] / 1000, 2)

    @property
    def extra_state_attributes(self) -> dict:
        learner = self._learner
        capacity = self.coordinator.thermal_capacity(self.consumer.subentry_id)
        state = self.coordinator.data.consumers.get(self.consumer.subentry_id) if self.coordinator.data else None
        temperature = state.temperature_c if state else None
        return {
            "temperature_c": None if temperature is None else round(temperature, 1),
            "until_cycling_kwh": None if capacity is None else round(capacity[0] / 1000, 2),
            "until_full_kwh": None if capacity is None else round(capacity[1] / 1000, 2),
            "kwh_per_k": None if learner.energy_per_k is None else round(learner.energy_per_k / 1000, 3),
            # Per sensor in the order of the configuration.
            "sensor_kwh_per_k": [
                None if (value := learner.sensor_energy_per_k(index)) is None else round(value / 1000, 3)
                for index in range(len(self.consumer.temperature_entity_ids))
            ],
            "cycling_temperature_c": learner.pause_temp,
            "full_temperature_c": learner.full_temp,
            "cycling_power_w": learner.cycling_w,
            "runs": len(learner.wh_per_k),
            "cycling_marks": len(learner.pause_temps),
            "full_marks": len(learner.full_temps),
        }


class _PhaseValues:
    """The phase a battery or consumer is connected to (learned, see phases)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [phase.value for phase in Phase]
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"shares"})
    coordinator: SlemsCoordinator
    _subentry_id: str

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def native_value(self) -> str | None:
        learner = self.coordinator.phase_learners.get(self._subentry_id)
        return learner.phase.value if learner is not None and learner.phase is not None else None

    @property
    def extra_state_attributes(self) -> dict:
        learner = self.coordinator.phase_learners.get(self._subentry_id)
        if learner is None:
            return {"chosen": False, "shares": None, "measured_now": None}
        return {
            # Chosen in a dialog against what was measured.
            "chosen": learner.manual,
            # Measured share of the device's power per phase L1, L2, L3 (see phases).
            "shares": None if learner.shares is None else [round(share, 2) for share in learner.shares],
            # Another phase measured (asked under Repairs).
            "measured_now": learner.changed_to.value if learner.changed_to else None,
        }


class BatteryPhaseSensor(_PhaseValues, SlemsBatteryEntity, SensorEntity):
    def __init__(self, coordinator: SlemsCoordinator, battery) -> None:
        super().__init__(coordinator, battery, "phase")
        self._subentry_id = battery.subentry_id


class ConsumerPhaseSensor(_PhaseValues, SlemsConsumerEntity, SensorEntity):
    def __init__(self, coordinator: SlemsCoordinator, consumer) -> None:
        super().__init__(coordinator, consumer, "phase")
        self._subentry_id = consumer.subentry_id
