"""Data coordinator: collects measurements and computes the allocation."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import partial
import asyncio
import logging
import math
import statistics
import time
from typing import Any

from homeassistant.components.modbus import async_get_unit
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration
from homeassistant.const import UnitOfTemperature
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter
from modbus_connection import ModbusTcpParams

from .allocation import (
    Allocation,
    AllocationSettings,
    BatteryGroup,
    CapControl,
    ConsumerRequest,
    Strategy,
    allocate,
    battery_full,
    damped_battery_power,
    drawn_power_w,
    expected_surplus_wh,
    limit_charge_to_surplus,
    limit_discharge_export,
    max_discharge_export_w,
    pv_end_today,
    remaining_pv_wh,
)
from .const import (
    CONF_GRID_MODBUS,
    CONF_GRID_MODBUS_HOST,
    CONF_GRID_MODBUS_INTERVAL_S,
    CONF_GRID_MODBUS_INVERTED,
    CONF_GRID_MODBUS_PORT,
    CONF_GRID_MODBUS_REGISTER,
    CONF_GRID_MODBUS_UNIT_ID,
    CONF_GRID_EXPORT_ENERGY_ENTITY,
    CONF_GRID_IMPORT_ENERGY_ENTITY,
    CONF_GRID_PHASE_ENTITIES,
    CONF_GRID_POWER_ENTITY,
    CONF_GRID_POWER_INVERTED,
    CONF_HOST,
    CONF_HOLIDAY_REGION,
    CONF_HOUSE_HISTORY_ENTITY,
    CONF_OUTDOOR_TEMPERATURE_ENTITY,
    CONF_PORT,
    CONF_PV_FORECAST_ENTRIES,
    CONF_PV_POWER_ENTITY,
    CONF_UNIT_ID,
    CONF_WEATHER_ENTITY,
    DEFAULT_BATTERY_PRIORITY_SOC_PCT,
    DEFAULT_BATTERY_SHARE_WHEN_SECURED_PCT,
    DEFAULT_CHARGE_GRID_TARGET_W,
    DEFAULT_CHARGE_SECURED_BUFFER_KWH,
    DEFAULT_GRID_FRIENDLY_BUFFER_KWH,
    DEFAULT_DISCHARGE_GRID_TARGET_W,
    DEFAULT_DISCHARGE_MAX_GRID_EXPORT_W,
    DEFAULT_FEED_IN_CAP_BUFFER_PCT,
    DEFAULT_FEED_IN_CAP_LIMIT_PCT,
    FEED_IN_CAP_MIN_BUFFER_PCT,
    DEFAULT_PV_PEAK_POWER_KWP,
    DEFAULT_NIGHT_RESERVE_PCT,
    DEFAULT_CONTROL_GAIN,
    DEFAULT_CONTROL_INTERVAL_S,
    DEFAULT_ROTATION_MIN_INTERVAL_MIN,
    DEFAULT_ROTATION_RAMP_MAX_S,
    DEFAULT_FULL_CHARGE_INTERVAL_DAYS,
    DEFAULT_ROTATION_RAMP_RATE_W_PER_S,
    DEFAULT_ROTATION_SOC_THRESHOLD_PCT,
    DEFAULT_OPERATING_MODE,
    DEFAULT_PEAK_SHAVING_GRID_LIMIT_W,
    DEFAULT_PEAK_SHAVING_SOC_THRESHOLD_PCT,
    DEFAULT_SURPLUS_AVERAGE_WINDOW_S,
    DOMAIN,
    SCAN_INTERVAL,
    CapMode,
    SurplusWindow,
    TargetSensor,
    TargetSource,
    TargetType,
    ConsumerType,
    ControlMode,
    OperatingMode,
    PeakShavingMode,
    ReleaseState,
)
from .controller import BATTERY_DEADBAND_W, ControlStatus, RealTimeController
from .consumers import (
    AVOID_CYCLING_RUN_S,
    RUNNING_AT_START_RATIO,
    ConsumerConfig,
    ConsumerState,
    RuntimeTracker,
    active_phases,
    amps_for,
    cycling_holds,
    read_consumer_state,
    temperature_c_of,
)
from .drivers import BatteryDriver, BatteryDriverError, BatteryTelemetry
from .drivers.base import implausible_battery_power
from .battery_flows import FlowCounter, split
from .battery_distribution import (
    LEAVE_RAMP_S,
    BatteryDistributor,
    BatteryUnit,
    Distribution,
    LossModel,
    RotationSettings,
)
from .battery_limits import (
    BatteryLimitSettings,
    PowerLimits,
    SocWindow,
    TemperatureLimit,
    TopTaper,
    power_limits,
)
from .charge_targets import ChargeTarget, TargetBattery, charge_targets
from .cell_balancing import BMS_END_CELL_V, BMS_END_SOC_PCT, BalancingPhase, CellBalancer, CellMonitor
from .own_pv import CurtailControl, feasible_command_w
from .response_probe import (
    CONSUMER_QUIET_S,
    EARLY_SHARE,
    METER_KEYS,
    SETTLED_S,
    ProbeHints,
    ProbeRecord,
    QuietWatch,
    Report as ProbeReport,
    ResponseProbe,
    digest,
    probe_offset_w,
)
from .self_test import (
    SOC_ROOM_POWER_W,
    Outcome,
    Phase as SelfTestPhase,
    Sample,
    SelfTest,
    self_test_power_w,
    soc_room,
    step_power_w,
)
from .trial import TrialState
from .delivery_monitor import Action, DeliveryMonitor
from .full_charge import REST_S as FULL_CHARGE_REST_S, FullChargeCandidate, due_battery
from .feed_in_cap import CAP_MARGIN_W, CapConsumer, CapPlan, CapSettings, auto_buffer, plan_cap
from .problems import ProblemReporter
from .efficiency import EfficiencyTracker, EnergyIntegrator, LossCurveLearner
from .min_power import (
    GateResult,
    LowLossTable,
    MinPowerGate,
    MinPowerMode,
    Prices,
    charge_floor_w,
    charge_threshold_w,
    deferrable_charge_threshold_w,
    discharge_threshold_w,
)
from .forecast import (
    ConsumptionForecast,
    ConsumptionForecaster,
    ForecastSources,
    VacationDays,
    async_statistic_means,
    sum_series,
)
from .forecast.accuracy import PvAccuracyTracker
from .hot_water_history import (
    PROFILE_DAYS as HOT_WATER_DAYS,
    expected_start,
    hot_water_spans,
    hour_profile,
    hourly_energy,
    moved_load,
)
from .bad_weather import BadWeatherMode
from .battery_wear import ESTIMATED_CT_PER_KWH, Wear
from .battery_priority import BatteryPriorityDay, night_energy_wh, priority_soc_pct
from .battery_support import BatterySupport, SupportBudget, next_refill, support_budget_wh
from .grid_filter import MAX_HOLD_S, GridPowerFilter
from .grid_meter import READ_TIMEOUT_S as GRID_READ_TIMEOUT_S, ModbusGridMeter
from .grid_costs import CostCounter, ended_month_extra, fixed_per_day
from .grid_quarters import GridQuarters
from .ha_modbus import holding_reader
from .netting import NettingCheck
from .phases import HISTORY_S, REPLAY_STEP_S, Phase, PhaseLearner, PhaseModel, replay
from .market_prices import MarketPrices
from .learning import (
    CapacityLearner,
    ConsumerLearner,
    CoolingLearner,
    GridTargetLearner,
    MorningGapLearner,
    OutdoorPowerLearner,
    ThermalLearner,
    auto_timing,
    consumption_underestimate,
    pv_overestimate,
)
from .grid_friendly import (
    corrected_forecast,
    energy_from_means,
    feed_in_limit,
    pv_correction,
    pv_elapsed_share,
    remaining_surplus,
    remaining_surplus_by_hour,
)
from .consumer_targets import (
    RUNNING_W,
    TargetMode,
    TargetProgress,
    TargetSettings,
    TargetState,
    ESTIMATE_DAYS,
    START_HOLD_K,
    SURPLUS_WINDOW_KEEP,
    SURPLUS_WINDOW_KEEP_WH,
    START_MARGIN,
    NoPowerWatch,
    SurplusDemand,
    charge_starts,
    charge_target_c,
    energy_to_soc_wh,
    energy_to_target,
    next_period_energy,
    evaluate,
    daily_demands,
    daily_energy_estimate,
    forced_load,
    limit_shortfall_wh,
    next_period_demand,
    period_end,
    no_power_threshold_s,
    plan_surplus_cover,
    remaining,
    run_load,
    surplus_demand,
    target_temperature,
    window_opens,
    window_start,
    without_own_charge,
)
from .local_time import HOUR, next_start
from .night_discharge import NightDischargePlan, plan_night_discharge, pv_takeover
from .price_chart import hourly_import_prices, period_import_prices, slot_price
from .grid_charge import MIN_STEP_WH as GRID_CHARGE_STEP_WH
from .grid_charge import (
    QUARTER,
    ChargeBattery,
    GridChargePlan,
    PlanChanges,
    PlanTiming,
    QuarterDecision,
    RAISE_DAY_SHARE,
    RAISE_HISTORY_DAYS,
    choose_import_limit,
    filled_charge_w,
    raise_day_share,
    price_decision,
    plan_grid_charge,
    slot_start,
)
from .energy_history import async_grid_energy, async_hourly_changes
from .price_backtest import SETTLE, BacktestBattery, measured_saving
from .peak_history import PeakHistory, QuarterTrace
from .control_history import FORECAST_UNTIL_HOUR, ControlHistory
from .history_report import async_close_days
from .price_savings import PriceSavings
from .price_hold import PriceHold, plan_cheapest_start, plan_price_hold
from .tariff import Role, Side, Tariff, Unit
from .tariff_comparison import configured_tariffs
from .peak_charge import PEAK_CHARGE_MIN_WH, QUARTER_H, charging_active, eager_quarters, missing_parts, staged_peak_charge
from .peak_shaving import (
    THRESHOLD_HOLD,
    EconomicLimit,
    PeakBlock,
    PeakProfile,
    ThresholdHold,
    auto_limit,
    auto_threshold,
    cushion_wh as peak_cushion_wh,
    day_surplus_wh,
    deficit_hours,
    displaced_wh,
    economic_limit,
    hours_until_refill,
    largest_block,
)
from .power_peak import (
    BUFFER_W as POWER_BUFFER_W,
    PeakState,
    PowerPrice,
    KEEP_CUSHION_SHARE,
    RecentImport,
    SmoothedLoad,
    interval_limits,
    peak_state as compute_peak_state,
    power_price,
    run_reserve_wh,
    sustainable_hold_w,
    threshold_with_run,
)
from .pv_forecast import (
    PvForecast,
    async_get_pv_forecast,
    energy_on_day,
    hourly,
    mean_power,
    power_lookup,
)
from .pv_forecast_log import PvForecastLog
from .soc_projection import OwnPvBattery, ProjectionSettings, SocProjection, own_charge_limit, project_soc
from .util import entity_ids, state_as_float, state_as_kwh, state_as_watts, watts_factor

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
# The stores of an entry, each a file "slems.<entry id>.<name>" (see async_remove_stores).
STORE_NAMES = ("efficiency", "grid_quarters", "pv_forecast_log", "market_prices", "control_history")
# Strategies where the minimum power of the batteries applies; the others set
# their power themselves (feed-in cap, grid charging, price hold, battery
# export, night discharge, peak shaving).
MIN_POWER_STRATEGIES = frozenset(
    {
        Strategy.SELF_CONSUMPTION,
        Strategy.BATTERY_PRIORITY,
        Strategy.SHARED,
        Strategy.GRID_FRIENDLY,
        Strategy.PRICE_ROOM,
    }
)
STORAGE_SAVE_DELAY_S = 600
# Prices per side and quarter hour kept at most (see SlemsCoordinator._slot_price).
SLOT_PRICES_KEPT = 2000
# Protection charge: starts this far below the minimum SoC, charges each battery
# with this power from the grid until it is back at its minimum. The Venus E 3.0
# does the same in its own modes (at 11 %), not under remote control.
PROTECT_CHARGE_BELOW_PCT = 3.0
PROTECT_CHARGE_W = 500.0
# Start, phase changes and end of a balancing run are saved sooner.
BALANCING_SAVE_DELAY_S = 5
# A self-test ends when the battery cannot be read for this long.
SELF_TEST_UNREADABLE_S = 30.0
# An unread battery counts with its last measured power for this long: the
# Venus keeps its last set point without new commands (measured for 90 s).
# Afterwards it may have reached a SoC limit, the house power is unknown.
UNREAD_BATTERY_HOLD_S = 300.0
# Charging from the grid is planned at most this far ahead without a refill.
MAX_GRID_CHARGE_HORIZON = timedelta(hours=36)
GRID_CHARGE_REPLAN_S = 60.0
# The recorded quarter hours are saved this often (a restart loses at most this).
QUARTERS_SAVE_INTERVAL = timedelta(minutes=15)
# Releases tried when SLEMS unloads, and the wait between them.
SHUTDOWN_RELEASE_ATTEMPTS = 3
SHUTDOWN_RELEASE_WAIT_S = 2.0
DEVICE_INFO_INTERVAL_S = 6 * 3600
# Store key of the controller data (next to the per battery subentry ids).
CONTROL_STORE_KEY = "control"
PV_ACCURACY_STORE_KEY = "pv_accuracy"
CONSUMERS_STORE_KEY = "consumers"
THERMAL_STORE_KEY = "thermal"
COOLING_STORE_KEY = "cooling"
TARGETS_STORE_KEY = "targets"
NO_POWER_STORE_KEY = "no_power"
PHASES_STORE_KEY = "phases"
NETTING_STORE_KEY = "netting"
# Share of the learned storage capacity the feed-in cap planning relies on.
THERMAL_SAFETY = 0.8
# A power consumer counts as commanded at full power from this share on.
FULL_COMMAND_SHARE = 0.9
# Its power is learned once a command is this old, at least twice its
# response time (some devices take several seconds to follow).
CONSUMER_SETTLE_S = 15.0
MORNING_GAP_STORE_KEY = "morning_gap"
BATTERY_PRIORITY_STORE_KEY = "battery_priority"
# Seconds between two checks whether the battery priority of today is due.
BATTERY_PRIORITY_CHECK_S = 60.0
PRICE_SAVINGS_STORE_KEY = "price_savings"
PEAK_HISTORY_STORE_KEY = "peak_history"
GRID_COSTS_STORE_KEY = "grid_costs"
BATTERY_FLOWS_STORE_KEY = "battery_flows"
# Sensor key and energy counter setting of the cost sensor of each side (see grid_costs).
GRID_COST_SENSORS = {
    Side.IMPORT: ("import_cost", CONF_GRID_IMPORT_ENERGY_ENTITY),
    Side.EXPORT: ("export_compensation", CONF_GRID_EXPORT_ENERGY_ENTITY),
}
PLAN_CHANGES_STORE_KEY = "price_plan_changes"
VACATION_DAYS_STORE_KEY = "vacation_days"
OUTDOOR_POWER_STORE_KEY = "outdoor_power"
# Hourly statistics of an hour are compiled a little after it ended.
STATISTICS_DELAY = timedelta(minutes=30)
HALF_HOUR = timedelta(minutes=30)


@dataclass
class BatteryRuntime:
    """A configured battery: its subentry id, name, driver and efficiency."""

    subentry_id: str
    name: str
    driver: BatteryDriver
    efficiency: EfficiencyTracker
    loss_curve: LossCurveLearner = field(default_factory=LossCurveLearner)
    # Conversion loss of small powers per direction, for the minimum power.
    low_loss: LowLossTable = field(default_factory=LowLossTable)
    # Temporarily disabled batteries are still measured (their power is part of
    # the energy balance) but neither planned with nor controlled.
    enabled: bool = True
    # Set while a battery disabled during discharging ramps out: the moment its
    # share reaches zero. It is released after it was commanded to 0 W.
    leaving_until: float | None = None
    cell_monitor: CellMonitor = field(default_factory=CellMonitor)
    # Active cell balancing run, None without one. A balancing battery is
    # treated like a disabled one (measured, but not planned with); a
    # discharging battery ramps out first.
    balancer: CellBalancer | None = None
    # Power the balancing run wants (+charge / -discharge), sent by the
    # controller; None while the run is paused.
    balancing_power_w: float | None = None
    # Outcome of the last run: "done", "cancelled", "timeout" or "telemetry".
    balancing_result: str | None = None
    # Running self-test, None without one. Like a balancing run the battery is
    # measured but not planned with meanwhile.
    self_test: SelfTest | None = None
    # Power the self-test wants (+charge / -discharge), None while nothing is sent.
    self_test_power_w: float | None = None
    # Result of the last self-test (SelfTest.as_dict), kept over restarts.
    self_test_last: dict | None = None
    # A self-test was asked for when the battery was added and has not run yet.
    self_test_pending: bool = False
    # Trial of a battery from a Modbus profile (see trial.py), None without one.
    trial: TrialState | None = None
    # Running probe step (see response_probe), None without one, and the last result.
    probe: ResponseProbe | None = None
    probe_record: ProbeRecord = field(default_factory=ProbeRecord)
    probe_hints: ProbeHints = field(default_factory=ProbeHints)
    # Fingerprint of the configuration that decides how the battery is
    # controlled (response_probe.CONFIG_KEYS) and the entity SLEMS writes
    # (batteries from entities), for the probe step.
    config_key: str = ""
    control_entity: str | None = None
    # A battery with a trial is controlled only once its device information
    # was compared after the start and after a pause (a firmware update).
    device_info_checked: bool = True
    # The write registers read for the next sample of a trial.
    trial_registers: dict[int, float | None] | None = None
    # The probe register read with them while the trial reads it at rest.
    trial_probe: float | None = None
    # The write registers read for an observation, and whether nothing was written during the read.
    observed_registers: tuple[dict[int, float | None], bool] | None = None
    # Duration of the last telemetry read (s), None before the first one.
    telemetry_read_s: float | None = None
    # Monotonic time of the first failed read since the last successful one.
    unreadable_since: float | None = None
    # SoC and states last written to the debug log (see _log_battery_state).
    logged_state: tuple[Any, ...] | None = None
    # Last polled AC power (+charge / -discharge) and its monotonic time; the
    # controller trusts it over a command the battery does not follow.
    measured_power_w: float | None = None
    measured_at: float | None = None
    # Production of the own PV modules at that time (batteries with own PV).
    measured_pv_w: float | None = None
    # Batteries with own PV: power sensor of the modules and the PV forecast
    # provider entry of them (None: no forecast, not part of the PV forecast).
    own_pv_entity: str | None = None
    own_pv_forecast_entry: str | None = None
    # Monotonic time since a release (hand back to its own logic) is
    # outstanding: it failed and is tried again until it succeeds.
    release_pending_since: float | None = None
    # Communication paused (e.g. for a firmware update) until this wall clock
    # time (UNIX timestamp); nothing is read or sent meanwhile.
    paused_until: float | None = None
    # "manual" or "firmware_update" (detected by the battery state).
    pause_reason: str | None = None
    # Firmware versions and other static information from the driver.
    device_info: dict[str, str] = field(default_factory=dict)
    device_info_read: float | None = None
    limits: BatteryLimitSettings = field(default_factory=BatteryLimitSettings)
    soc_window: SocWindow = field(default_factory=SocWindow)
    top_taper: TopTaper = field(default_factory=TopTaper)
    capacity_learner: CapacityLearner = field(default_factory=CapacityLearner)
    # Plan with the learned usable capacity instead of the configured one.
    learn_capacity: bool = True
    # Allowed power right now (updated with every poll).
    power_limits: PowerLimits | None = None
    # Costs per kWh stored and delivered again (see battery_wear).
    wear: Wear = field(default_factory=lambda: Wear(ESTIMATED_CT_PER_KWH))
    delivery: DeliveryMonitor = field(init=False)

    def __post_init__(self) -> None:
        self.delivery = DeliveryMonitor(self.name)

    @property
    def capacity_wh(self) -> float:
        """Usable capacity in effect: learned (if switched on and known) or configured."""
        learned = self.capacity_learner.capacity_wh
        if self.learn_capacity and learned is not None:
            return learned
        return self.driver.capabilities.capacity_wh

    @property
    def balancing_requested(self) -> bool:
        return self.balancer is not None

    @property
    def self_test_requested(self) -> bool:
        return self.self_test is not None

    @property
    def in_trial(self) -> bool:
        """Not controlled yet: in its trial or its device information not compared yet."""
        return (self.trial is not None and self.trial.in_trial) or not self.device_info_checked

    @property
    def not_responding(self) -> bool:
        """Excluded for a while because it did not deliver the commanded power."""
        return self.delivery.excluded(time.monotonic())

    @property
    def communication_paused(self) -> bool:
        return self.paused_until is not None and dt_util.utcnow().timestamp() < self.paused_until

    @property
    def participating(self) -> bool:
        """Planned and controlled (or still ramping out) by the normal operation."""
        return (
            (self.enabled and not self.balancing_requested and not self.self_test_requested)
            or self.leaving_until is not None
        ) and not self.not_responding and not self.communication_paused and not self.in_trial

    @property
    def plannable(self) -> bool:
        """Takes part in planning, total SoC and distribution."""
        return (
            self.enabled
            and not self.balancing_requested
            and not self.self_test_requested
            and not self.not_responding
            and not self.communication_paused
            and not self.in_trial
        )

    @property
    def supports_balancing(self) -> bool:
        keys = self.driver.extra_telemetry_keys
        return (
            self.driver.capabilities.controllable
            and "max_cell_voltage" in keys
            and "min_cell_voltage" in keys
        )

    @property
    def balancing_phase(self) -> BalancingPhase:
        if self.balancer is None:
            return BalancingPhase.OFF
        if self.balancing_power_w is None and not self.balancer.finished:
            return BalancingPhase.WAITING
        return self.balancer.phase


@dataclass
class ControlSettings:
    """User settings changed at runtime via entities (restored after restart)."""

    operating_mode: OperatingMode = DEFAULT_OPERATING_MODE
    # Household is away; the forecast uses the absence profile.
    vacation: bool = False
    # When enabled and the total SoC is at or below the threshold, the batteries
    # only discharge to keep the grid import below the limit.
    peak_shaving: bool = False
    peak_shaving_grid_limit_w: float = DEFAULT_PEAK_SHAVING_GRID_LIMIT_W
    peak_shaving_soc_threshold_pct: float = DEFAULT_PEAK_SHAVING_SOC_THRESHOLD_PCT
    # What is calculated from the consumption peaks (see peak_shaving).
    peak_shaving_mode: PeakShavingMode = PeakShavingMode.ECONOMIC
    # With a power price: top the batteries up to the threshold from the grid
    # below the limit before the peaks (see peak_charge).
    peak_grid_charge: bool = True
    peak_shaving_reserve_pct: float = 20.0
    # Averaging window of the grid power; 0 disables averaging.
    surplus_average_window_s: float = DEFAULT_SURPLUS_AVERAGE_WINDOW_S
    battery_priority_soc_pct: float = DEFAULT_BATTERY_PRIORITY_SOC_PCT
    # From the consumption of the coming night instead of the fixed value
    # (see battery_priority); off for installations from before it existed.
    battery_priority_auto: bool = True
    battery_share_when_secured_pct: float = DEFAULT_BATTERY_SHARE_WHEN_SECURED_PCT
    charge_secured_buffer_kwh: float = DEFAULT_CHARGE_SECURED_BUFFER_KWH
    charge_grid_target_w: float = DEFAULT_CHARGE_GRID_TARGET_W
    discharge_grid_target_w: float = DEFAULT_DISCHARGE_GRID_TARGET_W
    discharge_max_grid_export_w: float = DEFAULT_DISCHARGE_MAX_GRID_EXPORT_W
    # Rotation between batteries.
    rotation_soc_threshold_pct: float = DEFAULT_ROTATION_SOC_THRESHOLD_PCT
    rotation_min_interval_min: float = DEFAULT_ROTATION_MIN_INTERVAL_MIN
    rotation_ramp_rate_w_per_s: float = DEFAULT_ROTATION_RAMP_RATE_W_PER_S
    rotation_ramp_max_s: float = DEFAULT_ROTATION_RAMP_MAX_S
    # Prefer a battery not full for longer than the interval (see full_charge).
    regular_full_charge: bool = True
    full_charge_interval_days: float = DEFAULT_FULL_CHARGE_INTERVAL_DAYS
    # Minimum time between two control cycles.
    control_interval_s: float = DEFAULT_CONTROL_INTERVAL_S
    # Share of the remaining deviation corrected per control cycle: fixed value,
    # or start value of the automatic adaptation.
    control_gain: float = DEFAULT_CONTROL_GAIN
    auto_gain: bool = True
    # Learned instead of the fixed values (see learning); the fixed values
    # apply until enough is learned.
    grid_friendly_buffer_auto: bool = True
    charge_secured_buffer_auto: bool = True
    grid_targets_auto: bool = True
    # The learned discharge grid target is at least 0 W (no import aimed at).
    grid_targets_no_import: bool = False
    timing_auto: bool = True
    # Charge into the PV feed-in peak instead of as early as possible.
    grid_friendly_charging: bool = True
    # Energy grid friendly charging plans in addition to filling the
    # batteries (reserve against a too optimistic forecast).
    grid_friendly_buffer_kwh: float = DEFAULT_GRID_FRIENDLY_BUFFER_KWH
    night_discharge: bool = False
    # Keep the stored energy for the expensive hours (see price_hold); the
    # import price must be lower by at least the minimum gain.
    price_control: bool = False
    price_min_gain_ct: float = 2.0
    # With a power price: the price plans may import above this month's peak
    # where the energy saved pays for the higher power price (see
    # grid_charge.choose_import_limit); off: never above it.
    price_raise_peak: bool = True
    # Charge the batteries from the grid when it pays (see grid_charge; only
    # with price aware control), up to this state of charge.
    grid_charge: bool = False
    grid_charge_max_soc_pct: float = 100.0
    # Highest grid import any charging from the grid may cause (W, 0: no limit),
    # e.g. the main fuse; in addition to the import limit of peak shaving.
    grid_import_max_w: float = 0.0
    # Feed in from the batteries at a high credit, accepting grid import later
    # (see grid_charge; only with price aware control); not below the morning
    # reserve.
    battery_export: bool = False
    # Night discharge reserve in % of tomorrow's forecast daily consumption.
    night_reserve_pct: float = DEFAULT_NIGHT_RESERVE_PCT
    # Learned from the morning gaps; share of the mornings it covers (above
    # 100 %: the largest gap times this).
    night_reserve_auto: bool = True
    night_reserve_coverage_pct: float = 100.0
    # Feed-in cap at the grid connection point (see feed_in_cap).
    feed_in_cap: bool = False
    pv_peak_power_kwp: float = DEFAULT_PV_PEAK_POWER_KWP
    feed_in_cap_limit_pct: float = DEFAULT_FEED_IN_CAP_LIMIT_PCT
    # Buffer on the energy to absorb (may be negative) and the minimum buffer
    # per peak in % of the peak power (as energy of one hour).
    feed_in_cap_buffer_pct: float = DEFAULT_FEED_IN_CAP_BUFFER_PCT
    # Buffer from the recorded PV forecast errors instead of the fixed one.
    feed_in_cap_auto_buffer: bool = True
    # Duration of a communication pause (firmware update), minutes.
    communication_pause_min: float = 20.0
    # Charge power limited by the battery temperature (see battery_limits).
    temperature_limit: bool = False
    temperature_high_c: float = 40.0
    temperature_band_c: float = 10.0
    temperature_floor_pct: float = 40.0
    temperature_low_c: float = 0.0

    @property
    def feed_in_cap_limit_w(self) -> float:
        return self.pv_peak_power_kwp * 1000 * self.feed_in_cap_limit_pct / 100

    def temperature(self) -> TemperatureLimit:
        return TemperatureLimit(
            enabled=self.temperature_limit,
            high_c=self.temperature_high_c,
            band_c=self.temperature_band_c,
            floor_pct=self.temperature_floor_pct,
            low_c=self.temperature_low_c,
        )

    def allocation_settings(self) -> AllocationSettings:
        return AllocationSettings(
            battery_priority_soc_pct=self.battery_priority_soc_pct,
            battery_share_when_secured_pct=self.battery_share_when_secured_pct,
            charge_secured_buffer_wh=self.charge_secured_buffer_kwh * 1000,
            charge_grid_target_w=self.charge_grid_target_w,
            discharge_grid_target_w=self.discharge_grid_target_w,
            discharge_max_grid_export_w=self.discharge_max_grid_export_w,
            peak_shaving=self.peak_shaving,
            peak_shaving_grid_limit_w=self.peak_shaving_grid_limit_w,
            peak_shaving_soc_threshold_pct=self.peak_shaving_soc_threshold_pct,
            grid_friendly_charging=self.grid_friendly_charging,
        )


@dataclass
class SystemSnapshot:
    """One consistent view of the energy system.

    Power balance at the grid connection point:
    grid = house - pv + battery, where house contains every consumer behind the
    smart meter.
    """

    # Grid power, +import / -export.
    grid_power_w: float | None = None
    # Grid power without the batteries in the planning (what the house and the
    # PV do on their own) after the conservative averaging (see grid_filter).
    grid_without_batteries_filtered_w: float | None = None
    # The same plus the battery power the grid meter shows now.
    grid_power_filtered_w: float | None = None
    # PV of the installation, including the own PV modules of batteries.
    pv_power_w: float | None = None
    # Of it the own PV modules of the batteries that were read.
    own_pv_power_w: float = 0.0
    # PV the batteries with own PV curtail for the feed-in cap (see own_pv).
    own_pv_curtail_w: float = 0.0
    # Forecast of the own PV modules per battery (native periods, raw).
    own_pv_forecasts: dict[str, PvForecast] = field(default_factory=dict)
    # Per battery subentry id; missing if the battery could not be read.
    batteries: dict[str, BatteryTelemetry] = field(default_factory=dict)
    # Last measured power of the controllable batteries that could not be
    # read this time (see SlemsCoordinator._unread_battery_power_w); None: unknown.
    unread_battery_power_w: float | None = 0.0
    consumer_configs: dict[str, ConsumerConfig] = field(default_factory=dict)
    consumers: dict[str, ConsumerState] = field(default_factory=dict)
    # Consumers that did not draw the commanded power (own thermostat); they
    # are treated like uncontrolled loads for a while.
    saturated: frozenset[str] = frozenset()
    # Consumers with a cycling thermostat that draw nothing right now; they
    # keep their command, the batteries get their unused power.
    resting: frozenset[str] = frozenset()
    # Consumers switched off that run on their own (started by hand, a run a
    # closed release does not end); treated like uncontrolled loads meanwhile.
    running_on_its_own: frozenset[str] = frozenset()
    # Consumers whose control the user switched off (measured only).
    control_disabled: frozenset[str] = frozenset()
    # Import limit of peak shaving in effect (fixed or automatic), None when off.
    peak_shaving_limit_w: float | None = None
    # Import allowed for the rest of the running interval with a power price
    # (see power_peak), None when off or without one.
    peak_shaving_allowed_w: float | None = None
    # The automatic threshold reached the highest SoC (see ForecastPlan).
    peak_threshold_full: bool = False
    peak_threshold_pct: float | None = None
    peak_economic_fallback: str | None = None
    # Charging from the grid for peak shaving per quarter hour (see ForecastPlan).
    peak_charge: dict[datetime, float] = field(default_factory=dict)
    peak_charge_limit_w: dict[datetime, float] = field(default_factory=dict)
    # Replacement for a negative house power (last valid value, None: unknown).
    house_power_hold_w: float | None = None
    pv_forecast: PvForecast | None = None
    consumption_forecast: ConsumptionForecast | None = None
    # Current outdoor temperature of the weather entity (°C).
    outdoor_temperature_c: float | None = None
    night_discharge: NightDischargePlan | None = None
    # Hours in which the batteries keep their energy (see price_hold).
    price_hold: PriceHold | None = None
    # Charging from the grid (see grid_charge), None when nothing is planned.
    grid_charge: GridChargePlan | None = None
    # Charge power from the grid kept for the running quarter hour and its start
    # (see QuarterDecision), None while it does not charge from the grid.
    grid_charge_running: tuple[datetime, float] | None = None
    # Feed-in cap plan, None when off or without forecasts.
    feed_in_cap: CapPlan | None = None
    # Buffer of the feed-in cap in effect: % and "manual" or "auto" (+ days).
    feed_in_cap_buffer_pct: float | None = None
    feed_in_cap_buffer_source: str | None = None
    feed_in_cap_buffer_days: int = 0
    # Power SLEMS can distribute, +surplus / -deficit.
    available_power_w: float | None = None
    expected_surplus_wh: float | None = None
    # Grid friendly charging: batteries charge only the surplus above this.
    feed_in_limit_w: float | None = None
    # Why there is no feed-in limit: "disabled", "no_forecast" (no battery or
    # PV forecast) or "not_enough_surplus" (charge at once).
    feed_in_limit_reason: str | None = None
    # Ratio of today's PV production to the forecast until now, applied with a
    # weight depending on the share of the day passed (see grid_friendly).
    pv_correction: float = 1.0
    pv_elapsed_share: float = 0.0
    # Hours of today for the dashboard: start, corrected PV forecast (Wh),
    # consumption forecast (Wh), planned battery charging (W) and projected
    # total SoC at the end of the hour (%), the last two from now on.
    day_plan: list[dict] = field(default_factory=list)
    # Same for tomorrow (raw PV forecast, projection continued from today).
    day_plan_tomorrow: list[dict] = field(default_factory=list)
    allocation: Allocation | None = None
    # Planned power per battery subentry id (+charge / -discharge, AC).
    distribution: Distribution | None = None

    @property
    def battery_power_w(self) -> float | None:
        """Total AC battery power (+charge / -discharge), with the held power of
        unread batteries; None while one of them is unknown."""
        if self.unread_battery_power_w is None:
            return None
        powers = [
            power
            for b in self.batteries.values()
            if (power := b.grid_side_power_w) is not None
        ]
        if not powers and not self.unread_battery_power_w:
            return None
        return sum(powers) + self.unread_battery_power_w

    def _consumer_power_w(self, included_in_meter: bool) -> float:
        return sum(
            state.total_power_w or 0.0
            for subentry_id, state in self.consumers.items()
            if self.consumer_configs[subentry_id].included_in_meter == included_in_meter
        )

    def is_controllable_now(self, subentry_id: str) -> bool:
        """True if SLEMS may control the consumer right now."""
        config = self.consumer_configs[subentry_id]
        state = self.consumers[subentry_id]
        return (
            config.controllable
            and config.included_in_meter
            and not state.blocked
            and not state.unplugged
            and subentry_id not in self.saturated
            and subentry_id not in self.running_on_its_own
            and subentry_id not in self.control_disabled
        )

    def controlled_consumer_power_w(self) -> float:
        """Power of the consumers SLEMS may control right now (behind the meter)."""
        return sum(
            state.power_w or 0.0
            for subentry_id, state in self.consumers.items()
            if self.is_controllable_now(subentry_id)
        )

    @property
    def raw_house_power_w(self) -> float | None:
        """Consumption behind the smart meter from the energy balance, unchecked.

        Negative for a moment when the smart meter reports a change later than
        the PV and battery measurements. Unknown while an enabled battery
        could not be read for longer than UNREAD_BATTERY_HOLD_S: it keeps
        its last set point, its power would end up in the house (a disabled
        one never makes it unknown, see ``_unread_battery_power_w``).
        """
        if self.grid_power_w is None or self.unread_battery_power_w is None:
            return None
        return (
            self.grid_power_w
            + (self.pv_power_w or 0.0)
            - (self.battery_power_w or 0.0)
        )

    @property
    def house_power_w(self) -> float | None:
        """Consumption behind the smart meter; negative values replaced (see HousePowerHold)."""
        raw = self.raw_house_power_w
        if raw is None or raw >= 0:
            return raw
        return self.house_power_hold_w

    @property
    def base_load_w(self) -> float | None:
        """House consumption without the separately measured consumers."""
        house = self.house_power_w
        if house is None:
            return None
        return house - self._consumer_power_w(included_in_meter=True)

    @property
    def total_consumption_w(self) -> float | None:
        """House consumption plus consumers that are not behind the smart meter."""
        house = self.house_power_w
        if house is None:
            return None
        return house + self._consumer_power_w(included_in_meter=False)


@dataclass
class ForecastPlan:
    """Result of ``SlemsCoordinator.forecast_plan``."""

    cap: CapPlan | None = None
    feed_in_limit_w: float | None = None
    feed_in_limit_reason: str | None = None
    peak_threshold_pct: float = 0.0
    peak_limit_w: float = 0.0
    # The automatic threshold reached the highest state of charge: the set
    # limit can probably not be held until PV refills the batteries.
    peak_threshold_full: bool = False
    # Why the economic mode works as the automatic limit: "no_power_price";
    # None otherwise.
    peak_economic_fallback: str | None = None
    # Share of the capacity (%) the bad day needs above the limit; None
    # without a power price or in the manual mode (see _peak_shaving).
    peak_expected_pct: float | None = None
    # Charging from the grid for peak shaving: AC power per local quarter hour
    # start, and the import it may reach then (see peak_charge); in the eager
    # quarter hours with all the room below the month's peak.
    peak_charge: dict[datetime, float] = field(default_factory=dict)
    peak_charge_limit_w: dict[datetime, float] = field(default_factory=dict)
    peak_charge_eager: set[datetime] = field(default_factory=set)
    projection: SocProjection | None = None
    # Energy the batteries can spare for consumers on battery support
    # "automatic" (see battery_support); None without such a consumer.
    support_budget_wh: float | None = None
    price_hold: PriceHold | None = None
    grid_charge: GridChargePlan | None = None
    day_plan: list[dict] = field(default_factory=list)
    day_plan_tomorrow: list[dict] = field(default_factory=list)
    # Battery priority threshold (%) of today and, when automatic, of tomorrow.
    battery_priority_pct: float | None = None
    battery_priority_tomorrow_pct: float | None = None


class HousePowerHold:
    """Replacement for a negative house power from the energy balance.

    The smart meter often reports a change later than the PV and battery
    measurements; for a moment the balance then gives a negative consumption.
    The consumption itself has usually not changed, so the last valid value
    is kept, for at most ``HOLD_S``; afterwards the value is unknown (a
    persistent negative balance points to a wrong sensor).
    """

    HOLD_S = 30.0

    def __init__(self) -> None:
        self._last: tuple[float, float] | None = None

    def check(self, snapshot: SystemSnapshot, now: float) -> None:
        """Remember a valid value or set the replacement in ``snapshot``."""
        raw = snapshot.raw_house_power_w
        snapshot.house_power_hold_w = None
        if raw is None:
            return
        if raw >= 0:
            self._last = (raw, now)
        elif self._last is not None and now - self._last[1] <= self.HOLD_S:
            snapshot.house_power_hold_w = self._last[0]


type SlemsConfigEntry = ConfigEntry[SlemsCoordinator]


async def async_remove_stores(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the stored data of a removed entry: a new entry gets another id
    and would never read it."""
    for name in STORE_NAMES:
        await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.{name}").async_remove()


def is_full_command(consumer: ConsumerConfig, command: float | None, full_power_w: float) -> bool:
    """Commanded at its full power, so its measured power is the one to learn.

    An on/off consumer takes its power whenever it is on: its command is the
    planned power (the learned one once in use) and may be below the
    configured power without throttling it.
    """
    if command is None or command <= 0:
        return False
    return consumer.control_mode.on_off or command >= FULL_COMMAND_SHARE * full_power_w


class SlemsCoordinator(DataUpdateCoordinator[SystemSnapshot]):
    """Polls all batteries, reads the measurement entities and allocates power."""

    # Monotonic time of the pending save of the main store, None: none pending.
    _save_due: float | None = None
    # Batteries in their protection charge (see PROTECT_CHARGE_BELOW_PCT).
    protect_charging: frozenset[str] = frozenset()

    config_entry: SlemsConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SlemsConfigEntry,
        batteries: list[BatteryRuntime],
        consumers: list[ConsumerConfig],
        system_device_id: str,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.batteries = batteries
        self.consumers = consumers
        self._shut_down = False
        # Consumers whose control the user switched off (restored by their switch).
        self.consumer_control_disabled: set[str] = set()
        # Wallboxes charging now at full power (restored by their switch), and
        # those of them that had a car plugged in since: unplugging it ends it.
        self.charge_now: set[str] = set()
        self._charge_now_plugged: set[str] = set()
        # Part of each consumer in the feed-in cap (restored by its select).
        self.consumer_cap_modes: dict[str, CapMode] = {}
        # Device registry id of the central SLEMS device (parent of the batteries).
        self.system_device_id = system_device_id
        self.settings = ControlSettings()
        self._grid_filter = GridPowerFilter(self.settings.surplus_average_window_s)
        self._house_hold = HousePowerHold()
        # House load of the last seconds, for the probe step.
        self._probe_quiet = QuietWatch()
        self._runtime = RuntimeTracker()
        self._distributor = BatteryDistributor()
        self._curtail = CurtailControl()
        # PV energy produced today (in memory): (local date, Wh, last sample).
        self._pv_day: tuple[object, float, float | None, float | None] | None = None
        # True once the integration covers a whole day since midnight.
        self._pv_complete = False
        # Grid export today (Wh) from every grid value, like the PV energy:
        # (day, energy, monotonic time and grid power of the last value).
        self._export_day: tuple[object, float, float | None, float | None] | None = None
        self._export_complete = False
        self._store: Store[dict] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.efficiency"
        )
        self.forecaster = ConsumptionForecaster(hass, self._forecast_sources())
        self.forecaster.holiday_place = self._holiday_place()
        self.controller = RealTimeController(self)
        self.problems = ProblemReporter(hass, self)
        # Batteries left out because their profile cannot be used (subentry id -> name, error).
        self.unusable_profiles: dict[str, dict[str, str]] = {}
        # Day-ahead prices, fetched only when the user switches it on.
        self.market_prices = MarketPrices(hass, entry.entry_id)
        # Grid import / export per quarter hour (see grid_quarters), own store.
        self.grid_quarters = GridQuarters()
        self._quarters_store: Store[dict] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.grid_quarters"
        )
        # Measured saving of the price aware control (see price_savings).
        self.price_savings = PriceSavings()
        # Peak shaving with a power price, a record per day (see peak_history).
        self.peak_history = PeakHistory()
        self._peak_trace = QuarterTrace()
        self._recent_import = RecentImport()
        self._run_load = SmoothedLoad()
        self._price_trace = QuarterTrace()
        self._threshold_hold = ThresholdHold()
        # The block of peaks the threshold of peak shaving covers (see PeakProfile.block).
        self.peak_block: PeakBlock | None = None
        # Highest threshold of peak shaving since a run of a consumer became due (see threshold_with_run).
        self._run_threshold_pct: float | None = None
        # What the debug log last said of a run (kept threshold, kept import).
        self._run_logged: dict[str, tuple | None] = {}
        # Running costs of the import and credit of the feed-in (see grid_costs),
        # and the sides whose enabled cost sensor has no energy counter.
        self.grid_costs: dict[Side, CostCounter] = {side: CostCounter() for side in Side}
        self.grid_cost_missing: frozenset[Side] = frozenset()
        # Energy of each battery per direction (see battery_flows).
        self.battery_flows: dict[str, FlowCounter] = {b.subentry_id: FlowCounter() for b in batteries}
        # The current contract (None without one) and its prices per side and
        # quarter hour, for the market prices of the update they were computed with.
        self._contract_cache: tuple[Tariff | None] | None = None
        self._slot_prices: tuple[datetime | None, dict[tuple[Side, int], float | None]] = (None, {})
        # Hourly prices per side (import, feed-in credit): (quarter hour, end, prices update), prices.
        self._import_price_cache: dict[tuple[Side, bool], tuple[tuple, dict]] = {}
        # Power price of the current tariff per day and the month part of the
        # peak power per interval (see peak_state).
        self._power_price_cache: tuple[date, PowerPrice | None] | None = None
        # State of the removed switch "automatic import limit" (see PeakShavingModeSelect).
        self.legacy_peak_shaving_auto: bool | None = None
        self._peak_month: tuple[tuple, PeakState] | None = None
        self._economic_cache: tuple[tuple, EconomicLimit] | None = None
        # Whether charging for peak shaving was planned last time (logged on a change).
        self._peak_charge_planned = False
        # Charging for peak shaving started (more than the hysteresis was
        # missing) and goes on until the threshold (see peak_charge).
        self._peak_charge_active = False
        # The last plan of the control held the charging / fed in for the
        # feed-in cap (hysteresis, see feed_in_cap).
        self._cap_holding = False
        self._cap_exporting = False
        # Base and target SoC per battery of the last control cycle (see charge_targets).
        self.charge_targets: dict[str, ChargeTarget] = {}
        # Configuration the setup depends on (see __init__._setup_key).
        self.setup_key: str | None = None
        # Price plans of the last inputs (real and simulated) -> (monotonic expiry, plan).
        self._grid_charge_cache: dict[tuple, tuple[float, GridChargePlan | None]] = {}
        # Price plan of the real control in effect and the computation running
        # in the executor (see _grid_charge).
        self._grid_charge_last: GridChargePlan | None = None
        self._grid_charge_task: asyncio.Task | None = None
        # Duration of the price plans made since the start (also for the simulation).
        self.grid_charge_timing = PlanTiming()
        self.plan_changes = PlanChanges()
        self._price_decision = QuarterDecision()
        # The import limit above this month's peak chosen for the running
        # quarter hour: (what it rests on, limit or None, expected gain); see _grid_charge.
        self._raise_choice: tuple[tuple, float | None, float | None] | None = None
        # Share of the days left a day's saving counts for: (day and prices it
        # was learned from, share); see _raise_day_share.
        self._raise_share: tuple[tuple, float] | None = None
        # Last tariff comparison for the dashboard: (monotonic time, result).
        self.tariff_comparison_cache: tuple[float, tuple, dict] | None = None
        # Last comparison with the simulation's hardware: (monotonic time, request key, result).
        self.hardware_comparison_cache: tuple[float, tuple, dict] | None = None
        # Grid power read over Modbus (see grid_meter); None if not configured
        # or not available (then grid_meter_error says why).
        self.grid_meter: ModbusGridMeter | None = None
        self.grid_meter_error: str | None = None
        self.bad_weather = BadWeatherMode(
            lambda day: get_astral_event_date(hass, "sunrise", day),
            lambda day: get_astral_event_date(hass, "sunset", day),
        )
        # Battery support per consumer (restored by its select entity) and the
        # budget of the consumers on "automatic".
        self.battery_support: dict[str, BatterySupport] = {}
        self.support_budget = SupportBudget()
        # Consumers whose power the batteries do not cover right now.
        self.unsupported: frozenset[str] = frozenset()
        self.pv_accuracy = PvAccuracyTracker()
        # Hourly PV forecasts as they were (see pv_forecast_log), own store.
        self.pv_forecast_log = PvForecastLog()
        self._pv_forecast_log_store: Store[dict] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.pv_forecast_log"
        )
        # How the controls worked, a record per day (see control_history), own store.
        self.control_history = ControlHistory()
        self._control_history_store: Store[dict] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.control_history"
        )
        # Monotonic time since the export is above the feed-in cap.
        self.cap_exceeded_since: float | None = None
        self.grid_targets = GridTargetLearner()
        self.morning_gap = MorningGapLearner()
        self.battery_priority_day = BatteryPriorityDay()
        self._battery_priority_checked: float | None = None
        # Power of the on/off consumers' runs against the outdoor temperature.
        self.outdoor_power = {c.subentry_id: OutdoorPowerLearner() for c in consumers if c.control_mode.on_off}
        # Days left out of the learned consumption (see forecast).
        self.vacation_days = VacationDays()
        self.consumer_learners = {c.subentry_id: ConsumerLearner() for c in consumers}
        self.thermal_learners = {
            c.subentry_id: ThermalLearner() for c in consumers if c.temperature_entity_ids
        }
        self.cooling_learners = {
            c.subentry_id: CoolingLearner() for c in consumers if c.temperature_entity_ids
        }
        # Consumers whose learned power and thermostat behaviour are used.
        self.consumer_learning: set[str] = set()
        # Daily targets of the consumers (see consumer_targets): settings
        # (restored by their entities), progress of the period (stored) and
        # the mode of the last plan.
        self.consumer_targets = {c.subentry_id: TargetSettings() for c in consumers}
        # Avoid short runs: monotonic time since the surplus is short for a running consumer.
        self._short_since: dict[str, float] = {}
        # Consumers with a daily target that draw no power although switched on.
        self.no_power = {c.subentry_id: NoPowerWatch() for c in consumers}
        # Phase of each battery and consumer behind the meter (see phases), and
        # whether the meter's counters net the phases (see netting).
        self.phase_model = PhaseModel()
        # The recorder's history being taken into the phase statistics (live readings wait).
        self._phase_history_run = 0
        self._phase_history_loading = False
        # Last replay of the history (diagnostics): hours taken, error.
        self.phase_history_status: dict[str, Any] = {}
        self.netting = NettingCheck()
        self.target_progress = {c.subentry_id: TargetProgress() for c in consumers}
        self.target_states: dict[str, TargetState] = {}
        # Local hour start -> Wh of the forced runs the targets may still need
        # (extra load in the planning, see consumer_targets.forced_load).
        self.target_load: dict[datetime, float] = {}
        # Hot water of a heat pump taken out of the hours of the forecast (Wh,
        # negative): its run is in ``target_load`` where it is expected instead.
        self.target_moved: dict[datetime, float] = {}
        # The part of ``target_load`` that is the expected hot water runs (the
        # feed-in cap plans with them, not with the forced runs of other targets).
        self.target_hot_water: dict[datetime, float] = {}
        # Local half hour start -> Wh of the runs in ``target_load`` whose
        # start is known to the minute (for the chart of the day).
        self.target_load_half: dict[datetime, float] = {}
        # consumer id -> mean hot water energy per hour of the day (see hot_water_history).
        self.hot_water_profile: dict[str, dict[int, float]] = {}
        # The same per consumer with the source "grid" (battery support applies).
        self.target_load_grid: dict[str, dict[datetime, float]] = {}
        # Energy (Wh) each target still needs, and the parts expected from the
        # surplus in order of priority (see consumer_targets.surplus_demand).
        self.target_energy_wh: dict[str, float | None] = {}
        # A reached target: energy (Wh) of the coming period and its deadline.
        self.target_energy_next: dict[str, tuple[float | None, datetime]] = {}
        # Daily energy of the last days per controllable consumer (see
        # consumer_targets.daily_energy_estimate), the consumers whose target
        # energy is that estimate right now, and today's energy until the last
        # refresh with the counter reading (kWh) then.
        self.target_energy_estimate: dict[str, float] = {}
        self.target_energy_estimated: set[str] = set()
        self._energy_today: dict[str, tuple[float, float | None]] = {}
        self.target_demands: list[SurplusDemand] = []
        # Forecast temperature of a temperature target's storage at its deadline
        # without heating (None while the cooling is not learned).
        self.target_forecast_c: dict[str, float | None] = {}
        # Release consumers with a switching differential: the temperature
        # below which its own control starts a charge, while the target waits
        # for that (see _await_start), and the lowest temperature since the
        # release opened.
        self.target_start_below_c: dict[str, float] = {}
        self._release_lowest_c: dict[str, float] = {}
        # Whether it would start a charge from the surplus / a forced run, as
        # found last (kept by START_HOLD_K).
        self._start_ready: dict[str, tuple[bool, bool]] = {}
        # Planned surplus window of a release consumer: (opens, closes, deadline).
        self.surplus_windows: dict[str, tuple[datetime, datetime, datetime]] = {}
        # Energy (Wh) the surplus covers of a run in that window when planned,
        # and in the best covered one (the debug log).
        self._surplus_window_cover: dict[str, tuple[float, float]] = {}
        # Cheaper start chosen for a consumer's forced run: (start, deadline).
        self._price_starts: dict[str, tuple[datetime, datetime]] = {}
        # Mean price (ct/kWh) of a run from that start, from the cheapest one
        # and from the latest start (the debug log).
        self._price_start_cost: dict[str, tuple[float, ...]] = {}
        # What the debug log last said of a consumer's daily target (see _log_target).
        self._target_logged: dict[str, tuple] = {}
        # Forced runs of daily targets that have begun: the deadline they are
        # for and when they began (see _keep_forced).
        self._forced_runs: dict[str, tuple[datetime, datetime]] = {}
        # Daily targets notified as not fitting below the import limit of peak
        # shaving, with the deadline it was for (see _warn_target_limit).
        self._limit_warned: dict[str, datetime] = {}
        # Import limit of peak shaving for the forced runs planned below it
        # (None: off; see _request).
        self._forced_limit_w: float | None = None
        # Battery due for its regular full charge (see full_charge), batteries
        # resting after it (monotonic end) and the last full charge seen.
        self.full_charge_battery: str | None = None
        self._min_power_gate = MinPowerGate()
        # battery id -> (charge, discharge) threshold of the minimum power in the last controller cycle.
        self.min_power_thresholds: dict[str, tuple[float | None, float | None]] = {}
        self._prices_now_cache: tuple[int, Prices | None] | None = None
        self._full_charge_rest: dict[str, float] = {}
        self._last_full_seen: dict[str, float | None] = {}

    @property
    def _config(self):
        return self.config_entry.options or self.config_entry.data

    @property
    def grid_entity_id(self) -> str:
        return self._config[CONF_GRID_POWER_ENTITY]

    async def _async_setup(self) -> None:
        """Restore learned data and follow the grid meter."""
        stored = await self._store.async_load() or {}
        await self.market_prices.async_load()
        self._wanted_references()
        self.grid_quarters = GridQuarters.from_dict(await self._quarters_store.async_load())
        self.pv_accuracy.restore(stored.get(PV_ACCURACY_STORE_KEY))
        self.pv_forecast_log = PvForecastLog.from_dict(await self._pv_forecast_log_store.async_load())
        self.control_history = ControlHistory.from_dict(await self._control_history_store.async_load())
        self.morning_gap = MorningGapLearner.from_dict(stored.get(MORNING_GAP_STORE_KEY))
        self.battery_priority_day = BatteryPriorityDay.from_dict(stored.get(BATTERY_PRIORITY_STORE_KEY))
        self.price_savings = PriceSavings.from_dict(stored.get(PRICE_SAVINGS_STORE_KEY))
        self.peak_history = PeakHistory.from_dict(stored.get(PEAK_HISTORY_STORE_KEY))
        costs = stored.get(GRID_COSTS_STORE_KEY) or {}
        self.grid_costs = {side: CostCounter.from_dict(costs.get(side.value)) for side in Side}
        flows = stored.get(BATTERY_FLOWS_STORE_KEY) or {}
        self.battery_flows = {b.subentry_id: FlowCounter.from_dict(flows.get(b.subentry_id)) for b in self.batteries}
        self.plan_changes = PlanChanges.from_dict(stored.get(PLAN_CHANGES_STORE_KEY))
        self.vacation_days = VacationDays.from_list(stored.get(VACATION_DAYS_STORE_KEY))
        for subentry_id, data in (stored.get(OUTDOOR_POWER_STORE_KEY) or {}).items():
            if subentry_id in self.outdoor_power:
                self.outdoor_power[subentry_id] = OutdoorPowerLearner.from_dict(data)
        consumers = {c.subentry_id: c for c in self.consumers}
        for subentry_id, data in (stored.get(CONSUMERS_STORE_KEY) or {}).items():
            if (consumer := consumers.get(subentry_id)) is not None:
                self.consumer_learners[subentry_id] = ConsumerLearner.from_dict(
                    data, not consumer.control_mode.on_off
                )
        for subentry_id, data in (stored.get(THERMAL_STORE_KEY) or {}).items():
            if subentry_id not in self.thermal_learners:
                continue
            sensors = list(consumers[subentry_id].temperature_entity_ids)
            # What was learned with other temperature sensors does not apply
            # (data stored before the sensors were recorded is kept).
            if data.get("sensors", sensors) == sensors:
                self.thermal_learners[subentry_id] = ThermalLearner.from_dict(data)
        for subentry_id, data in (stored.get(COOLING_STORE_KEY) or {}).items():
            # Learned with other temperature sensors: starts anew.
            if subentry_id in self.cooling_learners and data.get("sensors") == list(
                consumers[subentry_id].temperature_entity_ids
            ):
                self.cooling_learners[subentry_id] = CoolingLearner.from_dict(data)
        for subentry_id, data in (stored.get(TARGETS_STORE_KEY) or {}).items():
            if subentry_id in self.target_progress:
                self.target_progress[subentry_id] = TargetProgress.from_dict(data)
        for subentry_id, data in (stored.get(NO_POWER_STORE_KEY) or {}).items():
            if subentry_id in self.no_power:
                self.no_power[subentry_id] = NoPowerWatch.from_dict(data)
        self.phase_model = PhaseModel.from_dict(stored.get(PHASES_STORE_KEY))
        self.phase_model.configure(self.phase_devices, (b.subentry_id for b in self.batteries))
        self.netting = NettingCheck.from_dict(stored.get(NETTING_STORE_KEY))
        control = stored.get(CONTROL_STORE_KEY) or {}
        if gain := control.get("gain"):
            self.controller.gain_adapter.reset(gain)
        self.bad_weather.restore(control.get("bad_weather"))
        # Response times learned with another grid source contain its delay.
        if control.get("grid_source", "entity") == self.grid_source_configured:
            if response := control.get("battery_response_s"):
                self.controller.battery_response.response_s = response
            self.controller.battery_responses.restore(control.get("battery_responses") or {})
            self.controller.battery_responses.restore_reversals(control.get("battery_reversal_start_responses") or {})
            self.controller.battery_responses.restore_starts(control.get("battery_start_responses") or {})
            if reversal := control.get("battery_reversal_start_response_s"):
                self.controller.battery_reversal_response.response_s = reversal
            samples = control.get("battery_response_samples") or {}
            self.controller.battery_response.restore_samples(samples.get("all") or [])
            self.controller.battery_reversal_response.restore_samples(samples.get("reversal_all") or [])
            self.controller.battery_responses.restore_samples(samples)
            names = {battery.subentry_id: battery.name for battery in self.batteries}
            for kind, battery_id in self.controller.battery_responses.drop_single_values():
                _LOGGER.debug(
                    "Battery %s: a single stored %s response time dropped, measured again",
                    names.get(battery_id, battery_id), kind,
                )
        self.controller.battery_starts.restore(control.get("battery_starts") or {})
        self.grid_targets = GridTargetLearner.from_dict(control.get("grid_targets"))
        for battery in self.batteries:
            data = stored.get(battery.subentry_id) or {}
            if integrator := data.get("integrator"):
                battery.efficiency.integrator = EnergyIntegrator.from_dict(integrator)
            if loss_curve := data.get("loss_curve"):
                battery.loss_curve = LossCurveLearner.from_dict(loss_curve)
            battery.low_loss = LowLossTable.from_dict(data.get("low_loss"))
            battery.cell_monitor.restore(data.get("cell_monitor"))
            battery.capacity_learner = CapacityLearner.from_dict(data.get("capacity_learner"))
            battery.paused_until = data.get("paused_until")
            battery.pause_reason = data.get("pause_reason")
            if balancer := data.get("balancer"):
                battery.balancer = CellBalancer.from_dict(
                    balancer, battery.driver.capabilities.max_charge_power_w
                )
            battery.self_test_last = data.get("self_test_last")
            battery.probe_record = ProbeRecord.from_dict(data.get("probe"))
            battery.delivery.restore_stop(data.get("bms_stop"), dt_util.utcnow().timestamp())
            if data.get("self_test_on_setup_done"):
                battery.self_test_pending = False
            if battery.driver.trial_spec is not None:
                battery.trial = TrialState.restore(
                    data.get("trial"), battery.driver.trial_key, dt_util.utcnow().timestamp(), battery.driver.trial_device
                )
                battery.device_info_checked = False
                if battery.trial.wrote:
                    # Written during the trial before the restart: handed back first.
                    battery.release_pending_since = time.monotonic()

        grid_entity = self._config[CONF_GRID_POWER_ENTITY]
        self._add_grid_sample(self.hass.states.get(grid_entity))
        if self._config.get(CONF_GRID_MODBUS):
            self._start_grid_meter()
        self.config_entry.async_on_unload(
            async_track_state_change_event(self.hass, grid_entity, self._on_grid_change)
        )
        self.config_entry.async_on_unload(
            async_track_state_report_event(self.hass, grid_entity, self._on_grid_report)
        )
        self.config_entry.async_on_unload(
            async_track_time_interval(self.hass, self._async_save_quarters, QUARTERS_SAVE_INTERVAL)
        )
        self.config_entry.async_on_unload(
            async_track_time_change(self.hass, self._on_price_runs_time, minute=40, second=0)
        )
        # The forecast is refitted every hour; the first run must not delay setup.
        self.config_entry.async_on_unload(
            async_track_time_change(
                self.hass, self._on_forecast_time, minute=5, second=0
            )
        )
        # Right after midnight "tomorrow" is a new day the forecast must cover.
        self.config_entry.async_on_unload(
            async_track_time_change(
                self.hass, self._on_forecast_time, hour=0, minute=0, second=30
            )
        )
        self.config_entry.async_create_background_task(
            self.hass, self.async_refresh_forecast(), "slems consumption forecast"
        )
        self.config_entry.async_create_background_task(
            self.hass, self._async_restore_pv_today(), "slems pv energy today"
        )
        self.config_entry.async_create_background_task(
            self.hass, self._async_restore_export_today(), "slems grid export today"
        )
        if self.phases_measured and self.phase_model.empty:
            self._load_phase_history()

    async def _on_forecast_time(self, _now: datetime) -> None:
        await self.async_refresh_forecast()

    async def async_refresh_forecast(self) -> None:
        """Refit the consumption forecast from the recorder statistics."""
        self.forecaster.sources = self._forecast_sources()
        self.forecaster.holiday_place = self._holiday_place()
        if self.settings.vacation and self.vacation_days.mark(dt_util.now().date()):
            self._schedule_save(STORAGE_SAVE_DELAY_S)
        excluded = frozenset(self.vacation_days.days)
        self.morning_gap.forget(excluded)
        try:
            await self.forecaster.async_refresh(self.settings.vacation, excluded)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Consumption forecast failed")
        try:
            await self._async_refresh_energy_estimates()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Daily energy of the consumers failed")
        try:
            await self._async_refresh_hot_water()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Hot water history of the heat pumps failed")

    async def _async_refresh_hot_water(self) -> None:
        """Hot water energy per hour of the day of the heat pumps with a hot
        water release, from the history of their mode entity and the 5 minute
        statistics of their power (see hot_water_history)."""
        end = dt_util.utcnow()
        start = end - timedelta(days=HOT_WATER_DAYS)
        profiles: dict[str, dict[int, float]] = {}
        for consumer in self.consumers:
            if (
                consumer.consumer_type is not ConsumerType.HEAT_PUMP
                or not consumer.hot_water_release
                or not consumer.power_entity_id
            ):
                continue
            means = (
                await async_statistic_means(self.hass, [consumer.power_entity_id], start, end, "5minute")
            ).get(consumer.power_entity_id, {})
            rows = await get_instance(self.hass).async_add_executor_job(
                partial(
                    get_significant_states,
                    self.hass,
                    start,
                    end,
                    [consumer.mode_entity_id],
                    include_start_time_state=True,
                    significant_changes_only=False,
                    minimal_response=True,
                    no_attributes=True,
                    compressed_state_format=True,
                )
            )
            changes = [
                (dt_util.utc_from_timestamp(float(row["lu"])), str(row["s"]))
                for row in rows.get(consumer.mode_entity_id) or []
            ]
            energy = hourly_energy(hot_water_spans(changes, consumer.hot_water_states, end), means)
            profile = hour_profile(energy, means, self.forecaster.excluded_days)
            if profile:
                profiles[consumer.subentry_id] = profile
            _LOGGER.debug(
                "Hot water of consumer %s per hour of the day (Wh): %s, %.0f Wh a day",
                consumer.subentry_id,
                {hour: round(wh) for hour, wh in sorted(profile.items())},
                sum(profile.values()),
            )
        self.hot_water_profile = profiles

    def _holiday_place(self) -> tuple[str | None, str | None]:
        """Country of Home Assistant and region of the public holidays."""
        return self.hass.config.country, self._config.get(CONF_HOLIDAY_REGION)

    async def _async_refresh_energy_estimates(self) -> None:
        """Daily energy of the last days and today's energy of the controllable consumers."""
        now = dt_util.now()
        today = now.date()
        end = dt_util.start_of_local_day(now)
        start = end - timedelta(days=ESTIMATE_DAYS)
        estimates: dict[str, float] = {}
        energy_today: dict[str, tuple[float, float | None]] = {}
        for consumer in self.consumers:
            # A hot water release: its counter includes the heating.
            if (
                not consumer.controllable
                or consumer.consumer_type is ConsumerType.WALLBOX
                or consumer.hot_water_release
                or not consumer.energy_entity_id
            ):
                continue
            counter = state_as_kwh(self.hass.states.get(consumer.energy_entity_id))
            hourly = await async_hourly_changes(self.hass, consumer.energy_entity_id, start, now)
            if (estimate := daily_energy_estimate(hourly, today, self.vacation_days.days)) is not None:
                estimates[consumer.subentry_id] = estimate
            so_far = sum(wh for hour, wh in hourly.items() if hour >= end)
            energy_today[consumer.subentry_id] = (so_far, counter)
        self.target_energy_estimate = estimates
        self._energy_today = energy_today

    def _today_wh(self, subentry_id: str, state: ConsumerState | None) -> float:
        """Energy of the consumer today: the statistics plus the counter since."""
        so_far, counter = self._energy_today.get(subentry_id, (0.0, None))
        if counter is not None and state is not None and state.energy_kwh is not None:
            so_far += max(0.0, state.energy_kwh - counter) * 1000
        return so_far

    def _wanted_references(self) -> None:
        """The official monthly market values the tariffs refer to (fetched with the market prices)."""
        self.market_prices.wanted_references = {
            item.market for tariff in configured_tariffs(self.config_entry).values() for item in tariff.items if item.market
        }

    @callback
    def tariffs_changed(self) -> None:
        """A tariff was added, changed or removed (no reload needed): forget what
        was computed with the old tariffs."""
        self._import_price_cache.clear()
        self._contract_cache = None
        self._slot_prices = (None, {})
        self._power_price_cache = None
        self._peak_month = None
        self._grid_charge_cache.clear()
        self._grid_charge_last = None
        self.tariff_comparison_cache = None
        self.hardware_comparison_cache = None
        self._wanted_references()
        self.market_prices.references_update = None
        self.market_prices.refresh()

    def _forecast_sources(self) -> ForecastSources:
        config = self._config
        registry = er.async_get(self.hass)
        entry_id = self.config_entry.entry_id

        def own(unique_id: str) -> str | None:
            return registry.async_get_entity_id("sensor", DOMAIN, unique_id)

        included = [c for c in self.consumers if c.included_in_meter]
        return ForecastSources(
            house=tuple(
                entity_id
                for entity_id in (
                    own(f"{entry_id}_house_power"),
                    config.get(CONF_HOUSE_HISTORY_ENTITY),
                )
                if entity_id
            ),
            grid=config[CONF_GRID_POWER_ENTITY],
            grid_inverted=config.get(CONF_GRID_POWER_INVERTED, False),
            pv=entity_ids(config.get(CONF_PV_POWER_ENTITY)),
            batteries=tuple(
                entity_id
                for battery in self.batteries
                if (entity_id := own(f"{battery.subentry_id}_battery_power"))
            ),
            heat_pumps=tuple(
                c.power_entity_id
                for c in included
                if c.consumer_type is ConsumerType.HEAT_PUMP
            ),
            # A wallbox charges when a car is there: never part of the house
            # forecast, even if it is only measured.
            controllable=tuple(
                c.power_entity_id
                for c in included
                if (c.controllable or c.consumer_type is ConsumerType.WALLBOX)
                and c.consumer_type is not ConsumerType.HEAT_PUMP
            ),
            temperature=config.get(CONF_OUTDOOR_TEMPERATURE_ENTITY)
            or own(f"{entry_id}_outdoor_temperature"),
            weather=config.get(CONF_WEATHER_ENTITY),
        )

    @property
    def grid_source_configured(self) -> str:
        return "modbus" if self._config.get(CONF_GRID_MODBUS) else "entity"

    @property
    def grid_source(self) -> str:
        """Where the grid power comes from right now: "modbus" or "entity"."""
        meter = self.grid_meter
        return "modbus" if meter is not None and meter.fresh(time.monotonic()) else "entity"

    def _start_grid_meter(self) -> None:
        config = self._config
        try:
            unit = async_get_unit(
                self.hass,
                self.config_entry,
                ModbusTcpParams(
                    host=config[CONF_GRID_MODBUS_HOST], port=config[CONF_GRID_MODBUS_PORT]
                ),
                config[CONF_GRID_MODBUS_UNIT_ID],
            )
        except HomeAssistantError as err:
            self.grid_meter_error = str(err)
            _LOGGER.warning("Grid meter over Modbus not available: %s", err)
            return
        # Before the first request: a raised time-out reconnects at once.
        unit.require_timeout(GRID_READ_TIMEOUT_S)
        self.config_entry.async_on_unload(partial(unit.require_timeout, None))
        self.grid_meter = ModbusGridMeter(
            holding_reader(unit, "Grid meter"),
            config[CONF_GRID_MODBUS_REGISTER],
            config[CONF_GRID_MODBUS_INTERVAL_S],
            config.get(CONF_GRID_MODBUS_INVERTED, False),
            self._on_modbus_grid,
        )
        self.config_entry.async_create_background_task(
            self.hass, self.grid_meter.run(), "slems grid meter"
        )

    @callback
    def _on_modbus_grid(self, grid: float) -> None:
        self.controller.observe_meter_report()
        self._grid_filter.add(time.monotonic(), grid, self._battery_seen_w())
        self._integrate_export(grid, time.monotonic())
        self.controller.observe_grid(grid)
        self._probe_report(grid)
        self.controller.request()

    def _grid_from_entity(self) -> float | None:
        grid = state_as_watts(self.hass.states.get(self._config[CONF_GRID_POWER_ENTITY]))
        if grid is not None and self._config.get(CONF_GRID_POWER_INVERTED, False):
            grid = -grid
        return grid

    def grid_power_w(self) -> float | None:
        """Current grid power: from Modbus while fresh, otherwise from the entity."""
        meter = self.grid_meter
        if meter is not None and meter.fresh(time.monotonic()):
            return meter.value
        return self._grid_from_entity()

    def _battery_seen_w(self, seen: dict[str, float] | None = None) -> float:
        """Battery power the grid meter shows now, of the batteries in the
        planning (the battery power of the energy balance in ``plan``): ``seen``
        (default: the controller's commands the meter shows already), otherwise
        the telemetry."""
        data = self.data
        if data is None:
            return 0.0
        if seen is None:
            seen = self.controller.seen_battery_power(time.monotonic())
        return sum(
            power
            for battery in self.batteries
            if battery.participating
            and (telemetry := data.batteries.get(battery.subentry_id)) is not None
            and (power := seen.get(battery.subentry_id, telemetry.grid_side_power_w)) is not None
        )

    def _filter_grid(
        self, snapshot: SystemSnapshot, now: float, seen: dict[str, float] | None = None
    ) -> None:
        """Fill the filtered grid power of ``snapshot``."""
        grid_filter = self._grid_filter
        grid_filter.window_s = self.average_window_s
        grid_filter.hold_s = self.grid_hold_s
        filtered = grid_filter.conservative(now)
        snapshot.grid_without_batteries_filtered_w = filtered
        snapshot.grid_power_filtered_w = None if filtered is None else filtered + self._battery_seen_w(seen)

    @property
    def grid_hold_s(self) -> float:
        """Time a rise of the grid power without the batteries must last to
        count: twice the time the batteries need to follow. A reaction to a
        shorter load pulse arrives after its end and only feeds its energy into
        the grid."""
        return min(MAX_HOLD_S, 2 * self.controller.battery_response.value)

    def grid_age_s(self) -> float | None:
        """Age of the current grid power (None without a value)."""
        meter = self.grid_meter
        now = time.monotonic()
        if meter is not None and meter.fresh(now):
            return now - meter.updated
        state = self.hass.states.get(self._config[CONF_GRID_POWER_ENTITY])
        if state is None or state_as_float(state) is None:
            return None
        return time.time() - state.last_reported.timestamp()

    @callback
    def _on_grid_change(self, event: Event[EventStateChangedData]) -> None:
        if self.grid_source == "modbus":
            # The entity is only the fallback; its reports would mix the cadence.
            return
        self.controller.observe_meter_report()
        grid = self._add_grid_sample(event.data["new_state"])
        if grid is not None:
            self.controller.observe_grid(grid)
            self._probe_report(grid)
        self.controller.request()

    @callback
    def _on_grid_report(self, _event: Event) -> None:
        # Reported without a change of the value: only the cadence is new.
        if self.grid_source == "entity":
            self.controller.observe_meter_report()
            if self._export_day is not None:
                self._integrate_export(self._export_day[3], time.monotonic())

    def _add_grid_sample(self, state) -> float | None:
        grid = state_as_watts(state)
        if grid is None:
            return None
        if self._config.get(CONF_GRID_POWER_INVERTED, False):
            grid = -grid
        self._grid_filter.add(time.monotonic(), grid, self._battery_seen_w())
        self._integrate_export(grid, time.monotonic())
        return grid

    def set_bad_weather(self, on: bool) -> None:
        """Switch the bad weather mode on (until the next morning, see bad_weather) or off."""
        if on:
            data = self.data
            now = dt_util.now()
            consumption = data.consumption_forecast if data is not None else None
            self.bad_weather.switch_on(
                now,
                hourly(self._pv_native(data, now)) if data and data.pv_forecast else None,
                self._with_target_load(consumption.total) if consumption is not None else None,
            )
        else:
            self.bad_weather.switch_off()
        self._schedule_save(BALANCING_SAVE_DELAY_S)
        self.hass.async_create_task(self.async_request_refresh())

    def _integrate_export(self, grid_w: float | None, now: float) -> None:
        """Add up today's grid export from the grid values (restarts at midnight)."""
        today = dt_util.now().date()
        day, energy, last_time, last_grid = self._export_day or (today, 0.0, None, None)
        if day != today:
            day, energy, last_time, last_grid = today, 0.0, None, None
            self._export_complete = True
        if last_time is not None and last_grid is not None and now - last_time < 300:
            energy += max(0.0, -last_grid) * (now - last_time) / 3600
        self._export_day = (day, energy, now, grid_w)
        self.grid_quarters.add(grid_w, time.time())

    async def _on_price_runs_time(self, _now: datetime) -> None:
        try:
            await self.async_evaluate_price_runs()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Evaluating the price aware control failed")
        try:
            if await async_close_days(self):
                self._save_control_history()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Closing the days of the history failed")

    def _save_control_history(self) -> None:
        self._control_history_store.async_delay_save(self.control_history.as_dict, BALANCING_SAVE_DELAY_S)

    async def async_evaluate_price_runs(self) -> None:
        """Add the measured saving of the finished runs whose statistics exist."""
        wall_now = dt_util.now()
        due = self.price_savings.due(wall_now, STATISTICS_DELAY)
        tariffs = configured_tariffs(self.config_entry)
        battery = self.backtest_battery()
        if not due or not tariffs or battery is None:
            return
        tariff = next(iter(tariffs.values()))
        sources = self.history_sources()
        config = self._config
        for run in due:
            start, end = run.start, run.end
            # The hours after the run show what the energy left in the batteries is worth.
            complete = dt_util.as_local(wall_now - STATISTICS_DELAY).replace(minute=0, second=0, microsecond=0)
            until = max(end, min(complete, dt_util.as_local(dt_util.as_utc(end) + SETTLE)))
            means = await async_statistic_means(self.hass, [*sources.house, *sources.pv], start, until)
            load = next((means[i] for i in sources.house if means.get(i)), None)
            if not load:
                continue
            pv = sum_series(means.get(p, {}) for p in sources.pv)
            energy = await async_grid_energy(
                self.hass, start, end,
                import_entity=config.get(CONF_GRID_IMPORT_ENERGY_ENTITY),
                export_entity=config.get(CONF_GRID_EXPORT_ENERGY_ENTITY),
                grid_power_entity=config[CONF_GRID_POWER_ENTITY],
                grid_inverted=config.get(CONF_GRID_POWER_INVERTED, False),
                quarters=self.grid_quarters,
            )
            imported: dict[datetime, float] = {}
            exported: dict[datetime, float] = {}
            for series, target in ((energy.imported, imported), (energy.exported, exported)):
                for moment, wh in series.items():
                    hour = dt_util.as_local(moment).replace(minute=0, second=0, microsecond=0)
                    target[hour] = target.get(hour, 0.0) + wh
            hours: list[datetime] = []
            after: list[datetime] = []
            hour = start
            while hour < until:
                (hours if hour < end else after).append(hour)
                hour = next_start(hour, HOUR)
            saving = measured_saving(
                hours,
                hourly({h: max(0.0, v) for h, v in load.items()}),
                hourly({h: max(0.0, v) for h, v in pv.items()}),
                battery,
                run.start_wh,
                imported,
                exported,
                hourly_import_prices(tariff, self.market_prices, start, until),
                hourly_import_prices(tariff, self.market_prices, start, until, Side.EXPORT),
                run.end_wh,
                after,
            )
            if saving is None:
                # Not settled yet: tried again in the next hour.
                continue
            self.price_savings.add(run, saving)
            self.control_history.add_price_run(start, end, saving, sorted(run.acts), run.peak_charged_wh)
            self._save_control_history()
            _LOGGER.debug("Price aware control %s – %s: saved %.2f €", start, end, saving)
        self._schedule_save(BALANCING_SAVE_DELAY_S)
        self.async_update_listeners()

    async def _async_save_quarters(self, _now: datetime) -> None:
        await self._quarters_store.async_save(self._quarters_to_store())

    def _quarters_to_store(self) -> dict:
        self.grid_quarters.prune(time.time())
        return self.grid_quarters.as_dict()

    async def _async_restore_export_today(self) -> None:
        """Take today's grid export until now from the recorder (5 minute means)."""
        grid_entity = self._config[CONF_GRID_POWER_ENTITY]
        wall_now = dt_util.now()
        try:
            means = await async_statistic_means(
                self.hass,
                [grid_entity],
                dt_util.start_of_local_day(dt_util.as_local(wall_now)),
                wall_now,
                "5minute",
            )
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Grid statistics of today not available", exc_info=True)
            return
        sign = 1.0 if self._config.get(CONF_GRID_POWER_INVERTED, False) else -1.0
        exported = {start: sign * mean for start, mean in means.get(grid_entity, {}).items()}
        energy, covered_until = energy_from_means(exported, timedelta(minutes=5))
        if covered_until is None:
            return
        # Bridge the minutes since the last statistics period with the current value.
        grid_now = self.grid_power_w()
        gap_h = max(0.0, (dt_util.now() - covered_until).total_seconds() / 3600)
        energy += max(0.0, -(grid_now or 0.0)) * gap_h
        self._export_day = (wall_now.date(), energy, time.monotonic(), grid_now)
        self._export_complete = True
        _LOGGER.debug("Grid export today restored from statistics: %.0f Wh", energy)

    @property
    def exported_today_wh(self) -> float | None:
        """Grid export today, None if it is not known since midnight."""
        if self._export_day is None or not self._export_complete:
            return None
        if self._export_day[0] != dt_util.now().date():
            return 0.0
        return self._export_day[1]

    def _schedule_save(self, delay_s: float) -> None:
        """Save the main store within ``delay_s``.

        ``Store.async_delay_save`` moves a pending save to the latest requested
        time, so calling it every cycle would postpone the save forever. A
        pending save that comes sooner is kept; it writes the current data.
        """
        now = time.monotonic()
        due = now + delay_s
        if self._save_due is not None and now < self._save_due <= due:
            return
        self._save_due = due
        self._store.async_delay_save(self._data_to_store, delay_s)

    def _data_to_store(self) -> dict:
        wall_now = dt_util.utcnow().timestamp()
        data: dict = {
            b.subentry_id: {
                "integrator": b.efficiency.integrator.as_dict(),
                "loss_curve": b.loss_curve.as_dict(),
                "low_loss": b.low_loss.as_dict(),
                "cell_monitor": b.cell_monitor.as_dict(),
                "balancer": b.balancer.as_dict() if b.balancer else None,
                "paused_until": b.paused_until,
                "pause_reason": b.pause_reason,
                "capacity_learner": b.capacity_learner.as_dict(),
                "self_test_last": b.self_test_last,
                "self_test_on_setup_done": not b.self_test_pending,
                "trial": b.trial.as_dict() if b.trial is not None else None,
                "probe": b.probe_record.as_dict(),
                "bms_stop": b.delivery.stop_as_dict(wall_now),
            }
            for b in self.batteries
        }
        data[CONSUMERS_STORE_KEY] = {
            subentry_id: learner.as_dict() for subentry_id, learner in self.consumer_learners.items()
        }
        sensors = {c.subentry_id: list(c.temperature_entity_ids) for c in self.consumers}
        data[THERMAL_STORE_KEY] = {
            subentry_id: {**learner.as_dict(), "sensors": sensors[subentry_id]}
            for subentry_id, learner in self.thermal_learners.items()
        }
        data[COOLING_STORE_KEY] = {
            subentry_id: {**learner.as_dict(), "sensors": sensors[subentry_id]}
            for subentry_id, learner in self.cooling_learners.items()
        }
        data[TARGETS_STORE_KEY] = {
            subentry_id: progress.as_dict() for subentry_id, progress in self.target_progress.items()
        }
        data[NO_POWER_STORE_KEY] = {
            subentry_id: watch.as_dict() for subentry_id, watch in self.no_power.items()
        }
        data[CONTROL_STORE_KEY] = {
            "gain": self.controller.gain_adapter.gain,
            "battery_response_s": self.controller.battery_response.response_s,
            "battery_responses": self.controller.battery_responses.as_dict(),
            # Reversals until the new direction shows.
            "battery_reversal_start_response_s": self.controller.battery_reversal_response.response_s,
            "battery_reversal_start_responses": self.controller.battery_responses.reversals_as_dict(),
            "battery_start_responses": self.controller.battery_responses.starts_as_dict(),
            # The measurements behind the learned times (their medians, stored above too).
            "battery_response_samples": {
                "all": self.controller.battery_response.samples,
                "reversal_all": self.controller.battery_reversal_response.samples,
                **self.controller.battery_responses.samples_as_dict(),
            },
            "battery_starts": self.controller.battery_starts.as_dict(),
            "grid_targets": self.grid_targets.as_dict(),
            "grid_source": self.grid_source_configured,
            "bad_weather": self.bad_weather.as_dict(),
        }
        data[PV_ACCURACY_STORE_KEY] = self.pv_accuracy.as_dict()
        data[MORNING_GAP_STORE_KEY] = self.morning_gap.as_dict()
        data[BATTERY_PRIORITY_STORE_KEY] = self.battery_priority_day.as_dict()
        data[PRICE_SAVINGS_STORE_KEY] = self.price_savings.as_dict()
        data[PEAK_HISTORY_STORE_KEY] = self.peak_history.as_dict()
        data[GRID_COSTS_STORE_KEY] = {side.value: counter.as_dict() for side, counter in self.grid_costs.items()}
        data[BATTERY_FLOWS_STORE_KEY] = {
            subentry_id: counter.as_dict() for subentry_id, counter in self.battery_flows.items()
        }
        data[PLAN_CHANGES_STORE_KEY] = self.plan_changes.as_dict()
        data[VACATION_DAYS_STORE_KEY] = self.vacation_days.as_list()
        data[OUTDOOR_POWER_STORE_KEY] = {
            subentry_id: learner.as_dict() for subentry_id, learner in self.outdoor_power.items()
        }
        data[PHASES_STORE_KEY] = self.phase_model.as_dict()
        data[NETTING_STORE_KEY] = self.netting.as_dict()
        return data

    @property
    def phases_measured(self) -> bool:
        """Whether the smart meter's power per phase is configured."""
        return all(self._config.get(key) for key in CONF_GRID_PHASE_ENTITIES)

    @property
    def phase_devices(self) -> dict[str, str]:
        """Subentry id -> name of the batteries and the consumers behind the meter (whose phase is learned)."""
        devices = {battery.subentry_id: battery.name for battery in self.batteries}
        devices.update({c.subentry_id: c.name for c in self.consumers if c.included_in_meter})
        return devices

    @property
    def phase_learners(self) -> dict[str, PhaseLearner]:
        return self.phase_model.learners

    def phase_learner(self, subentry_id: str) -> PhaseLearner:
        return self.phase_model.learner(subentry_id)

    def _observe_phases(self, snapshot: SystemSnapshot, now: float) -> None:
        """One reading of the phases for every battery and consumer behind the meter."""
        phases = self._grid_phases_w()
        if phases is None:
            return
        if self.phase_model.configure(self.phase_devices, (b.subentry_id for b in self.batteries)):
            self._load_phase_history()
        if self._phase_history_loading:
            return
        readings: dict[str, float | None] = {}
        for battery in self.batteries:
            telemetry = snapshot.batteries.get(battery.subentry_id)
            readings[battery.subentry_id] = telemetry.connection_power_w if telemetry is not None else None
        three_phase_w = 0.0
        for consumer in self.consumers:
            if not consumer.included_in_meter:
                continue
            state = snapshot.consumers.get(consumer.subentry_id)
            power = None
            if state is not None:
                power = state.total_power_w if state.total_power_w is not None else state.power_w
            active = state_as_float(self.hass.states.get(consumer.phases_entity_id)) if consumer.phases_entity_id else 1
            if active is not None and active != 1 and power is not None:
                # Switching between one and three phases is no change of the phase: only the one phase is
                # learned, on more the power counts as spread evenly.
                three_phase_w += power
                power = 0.0
            readings[consumer.subentry_id] = power
        # The own PV modules of a battery are part of its output.
        pv = None if snapshot.pv_power_w is None else snapshot.pv_power_w - snapshot.own_pv_power_w
        if self.phase_model.add(now, readings, phases, pv, three_phase_w):
            self.phase_model.evaluate()
            self._schedule_save(STORAGE_SAVE_DELAY_S)

    def _grid_phases_w(self) -> tuple[float | None, float | None, float | None] | None:
        """The smart meter's power per phase (+ import), None if not configured."""
        if not self.phases_measured:
            return None
        sign = -1.0 if self._config.get(CONF_GRID_POWER_INVERTED, False) else 1.0
        watts = [state_as_watts(self.hass.states.get(self._config[key])) for key in CONF_GRID_PHASE_ENTITIES]
        return tuple(None if w is None else sign * w for w in watts)  # type: ignore[return-value]

    def _load_phase_history(self) -> None:
        """Start the phase statistics anew from the recorder's history (in the background)."""
        self.phase_model.restart()
        self._phase_history_run += 1
        self._phase_history_loading = True
        self.config_entry.async_create_background_task(
            self.hass, self._async_load_phase_history(self._phase_history_run), "slems phase history"
        )

    def _phase_history_sources(self) -> dict[str, tuple[str, float]]:
        """Key -> entity and the factor to W with the sign of the live readings (+ import)."""
        sign = -1.0 if self._config.get(CONF_GRID_POWER_INVERTED, False) else 1.0
        sources = {f"phase_{i}": (self._config[key], sign) for i, key in enumerate(CONF_GRID_PHASE_ENTITIES)}
        registry = er.async_get(self.hass)
        for battery in self.batteries:
            # SLEMS' own sensors: the AC power (+ discharge), else the battery power (+ charge).
            for key, factor in (("ac_power", -1.0), ("battery_power", 1.0)):
                if entity_id := registry.async_get_entity_id("sensor", DOMAIN, f"{battery.subentry_id}_{key}"):
                    sources[battery.subentry_id] = (entity_id, factor)
                    break
        for consumer in self.consumers:
            if consumer.included_in_meter:
                sources[consumer.subentry_id] = (consumer.power_entity_id, 1.0)
                if consumer.phases_entity_id:
                    sources[f"active_{consumer.subentry_id}"] = (consumer.phases_entity_id, 1.0)
        for i, entity_id in enumerate(entity_ids(self._config.get(CONF_PV_POWER_ENTITY))):
            sources[f"pv_{i}"] = (entity_id, 1.0)
        return {
            key: (entity_id, factor if key.startswith("active_") else factor * watts_factor(self.hass.states.get(entity_id)))
            for key, (entity_id, factor) in sources.items()
        }

    async def _async_load_phase_history(self, run: int) -> None:
        """Replay the last ``HISTORY_S`` of the recorder into the phase statistics, an hour at a time."""
        sources = self._phase_history_sources()
        entity_list = sorted({entity_id for entity_id, _ in sources.values()})
        end = time.time() // REPLAY_STEP_S * REPLAY_STEP_S
        start = end - HISTORY_S
        status: dict[str, Any] = {"started": dt_util.utcnow().isoformat(), "hours": 0, "error": None}
        status["sources"] = {key: entity_id for key, (entity_id, _) in sources.items()}
        self.phase_history_status = status
        try:
            while start < end and run == self._phase_history_run:
                chunk_end = min(end, start + 3600)
                rows = await get_instance(self.hass).async_add_executor_job(
                    partial(
                        get_significant_states,
                        self.hass,
                        dt_util.utc_from_timestamp(start),
                        dt_util.utc_from_timestamp(chunk_end),
                        entity_list,
                        include_start_time_state=True,
                        significant_changes_only=False,
                        minimal_response=True,
                        no_attributes=True,
                        compressed_state_format=True,
                    )
                )
                if run != self._phase_history_run:
                    return
                series = {key: _history_series(rows.get(entity_id) or [], factor) for key, (entity_id, factor) in sources.items()}
                replay(
                    self.phase_model,
                    start,
                    chunk_end,
                    [series[f"phase_{i}"] for i in range(3)],
                    {device: series[device] for device in self.phase_devices if device in series},
                    [s for key, s in series.items() if key.startswith("pv_")],
                    {key.removeprefix("active_"): s for key, s in series.items() if key.startswith("active_")},
                )
                start = chunk_end
                status["hours"] += 1
                # Let the event loop run between the hours.
                await asyncio.sleep(0)
        except Exception as err:  # noqa: BLE001
            status["error"] = repr(err)
            _LOGGER.warning("Phase history not available: %s", err, exc_info=True)
        finally:
            if run == self._phase_history_run:
                self._phase_history_loading = False
        if run == self._phase_history_run:
            status["finished"] = dt_util.utcnow().isoformat()
            _LOGGER.info("Phase statistics from %s hours of history", status["hours"])
            self.phase_model.evaluate()
            self._phase_changed()

    def _observe_netting(self) -> None:
        imported = self._config.get(CONF_GRID_IMPORT_ENERGY_ENTITY)
        exported = self._config.get(CONF_GRID_EXPORT_ENERGY_ENTITY)
        if not imported or not exported:
            return
        found = len(self.netting.per_phase)
        self.netting.observe(
            time.time(),
            (imported, exported),
            state_as_kwh(self.hass.states.get(imported)),
            state_as_kwh(self.hass.states.get(exported)),
            self.grid_quarters,
        )
        if len(self.netting.per_phase) != found:
            self._schedule_save(STORAGE_SAVE_DELAY_S)

    def _contract(self) -> Tariff | None:
        """The current contract (several current tariffs together), None without one."""
        if self._contract_cache is None:
            tariffs = configured_tariffs(self.config_entry)
            self._contract_cache = (next((tariff for tariff in tariffs.values() if tariff.role is Role.CURRENT), None),)
        return self._contract_cache[0]

    def _slot_price(self, tariff: Tariff, side: Side, slot: int) -> float | None:
        """Price of a kWh (export: its credit; ct incl. VAT) in the quarter hour
        starting at ``slot`` (unix time); None without its market price."""
        stamp, cache = self._slot_prices
        if stamp != self.market_prices.last_update or len(cache) > SLOT_PRICES_KEPT:
            cache = {}
            self._slot_prices = (self.market_prices.last_update, cache)
        key = (side, slot)
        if key not in cache:
            cache[key] = slot_price(tariff, self.market_prices, dt_util.utc_from_timestamp(slot), side)
        return cache[key]

    def kwh_price_now(self, side: Side) -> float | None:
        """What a kWh costs now with the current contract (export: what it
        earns; ct incl. VAT, without yearly items and the power price); None
        without per kWh items of that side or without the market price."""
        tariff = self._contract()
        if tariff is None or not any(item.side is side and item.unit.per_kwh for item in tariff.items):
            return None
        now = int(time.time())
        return self._slot_price(tariff, side, now - now % 900)

    def grid_cost_ready(self, side: Side) -> bool:
        """Whether the costs of ``side`` can be counted: a current contract and its energy counter."""
        return self._contract() is not None and bool(self._config.get(GRID_COST_SENSORS[side][1]))

    def _own_sensor_enabled(self, key: str) -> bool:
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{self.config_entry.entry_id}_{key}")
        entry = registry.async_get(entity_id) if entity_id else None
        return entry is not None and not entry.disabled

    def _update_grid_costs(self) -> None:
        """Add to the costs of each side whose sensor is enabled (see grid_costs)."""
        tariff = self._contract()
        now = time.time()
        missing: set[Side] = set()
        changed = False
        for side, (key, setting) in GRID_COST_SENSORS.items():
            counter = self.grid_costs[side]
            entity_id = self._config.get(setting)
            enabled = self._own_sensor_enabled(key)
            if enabled and not entity_id:
                missing.add(side)
            if not enabled or not entity_id or tariff is None:
                counter.pause()
                continue
            before = counter.total
            state = self.hass.states.get(entity_id)
            kwh = state_as_kwh(state)
            if state is not None and kwh is not None:
                counter.add_energy(
                    entity_id, kwh, state.last_reported.timestamp(), lambda slot: self._slot_price(tariff, side, slot)
                )
            counter.add_fixed(now, lambda day: fixed_per_day(tariff, side, day))
            if side is Side.IMPORT:
                peak = self.peak_state(now)
                month = dt_util.as_local(dt_util.utc_from_timestamp(now)).strftime("%Y-%m")
                counter.add_peak(
                    month,
                    peak.extra_cost if peak else 0.0,
                    lambda ended: ended_month_extra(tariff, self.grid_quarters, ended),
                )
            changed |= counter.total != before
        self.grid_cost_missing = frozenset(missing)
        if changed:
            self._schedule_save(STORAGE_SAVE_DELAY_S)

    def _update_battery_flows(self, snapshot: SystemSnapshot) -> None:
        """Add to the energy of each battery per direction (see battery_flows)."""
        now = time.time()
        powers = {
            subentry_id: power
            for subentry_id, telemetry in snapshot.batteries.items()
            if (power := telemetry.grid_side_power_w) is not None
        }
        # Without the grid power or with a battery whose power is unknown the split would be a guess.
        known = snapshot.grid_power_w is not None and snapshot.unread_battery_power_w == 0
        flows = split(snapshot.grid_power_w, snapshot.pv_power_w, powers) if known else {}
        before = [counter.as_dict() for counter in self.battery_flows.values()]
        for subentry_id, counter in self.battery_flows.items():
            counter.add(flows.get(subentry_id), now)
        if before != [counter.as_dict() for counter in self.battery_flows.values()]:
            self._schedule_save(STORAGE_SAVE_DELAY_S)

    @callback
    def relearn_phase(self, subentry_id: str) -> None:
        """Learn the phase of a battery or consumer anew (its button): forgets it and starts the
        statistics anew from the recorder's history."""
        self.phase_learner(subentry_id).relearn()
        if self.phases_measured:
            self._load_phase_history()
        self._phase_changed()

    @callback
    def choose_phase(self, subentry_id: str, phase: Phase) -> None:
        """The user's answer to a changed or confirmed phase; another than measured counts as chosen by hand."""
        learner = self.phase_learner(subentry_id)
        learner.choose(phase, manual=phase not in (learner.changed_to, learner.confirm))
        self._phase_changed()

    def _phase_changed(self) -> None:
        self._schedule_save(STORAGE_SAVE_DELAY_S)
        if self.data is not None:
            self.problems.update(time.monotonic(), self.data)
            self.async_update_listeners()

    async def _async_update_data(self) -> SystemSnapshot:
        config = self._config
        now = time.monotonic()
        snapshot = SystemSnapshot(
            consumer_configs={c.subentry_id: c for c in self.consumers},
            control_disabled=frozenset(self.consumer_control_disabled),
        )

        grid = self.grid_power_w()
        snapshot.grid_power_w = grid
        self._filter_grid(snapshot, now)

        for consumer in self.consumers:
            snapshot.consumers[consumer.subentry_id] = read_consumer_state(
                self.hass, consumer
            )
            # Learned all the time, used when switched on (effective_consumer).
            command = (
                self.controller.consumer_command(consumer.subentry_id)
                if self.settings.operating_mode is OperatingMode.ACTIVE
                else None
            )
            state = snapshot.consumers[consumer.subentry_id]
            learner = self.consumer_learners[consumer.subentry_id]
            full_power = self._full_power_w(consumer)
            since = self.controller.consumer_command_since(consumer.subentry_id)
            response = self.controller.consumer_response_s(consumer.subentry_id, on=True) or 0.0
            settled = since is None or now - since >= max(CONSUMER_SETTLE_S, 2 * response)
            full_command = settled and is_full_command(consumer, command, full_power)
            learner.update(now, command is not None and command > 0, state.power_w, full_command)
            self._runtime.note_running(
                consumer.subentry_id, state.power_w is not None and state.power_w >= RUNNING_W, now
            )
            if thermal := self.thermal_learners.get(consumer.subentry_id):
                thermal.update(
                    now,
                    command is not None and command > 0,
                    state.power_w,
                    state.temperature_c,
                    learner.nominal_w or full_power,
                    full_command,
                    state.temperatures_c,
                )
            if cooling := self.cooling_learners.get(consumer.subentry_id):
                settings = self.consumer_targets[consumer.subentry_id]
                cooling.use_sensor(settings.sensor.value)
                cooling.update(
                    now,
                    dt_util.now(),
                    target_temperature(settings, state.temperature_c, state.temperatures_c),
                    heating=state.power_w is not None and state.power_w >= RUNNING_W,
                )
            self._count_target(consumer, state, now, command is not None and command > 0)
            self._update_charge_now(consumer, state)

        forecast_entries = list(config.get(CONF_PV_FORECAST_ENTRIES) or [])
        # The forecasts of own PV modules are part of the installation's PV.
        own_entries = {
            battery.subentry_id: entry_id
            for battery in self.batteries
            if (entry_id := battery.own_pv_forecast_entry) and battery.driver.capabilities.own_pv
        }
        forecast_entries += [e for e in dict.fromkeys(own_entries.values()) if e not in forecast_entries]
        snapshot.own_pv_forecasts = {}
        if forecast_entries:
            snapshot.pv_forecast = await async_get_pv_forecast(self.hass, forecast_entries)
            for subentry_id, entry_id in own_entries.items():
                if (own := await async_get_pv_forecast(self.hass, [entry_id])) is not None:
                    snapshot.own_pv_forecasts[subentry_id] = own
            if snapshot.pv_forecast is not None:
                wall_now = dt_util.now()
                self.pv_accuracy.record_forecast(
                    wall_now.date(), energy_on_day(snapshot.pv_forecast, wall_now.date()), wall_now
                )
                if self.pv_forecast_log.record(snapshot.pv_forecast, wall_now, self._pv_today_wh):
                    self._pv_forecast_log_store.async_delay_save(
                        self.pv_forecast_log.as_dict, STORAGE_SAVE_DELAY_S
                    )
        snapshot.consumption_forecast = self.forecaster.forecast
        if weather := config.get(CONF_WEATHER_ENTITY):
            snapshot.outdoor_temperature_c = _weather_temperature(self.hass.states.get(weather))
        outdoor = self._live_outdoor_c(snapshot)
        for subentry_id, outdoor_learner in self.outdoor_power.items():
            if outdoor_learner.update(now, snapshot.consumers[subentry_id].power_w, outdoor):
                self._schedule_save(STORAGE_SAVE_DELAY_S)

        # The batteries are read in parallel (each has its own connection), so
        # a slow one does not delay the others. A failing battery must not take
        # the whole system down: it is simply missing from the snapshot and its
        # entities become unavailable.
        readings = await asyncio.gather(
            *(self._async_read_battery(battery, now) for battery in self.batteries)
        )
        for battery, telemetry in zip(self.batteries, readings, strict=True):
            if telemetry is None:
                continue
            if telemetry.extra.get("inverter_state") == "ota_upgrade":
                # A firmware update is running: no further Modbus traffic.
                await self.async_pause_communication(battery, "firmware_update")
                continue
            snapshot.batteries[battery.subentry_id] = telemetry
            self._update_efficiency(battery, telemetry, now)
            if telemetry.ac_power_w is not None:
                battery.loss_curve.add(telemetry.ac_power_w, telemetry.power_w)
                battery.low_loss.add(telemetry.ac_power_w, telemetry.power_w)
            battery.soc_window.update(telemetry.soc_pct, battery.limits)
            battery.delivery.update_stop(telemetry.soc_pct, telemetry.grid_side_power_w)
            battery.delivery.update_full(
                telemetry.soc_pct, telemetry.grid_side_power_w, telemetry.extra.get("max_cell_voltage")
            )
            battery.measured_power_w = telemetry.grid_side_power_w
            battery.measured_pv_w = telemetry.pv_w
            battery.measured_at = now
            battery.top_taper.update(
                telemetry.extra.get("max_cell_voltage"), telemetry.soc_pct, telemetry.grid_side_power_w
            )
            battery.capacity_learner.update(
                now, telemetry.soc_pct, telemetry.power_w, battery.driver.capabilities.capacity_wh
            )
            battery.power_limits = self._power_limits(battery, telemetry)
            if (
                battery.trial is not None
                and (observation := battery.trial.observation) is not None
                and observation.quiet_ok
                and (spec := battery.driver.trial_spec) is not None
            ):
                battery.power_limits = observation.cap(battery.power_limits, spec.small_w)
            self._check_delivery(battery, telemetry, now)
            self._update_observation(battery, telemetry, now)
        self._set_pv_power(snapshot)
        self._integrate_pv(self._forecast_pv_power_w(snapshot), now)
        # After all batteries were read: the balancing share of the surplus
        # depends on the other batteries.
        for battery in self.batteries:
            self._update_cells(battery, snapshot, now)
            self._update_self_test(battery, snapshot, now)
        self._update_probes(now)
        self._update_full_charge(snapshot, now)
        self._schedule_save(STORAGE_SAVE_DELAY_S)

        snapshot.unread_battery_power_w = self._unread_battery_power_w(snapshot, now)
        self._house_hold.check(snapshot, now)
        self._learn_morning_gap(snapshot, now)
        self._update_battery_priority(snapshot, now)
        snapshot.saturated = self.controller.saturated
        snapshot.resting = self.controller.resting
        snapshot.running_on_its_own = self.controller.running_on_its_own
        self.controller.observe_consumers(snapshot)
        mode = self.settings.operating_mode
        if mode is OperatingMode.ACTIVE and self.data is not None:
            # In active mode only the controller plans (it owns the state of
            # distribution and runtimes); keep showing its latest result.
            for name in (
                "available_power_w",
                "expected_surplus_wh",
                "feed_in_limit_w",
                "feed_in_limit_reason",
                "peak_shaving_limit_w",
                "peak_shaving_allowed_w",
                "peak_threshold_full",
                "peak_threshold_pct",
                "peak_economic_fallback",
                "peak_charge",
                "peak_charge_limit_w",
                "price_hold",
                "grid_charge",
                "grid_charge_running",
                "own_pv_curtail_w",
                "pv_correction",
                "pv_elapsed_share",
                "day_plan",
                "day_plan_tomorrow",
                "allocation",
                "distribution",
                "night_discharge",
                "feed_in_cap",
                "feed_in_cap_buffer_pct",
                "feed_in_cap_buffer_source",
                "feed_in_cap_buffer_days",
            ):
                setattr(snapshot, name, getattr(self.data, name))
        elif mode is not OperatingMode.OFF:
            self.plan(snapshot, dt_util.now(), now)
        self._check_cap_exceeded(snapshot, now)
        self._observe_phases(snapshot, now)
        self._observe_netting()
        self._update_grid_costs()
        self._update_battery_flows(snapshot)
        # Runs after the new data has been stored.
        self.hass.loop.call_soon(self.controller.request)
        self.problems.update(now, snapshot)
        return snapshot

    def _check_cap_exceeded(self, snapshot: SystemSnapshot, now: float) -> None:
        settings = self.settings
        grid = snapshot.grid_power_w
        if (
            settings.feed_in_cap
            and settings.operating_mode is not OperatingMode.OFF
            and grid is not None
            and -grid > settings.feed_in_cap_limit_w
        ):
            if self.cap_exceeded_since is None:
                self.cap_exceeded_since = now
        else:
            self.cap_exceeded_since = None

    def _pv_power_w(self) -> float | None:
        """Power of all PV systems; one that reports nothing (e.g. a micro inverter at night) counts as 0,
        None only if none reports."""
        values = [
            watts
            for entity_id in entity_ids(self._config.get(CONF_PV_POWER_ENTITY))
            if (watts := state_as_watts(self.hass.states.get(entity_id))) is not None
        ]
        return sum(values) if values else None

    def _set_pv_power(self, snapshot: SystemSnapshot) -> None:
        """PV of the PV systems plus the own PV modules of the batteries read."""
        own = [pv for telemetry in snapshot.batteries.values() if (pv := telemetry.pv_w) is not None]
        pv = self._pv_power_w()
        snapshot.own_pv_power_w = sum(own)
        snapshot.pv_power_w = pv if not own else (pv or 0.0) + sum(own)

    def _forecast_pv_power_w(self, snapshot: SystemSnapshot) -> float | None:
        """PV the PV forecast covers: without own PV modules that have no forecast entry."""
        if snapshot.pv_power_w is None:
            return None
        uncovered = sum(
            telemetry.pv_w
            for battery in self.batteries
            if not battery.own_pv_forecast_entry
            and (telemetry := snapshot.batteries.get(battery.subentry_id)) is not None
            and telemetry.pv_w is not None
        )
        return snapshot.pv_power_w - uncovered

    def _integrate_pv(self, pv_power_w: float | None, now: float) -> None:
        """Add up today's PV energy the forecast covers from the live values
        (restarts at midnight); the actual value of the PV correction and accuracy."""
        today = dt_util.now().date()
        day, energy, last_time, last_power = self._pv_day or (today, 0.0, None, None)
        if day != today:
            if self._pv_complete:
                self.pv_accuracy.record_actual(day, energy)
            day, energy, last_time, last_power = today, 0.0, None, None
            self._pv_complete = True
        if last_time is not None and last_power is not None and now - last_time < 300:
            energy += last_power * (now - last_time) / 3600
        self._pv_day = (day, energy, now, pv_power_w)

    async def _async_restore_pv_today(self) -> None:
        """Take today's PV energy from the recorder so a restart loses nothing.

        Without statistics for the PV sensor the integration only becomes
        complete at the next midnight.
        """
        pv_entities = [
            *entity_ids(self._config.get(CONF_PV_POWER_ENTITY)),
            *(b.own_pv_entity for b in self.batteries if b.own_pv_entity and b.own_pv_forecast_entry),
        ]
        if not pv_entities:
            return
        wall_now = dt_util.now()
        try:
            means = await async_statistic_means(
                self.hass,
                list(pv_entities),
                dt_util.start_of_local_day(dt_util.as_local(wall_now)),
                wall_now,
                "5minute",
            )
        except Exception:  # noqa: BLE001
            _LOGGER.debug("PV statistics of today not available", exc_info=True)
            return
        energy = 0.0
        covered_until = None
        for pv_entity in pv_entities:
            part, until = energy_from_means(means.get(pv_entity, {}), timedelta(minutes=5))
            if until is None:
                # One PV system without statistics: today is only known from the next midnight.
                return
            energy += part
            covered_until = until if covered_until is None else min(covered_until, until)
        assert covered_until is not None
        # Bridge the minutes since the last statistics period with the current value.
        pv_now = self._forecast_pv_power_w(self.data) if self.data is not None else None
        gap_h = max(0.0, (dt_util.now() - covered_until).total_seconds() / 3600)
        energy += (pv_now or 0.0) * gap_h
        self._pv_day = (wall_now.date(), energy, time.monotonic(), pv_now)
        self._pv_complete = True
        _LOGGER.debug("PV energy today restored from statistics: %.0f Wh", energy)

    @property
    def _pv_today_wh(self) -> float | None:
        """PV energy today, None if it is not known since midnight."""
        if self._pv_day is None or not self._pv_complete:
            return None
        return self._pv_day[1]

    def _update_cells(self, battery: BatteryRuntime, snapshot: SystemSnapshot, now: float) -> None:
        """Cell monitor and one step of an active balancing run."""
        telemetry = snapshot.batteries.get(battery.subentry_id)
        extra = telemetry.extra if telemetry else {}
        max_cell = extra.get("max_cell_voltage")
        min_cell = extra.get("min_cell_voltage")
        power = telemetry.power_w if telemetry else None
        wall = dt_util.utcnow().timestamp()
        if telemetry is not None:
            battery.cell_monitor.observe_full(
                max_cell, telemetry.soc_pct, wall, bms_full=battery.delivery.bms_full
            )
        balancer = battery.balancer
        if balancer is None:
            if telemetry is not None:
                battery.cell_monitor.update(
                    now, max_cell, min_cell, power, wall, telemetry.soc_pct
                )
            return
        # The run measures itself.
        battery.cell_monitor.pause()
        if not battery.enabled:
            self.end_balancing(battery, "cancelled")
            return
        if (
            self.settings.operating_mode is not OperatingMode.ACTIVE
            or battery.leaving_until is not None
            or battery.communication_paused
        ):
            # Commands are only sent in active mode, after the ramp-out and
            # while the communication is not paused.
            balancer.pause()
            battery.balancing_power_w = None
            return
        if telemetry is None:
            # As in Omnibattery: invalid telemetry ends the run at once.
            self.end_balancing(battery, "telemetry")
            return
        previous_phase = balancer.phase
        previous_delta = balancer.last_delta_mv
        step = balancer.step(
            now, wall, max_cell, min_cell, power, self._balancing_surplus_w(battery, snapshot)
        )
        if balancer.last_delta_mv is not None and balancer.last_delta_mv != previous_delta:
            battery.cell_monitor.record(balancer.last_delta_mv, wall, "balancing")
        # Power and temperature limits apply, the SoC window does not (the run
        # needs the top of the charge).
        limits = self._power_limits(battery, telemetry, use_soc_window=False)
        battery.balancing_power_w = max(-limits.discharge_w, min(limits.charge_w, step.power_w))
        if step.phase is BalancingPhase.DONE:
            self.end_balancing(battery, "done")
        elif step.phase is BalancingPhase.ERROR:
            self.end_balancing(battery, balancer.error or "error")
        elif step.phase is not previous_phase:
            self._schedule_save(BALANCING_SAVE_DELAY_S)

    def _update_full_charge(self, snapshot: SystemSnapshot, now: float) -> None:
        """Battery due for its regular full charge, and the rest once it got full."""
        for battery in self.batteries:
            last_full = battery.cell_monitor.last_full
            previous = self._last_full_seen.get(battery.subentry_id, last_full)
            if last_full != previous and battery.subentry_id == self.full_charge_battery:
                # Full now: no power for a moment, so the top cell delta is measured.
                self._full_charge_rest[battery.subentry_id] = now + FULL_CHARGE_REST_S
            self._last_full_seen[battery.subentry_id] = last_full
        self._full_charge_rest = {k: v for k, v in self._full_charge_rest.items() if v > now}
        if not self.settings.regular_full_charge:
            self.full_charge_battery = None
            return
        candidates = [
            FullChargeCandidate(battery.subentry_id, battery.name, battery.cell_monitor.last_full)
            for battery in self.batteries
            if battery.plannable
            and battery.driver.capabilities.controllable
            and battery.subentry_id in snapshot.batteries
        ]
        self.full_charge_battery = due_battery(
            candidates, dt_util.utcnow().timestamp(), self.settings.full_charge_interval_days
        )

    def _power_limits(
        self,
        battery: BatteryRuntime,
        telemetry: BatteryTelemetry,
        *,
        use_soc_window: bool = True,
        plan: bool = False,
    ) -> PowerLimits:
        """Limits right now; ``plan``: for the plans ahead, where the own PV of
        the hour decides (charging not limited by the PV now, discharging by
        the whole output)."""
        caps = battery.driver.capabilities
        own_pv_w = (0.0 if plan else telemetry.pv_w) if caps.own_pv else None
        return power_limits(
            caps.max_charge_power_w,
            caps.max_discharge_power_w,
            battery.limits,
            battery.soc_window,
            telemetry.extra.get("internal_temperature"),
            self.settings.temperature(),
            # Read-only batteries follow their own logic.
            use_soc_window=use_soc_window and caps.controllable,
            full_charge=battery.subentry_id == self.full_charge_battery,
            # Read-only batteries charge by their own logic.
            top_taper_w=battery.top_taper.limit_w if caps.controllable else None,
            bms_limit_w=battery.delivery.bms_limit_w,
            bms_full=battery.delivery.bms_full,
            own_pv_w=own_pv_w,
            ac_charge=caps.ac_charge or plan,
            max_output_w=caps.max_output_w,
            full=telemetry.soc_pct is not None and battery_full(telemetry.soc_pct, 100.0),
        )

    def _check_delivery(
        self, battery: BatteryRuntime, telemetry: BatteryTelemetry, now: float
    ) -> None:
        """Judge whether the battery delivers the commanded power (see delivery_monitor)."""
        battery.delivery.tick(now)
        if (
            self.settings.operating_mode is not OperatingMode.ACTIVE
            or not battery.driver.capabilities.controllable
            or not battery.participating
            or battery.leaving_until is not None
        ):
            return
        command = self.controller.command_state(battery.subentry_id)
        if command is None:
            return
        commanded, since = command
        caps = battery.driver.capabilities
        if caps.own_pv:
            commanded = feasible_command_w(
                commanded, telemetry.pv_w, ac_charge=caps.ac_charge, max_output_w=caps.max_output_w
            )
        action = battery.delivery.observe(
            now,
            commanded,
            since,
            telemetry.grid_side_power_w,
            telemetry.soc_pct,
            telemetry.extra.get("max_cell_voltage"),
        )
        if action in (Action.WAKE, Action.EXCLUDE) and battery.probe_hints.not_delivered(now):
            _LOGGER.info(
                "Battery %s did not deliver its command repeatedly within a day; "
                "a probe step (Measure response time and phase) may help",
                battery.name,
            )
        if action is Action.WAKE:
            self.controller.force_refresh(battery.subentry_id)
        elif action is Action.EXCLUDE:
            self.controller.request()
        elif action in (Action.BMS_STOP, Action.BMS_FULL):
            battery.power_limits = self._power_limits(battery, telemetry)
            self.controller.request()

    def _balancing_surplus_w(self, battery: BatteryRuntime, snapshot: SystemSnapshot) -> float:
        """PV surplus a balancing battery may take (before the other batteries).

        What would be fed in if neither the batteries in normal operation nor
        the controlled consumers nor this battery took power.
        """
        if snapshot.grid_without_batteries_filtered_w is None:
            return 0.0
        # The batteries in normal operation are not part of the filtered power.
        own_w = (
            0.0
            if battery.participating
            or (telemetry := snapshot.batteries.get(battery.subentry_id)) is None
            else telemetry.grid_side_power_w or 0.0
        )
        return (
            -snapshot.grid_without_batteries_filtered_w
            + own_w
            + snapshot.controlled_consumer_power_w()
        )

    async def async_pause_communication(self, battery: BatteryRuntime, reason: str) -> None:
        """Stop all communication with a battery for the configured time.

        A manual pause first hands the battery back to its own logic; during a
        detected firmware update nothing is sent any more. A running pause is
        extended by the configured time (counted from its end).
        """
        now = dt_util.utcnow().timestamp()
        if battery.paused_until is not None and battery.paused_until > now:
            battery.paused_until += self.settings.communication_pause_min * 60
            if reason == "firmware_update":
                battery.pause_reason = reason
            _LOGGER.info("Battery %s: communication pause extended", battery.name)
            self._schedule_save(BALANCING_SAVE_DELAY_S)
            self.async_update_listeners()
            return
        if reason == "manual" and battery.driver.capabilities.controllable:
            await self.controller.async_release([battery])
        await battery.driver.close()
        battery.paused_until = (
            dt_util.utcnow().timestamp() + self.settings.communication_pause_min * 60
        )
        battery.pause_reason = reason
        battery.unreadable_since = None
        if battery.trial is not None:
            # A firmware update shows in the device information: compared
            # before it is controlled again (the pause ends by the clock,
            # before the next poll resumes it).
            battery.device_info_checked = False
        # Nothing is sent while paused: an outstanding release is given up (the
        # user paused on purpose, e.g. another integration holds the connection).
        battery.release_pending_since = None
        if reason == "firmware_update":
            _LOGGER.warning(
                "Battery %s reports a firmware update, communication paused for %d minutes",
                battery.name,
                self.settings.communication_pause_min,
            )
        else:
            _LOGGER.info(
                "Battery %s: communication paused for %d minutes (%s)",
                battery.name,
                self.settings.communication_pause_min,
                reason,
            )
        self.controller.request()
        self._schedule_save(BALANCING_SAVE_DELAY_S)
        self.async_update_listeners()

    def communicating_twin(self, battery: BatteryRuntime) -> BatteryRuntime | None:
        """Another battery at the same address (host, port and unit) that is not
        paused: the same device under another driver, added for a comparison
        while this one is paused (see the battery flow)."""
        address = self._address(battery)
        if address is None:
            return None
        return next(
            (
                other
                for other in self.batteries
                if other is not battery and not other.communication_paused and self._address(other) == address
            ),
            None,
        )

    def _address(self, battery: BatteryRuntime) -> tuple[Any, ...] | None:
        subentry = self.config_entry.subentries.get(battery.subentry_id)
        if subentry is None or not subentry.data.get(CONF_HOST):
            return None
        return tuple(subentry.data.get(key) for key in (CONF_HOST, CONF_PORT, CONF_UNIT_ID))

    def _keep_paused(self, battery: BatteryRuntime, twin: BatteryRuntime) -> None:
        """A device takes only one connection: the pause goes on while the twin communicates."""
        battery.paused_until = dt_util.utcnow().timestamp() + self.settings.communication_pause_min * 60
        _LOGGER.info("Battery %s stays paused: %s at the same address communicates", battery.name, twin.name)
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    @callback
    def resume_communication(self, battery: BatteryRuntime) -> None:
        """Communicate again (reconnects with the next poll)."""
        if battery.paused_until is not None:
            _LOGGER.info("Battery %s: communication resumed", battery.name)
        battery.paused_until = None
        battery.pause_reason = None
        if battery.trial is not None:
            battery.device_info_checked = False
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    def _unread_battery_power_w(self, snapshot: SystemSnapshot, now: float) -> float | None:
        """Last measured power of the controllable batteries missing from
        ``snapshot``; None if an enabled one was not read for UNREAD_BATTERY_HOLD_S.

        A disabled battery never makes it unknown: until it is handed back to
        its own logic it may hold its last set point and keeps its last power;
        once released it counts 0 W, in release state AUTO only after
        UNREAD_BATTERY_HOLD_S (it regulates on its own and likely goes on
        like before a short gap, see ``unread_power_unknown``).
        """
        total = 0.0
        for battery in self.batteries:
            if battery.subentry_id in snapshot.batteries or not battery.driver.capabilities.controllable:
                continue
            if battery.communication_paused and self.communicating_twin(battery) is not None:
                # Its power is read by the twin at the same address.
                continue
            held = battery.measured_at is not None and now - battery.measured_at <= UNREAD_BATTERY_HOLD_S
            if battery.enabled:
                if not held:
                    return None
            elif self.disabled_and_released(battery) and not (
                held and battery.driver.release_state is ReleaseState.AUTO
            ):
                continue
            # Without its own PV (unknown now) only its output counts.
            total += (battery.measured_power_w or 0.0) - (battery.measured_pv_w or 0.0)
        return total

    def disabled_and_released(self, battery: BatteryRuntime) -> bool:
        """Disabled and handed back to its own logic (the release confirmed)."""
        return (
            not battery.enabled
            and battery.leaving_until is None
            and battery.release_pending_since is None
            and not self.controls(battery)
        )

    def unread_power_unknown(self, battery: BatteryRuntime) -> bool:
        """Counts 0 W in the balance while unread although it may charge or
        discharge: disabled and released to its own logic (release state AUTO)."""
        return (
            battery.driver.capabilities.controllable
            and battery.driver.release_state is ReleaseState.AUTO
            and self.disabled_and_released(battery)
        )

    async def _async_read_battery(self, battery: BatteryRuntime, now: float) -> BatteryTelemetry | None:
        """Read one battery (an outstanding release first); None if not read."""
        if battery.paused_until is not None:
            if battery.communication_paused:
                return None
            if (twin := self.communicating_twin(battery)) is not None:
                self._keep_paused(battery, twin)
                return None
            self.resume_communication(battery)
        if battery.release_pending_since is not None and not self.controls(battery):
            await self.async_release_battery(battery)
        read_start = time.monotonic()
        try:
            telemetry = await battery.driver.read_telemetry(complete=battery.self_test is not None)
        except BatteryDriverError as err:
            _LOGGER.debug("Battery %s unavailable: %s", battery.name, err)
            if battery.unreadable_since is None:
                battery.unreadable_since = now
            return None
        finally:
            battery.telemetry_read_s = round(time.monotonic() - read_start, 3)
        if implausible_battery_power(telemetry, battery.driver.capabilities):
            _LOGGER.debug(
                "Battery %s: implausible power in %s, read as unavailable", battery.name, telemetry
            )
            if battery.unreadable_since is None:
                battery.unreadable_since = now
            return None
        battery.unreadable_since = None
        self._log_battery_state(battery, telemetry)
        if telemetry.extra.get("inverter_state") != "ota_upgrade":
            await self._async_read_device_info(battery, now)
        battery.trial_registers = None
        if battery.self_test is not None and battery.self_test.registers_due(now):
            try:
                battery.trial_registers = await battery.driver.read_control_registers()
                if battery.self_test.reads_probe:
                    battery.trial_probe = await battery.driver.read_probe()
            except BatteryDriverError as err:
                _LOGGER.debug("Battery %s: registers of the trial not read: %s", battery.name, err)
                battery.trial_registers = {r.address: None for r in battery.self_test.trial.registers}  # type: ignore[union-attr]
        battery.observed_registers = None
        observation = battery.trial.observation if battery.trial is not None else None
        if (
            observation is not None
            and battery.self_test is None
            and battery.device_info_checked
            and observation.registers_due(now, self._command_direction(battery), not self.controls(battery))
        ):
            count = battery.driver.write_count
            try:
                registers = await battery.driver.read_control_registers()
            except BatteryDriverError as err:
                _LOGGER.debug("Battery %s: registers not read for its observation: %s", battery.name, err)
            else:
                battery.observed_registers = (registers, battery.driver.write_count == count)
        return telemetry

    @staticmethod
    def _log_battery_state(battery: BatteryRuntime, telemetry: BatteryTelemetry) -> None:
        """Debug log of the SoC and the device states whenever one of them changes.

        Power and cell voltages change with almost every poll and are left out
        (the power is in the controller's cycle lines).
        """
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            return
        extra = telemetry.extra
        state = (
            telemetry.soc_pct,
            extra.get("bms_soc"),
            extra.get("inverter_state"),
            extra.get("rs485_control"),
        )
        if state == battery.logged_state:
            return
        battery.logged_state = state
        _LOGGER.debug(
            "Battery %s: SoC %s %% (BMS register %s %%), inverter state %s, RS485 control %s",
            battery.name,
            *state,
        )

    def _command_direction(self, battery: BatteryRuntime) -> str | None:
        """Direction of the latest command while SLEMS controls the battery."""
        state = self.controller.command_state(battery.subentry_id) if self.controls(battery) else None
        if state is None or abs(state[0]) < 1:
            return None
        return "charge" if state[0] > 0 else "discharge"

    def _update_observation(self, battery: BatteryRuntime, telemetry: BatteryTelemetry, now: float) -> None:
        """One step of the observation after a firmware update (see trial.py)."""
        trial = battery.trial
        observation = trial.observation if trial is not None else None
        read, battery.observed_registers = battery.observed_registers, None
        if trial is None or observation is None or battery.self_test is not None:
            return
        spec = battery.driver.trial_spec
        assert spec is not None
        wall = dt_util.utcnow().timestamp()
        registers, quiet_write = read if read is not None else (None, False)
        if not observation.quiet_ok:
            if registers is None or (check := observation.quiet(spec, now, registers)) is None:
                return
            if check.outcome is Outcome.OK:
                _LOGGER.info("Battery %s: registers unchanged at rest after the firmware update, controlled under observation", battery.name)
                self.controller.request()
            elif check.outcome is Outcome.FAILED:
                trial.observation_failed(wall, quiet=True)
                self._observation_found(battery, {"reason": "quiet", "check": check.as_dict()})
            self._schedule_save(BALANCING_SAVE_DELAY_S)
            return
        problem = None
        if self.controls(battery):
            state = self.controller.command_state(battery.subentry_id)
            problem = observation.observe_power(
                now, state[0] if state else None, telemetry.grid_side_power_w, spec.small_w
            )
            if problem is None and registers is not None and quiet_write:
                problem = observation.observe_registers(spec, now, registers, battery.driver.written_values())
            if observation.release_pending:
                observation.taken_over()
        elif registers is not None and observation.release_pending:
            problem = observation.observe_release(spec, now, registers)
        if problem is None and battery.not_responding:
            problem = {"reason": "not_delivering"}
        if problem is not None:
            trial.observation_failed(wall)
            if self.controls(battery) or battery.leaving_until is not None:
                # Handed back to its own logic until its trial.
                trial.wrote = True
                battery.release_pending_since = time.monotonic()
            self._observation_found(battery, problem)
            self.controller.request()
        elif observation.complete(wall):
            trial.observation_passed()
            _LOGGER.info("Battery %s: observation after the firmware update passed", battery.name)
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    def _observation_found(self, battery: BatteryRuntime, problem: dict) -> None:
        _LOGGER.warning("Battery %s behaves differently after the firmware update: %s", battery.name, problem)
        self.config_entry.async_create_background_task(
            self.hass,
            self.problems.async_notify_observation(battery, problem),
            "slems observation notification",
        )

    async def _async_read_device_info(self, battery: BatteryRuntime, now: float) -> None:
        """Read the device information once after connecting and then every few hours;
        for a battery with a trial compared with the one before (a firmware update)."""
        if (
            battery.device_info_checked
            and battery.device_info_read is not None
            and now - battery.device_info_read < DEVICE_INFO_INTERVAL_S
        ):
            return
        battery.device_info_read = now
        try:
            info = await battery.driver.read_device_info()
        except BatteryDriverError as err:
            _LOGGER.debug("Battery %s: device information not read: %s", battery.name, err)
            return
        battery.device_info = info or battery.device_info
        self._check_probe_fingerprint(battery)
        if battery.trial is None:
            return
        controlled = self.controls(battery)
        if battery.trial.device_info_read(info, dt_util.utcnow().timestamp()):
            _LOGGER.warning(
                "Battery %s: device information changed (%s), observed",
                battery.name,
                ", ".join(f"{key} {old} -> {new}" for key, (old, new) in battery.trial.firmware_change.items()),
            )
            if controlled:
                # It still holds a set point of SLEMS: handed back to its own logic.
                battery.trial.wrote = True
                battery.release_pending_since = time.monotonic()
            self.controller.request()
        battery.device_info_checked = True
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    @property
    def measurement_holds(self) -> bool:
        """A self-test or probe step measures: the other batteries and the consumers keep their set points."""
        return any(
            (b.self_test is not None and b.self_test.holds_others) or (b.probe is not None and b.probe.holds_others)
            for b in self.batteries
        )

    # --- probe step (see response_probe) -----------------------------------------

    def probe_dead_time_s(self, battery_id: str) -> float | None:
        """Dead time of the battery's last probe step, None if not measured."""
        battery = next((b for b in self.batteries if b.subentry_id == battery_id), None)
        return battery.probe_record.dead_time_s if battery is not None else None

    def probe_blocked(self, battery: BatteryRuntime, house_w: float | None = None) -> str | None:
        """Why a probe step of the battery cannot run now, None if it can (the grid
        being quiet aside)."""
        if not battery.driver.capabilities.controllable:
            return "not_controllable"
        if battery.driver.min_command_interval_s > 1:
            return "slow"
        if self.settings.operating_mode is not OperatingMode.ACTIVE:
            return "not_active"
        if not battery.plannable or battery.leaving_until is not None:
            return "not_participating"
        if any(b.self_test is not None or b.balancing_requested for b in self.batteries):
            return "self_test"
        if self.controller.status is ControlStatus.GRID_STALE:
            return "grid_stale"
        if battery.delivery.bms_full or battery.delivery.bms_stop_soc is not None:
            return "bms"
        if (
            house_w is not None
            and self.settings.feed_in_cap
            and -house_w > self.settings.feed_in_cap_limit_w - CAP_MARGIN_W
        ):
            return "feed_in_cap"
        return None

    @callback
    def request_probe(self, battery: BatteryRuntime) -> None:
        """Probe the battery as soon as the grid is quiet (the button)."""
        battery.probe_record.request("manual")
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    def _probe_report(self, grid: float) -> None:
        """A grid meter report: the house load for the quiet check and the running probe step."""
        now = time.monotonic()
        house = grid - sum(self.controller.seen_battery_power(now).values())
        self._probe_quiet.add(now, house)
        for battery in self.batteries:
            if battery.probe is not None:
                battery.probe.report(ProbeReport(now, grid, self._fast_grid_phases_w(now)))
                self._advance_probe(battery, now, house)

    def _fast_grid_phases_w(self, now: float) -> tuple[float, float, float] | None:
        """The smart meter's phases if each reported as recently as the grid meter's cadence."""
        if not self.phases_measured:
            return None
        phases = self._grid_phases_w()
        if phases is None or any(w is None for w in phases):
            return None
        wall = time.time()
        limit = max(1.0, 1.5 * self.controller.meter.value)
        for key in CONF_GRID_PHASE_ENTITIES:
            state = self.hass.states.get(self._config[key])
            if state is None or wall - state.last_reported.timestamp() > limit:
                return None
        return phases  # type: ignore[return-value]

    def _advance_probe(self, battery: BatteryRuntime, now: float, house_w: float | None) -> None:
        """One step of a running probe step: stop it when blocked, begin the next attempt when quiet."""
        probe = battery.probe
        if probe is None:
            return
        probe.advance(now)
        if probe.result is not None:
            self.end_probe(battery)
            return
        if (blocked := self.probe_blocked(battery, None if probe.holds_others else house_w)) is not None:
            self.end_probe(battery, blocked)
            return
        if not probe.ready(now):
            return
        if probe.waited_too_long(now):
            self.end_probe(battery, f"not_{probe.waiting_for}")
            return
        base = self.controller.latest_command(battery.subentry_id)
        limits = battery.power_limits
        if house_w is None or limits is None:
            return
        offset = None if base is None else probe_offset_w(base, house_w, limits.charge_w, limits.discharge_w)
        probe.waiting_for = "running" if offset is None else "quiet"
        if offset is None or base is None or not self._probe_quiet_now(now):
            return
        _LOGGER.debug("Probe %s: attempt %d, %+.0f W from %.0f W", battery.name, probe.attempts + 1, offset, base)
        probe.begin(now, base, offset)
        self.controller.request()

    def _probe_quiet_now(self, now: float) -> bool:
        """The house load quiet, no battery command moved and no consumer command lately."""
        if not self._probe_quiet.quiet(now):
            return False
        changed = self.controller.last_battery_change()
        consumer = self.controller.last_consumer_command()
        return (changed is None or now - changed >= SETTLED_S) and (
            consumer is None or now - consumer >= CONSUMER_QUIET_S
        )

    def _update_probes(self, now: float) -> None:
        """With every poll: advance a running probe step, or start one that is due."""
        running = next((b for b in self.batteries if b.probe is not None), None)
        if running is not None:
            self._advance_probe(running, now, None)
            return
        wall = dt_util.utcnow().timestamp()
        for battery in self.batteries:
            responses = self.controller.battery_responses
            share = responses.early_share(battery.subentry_id)
            if share is not None and share > EARLY_SHARE:
                _LOGGER.debug(
                    "Battery %s: %.0f %% of the last response measurements moved too early, probe step due",
                    battery.name,
                    100 * share,
                )
                battery.probe_record.request("early")
                responses.reset_outcomes(battery.subentry_id)
            self._log_probe_hints(battery, now)
            reason = battery.probe_record.due(wall)
            if reason is None or self.probe_blocked(battery) is not None:
                continue
            # Only a running battery is probed: a waiting probe step keeps
            # those of the other batteries from starting. One asked for by
            # hand starts at once and reports a battery that does not run.
            if reason != "manual" and not self.controller.latest_command(battery.subentry_id):
                continue
            _LOGGER.debug("Battery %s: probe step (%s)", battery.name, reason)
            battery.probe = ResponseProbe(reason, now)
            return

    def _log_probe_hints(self, battery: BatteryRuntime, now: float) -> None:
        """Log signs that the battery's probe result may be outdated (no probe is started)."""
        record = battery.probe_record
        learner = self.controller.battery_responses.learners.get(battery.subentry_id)
        samples = learner.samples if learner is not None else []
        for hint in battery.probe_hints.check(now, record, self.controller.meter.interval_s, samples):
            if hint == "cadence":
                _LOGGER.info(
                    "Battery %s: the smart meter reports every %.2f s for a day, at the last probe step every %.2f s; "
                    "a probe step (Measure response time and phase) may help",
                    battery.name, self.controller.meter.interval_s, record.meter_interval_s,
                )
            elif hint == "drift":
                _LOGGER.info(
                    "Battery %s: learned step time %.2f s, %.2f s at the last probe step; "
                    "a probe step (Measure response time and phase) may help",
                    battery.name, statistics.median(samples), record.arrived_s,
                )
            else:
                _LOGGER.info(
                    "Battery %s: the learned step times scatter widely (%s s); "
                    "a probe step (Measure response time and phase) may help",
                    battery.name, ", ".join(f"{value:.2f}" for value in samples),
                )

    @callback
    def end_probe(self, battery: BatteryRuntime, reason: str | None = None) -> None:
        """End the probe step: early with ``reason``, or after its attempts."""
        probe = battery.probe
        if probe is None:
            return
        if reason is not None:
            probe.stop(reason)
        battery.probe = None
        battery.probe_record.finished(probe, dt_util.utcnow().timestamp(), self.controller.meter.interval_s)
        if probe.result == "ok":
            responses = self.controller.battery_responses
            for seconds in probe.arrived_s:
                responses.add("step", battery.subentry_id, seconds)
            responses.reset_outcomes(battery.subentry_id)
            if (phase := probe.phase) is not None and battery.subentry_id in self.phase_model.devices:
                self.phase_learner(battery.subentry_id).observe(phase)
                self._phase_changed()
        _LOGGER.debug(
            "Probe step of %s: %s, dead time %s, measurements %s",
            battery.name,
            probe.result,
            "-" if probe.dead_time_s is None else f"{probe.dead_time_s:.2f} s",
            probe.measurements,
        )
        self.controller.request()
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    def _check_probe_fingerprint(self, battery: BatteryRuntime) -> None:
        """Compare what decides the battery's response times with its last probe step;
        a change drops the learned times and asks for a probe step."""
        fingerprint: dict[str, dict[str, str]] = {
            "config": {"key": battery.config_key},
            "meter": {"config": digest(self._config, METER_KEYS), **self._entity_versions(self._config[CONF_GRID_POWER_ENTITY])},
        }
        if battery.device_info:
            fingerprint["device"] = dict(battery.device_info)
        if battery.control_entity is not None:
            fingerprint["control"] = self._entity_versions(battery.control_entity)
        if changed := battery.probe_record.check(fingerprint):
            _LOGGER.debug("Battery %s: %s changed, learned response times dropped, probe step due", battery.name, ", ".join(changed))
            self.controller.battery_responses.clear(battery.subentry_id)

    def _entity_versions(self, entity_id: str) -> dict[str, str]:
        """Firmware of an entity's device and the version of its integration (custom ones only:
        a core integration changes with every Home Assistant update)."""
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None:
            return {}
        values: dict[str, str] = {}
        if entry.device_id is not None and (device := dr.async_get(self.hass).async_get(entry.device_id)) is not None:
            for key in ("sw_version", "hw_version"):
                if value := getattr(device, key):
                    values[key] = str(value)
        try:
            integration = async_get_loaded_integration(self.hass, entry.platform)
        except IntegrationNotLoaded:
            return values
        if not integration.is_built_in and integration.version is not None:
            values["integration"] = str(integration.version)
        return values

    def self_test_blocked(self, battery: BatteryRuntime) -> str | None:
        """Why a self-test of the battery cannot start now (translation key), None if it can."""
        if not battery.driver.capabilities.controllable:
            return "self_test_not_controllable"
        if self.settings.operating_mode is not OperatingMode.ACTIVE:
            return "self_test_requires_active"
        if not battery.enabled:
            return "self_test_disabled"
        if battery.communication_paused:
            return "self_test_communication_paused"
        if battery.balancing_requested:
            return "self_test_balancing"
        if any(b.self_test is not None for b in self.batteries if b is not battery):
            return "self_test_other_running"
        if battery.power_limits is None or battery.unreadable_since is not None or not battery.device_info_checked:
            return "self_test_unreadable"
        return None

    @callback
    def start_self_test(self, battery: BatteryRuntime) -> None:
        """Start a self-test (check ``self_test_blocked`` first)."""
        capabilities = battery.driver.capabilities
        power = self_test_power_w(capabilities.max_charge_power_w, capabilities.max_discharge_power_w)
        limits = battery.power_limits
        battery.self_test = SelfTest(
            step_power_w(power, limits.charge_w if limits else 0.0),
            step_power_w(power, limits.discharge_w if limits else 0.0),
            dt_util.utcnow().timestamp(),
            battery.driver.release_state.value,
            battery.driver.trial_spec if battery.trial is not None and battery.trial.in_trial else None,
            soc_room(battery.limits.min_soc_pct, battery.limits.max_soc_pct),
            (
                min(SOC_ROOM_POWER_W, limits.charge_w if limits else 0.0),
                min(SOC_ROOM_POWER_W, limits.discharge_w if limits else 0.0),
            ),
        )
        battery.self_test_power_w = None
        battery.self_test_pending = False
        # A discharging battery hands over smoothly, like when it is disabled.
        self.controller.disable_battery(battery)
        self.controller.request()
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    @callback
    def end_self_test(self, battery: BatteryRuntime, reason: str | None = None) -> None:
        """End a self-test: early with ``reason`` ("cancelled", ...), or after the release."""
        test = battery.self_test
        if test is None:
            return
        if reason is not None:
            test.stop(reason, dt_util.utcnow().timestamp())
        battery.self_test = None
        battery.self_test_power_w = None
        battery.leaving_until = None
        battery.self_test_last = test.as_dict()
        if test.trial is not None and battery.trial is not None:
            battery.trial.finished(battery.self_test_last, dt_util.utcnow().timestamp())
            _LOGGER.info("Trial of %s: %s", battery.name, battery.trial.status)
        if (phase := test.grid_phase()) is not None and battery.subentry_id in self.phase_model.devices:
            self.phase_learner(battery.subentry_id).observe(phase)
            self._phase_changed()
        if test.result != "cancelled":
            self.config_entry.async_create_background_task(
                self.hass,
                self.problems.async_notify_self_test(battery, test),
                "slems self-test notification",
            )
        _LOGGER.info("Self-test of %s: %s", battery.name, test.result)
        self.controller.request()
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    @callback
    def cancel_self_test(self, battery: BatteryRuntime) -> None:
        """Cancel a running self-test, or no longer wait for the one asked for at the setup."""
        battery.self_test_pending = False
        self.end_self_test(battery, "cancelled")
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    def _update_self_test(self, battery: BatteryRuntime, snapshot: SystemSnapshot, now: float) -> None:
        """One step of a running self-test, or the start of one asked for at the setup."""
        test = battery.self_test
        wall = dt_util.utcnow().timestamp()
        if test is None:
            due = battery.self_test_pending or (battery.trial is not None and battery.trial.due(wall))
            if due and self.self_test_blocked(battery) is None:
                self.start_self_test(battery)
            return
        if not battery.enabled:
            self.end_self_test(battery, "cancelled")
            return
        if test.phase is SelfTestPhase.DONE:
            self.end_self_test(battery)
            return
        if test.awaiting_release:
            if self.controller.has_override(battery.subentry_id):
                return
            # Released by the controller (None: nothing was sent before); the meter is watched then.
            test.released(self.controller.pop_release_result(battery.subentry_id), wall, now)
            if test.phase is SelfTestPhase.DONE:
                self.end_self_test(battery)
                return
        if self.settings.operating_mode is not OperatingMode.ACTIVE:
            self.end_self_test(battery, "not_active")
            return
        if battery.communication_paused:
            self.end_self_test(battery, "paused")
            return
        if self.controller.status is ControlStatus.GRID_STALE:
            # Nothing is sent, and the meter is the reference.
            self.end_self_test(battery, "grid_stale")
            return
        telemetry = snapshot.batteries.get(battery.subentry_id)
        if telemetry is None:
            if battery.unreadable_since is not None and now - battery.unreadable_since >= SELF_TEST_UNREADABLE_S:
                self.end_self_test(battery, "unreadable")
            return
        others: list[float | None] = []
        for other in self.batteries:
            if other is not battery:
                other_telemetry = snapshot.batteries.get(other.subentry_id)
                others.append(other_telemetry.grid_side_power_w if other_telemetry is not None else None)
        grid = snapshot.grid_power_w
        sample = Sample(
            now,
            None if grid is None else grid - sum(p for p in others if p is not None),
            telemetry.grid_side_power_w,
            telemetry.soc_pct,
            telemetry.extra.get("total_charging_energy"),
            telemetry.extra.get("total_discharging_energy"),
            self._grid_phases_w(),
            tuple(others),
            battery.trial_registers,
            battery.trial_probe,
        )
        battery.trial_registers = None
        battery.trial_probe = None
        battery.self_test_power_w = test.step(now, sample, ready=battery.leaving_until is None, wall=wall)
        if test.phase is SelfTestPhase.DONE:
            self.end_self_test(battery)

    @callback
    def start_balancing(self, battery: BatteryRuntime) -> None:
        """Start an active balancing run (operating mode active only)."""
        battery.balancer = CellBalancer(
            battery.driver.capabilities.max_charge_power_w, dt_util.utcnow().timestamp()
        )
        if battery.cell_monitor.last is not None:
            battery.balancer.initial_delta_mv = battery.cell_monitor.last.delta_mv
        battery.balancing_power_w = None
        battery.balancing_result = None
        # A discharging battery hands over smoothly, like when it is disabled.
        self.controller.disable_battery(battery)
        self.controller.request()
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    @callback
    def end_balancing(self, battery: BatteryRuntime, result: str) -> None:
        """End a balancing run; the battery returns to normal operation."""
        balancer = battery.balancer
        if balancer is None:
            return
        if result == "done":
            _LOGGER.info(
                "Cell balancing of %s finished, cell delta %s mV", battery.name, balancer.last_delta_mv
            )
        elif result != "cancelled":
            _LOGGER.warning("Cell balancing of %s stopped: %s", battery.name, result)
        if result != "cancelled":
            self.config_entry.async_create_background_task(
                self.hass,
                self.problems.async_notify_balancing(
                    battery,
                    result,
                    balancer.initial_delta_mv,
                    balancer.last_delta_mv,
                    dt_util.utcnow().timestamp() - balancer.started_at,
                    balancer.end_reason,
                ),
                "slems balancing notification",
            )
        battery.balancer = None
        battery.balancing_power_w = None
        battery.balancing_result = result
        battery.leaving_until = None
        self.controller.request()
        self._schedule_save(BALANCING_SAVE_DELAY_S)

    def _balancing_charge_wh(self, snapshot: SystemSnapshot) -> float:
        """Energy balancing batteries still charge before they reach the top."""
        total = 0.0
        for battery in self.batteries:
            balancer = battery.balancer
            telemetry = snapshot.batteries.get(battery.subentry_id)
            if (
                balancer is None
                or balancer.phase not in (BalancingPhase.PRE_TOP_CHARGE, BalancingPhase.CHARGE)
                or telemetry is None
                or telemetry.soc_pct is None
            ):
                continue
            missing = max(0.0, 100.0 - telemetry.soc_pct) / 100
            total += missing * battery.capacity_wh / battery.efficiency.one_way
        return total

    @staticmethod
    def _update_efficiency(
        battery: BatteryRuntime, telemetry: BatteryTelemetry, now: float
    ) -> None:
        extra = telemetry.extra
        battery.efficiency.update(
            now,
            telemetry.grid_side_power_w,
            telemetry.soc_pct,
            extra.get("total_charging_energy"),
            extra.get("total_discharging_energy"),
        )

    def _battery_group(self, snapshot: SystemSnapshot, *, planning: bool = False) -> BatteryGroup | None:
        """All plannable batteries as one; their powers are the limits right now.

        ``planning``: the powers for the plans ahead, like the feed-in cap
        (without the SoC window, full batteries included), so a battery full
        or blocked right now still charges and discharges in later hours.
        """
        energy = capacity = max_charge = max_discharge = weighted_eff = 0.0
        min_soc = full_soc = 0.0
        all_full = True
        for battery in self.batteries:
            telemetry = snapshot.batteries.get(battery.subentry_id)
            if not battery.plannable or telemetry is None or telemetry.soc_pct is None:
                continue
            caps = battery.driver.capabilities
            if planning:
                limits = self._power_limits(battery, telemetry, use_soc_window=False, plan=True)
            else:
                limits = battery.power_limits or self._power_limits(battery, telemetry)
            energy += telemetry.soc_pct * battery.capacity_wh
            capacity += battery.capacity_wh
            max_discharge += limits.discharge_w
            weighted_eff += battery.efficiency.one_way * battery.capacity_wh
            if caps.controllable:
                min_soc += battery.limits.min_soc_pct * battery.capacity_wh
                # Due for its full charge: may charge above its maximum SoC.
                maximum = 100.0 if battery.subentry_id == self.full_charge_battery else battery.limits.max_soc_pct
            else:
                maximum = 100.0
            full_soc += maximum * battery.capacity_wh
            # A full battery takes nothing, whatever its power limit says.
            if battery_full(telemetry.soc_pct, maximum) or battery.delivery.bms_full:
                if planning:
                    max_charge += limits.charge_w
                continue
            all_full = False
            max_charge += limits.charge_w
        if not capacity:
            return None
        return BatteryGroup(
            soc_pct=energy / capacity,
            capacity_wh=capacity,
            max_charge_w=max_charge,
            max_discharge_w=max_discharge,
            charge_efficiency=weighted_eff / capacity,
            min_soc_pct=min_soc / capacity,
            full_soc_pct=full_soc / capacity,
            all_full=all_full,
        )

    def plan(
        self,
        snapshot: SystemSnapshot,
        wall_now: datetime,
        now: float,
        *,
        previous_total_w: float | None = None,
        gain: float = 1.0,
    ) -> None:
        """Compute allocation and distribution for ``snapshot`` (in place).

        With ``previous_total_w`` the total battery power only moves by
        ``gain`` of the difference towards the allocation (damped correction).
        """
        if snapshot.grid_without_batteries_filtered_w is None:
            return
        controlled_w = measured_controlled_w = snapshot.controlled_consumer_power_w()
        seen_w: dict[str, float] = {}
        beyond_w: dict[str, float] = {}
        if previous_total_w is not None:
            # Controller cycle: the consumers as the grid meter shows them, like
            # the batteries (commands still on their way count as not yet done),
            # at most with their command while switched off or turned down: the
            # rest is house load until they really draw less.
            for subentry_id, state in snapshot.consumers.items():
                if not snapshot.is_controllable_now(subentry_id):
                    continue
                seen = self.controller.consumer_power_seen(subentry_id, state.power_w, now)
                seen_w[subentry_id] = self.controller.consumer_power_counted(subentry_id, seen)
                beyond_w[subentry_id] = seen - seen_w[subentry_id]
            controlled_w = sum(seen_w.values())
        enabled_battery_w = sum(
            power
            for battery in self.batteries
            if battery.participating
            and (telemetry := snapshot.batteries.get(battery.subentry_id)) is not None
            and (power := telemetry.grid_side_power_w) is not None
        )
        # A balancing battery counts like a load while it charges (the other
        # batteries cover it), but its discharge is fed in and not stored by
        # the other batteries.
        balancing_discharge_w = sum(
            min(0.0, power)
            for battery in self.batteries
            if battery.balancing_requested
            and not battery.participating
            and (telemetry := snapshot.batteries.get(battery.subentry_id)) is not None
            and (power := telemetry.grid_side_power_w) is not None
        )
        snapshot.available_power_w = (
            -snapshot.grid_without_batteries_filtered_w + controlled_w + balancing_discharge_w
        )
        house = snapshot.house_power_w
        load = None if house is None else house - measured_controlled_w
        consumption = snapshot.consumption_forecast
        pv_forecast = snapshot.pv_forecast
        if pv_forecast is not None:
            self._set_pv_correction(snapshot, wall_now)
            pv_forecast = self._pv_native(snapshot, wall_now)
        # Balancing batteries take the PV surplus first.
        balancing_wh = self._balancing_charge_wh(snapshot)
        snapshot.expected_surplus_wh = expected_surplus_wh(
            pv_forecast, wall_now, load, consumption.total if consumption else None
        )
        if snapshot.expected_surplus_wh is not None:
            snapshot.expected_surplus_wh = max(0.0, snapshot.expected_surplus_wh - balancing_wh)
        battery = self._battery_group(snapshot)
        plan_battery = self._battery_group(snapshot, planning=True)
        settings = self.settings
        # The daily targets first: their forced runs are a load in the plans.
        self._target_states(snapshot, battery, pv_forecast, load, wall_now)
        # Consumers that have no target any more or are not controlled.
        for subentry_id in set(self._limit_warned) - set(self.target_states):
            self.problems.dismiss_target_limit(subentry_id)
            del self._limit_warned[subentry_id]
        for subentry_id in set(self._forced_runs) - set(self.target_states):
            del self._forced_runs[subentry_id]
        self._end_needless_saturation(time.monotonic(), snapshot.available_power_w)
        if self.bad_weather.update(
            wall_now,
            hourly(pv_forecast) if pv_forecast is not None else None,
            self._with_target_load(consumption.total) if consumption else None,
        ):
            self._schedule_save(BALANCING_SAVE_DELAY_S)
        forecast_plan = self.forecast_plan(
            snapshot, plan_battery, wall_now, load, settings, balancing_wh, background=True
        )
        self.support_budget.update(forecast_plan.support_budget_wh)
        cap = forecast_plan.cap
        snapshot.feed_in_cap = cap
        snapshot.feed_in_limit_w = forecast_plan.feed_in_limit_w
        snapshot.feed_in_limit_reason = forecast_plan.feed_in_limit_reason
        peak_threshold_pct = forecast_plan.peak_threshold_pct
        peak_limit_w = forecast_plan.peak_limit_w
        snapshot.peak_shaving_limit_w = peak_limit_w if settings.peak_shaving else None
        self._forced_limit_w = snapshot.peak_shaving_limit_w
        snapshot.peak_threshold_pct = peak_threshold_pct if settings.peak_shaving else None
        snapshot.peak_threshold_full = forecast_plan.peak_threshold_full and settings.peak_shaving
        snapshot.peak_economic_fallback = forecast_plan.peak_economic_fallback
        snapshot.peak_charge = forecast_plan.peak_charge if settings.peak_shaving else {}
        snapshot.peak_charge_limit_w = forecast_plan.peak_charge_limit_w if settings.peak_shaving else {}
        snapshot.day_plan = forecast_plan.day_plan
        snapshot.day_plan_tomorrow = forecast_plan.day_plan_tomorrow
        snapshot.price_hold = forecast_plan.price_hold
        snapshot.grid_charge = forecast_plan.grid_charge
        price_plan = forecast_plan.grid_charge or forecast_plan.price_hold
        price_limit_w = price_plan.limit_w(wall_now) if price_plan else None
        grid_charge_w = forecast_plan.grid_charge.charge_at(wall_now) if forecast_plan.grid_charge else 0.0
        battery_export_w = forecast_plan.grid_charge.export_at(wall_now) if forecast_plan.grid_charge else 0.0
        charge_cap_w = forecast_plan.grid_charge.charge_cap_at(wall_now) if forecast_plan.grid_charge else None
        # The import limit the price plan chose above this month's peak (0: none).
        price_raised_w = (forecast_plan.grid_charge.raised_limit_w or 0.0) if forecast_plan.grid_charge else 0.0
        # The first decision of a quarter hour stays for it (see QuarterDecision).
        price_limit_w, grid_charge_w, battery_export_w, charge_cap_w, price_raised_w = self._price_decision.keep(
            wall_now,
            (
                settings.price_control, settings.grid_charge, settings.battery_export, settings.price_min_gain_ct,
                settings.price_raise_peak, self.market_prices.last_update,
            ),
            (price_limit_w, grid_charge_w, battery_export_w, charge_cap_w, price_raised_w),
        )
        quarter = slot_start(dt_util.as_local(wall_now))
        snapshot.grid_charge_running = (quarter, grid_charge_w) if grid_charge_w > 0 else None
        peak_charge_w = forecast_plan.peak_charge.get(quarter, 0.0) if settings.peak_shaving else 0.0
        if settings.peak_shaving and quarter in forecast_plan.peak_charge_eager and battery is not None:
            # The house draws less than forecast: all the room below the month's peak.
            peak_charge_w = max(peak_charge_w, battery.max_charge_w)
        peak_charge_limit_w = forecast_plan.peak_charge_limit_w.get(quarter, math.inf) if peak_charge_w else math.inf
        if settings.price_control:
            self.plan_changes.add(wall_now, price_decision(price_limit_w, grid_charge_w, battery_export_w, charge_cap_w))
        protect_charge_w = self._protect_charge_w(snapshot)

        surplus_w = self._run_surplus(pv_forecast, consumption, load, wall_now)
        for consumer in map(self.effective_consumer, self.consumers):
            state = snapshot.consumers.get(consumer.subentry_id)
            nominal = consumer.nominal_power_w or 0
            if (
                consumer.control_mode.on_off
                and nominal > 0
                and snapshot.is_controllable_now(consumer.subentry_id)
                and state is not None
                and (state.power_w or 0.0) >= RUNNING_AT_START_RATIO * nominal
            ):
                self._runtime.adopt_running(consumer.subentry_id, now)
        # The consumers' power as it is in the energy balance (available power).
        drawing_w = seen_w or {
            subentry_id: state.power_w or 0.0
            for subentry_id, state in snapshot.consumers.items()
            if snapshot.is_controllable_now(subentry_id)
        }
        requests = [
            self._request(
                consumer,
                now,
                battery,
                snapshot.available_power_w,
                surplus_w,
                drawing_w.get(consumer.subentry_id),
            )
            for consumer in map(self.effective_consumer, self.consumers)
            if snapshot.is_controllable_now(consumer.subentry_id)
        ]
        # Always set: in active mode the snapshot is a copy of the previous one.
        snapshot.night_discharge = None
        if (
            settings.night_discharge
            and not self.bad_weather.active(wall_now)
            and battery is not None
            and snapshot.pv_forecast is not None
            and snapshot.consumption_forecast is not None
        ):
            snapshot.night_discharge = plan_night_discharge(
                wall_now,
                battery.soc_pct,
                battery.capacity_wh,
                battery.charge_efficiency,
                battery.charge_efficiency,
                snapshot.pv_forecast,
                self._with_target_load(snapshot.consumption_forecast.total),
                self.night_reserve_pct(settings),
                self.secured_buffer_wh(settings, *self._next_day_energy(snapshot, wall_now)),
                # Below the threshold of peak shaving the batteries cover peaks only.
                max(
                    battery.min_soc_pct,
                    peak_threshold_pct if settings.peak_shaving and peak_threshold_pct is not None else 0.0,
                )
                / 100
                * battery.capacity_wh,
                (
                    lambda moment: battery.full_soc_pct / 100 * battery.capacity_wh
                    - cap.space_needed_at(moment)
                )
                if cap is not None
                else None,
                full_wh=battery.full_soc_pct / 100 * battery.capacity_wh,
                max_charge_w=plan_battery.max_charge_w,
                demands=self.target_demands,
                charge_limit=own_charge_limit(self._own_pv_batteries(snapshot, wall_now), plan_battery.max_charge_w),
                keep=_price_keep(forecast_plan.grid_charge, forecast_plan.price_hold, battery),
            )
        cap_control = (
            CapControl(
                limit_w=cap.limit_w,
                hold_charging=cap.hold_charging,
                export_w=cap.export_power_w,
                margin_w=CAP_MARGIN_W,
                support_w=cap.support_w,
            )
            if cap is not None
            else None
        )
        unsupported_measured_w = self._update_unsupported(snapshot, beyond_w)
        # With a power price the limit holds on average over the running
        # interval: what is left of its budget over the time left.
        month = self.peak_state()
        peak = month if settings.peak_shaving else None
        recent_import_w = (
            self._recent_import.add(
                wall_now.timestamp(), snapshot.grid_without_batteries_filtered_w or 0.0, month.interval_s
            )
            if month is not None
            else None
        )
        control_limit_w, peak_charge_limit_w = interval_limits(
            month,
            settings.peak_shaving,
            peak_limit_w,
            peak_charge_w,
            peak_charge_limit_w,
            snapshot.grid_without_batteries_filtered_w or 0.0,
            # Without batteries nothing is held.
            max(0.0, battery.soc_pct - battery.min_soc_pct) / 100 * battery.capacity_wh
            * (battery.charge_efficiency or 1.0)
            if battery is not None
            else 0.0,
            battery.max_discharge_w if battery is not None else 0.0,
            peak_cushion_wh(battery.max_discharge_w, month.interval_s)
            if battery is not None and month is not None
            else 0.0,
            price_raised_w if grid_charge_w > 0 or price_limit_w is not None else 0.0,
            # Charging ahead of the plan leaves room for the house (see interval_limits).
            recent_import_w if settings.peak_shaving and quarter in forecast_plan.peak_charge_eager else None,
            self._run_hold_w(snapshot, battery, month) if settings.peak_shaving else None,
        )
        snapshot.peak_shaving_allowed_w = control_limit_w if peak is not None else None
        allocation = allocate(
            snapshot.available_power_w,
            battery,
            requests,
            replace(
                settings.allocation_settings(),
                battery_priority_soc_pct=self.battery_priority_soc_pct(settings, battery),
                peak_shaving_grid_limit_w=control_limit_w,
                peak_shaving_soc_threshold_pct=peak_threshold_pct,
                charge_secured_buffer_wh=self.secured_buffer_wh(
                    settings, *self._rest_of_day_energy(snapshot, wall_now)
                ),
                charge_grid_target_w=self.grid_target_w(settings, charging=True),
                discharge_grid_target_w=self.grid_target_w(settings, charging=False),
            ),
            snapshot.expected_surplus_wh,
            snapshot.night_discharge.power_w if snapshot.night_discharge and price_limit_w is None else None,
            snapshot.feed_in_limit_w,
            cap_control,
            unsupported=self.unsupported,
            unsupported_measured_w=unsupported_measured_w,
            discharge_limit_w=price_limit_w,
            # With an import limit the control uses all the room below it (see filled_charge_w).
            grid_charge_w=(
                filled_charge_w(
                    grid_charge_w, forecast_plan.grid_charge.charge_left_wh(wall_now), battery.max_charge_w
                )
                if battery is not None
                and forecast_plan.grid_charge is not None
                and (month is not None or settings.grid_import_max_w > 0)
                else grid_charge_w
            ),
            battery_export_w=battery_export_w,
            charge_cap_w=charge_cap_w,
            grid_import_limit_w=settings.grid_import_max_w or math.inf,
            peak_charge_w=peak_charge_w,
            protect_charge_w=protect_charge_w,
            peak_charge_limit_w=peak_charge_limit_w,
            grid_charge_limit_w=month.allowed_w(max(month.limit_w, price_raised_w)) if month is not None else math.inf,
        )
        # Resting consumers draw nothing: the batteries take their allocation.
        # Counted at their command (controller cycle), that command is not in
        # the grid power and comes off again.
        unused_w = 0.0
        by_id = {request.subentry_id: request for request in requests}
        for subentry_id, power in allocation.consumer_power_w.items():
            if subentry_id in snapshot.resting:
                measured = snapshot.consumers[subentry_id].power_w or 0.0
                drawn = drawn_power_w(by_id[subentry_id], power) if subentry_id in by_id else power
                unused_w += max(0.0, drawn - measured) - (seen_w.get(subentry_id, measured) - measured)
        if unused_w > 0 and battery is not None:
            max_charge = 0.0 if battery.is_full else battery.max_charge_w
            allocation.battery_power_w = max(
                allocation.battery_power_w,
                min(max_charge, allocation.battery_power_w + unused_w),
            )
        elif unused_w < 0:
            allocation.battery_power_w += unused_w
        if allocation.strategy not in (Strategy.GRID_CHARGE, Strategy.PEAK_CHARGE, Strategy.PROTECT_CHARGE):
            allocation.battery_power_w = limit_charge_to_surplus(
                allocation.battery_power_w,
                -snapshot.grid_without_batteries_filtered_w,
                self.grid_target_w(settings, charging=True),
            )
        units = self._battery_units(
            snapshot,
            self._charge_targets(
                snapshot,
                peak_threshold_pct if settings.peak_shaving and month is not None else None,
                peak_limit_w,
                month.interval_s if month is not None else 900.0,
            ),
        )
        gate = (
            self._apply_min_power(allocation, units, previous_total_w, settings, wall_now, now)
            if previous_total_w is not None
            else None
        )
        if previous_total_w is not None:
            allocation.battery_power_w = damped_battery_power(
                allocation.battery_power_w, previous_total_w, gain, BATTERY_DEADBAND_W
            )
        if gate is not None:
            if gate.stop:
                allocation.battery_power_w = 0.0
            elif gate.start_w is not None and abs(allocation.battery_power_w) < gate.start_w:
                allocation.battery_power_w = math.copysign(gate.start_w, gate.target_w)
        max_export_w = max_discharge_export_w(settings.allocation_settings(), cap_control)
        if snapshot.grid_power_w is not None:
            allocation.battery_power_w = limit_discharge_export(
                allocation.battery_power_w, enabled_battery_w, snapshot.grid_power_w, max_export_w
            )
        if previous_total_w is not None:
            self._learn_grid_target(snapshot, allocation, battery, settings, max_export_w, now)
        for subentry_id, power in allocation.consumer_power_w.items():
            self._runtime.update(subentry_id, power > 0, now)
        snapshot.allocation = allocation
        if settings.peak_shaving and month is not None and battery is not None and peak_threshold_pct is not None:
            self._log_peak_quarter(wall_now, month, battery, peak_limit_w, peak_threshold_pct, allocation)
        if settings.price_control and battery is not None:
            self._log_price_quarter(
                wall_now, battery, allocation, forecast_plan.grid_charge, price_limit_w, grid_charge_w,
                battery_export_w, charge_cap_w,
            )
        if (
            settings.peak_shaving
            and settings.operating_mode is OperatingMode.ACTIVE
            and month is not None
            and battery is not None
            and peak_threshold_pct is not None
            and self.peak_history.observe(
                wall_now,
                limit_w=peak_limit_w,
                threshold_pct=peak_threshold_pct,
                soc_pct=battery.soc_pct,
                month_peak_kw=month.billed_kw,
                charge_w=allocation.battery_power_w if allocation.strategy is Strategy.PEAK_CHARGE else 0.0,
                discharge_w=-allocation.battery_power_w if allocation.strategy is Strategy.PEAK_SHAVING else 0.0,
            )
        ):
            self._schedule_save(BALANCING_SAVE_DELAY_S)
        if (
            settings.peak_shaving
            and month is not None
            and peak_threshold_pct is not None
            and self._judge_peak_day(wall_now, peak_limit_w)
        ):
            self._schedule_save(BALANCING_SAVE_DELAY_S)
        if self.price_savings.observe(
            wall_now,
            price_plan is not None,
            battery.soc_pct / 100 * battery.capacity_wh if battery is not None else None,
            settings.operating_mode is OperatingMode.ACTIVE
            and allocation.strategy in (Strategy.PRICE_HOLD, Strategy.GRID_CHARGE, Strategy.BATTERY_EXPORT),
            allocation.strategy.value,
            self.peak_history.days.get(dt_util.as_local(wall_now).date().isoformat(), {}).get("charged_wh", 0.0),
        ):
            self._schedule_save(BALANCING_SAVE_DELAY_S)
        self._observe_control_history(
            snapshot, settings, battery, allocation, wall_now,
            peak_cushion_wh(battery.max_discharge_w, month.interval_s)
            if settings.peak_shaving and battery is not None and month is not None
            else None,
            # The price plans do not discharge below the peak shaving threshold (see forecast_plan).
            peak_threshold_pct
            if settings.price_control and settings.peak_shaving and self.price_savings.run is not None
            else None,
        )
        snapshot.distribution = self._distributor.distribute(
            allocation.battery_power_w,
            units,
            RotationSettings(
                soc_threshold_pct=settings.rotation_soc_threshold_pct,
                min_interval_s=settings.rotation_min_interval_min * 60,
                ramp_rate_w_per_s=settings.rotation_ramp_rate_w_per_s,
                ramp_max_s=settings.rotation_ramp_max_s,
            ),
            now,
            full_charge=self.full_charge_battery,
            # Above the threshold of peak shaving the batteries cover the house.
            spare_reserve=(
                settings.peak_shaving
                and peak_threshold_pct is not None
                and battery is not None
                and battery.soc_pct > peak_threshold_pct
            ),
        )
        self._own_pv_control(snapshot, allocation, cap_control, controller_cycle=previous_total_w is not None)

    def _apply_min_power(
        self,
        allocation: Allocation,
        units: list[BatteryUnit],
        previous_w: float,
        settings: ControlSettings,
        wall_now: datetime,
        now: float,
    ) -> GateResult | None:
        """The minimum power (see min_power) on the unsmoothed target of a
        controller cycle; None where it does not apply."""
        target = allocation.battery_power_w
        charging = target > 0
        # Charging from the grid for peaks takes what the quarter hour leaves
        # below the month's peak: with too little of it nothing is charged.
        peak_charge = charging and allocation.strategy is Strategy.PEAK_CHARGE
        if (
            target == 0
            or not (peak_charge or allocation.strategy in MIN_POWER_STRATEGIES)
            or self.measurement_holds
            or (charging and not peak_charge and self.full_charge_battery is not None)
            or any(unit.min_charge_w > 0 for unit in units)
        ):
            return None
        battery_id = self._distributor.small_power_battery(units, charging)
        battery = next((b for b in self.batteries if b.subentry_id == battery_id), None)
        if battery is None:
            return None
        charge_w, discharge_w = self._min_power_thresholds(battery, allocation.charge_secured, settings, wall_now)
        if peak_charge:
            charge_w = deferrable_charge_threshold_w(
                battery.low_loss,
                MinPowerMode(battery.limits.min_power_mode),
                battery.limits.min_power_w,
                battery.efficiency.one_way,
            )
        floor = (charge_floor_w(battery.low_loss) or 0.0) if charging else 0.0
        result = self._min_power_gate.apply(
            target,
            previous_w,
            charge_w if charging else discharge_w,
            floor,
            self.controller.battery_start_response_s(battery.subentry_id),
            now,
        )
        allocation.battery_power_w = result.target_w
        if result.suppressed:
            allocation.strategy = Strategy.BELOW_MIN_POWER
        return result

    def min_power_thresholds_now(self, battery: BatteryRuntime) -> tuple[float | None, float | None]:
        """Charge and discharge threshold of the battery's minimum power now, for
        showing them (the control computes them only for the battery it gives a
        small power)."""
        allocation = self.data.allocation if self.data is not None else None
        secured = bool(allocation and allocation.charge_secured)
        return self._min_power_thresholds(battery, secured, self.settings, dt_util.now(), store=False)

    def _min_power_thresholds(
        self,
        battery: BatteryRuntime,
        secured: bool,
        settings: ControlSettings,
        wall_now: datetime,
        *,
        store: bool = True,
    ) -> tuple[float | None, float | None]:
        """Charge and discharge threshold of the battery's minimum power now."""
        limits = battery.limits
        mode = MinPowerMode(limits.min_power_mode)
        prices = self._prices_now(wall_now)
        efficiency = battery.efficiency.one_way
        thresholds = (
            charge_threshold_w(
                battery.low_loss,
                mode,
                limits.min_power_w,
                secured=secured,
                prices=prices,
                charge_efficiency=efficiency,
                discharge_efficiency=efficiency,
            ),
            discharge_threshold_w(
                battery.low_loss,
                mode,
                limits.min_power_w,
                no_import=settings.grid_targets_no_import,
                prices=prices,
                charge_efficiency=efficiency,
            ),
        )
        if store:
            self.min_power_thresholds[battery.subentry_id] = thresholds
        return thresholds

    def _prices_now(self, wall_now: datetime) -> Prices | None:
        """Import price and feed-in credit of the current quarter hour; None without both."""
        stamp = int(wall_now.timestamp())
        quarter = stamp - stamp % 900
        if self._prices_now_cache is not None and self._prices_now_cache[0] == quarter:
            return self._prices_now_cache[1]
        tariffs = configured_tariffs(self.config_entry)
        prices = None
        if tariffs:
            tariff = next(iter(tariffs.values()))
            until = datetime.fromtimestamp(quarter + 900, tz=wall_now.tzinfo)
            values = [
                next(iter(series.values()), None) if series else None
                for series in (
                    period_import_prices(tariff, self.market_prices, wall_now, until, side)
                    for side in (Side.IMPORT, Side.EXPORT)
                )
            ]
            if None not in values:
                prices = Prices(import_price=values[0], export_price=values[1])
        self._prices_now_cache = (quarter, prices)
        return prices

    def _own_pv_control(
        self,
        snapshot: SystemSnapshot,
        allocation: Allocation,
        cap: CapControl | None,
        *,
        controller_cycle: bool,
    ) -> None:
        """Batteries with own PV: probing for curtailed PV at the top of the
        charge and curtailing for the feed-in cap (see own_pv)."""
        own = [
            b for b in self.batteries
            if b.driver.capabilities.own_pv and b.driver.capabilities.controllable
        ]
        if not own:
            return
        curtailable: dict[str, float] = {}
        for battery in own:
            telemetry = snapshot.batteries.get(battery.subentry_id)
            if not battery.participating or telemetry is None or telemetry.pv_w is None:
                continue
            full = battery.delivery.bms_full or (
                telemetry.soc_pct is not None and battery_full(telemetry.soc_pct, 100.0)
            )
            caps = battery.driver.capabilities
            if not caps.controls_output or (caps.passes_pv_through and full):
                continue
            power = snapshot.distribution.power_w.get(battery.subentry_id, 0.0)
            available = battery.driver.own_pv_available_w(telemetry.pv_w)
            curtailable[battery.subentry_id] = max(0.0, available - max(0.0, power))
        if controller_cycle:
            export = None if snapshot.grid_power_filtered_w is None else -snapshot.grid_power_filtered_w
            self._curtail.update(
                export, cap.max_export_w if cap is not None else None,
                allocation.cap_excess_w, sum(curtailable.values()),
            )
        left = snapshot.own_pv_curtail_w = self._curtail.total_w
        for battery in own:
            share = min(left, curtailable.get(battery.subentry_id, 0.0))
            left -= share
            battery.driver.set_own_pv_state(at_top=self._own_pv_at_top(battery, snapshot), curtail_w=share)

    @staticmethod
    def _own_pv_at_top(battery: BatteryRuntime, snapshot: SystemSnapshot) -> bool:
        """Whether the battery may take less than commanded (full, at the top
        of the charge, limited by temperature). The maximum SoC of SLEMS is not
        enough: below the top the battery takes what the output leaves."""
        telemetry = snapshot.batteries.get(battery.subentry_id)
        if telemetry is None or telemetry.soc_pct is None:
            return False
        limits = battery.power_limits
        if battery.delivery.bms_full or (
            limits is not None and limits.charge_reason in ("temperature", "top", "bms")
        ):
            return True
        cell = telemetry.extra.get("max_cell_voltage")
        return cell >= BMS_END_CELL_V if cell is not None else telemetry.soc_pct >= BMS_END_SOC_PCT

    # --- learned values (see learning) ------------------------------------------------

    @property
    def pv_overestimate(self) -> tuple[float | None, int]:
        return pv_overestimate(self.pv_accuracy.days)

    @property
    def consumption_underestimate(self) -> tuple[float | None, int]:
        accuracy = self.forecaster.accuracy
        days = [(d.forecast_wh, d.actual_wh) for d in accuracy.days] if accuracy else []
        return consumption_underestimate(days)

    def night_reserve_pct(self, settings: ControlSettings) -> float:
        """Reserve of the night discharge in %: learned from the morning gaps or set."""
        learned = self.morning_gap.reserve_pct(settings.night_reserve_coverage_pct)
        if settings.night_reserve_auto and learned is not None:
            return learned
        return settings.night_reserve_pct

    def _learn_morning_gap(self, snapshot: SystemSnapshot, now: float) -> None:
        """Keep the planned PV takeover of the coming morning and measure the gap."""
        local_now = dt_util.now()
        learner = self.morning_gap
        consumption = snapshot.consumption_forecast
        if snapshot.pv_forecast is not None and consumption is not None and (
            learner.planned is None or local_now < learner.planned
        ):
            takeover = pv_takeover(local_now, snapshot.pv_forecast, consumption.total)
            if takeover is not None:
                learner.plan(takeover, consumption.energy_on_day(takeover.date()))
        learner.update(now, local_now, snapshot.pv_power_w, snapshot.total_consumption_w)

    def battery_priority_soc_pct(
        self, settings: ControlSettings, battery: BatteryGroup | None, consumption_factor: float = 1.0
    ) -> float:
        """Battery priority threshold in %: from the night consumption kept at
        the last PV takeover (times ``consumption_factor``, simulation) or set."""
        night = self.battery_priority_day.night_wh
        if settings.battery_priority_auto and battery is not None and night is not None:
            return priority_soc_pct(
                night * consumption_factor, battery.min_soc_pct, battery.capacity_wh, battery.charge_efficiency
            )
        return settings.battery_priority_soc_pct

    def _battery_priority_days(
        self,
        settings: ControlSettings,
        battery: BatteryGroup,
        wall_now: datetime,
        pv_hourly: dict[datetime, float],
        consumption: ConsumptionForecast | None,
    ) -> tuple[tuple[date, float], ...]:
        """Thresholds as the takeovers of today (while still to come, as the
        surplus hours of today follow it) and tomorrow will compute them from
        the forecasts now; a day without a surplus keeps the threshold in
        effect. Nothing without automatic."""
        if not settings.battery_priority_auto or consumption is None:
            return ()
        today = dt_util.as_local(wall_now).date()
        days = [today + timedelta(days=1)]
        if self.battery_priority_day.day != today:
            days.insert(0, today)
        night_consumption = self._night_consumption(consumption)
        result = []
        for day in days:
            night = night_energy_wh(day, pv_hourly, night_consumption)
            if night is not None:
                pct = priority_soc_pct(night, battery.min_soc_pct, battery.capacity_wh, battery.charge_efficiency)
                result.append((day, pct))
        return tuple(result)

    def _night_consumption(self, consumption: ConsumptionForecast) -> dict[datetime, float]:
        """Hourly consumption the batteries cover (see battery_priority): with the
        forced runs of the daily targets, without those of consumers on battery
        support never or automatic, and without the heat pump forecast while no
        heat pump has the battery support always."""
        grid_load, budget_load = self._support_loads()
        heat_pumps = [
            c for c in self.consumers if c.consumer_type is ConsumerType.HEAT_PUMP and c.included_in_meter
        ]
        heat_pump = (
            hourly(consumption.heat_pump)
            if heat_pumps and all(self.support_of(c.subentry_id) is not BatterySupport.ALWAYS for c in heat_pumps)
            else {}
        )
        return {
            hour: max(0.0, wh - grid_load.get(hour, 0.0) - budget_load.get(hour, 0.0) - heat_pump.get(hour, 0.0))
            for hour, wh in self._with_target_load(consumption.total).items()
        }

    def _update_battery_priority(self, snapshot: SystemSnapshot, now: float) -> None:
        """Compute the night consumption of the battery priority at today's PV
        takeover (checked at most every BATTERY_PRIORITY_CHECK_S)."""
        local_now = dt_util.now()
        day = self.battery_priority_day
        consumption = snapshot.consumption_forecast
        if (
            day.day == local_now.date()
            or snapshot.pv_forecast is None
            or consumption is None
            or (
                self._battery_priority_checked is not None
                and now - self._battery_priority_checked < BATTERY_PRIORITY_CHECK_S
            )
        ):
            return
        self._battery_priority_checked = now
        # The corrected forecast, as the day plan: this check runs before the plan.
        self._set_pv_correction(snapshot, local_now)
        day.update(local_now, hourly(self._pv_native(snapshot, local_now)), self._night_consumption(consumption))

    def _set_pv_correction(self, snapshot: SystemSnapshot, wall_now: datetime) -> None:
        """Correction of today's PV forecast by the production so far (into ``snapshot``)."""
        if snapshot.pv_forecast is None:
            return
        snapshot.pv_correction = pv_correction(snapshot.pv_forecast, wall_now, self._pv_today_wh)
        snapshot.pv_elapsed_share = pv_elapsed_share(snapshot.pv_forecast, wall_now)

    def grid_friendly_buffer_wh(
        self, settings: ControlSettings, pv_remaining_wh: float, consumption_wh: float
    ) -> float:
        """Buffer of grid friendly charging: learned PV overestimate of the rest
        of the day plus the learned consumption underestimate while PV is still
        produced (0 until learned), both reducing the surplus to charge from."""
        share = self.pv_overestimate[0]
        if settings.grid_friendly_buffer_auto and share is not None:
            consumption_share = self.consumption_underestimate[0] or 0.0
            return share * pv_remaining_wh + consumption_share * consumption_wh
        return settings.grid_friendly_buffer_kwh * 1000

    def secured_buffer_wh(
        self, settings: ControlSettings, pv_wh: float, consumption_wh: float
    ) -> float:
        """Buffer of charge secured and night discharge: PV too high plus
        consumption too low. While only one part is learned, the larger of it
        and the set buffer."""
        fixed = settings.charge_secured_buffer_kwh * 1000
        if not settings.charge_secured_buffer_auto:
            return fixed
        pv_share = self.pv_overestimate[0]
        consumption_share = self.consumption_underestimate[0]
        pv_part = None if pv_share is None else pv_share * pv_wh
        consumption_part = None if consumption_share is None else consumption_share * consumption_wh
        if pv_part is not None and consumption_part is not None:
            return pv_part + consumption_part
        learned = pv_part if pv_part is not None else consumption_part
        return fixed if learned is None else max(fixed, learned)

    def grid_target_w(self, settings: ControlSettings, *, charging: bool) -> float:
        learned = self.grid_targets.target_w(charging, settings.grid_targets_no_import)
        if settings.grid_targets_auto and learned is not None:
            return learned
        return settings.charge_grid_target_w if charging else settings.discharge_grid_target_w

    @property
    def learned_timing(self) -> tuple[float, float] | None:
        """(control interval, averaging window) from the smart meter, None until known."""
        return auto_timing(self.controller.meter.interval_s)

    @property
    def control_interval_s(self) -> float:
        timing = self.learned_timing
        if self.settings.timing_auto and timing is not None:
            return timing[0]
        return self.settings.control_interval_s

    @property
    def average_window_s(self) -> float:
        timing = self.learned_timing
        if self.settings.timing_auto and timing is not None:
            return timing[1]
        return self.settings.surplus_average_window_s

    def effective_consumer(self, consumer: ConsumerConfig) -> ConsumerConfig:
        """The consumer with its active phases (current control), its observed
        thermostat cycling and, if switched on, its learned power.

        On/off: the learned power replaces the nominal power. Power controlled:
        the learned power at full command becomes its nominal power, used for
        planning (forecast, daily target, feed-in cap); the maximum power it is
        commanded stays as configured, as its power varies (e.g. a heating
        element with the water temperature) and the batteries balance what it
        does not take.
        """
        if consumer.control_mode is ControlMode.CURRENT:
            consumer = consumer.with_phases(active_phases(self.hass, consumer))
        learner = self.consumer_learners.get(consumer.subentry_id)
        if learner is None:
            return consumer
        # Observed pauses of its own thermostat apply also without the learned values.
        if learner.thermostat_cycles and not consumer.thermostat_cycles:
            consumer = replace(consumer, thermostat_cycles=True)
        if consumer.subentry_id not in self.consumer_learning:
            return consumer
        nominal = learner.nominal_w
        if nominal is None:
            return consumer
        if not consumer.control_mode.on_off:
            nominal = max(nominal, consumer.min_power_w or 0)
        return replace(consumer, nominal_power_w=nominal)

    @staticmethod
    def _energy(series: dict[datetime, float] | None, start: datetime, end: datetime) -> float:
        return sum(wh for moment, wh in (series or {}).items() if start <= moment < end)

    def _rest_of_day_energy(self, snapshot: SystemSnapshot, wall_now: datetime) -> tuple[float, float]:
        """(PV, consumption) forecast from the current hour until midnight (Wh)."""
        start = dt_util.as_local(wall_now).replace(minute=0, second=0, microsecond=0)
        end = dt_util.start_of_local_day(dt_util.as_local(wall_now)) + timedelta(days=1)
        return self._forecast_energy(snapshot, start, end)

    def _consumption_while_pv_wh(self, snapshot: SystemSnapshot, wall_now: datetime) -> float:
        """Consumption forecast from the current hour until PV production ends today (Wh)."""
        consumption = snapshot.consumption_forecast
        if consumption is None or not snapshot.pv_forecast:
            return 0.0
        end = pv_end_today(self._pv_native(snapshot, wall_now), wall_now)
        if end is None:
            return 0.0
        start = dt_util.as_local(wall_now).replace(minute=0, second=0, microsecond=0)
        return self._energy(consumption.total, start, end)

    def _next_day_energy(self, snapshot: SystemSnapshot, wall_now: datetime) -> tuple[float, float]:
        """(PV, consumption) forecast of the next 24 hours (Wh)."""
        start = dt_util.as_local(wall_now).replace(minute=0, second=0, microsecond=0)
        return self._forecast_energy(snapshot, start, start + timedelta(days=1))

    def _forecast_energy(
        self, snapshot: SystemSnapshot, start: datetime, end: datetime
    ) -> tuple[float, float]:
        consumption = snapshot.consumption_forecast
        pv = (
            self._energy(self._pv_native(snapshot, dt_util.now()), start, end)
            if snapshot.pv_forecast
            else 0.0
        )
        return pv, self._energy(consumption.total if consumption else None, start, end)

    def _learn_grid_target(
        self,
        snapshot: SystemSnapshot,
        allocation: Allocation,
        battery: BatteryGroup | None,
        settings: ControlSettings,
        max_export_w: float,
        now: float | None = None,
    ) -> None:
        """Sample the grid deviation while the batteries control the grid (active mode).

        The deviation is taken from the filtered grid power the control follows
        and from the target the batteries really aim at: the maximum grid export
        while discharging lowers the discharge target, and grid friendly
        charging holds the batteries back on purpose (not sampled).
        """
        grid = snapshot.grid_power_filtered_w
        if (
            grid is None
            or battery is None
            or settings.operating_mode is not OperatingMode.ACTIVE
            or self.controller.status is not ControlStatus.ACTIVE
        ):
            return
        power = allocation.battery_power_w
        # Not at a limit, otherwise the batteries cannot correct the deviation.
        if allocation.strategy in (Strategy.BATTERY_PRIORITY, Strategy.SHARED):
            if 50 < power < 0.9 * battery.max_charge_w:
                self.grid_targets.add(True, grid, self.grid_target_w(settings, charging=True), now)
        elif allocation.strategy is Strategy.SELF_CONSUMPTION:
            if -0.9 * battery.max_discharge_w < power < -50:
                target = min(self.grid_target_w(settings, charging=False), max_export_w)
                self.grid_targets.add(False, grid, target, now)

    def forecast_plan(
        self,
        snapshot: SystemSnapshot,
        battery: BatteryGroup | None,
        wall_now: datetime,
        load: float | None,
        settings: ControlSettings,
        balancing_wh: float = 0.0,
        power_w: tuple[float, float] | None = None,
        tariff: Tariff | None = None,
        background: bool = False,
        consumption_factor: float = 1.0,
    ) -> ForecastPlan:
        """Plans from the forecasts with ``settings``: feed-in limit, feed-in
        cap, peak shaving and the SoC projection with the day plans.

        Used for the real planning and, with other settings, battery,
        forecasts and ``tariff`` (instead of the current one), for the
        simulation. ``power_w`` replaces the charge and discharge power of the
        batteries for the feed-in cap; ``consumption_factor`` is the change of
        the consumption forecast in the simulation (for the night consumption
        kept for today's battery priority).
        """
        result = ForecastPlan()
        consumption = snapshot.consumption_forecast
        pv_forecast = (
            self._pv_native(snapshot, wall_now) if snapshot.pv_forecast is not None else None
        )
        cap = self._feed_in_cap(snapshot, battery, wall_now, settings, power_w, live=background and tariff is None)
        result.cap = cap
        if not settings.grid_friendly_charging:
            result.feed_in_limit_reason = "disabled"
        elif self.bad_weather.active(wall_now):
            result.feed_in_limit_reason = "bad_weather"
        elif battery is None or pv_forecast is None:
            result.feed_in_limit_reason = "no_forecast"
        else:
            surplus = remaining_surplus(
                pv_forecast, consumption.total if consumption else None, load, wall_now
            )
            result.feed_in_limit_w = feed_in_limit(
                surplus,
                battery.energy_to_full_wh
                + self.grid_friendly_buffer_wh(
                    settings,
                    remaining_pv_wh(pv_forecast, wall_now),
                    self._consumption_while_pv_wh(snapshot, wall_now),
                )
                + balancing_wh,
                battery.max_charge_w,
            )
            result.feed_in_limit_reason = (
                "not_enough_surplus" if result.feed_in_limit_w is None else None
            )
            if cap is not None and result.feed_in_limit_w is not None:
                result.feed_in_limit_w = min(result.feed_in_limit_w, cap.limit_w)
        pv_hourly = hourly(pv_forecast) if pv_forecast is not None else None
        consumption_hourly = self._with_target_load(consumption.total) if consumption else None
        own = self._own_pv_batteries(snapshot, wall_now)
        (
            result.peak_threshold_pct,
            result.peak_limit_w,
            result.peak_threshold_full,
            result.peak_economic_fallback,
            result.peak_expected_pct,
        ) = self._peak_shaving(
            battery, wall_now, pv_hourly, consumption_hourly, settings, own, tariff, background and tariff is None
        )
        if background and tariff is None and battery is not None and settings.peak_shaving:
            result.peak_threshold_pct = self._threshold_with_due_runs(result.peak_threshold_pct, battery, snapshot)
        if pv_forecast is None:
            return result
        if battery is not None:
            result.battery_priority_pct = self.battery_priority_soc_pct(settings, battery, consumption_factor)
            priority_days = self._battery_priority_days(settings, battery, wall_now, pv_hourly, consumption)
            result.battery_priority_tomorrow_pct = dict(priority_days).get(
                dt_util.as_local(wall_now).date() + timedelta(days=1)
            )
            projection_settings = ProjectionSettings(
                    grid_friendly_charging=settings.grid_friendly_charging,
                    # Like the feed-in limit: only with grid friendly charging.
                    charge_buffer_wh=(
                        self.grid_friendly_buffer_wh(
                            settings,
                            remaining_pv_wh(pv_forecast, wall_now),
                            self._consumption_while_pv_wh(snapshot, wall_now),
                        )
                        if settings.grid_friendly_charging
                        else 0.0
                    ),
                    night_buffer_wh=self.secured_buffer_wh(
                        settings, *self._next_day_energy(snapshot, wall_now)
                    ),
                    peak_shaving=settings.peak_shaving,
                    peak_shaving_grid_limit_w=result.peak_limit_w,
                    peak_shaving_soc_threshold_pct=result.peak_threshold_pct,
                    night_discharge=settings.night_discharge,
                    night_reserve_pct=self.night_reserve_pct(settings),
                    discharge_max_grid_export_w=settings.discharge_max_grid_export_w,
                    bad_weather_until=self.bad_weather.until,
                    battery_priority_soc_pct=result.battery_priority_pct,
                    battery_priority_days=priority_days,
                )
            grid_load, budget_load = self._support_loads()
            until = (
                next_refill(
                    wall_now,
                    pv_hourly,
                    consumption_hourly,
                    (battery.full_soc_pct - battery.min_soc_pct) / 100 * battery.capacity_wh
                    / (battery.charge_efficiency or 1.0),
                    battery.max_charge_w,
                )
                if consumption_hourly
                else None
            )
            if settings.peak_shaving and settings.peak_grid_charge and consumption_hourly:
                result.peak_charge, result.peak_charge_limit_w, result.peak_charge_eager = self._peak_charge(
                    battery, wall_now, pv_forecast, consumption_hourly,
                    result.peak_threshold_pct, result.peak_limit_w, tariff,
                    settings.peak_shaving_mode is not PeakShavingMode.MANUAL, result.peak_expected_pct,
                    live=background and tariff is None,
                )
            if settings.price_control and consumption_hourly:
                # Below the peak shaving threshold the batteries only cover
                # peaks: the price plans cannot count on that energy for the house.
                price_floor = result.peak_threshold_pct if settings.peak_shaving else None
                result.grid_charge = self._grid_charge(
                    battery, wall_now, pv_forecast, pv_hourly, consumption_hourly, grid_load, until, settings,
                    result.peak_limit_w, cap, tariff, background,
                    own=own, floor_pct=price_floor,
                )
                if result.grid_charge is None:
                    result.price_hold = self._price_hold(
                        battery, wall_now, pv_forecast, consumption_hourly, grid_load, until, settings, tariff,
                        price_floor,
                    )
                limits = (result.grid_charge or result.price_hold)
                if limits is not None:
                    # Beyond the allowed discharge the grid covers the deficit.
                    grid_load = {
                        **grid_load,
                        **{
                            hour: max(0.0, consumption_hourly.get(hour, 0.0) - (pv_hourly or {}).get(hour, 0.0) - limit)
                            for hour, limit in limits.hourly_limits_w.items()
                        },
                    }
            if consumption_hourly and any(
                self.support_of(c.subentry_id) is BatterySupport.AUTO for c in self.consumers
            ):
                result.support_budget_wh = self._support_budget(
                    snapshot,
                    battery,
                    wall_now,
                    load,
                    pv_hourly,
                    consumption_hourly,
                    grid_load,
                    budget_load,
                    until,
                    settings,
                    replace(projection_settings, night_discharge=False),
                    result.feed_in_limit_w,
                    balancing_wh,
                    cap,
                )
            result.projection = project_soc(
                wall_now,
                battery,
                pv_hourly,
                consumption_hourly,
                load,
                projection_settings,
                result.feed_in_limit_w,
                balancing_wh,
                cap,
                self.target_demands,
                grid_load=grid_load,
                budget_load=budget_load,
                budget_wh=result.support_budget_wh,
                budget_until=until,
                grid_charge=_with_peak_charge(
                    result.grid_charge.hourly_charge_w if result.grid_charge else None, result.peak_charge
                ),
                battery_export=result.grid_charge.hourly_export_w if result.grid_charge else None,
                charge_caps=result.grid_charge.hourly_caps_w if result.grid_charge else None,
                night_keep=_price_keep(result.grid_charge, result.price_hold, battery),
                own=own,
                fine_load=self._fine_load(consumption_hourly),
                discharge_limits=kept.hourly_limits_w if (kept := result.grid_charge or result.price_hold) else None,
                grid_charge_half=_charge_halves(result.grid_charge, result.peak_charge),
            )
        pv_power = power_lookup(self._pv_native(snapshot, wall_now))
        result.day_plan = self._day_plan(
            pv_hourly,
            consumption_hourly,
            result.projection,
            wall_now,
            cap=cap,
            pv_power=pv_power,
            battery=battery,
            target_load=self.target_load,
            target_half=self.target_load_half,
            grid_charge=result.grid_charge,
        )
        result.day_plan_tomorrow = self._day_plan(
            pv_hourly,
            consumption_hourly,
            result.projection,
            wall_now,
            day_offset=1,
            cap=cap,
            pv_power=pv_power,
            battery=battery,
            target_load=self.target_load,
            target_half=self.target_load_half,
            grid_charge=result.grid_charge,
        )
        return result

    def support_of(self, subentry_id: str) -> BatterySupport:
        """Battery support of a consumer; a wallbox defaults to automatic."""
        if (support := self.battery_support.get(subentry_id)) is not None:
            return support
        consumer = next((c for c in self.consumers if c.subentry_id == subentry_id), None)
        if consumer is not None and consumer.consumer_type is ConsumerType.WALLBOX:
            return BatterySupport.AUTO
        return BatterySupport.ALWAYS

    def consumer_current(self, consumer: ConsumerConfig, power_w: float) -> tuple[int, int] | None:
        """(amperes, phases) a current controlled consumer gets for ``power_w``."""
        if consumer.control_mode is not ControlMode.CURRENT:
            return None
        phases = active_phases(self.hass, consumer)
        return amps_for(power_w, consumer.voltage_v, phases), phases

    def _update_unsupported(self, snapshot: SystemSnapshot, beyond_w: Mapping[str, float]) -> float:
        """Consumers the batteries must not cover right now (see battery_support).

        Sets ``unsupported`` and returns the measured power of those SLEMS does
        not control right now (blocked, control off, measured only or running
        on its own), and what those it controls draw beyond their command
        (``beyond_w``, see controller.consumer_power_counted).
        """
        unsupported: set[str] = set()
        measured_w = 0.0
        for consumer in self.consumers:
            subentry_id = consumer.subentry_id
            support = self.support_of(subentry_id)
            if not consumer.included_in_meter or support is BatterySupport.ALWAYS:
                continue
            if support is BatterySupport.AUTO and self.support_budget.available:
                continue
            # A forced run with the source "battery" may use the batteries.
            state = self.target_states.get(subentry_id)
            if (
                state is not None
                and state.mode in (TargetMode.FORCED, TargetMode.WINDOW, TargetMode.PLANNED)
                and self.consumer_targets[subentry_id].source is TargetSource.BATTERY
            ):
                continue
            unsupported.add(subentry_id)
            if not snapshot.is_controllable_now(subentry_id):
                measured = snapshot.consumers.get(subentry_id)
                measured_w += max(0.0, (measured.power_w or 0.0) if measured else 0.0)
            else:
                measured_w += max(0.0, beyond_w.get(subentry_id, 0.0))
        self.unsupported = frozenset(unsupported)
        return measured_w

    def _price_hold(
        self,
        battery: BatteryGroup,
        wall_now: datetime,
        pv_forecast: PvForecast | None,
        consumption_hourly: Mapping[datetime, float],
        grid_load: Mapping[datetime, float],
        until: datetime | None,
        settings: ControlSettings,
        tariff: Tariff | None = None,
        floor_pct: float | None = None,
    ) -> PriceHold | None:
        """Quarter hours in which the batteries keep their energy for more expensive
        ones. ``floor_pct``: the state of charge down to which they cover the
        house (the peak shaving threshold, below it only peaks)."""
        if until is None:
            return None
        prices = self._import_prices(wall_now, until, tariff=tariff)
        if prices is None:
            return None
        deficits = {
            start: max(0.0, wh)
            for start, wh in _quarter_nets(wall_now, until, pv_forecast, consumption_hourly, grid_load).items()
        }
        stored = battery.soc_pct / 100 * battery.capacity_wh
        floor = max(battery.min_soc_pct, floor_pct or 0.0) / 100 * battery.capacity_wh
        usable = max(0.0, stored - floor) * (battery.charge_efficiency or 1.0)
        return plan_price_hold(wall_now, usable, deficits, prices, until, settings.price_min_gain_ct)

    def _grid_charge(
        self,
        battery: BatteryGroup,
        wall_now: datetime,
        pv_forecast: PvForecast | None,
        pv_hourly: Mapping[datetime, float] | None,
        consumption_hourly: Mapping[datetime, float],
        grid_load: Mapping[datetime, float],
        until: datetime | None,
        settings: ControlSettings,
        peak_limit_w: float,
        cap: CapPlan | None,
        tariff: Tariff | None = None,
        background: bool = False,
        own: Sequence[OwnPvBattery] = (),
        floor_pct: float | None = None,
    ) -> GridChargePlan | None:
        """Price plan of the batteries (see grid_charge).

        ``floor_pct``: the state of charge down to which the batteries cover
        the house (the peak shaving threshold, below it only peaks).

        Until the refill (a day whose PV surplus fills the batteries, see
        next_refill) or the last known price; smaller PV surpluses before are
        part of the plan. With a negative import or feed-in price ahead the
        plan goes on until the last known price: it keeps room for the PV
        surplus of the negative hours (feeding in before at a positive price)
        and charges from the grid when the import price is negative. Not into
        the space the feed-in cap needs.
        """
        local_now = dt_util.as_local(wall_now)
        # Whole hours, so the prices are computed once per quarter hour.
        horizon = local_now.replace(minute=0, second=0, microsecond=0) + MAX_GRID_CHARGE_HORIZON
        prices = self._import_prices(wall_now, horizon, tariff=tariff)
        if prices is None:
            if background:
                self._grid_charge_last = None
            return None
        credits = self._import_prices(wall_now, horizon, Side.EXPORT, tariff=tariff) or {}
        # Only known negative prices plan for them; the estimates are means of past days.
        negative = any(
            v is not None and v < 0
            for v in [
                *(self._import_prices(wall_now, horizon, estimate=False, tariff=tariff) or {}).values(),
                *(self._import_prices(wall_now, horizon, Side.EXPORT, estimate=False, tariff=tariff) or {}).values(),
            ]
        )
        # A credit that follows the market price: the surplus hours are part
        # of the plan (room kept for the hours with a lower credit).
        surplus = self.battery_export_effective(tariff)
        if not (negative or surplus):
            if not (settings.grid_charge or settings.battery_export):
                if background:
                    self._grid_charge_last = None
                return None
            horizon = min(until, horizon) if until is not None else horizon
        if negative or surplus:
            until = None
        nets = _quarter_nets(wall_now, horizon, pv_forecast, consumption_hourly, grid_load)
        capacity = battery.capacity_wh
        wear = self._wear_ct()
        # Batteries with own PV and without an input do not charge from the grid.
        grid_power = (
            max(0.0, battery.max_charge_w - sum(b.max_charge_w for b in own)) if settings.grid_charge else 0.0
        )
        own_room_wh = sum(max(0.0, b.full_wh - b.stored_wh) for b in own)
        import_limit = peak_limit_w if settings.peak_shaving else math.inf
        if settings.grid_import_max_w > 0:
            import_limit = min(import_limit, settings.grid_import_max_w)
        # With a power price the import limit of the plan is chosen: this
        # month's peak, or more where that pays (see choose_import_limit).
        peak = self.peak_state(tariff=tariff)
        price = self._current_power_price(local_now.date(), tariff) if peak is not None else None
        days_left = _days_left_in_month(local_now)
        # Whole per cent: the threshold moves a little with every forecast, the
        # plan is kept while its inputs stay the same.
        floor_wh = max(battery.min_soc_pct, math.ceil(floor_pct or 0.0)) / 100 * battery.capacity_wh
        day_start = dt_util.start_of_local_day(local_now) + timedelta(days=1)
        tomorrow = sum(
            wh for start, wh in consumption_hourly.items() if day_start <= start < day_start + timedelta(days=1)
        )
        charge_battery = ChargeBattery(
            capacity_wh=capacity,
            stored_wh=battery.soc_pct / 100 * capacity,
            floor_wh=floor_wh,
            grid_max_wh=min(
                min(settings.grid_charge_max_soc_pct, battery.full_soc_pct) / 100 * capacity,
                battery.full_soc_pct / 100 * capacity - cap.space_needed_at(horizon)
                if cap is not None
                else math.inf,
                battery.full_soc_pct / 100 * capacity - own_room_wh,
            ),
            max_charge_w=battery.max_charge_w,
            max_discharge_w=battery.max_discharge_w,
            efficiency=battery.charge_efficiency or 1.0,
            wear_ct=wear,
            full_wh=battery.full_soc_pct / 100 * capacity,
            grid_charge_w=grid_power,
        )
        # Not below the morning reserve (as the night discharge).
        export_floor = floor_wh + self.night_reserve_pct(settings) / 100 * tomorrow
        export_max = min(settings.discharge_max_grid_export_w, cap.limit_w if cap is not None else math.inf)
        # The plan takes a noticeable time: made again for a new quarter hour,
        # a step of the stored energy, other settings or at least every minute.
        step = max(GRID_CHARGE_STEP_WH, capacity / 100)
        key = (
            slot_start(local_now),
            _plan_key_battery(charge_battery, step),
            until,
            settings.price_min_gain_ct,
            import_limit,
            None
            if peak is None
            else (round(peak.limit_w), round(peak.billed_kw, 2), int(days_left), settings.price_raise_peak),
            round(export_floor / step),
            export_max,
            settings.battery_export,
            tuple(sorted(grid_load.items())),
            self.market_prices.last_update,
            None if tariff is None else (tariff.items, tuple(sorted(tariff.vat_pct.items()))),
        )
        monotonic = time.monotonic()
        cached = self._grid_charge_cache.get(key)
        if cached is not None and cached[0] > monotonic:
            if background:
                self._grid_charge_last = cached[1]
            return cached[1]
        grid_loads = {
            start: grid_load.get(start.replace(minute=0), 0.0) * (QUARTER / timedelta(hours=1)) for start in nets
        }

        def plan_for(limit_w: float) -> GridChargePlan | None:
            """The plan importing up to ``limit_w`` (infinite: no power price)."""
            return plan_grid_charge(
                wall_now,
                charge_battery,
                nets,
                prices,
                until,
                settings.price_min_gain_ct,
                import_limit_w=min(import_limit, limit_w),
                export_prices=credits,
                export_floor_wh=export_floor,
                export_max_w=export_max,
                battery_export=settings.battery_export,
                grid_loads=grid_loads,
                hold_limit_w=limit_w,
            )

        if peak is None or price is None:
            plan_args = partial(plan_for, math.inf)
        elif not settings.price_raise_peak:
            plan_args = partial(plan_for, peak.limit_w)
        else:

            def extra_cost(limit_w: float) -> float:
                billed = max(peak.billed_kw, price.base.billed_kw((limit_w + POWER_BUFFER_W) / 1000))
                return price.cost(billed) - peak.cost

            day_share = self._raise_day_share(
                local_now, tariff, charge_battery.efficiency, wear + settings.price_min_gain_ct
            )
            month_peak_w = peak.limit_w
            # The limits are compared once per quarter hour (several plans);
            # in between only the plan with the chosen limit is made again.
            choice_key = (
                slot_start(local_now), round(month_peak_w), round(peak.billed_kw, 2), int(days_left),
                self.market_prices.last_update, settings.price_min_gain_ct, settings.grid_charge,
                settings.battery_export, import_limit, floor_wh, round(day_share, 2),
            )
            kept = self._raise_choice if background and tariff is None else None

            def chosen() -> GridChargePlan | None:
                if kept is not None and kept[0] == choice_key:
                    plan = plan_for(kept[1] or month_peak_w)
                    return replace(plan, raised_limit_w=kept[1], raised_gain=kept[2]) if plan and kept[1] else plan
                # Up to what the batteries add to or take off the import.
                plan = choose_import_limit(
                    plan_for, wall_now, month_peak_w, import_limit, extra_cost, days_left,
                    max(grid_power, battery.max_discharge_w), day_share,
                )
                if background and tariff is None:
                    self._raise_choice = (
                        choice_key, plan.raised_limit_w if plan else None, plan.raised_gain if plan else None
                    )
                return plan

            plan_args = chosen
        if not background:
            started = time.perf_counter()
            plan = plan_args()
            self._store_grid_charge(key, plan, time.perf_counter() - started, len(nets))
            return plan
        # Computed in the executor (up to about a second on a slow host); the
        # control goes on with the last plan meanwhile.
        if self._grid_charge_task is None:
            self._grid_charge_task = self.config_entry.async_create_background_task(
                self.hass, self._async_grid_charge(key, plan_args, len(nets)), "slems price plan"
            )
        return self._grid_charge_last

    def _raise_day_share(
        self, local_now: datetime, tariff: Tariff | None, efficiency: float, cost_ct: float
    ) -> float:
        """Share of the days left today's saving of the price plan counts for,
        learned from the import prices of the last days (see
        grid_charge.raise_day_share); kept per day and price update. ``tariff``:
        instead of the current one (the simulation), not kept."""
        key = (local_now.date(), self.market_prices.last_update, round(efficiency, 3), round(cost_ct, 2))
        if tariff is None and self._raise_share is not None and self._raise_share[0] == key:
            return self._raise_share[1]
        current = tariff
        if current is None:
            current = next(iter(configured_tariffs(self.config_entry).values()), None)
        if current is None:
            return RAISE_DAY_SHARE
        today = dt_util.start_of_local_day(local_now)
        prices = period_import_prices(
            current, self.market_prices, today - timedelta(days=RAISE_HISTORY_DAYS), today + timedelta(days=1),
            period=timedelta(hours=1),
        )
        days: dict[date, list[float]] = {}
        incomplete: set[date] = set()
        for start, value in prices.items():
            if value is None:
                incomplete.add(start.date())
            else:
                days.setdefault(start.date(), []).append(value)
        share = raise_day_share(
            [values for day, values in days.items() if day != today.date() and day not in incomplete],
            days.get(today.date(), []) if today.date() not in incomplete else [],
            efficiency,
            cost_ct,
        )
        if tariff is None:
            self._raise_share = (key, share)
        return share

    def _peak_charge(
        self,
        battery: BatteryGroup,
        wall_now: datetime,
        pv_forecast: PvForecast | None,
        consumption_hourly: Mapping[datetime, float],
        threshold_pct: float,
        limit_w: float,
        tariff: Tariff | None = None,
        cushion: bool = True,
        expected_pct: float | None = None,
        live: bool = False,
    ) -> tuple[dict[datetime, float], dict[datetime, float], set[datetime]]:
        """Charging from the grid up to the peak shaving threshold, the import it
        may reach per quarter hour (see peak_charge.staged_peak_charge) and the
        quarter hours with all the room below the month's peak (see
        peak_charge.eager_quarters); only with a power price. ``tariff``:
        instead of the current one (the simulation); ``cushion``: the
        threshold holds the cushion for an unexpected peak (not in the manual
        mode); ``expected_pct``: the share the bad day needs above the limit,
        the only part that may raise the month's peak (None: all); ``live``:
        the plan of the control, which keeps the hysteresis and logs (not a
        simulation)."""
        profile = self.forecaster.peak_profile
        peak = self.peak_state(tariff=tariff)
        if peak is None or profile is None or profile.is_empty:
            return {}, {}, set()
        local_now = dt_util.as_local(wall_now)
        horizon = local_now + MAX_GRID_CHARGE_HORIZON
        # The whole import counts against the month's peak, also the forced
        # runs the batteries do not cover (see _support_loads).
        nets = _quarter_nets(wall_now, horizon, pv_forecast, consumption_hourly, {})
        first = slot_start(local_now)
        # Until the next quarter hour with a peak on the worst day, which the
        # threshold covers (in one: the current quarter hour).
        worst = profile.with_worst_day()
        deadline = horizon
        for start in sorted(nets):
            if worst.energy_above(start.hour, limit_w) > 0:
                deadline = max(start, first + QUARTER)
                break
        # The bad day's first peak, which the economic calculation counts on.
        bad = profile.with_quantile()
        bad_deadline = next(
            (max(start, first + QUARTER) for start in sorted(nets) if bad.energy_above(start.hour, limit_w) > 0),
            horizon,
        )
        efficiency = battery.charge_efficiency or 1.0
        capacity = battery.capacity_wh / 100
        stored = battery.soc_pct * capacity
        missing = max(0.0, threshold_pct * capacity - stored)
        active = charging_active(missing, battery.capacity_wh, live and self._peak_charge_active)
        if live:
            self._peak_charge_active = active
        cushion_top = battery.min_soc_pct * capacity + (
            peak_cushion_wh(battery.max_discharge_w, peak.interval_s) / efficiency if cushion else 0.0
        )
        # A PV surplus before the peak charges the batteries anyway.
        surplus = sum(-wh for start, wh in nets.items() if start < deadline and wh < 0) * efficiency
        cushion_missing, peak_missing, above_wh = missing_parts(
            stored,
            threshold_pct * capacity if active else stored,
            cushion_top,
            surplus,
            None if expected_pct is None else expected_pct * capacity,
        )
        if not active:
            missing = 0.0
        if bad_deadline <= first + QUARTER:
            # The peak is expected now: charging above the month's peak would add to it.
            above_wh = 0.0
        # Batteries with own PV and without an input do not charge from the grid.
        own = self._own_pv_batteries(self.data, wall_now) if self.data is not None else []
        charge_w = max(0.0, battery.max_charge_w - sum(b.max_charge_w for b in own))
        prices = self._import_prices(wall_now, horizon, tariff=tariff) or {}
        plan, limits = staged_peak_charge(
            wall_now, cushion_missing, peak_missing, efficiency, charge_w, nets, peak.limit_w, limit_w,
            prices, deadline, horizon, above_wh, bad_deadline,
        )
        # A few Wh left over (the PV surplus before the peak nearly covers
        # what is missing) are no charge: the plan came and went every few seconds.
        if sum(plan.values()) * QUARTER_H < PEAK_CHARGE_MIN_WH:
            plan, limits = {}, {}
        free_w = min(peak.limit_w, limit_w)
        eager = eager_quarters(nets, plan, limits, prices, free_w, max([deadline, *(s + QUARTER for s in plan)]))
        limits = {**{start: free_w for start in eager}, **limits}
        planned = bool(plan)
        if live and planned != self._peak_charge_planned:
            _LOGGER.debug(
                "Peak shaving charge from the grid %s: %.0f Wh missing to %.1f %% (cushion %.0f Wh, "
                "bad day %s Wh), before %s, below the month's peak %.0f W, above it up to %.0f W: %s",
                "planned" if planned else "not needed", missing, threshold_pct, cushion_missing,
                None if above_wh is None else round(above_wh), deadline.isoformat(), peak.limit_w, limit_w,
                {
                    start.strftime("%H:%M") + ("+" if limits[start] > peak.limit_w else ""): round(power)
                    for start, power in sorted(plan.items())
                },
            )
            self._peak_charge_planned = planned
        return plan, limits, eager

    def _wear_ct(self) -> float:
        """Wear costs per kWh of the enabled batteries (ct, weighted by capacity)."""
        enabled = [b for b in self.batteries if b.enabled]
        weights = [b.driver.capabilities.capacity_wh or 1.0 for b in enabled]
        if not enabled:
            return 0.0
        return sum(b.wear.ct_per_kwh * w for b, w in zip(enabled, weights, strict=True)) / sum(weights)

    async def _async_grid_charge(self, key: tuple, plan_args: partial, periods: int) -> None:
        """Make the price plan in the executor and start a control cycle with it."""
        try:
            started = time.perf_counter()
            plan = await self.hass.async_add_executor_job(plan_args)
            self._store_grid_charge(key, plan, time.perf_counter() - started, periods)
            self._grid_charge_last = plan
        finally:
            self._grid_charge_task = None
        self.controller.request()

    def _store_grid_charge(self, key: tuple, plan: GridChargePlan | None, seconds: float, periods: int) -> None:
        self.grid_charge_timing.add(seconds, periods)
        monotonic = time.monotonic()
        self._grid_charge_cache = {
            k: v for k, v in self._grid_charge_cache.items() if v[0] > monotonic
        }
        self._grid_charge_cache[key] = (monotonic + GRID_CHARGE_REPLAN_S, plan)

    def backtest_battery(
        self, settings: ControlSettings | None = None, group: BatteryGroup | None = None
    ) -> BacktestBattery | None:
        """The batteries and price settings for the backtest of the price aware
        control; ``settings`` / ``group``: other ones (simulation) instead of the real."""
        snapshot = self.data
        battery = group or (self._battery_group(snapshot, planning=True) if snapshot is not None else None)
        if battery is None:
            return None
        settings = settings or self.settings
        capacity = battery.capacity_wh
        enabled = [b for b in self.batteries if b.enabled]
        weights = [b.driver.capabilities.capacity_wh or 1.0 for b in enabled]
        # Batteries with own PV and without an input take no AC power.
        own = self._own_pv_batteries(snapshot, dt_util.now()) if snapshot is not None else []
        max_charge = max(0.0, battery.max_charge_w - sum(b.max_charge_w for b in own))
        return BacktestBattery(
            capacity_wh=capacity,
            min_wh=battery.min_soc_pct / 100 * capacity,
            full_wh=battery.full_soc_pct / 100 * capacity,
            max_charge_w=max_charge,
            max_discharge_w=battery.max_discharge_w,
            efficiency=battery.charge_efficiency or 1.0,
            wear_ct=sum(b.wear.ct_per_kwh * w for b, w in zip(enabled, weights, strict=True)) / sum(weights)
            if enabled
            else 0.0,
            grid_charge=settings.grid_charge,
            grid_max_wh=min(settings.grid_charge_max_soc_pct, battery.full_soc_pct) / 100 * capacity,
            battery_export=settings.battery_export,
            export_max_w=min(
                settings.discharge_max_grid_export_w,
                settings.feed_in_cap_limit_w if settings.feed_in_cap else math.inf,
            ),
        )

    def battery_export_effective(self, tariff: Tariff | None = None) -> bool:
        """Whether the feed-in credit of ``tariff`` (default: the current one)
        changes over the day (market price)."""
        if tariff is None:
            tariffs = configured_tariffs(self.config_entry)
            if not tariffs:
                return False
            tariff = next(iter(tariffs.values()))
        return any(item.side is Side.EXPORT and item.unit is Unit.SPOT for item in tariff.items)

    def history_sources(self) -> ForecastSources:
        """Statistic ids of house consumption and PV (as the consumption forecast uses them)."""
        return self._forecast_sources()

    def _import_prices(
        self,
        wall_now: datetime,
        until: datetime,
        side: Side = Side.IMPORT,
        *,
        estimate: bool = True,
        tariff: Tariff | None = None,
    ) -> dict[datetime, float | None] | None:
        """Import price (or feed-in credit) per quarter hour with the current
        tariff, after the last known market price estimated (see
        market_prices.estimate_prices), kept per quarter hour; None without tariff.
        With ``tariff`` (the simulation) its prices, not kept."""
        if tariff is not None:
            return period_import_prices(tariff, self.market_prices, wall_now, until, side, estimate=estimate)
        tariffs = configured_tariffs(self.config_entry)
        if not tariffs:
            return None
        stamp = int(wall_now.timestamp())
        key = (stamp - stamp % 900, until, self.market_prices.last_update)
        cached = self._import_price_cache.get((side, estimate))
        if cached is None or cached[0] != key:
            prices = period_import_prices(
                next(iter(tariffs.values())), self.market_prices, wall_now, until, side, estimate=estimate
            )
            cached = self._import_price_cache[(side, estimate)] = (key, prices)
        return cached[1]

    def _support_loads(self) -> tuple[dict[datetime, float], dict[datetime, float]]:
        """Forced runs (source "grid") of consumers on battery support never / automatic."""
        grid: dict[datetime, float] = {}
        auto: dict[datetime, float] = {}
        for subentry_id, load in self.target_load_grid.items():
            target = {BatterySupport.NEVER: grid, BatterySupport.AUTO: auto}.get(
                self.support_of(subentry_id)
            )
            if target is None:
                continue
            for hour, wh in load.items():
                target[hour] = target.get(hour, 0.0) + wh
        return grid, auto

    def _support_budget(
        self,
        snapshot: SystemSnapshot,
        battery: BatteryGroup,
        wall_now: datetime,
        load: float | None,
        pv_hourly: dict[datetime, float],
        consumption_hourly: dict[datetime, float],
        grid_load: dict[datetime, float],
        budget_load: dict[datetime, float],
        until: datetime | None,
        settings: ControlSettings,
        projection_settings: ProjectionSettings,
        feed_in_limit_w: float | None,
        balancing_wh: float,
        cap: CapPlan | None,
    ) -> float:
        """Energy the batteries can spare for consumers on "automatic" (see battery_support)."""
        # The house without the loads the budget is for (and without the ones
        # the grid covers anyway), without night discharge.
        house = {
            hour: wh - grid_load.get(hour, 0.0) - budget_load.get(hour, 0.0)
            for hour, wh in consumption_hourly.items()
        }
        projection = project_soc(
            wall_now,
            battery,
            pv_hourly,
            house,
            load,
            projection_settings,
            feed_in_limit_w,
            balancing_wh,
            cap,
            self.target_demands,
            own=self._own_pv_batteries(snapshot, wall_now),
        )
        capacity = battery.capacity_wh
        floor = battery.min_soc_pct / 100 * capacity
        if settings.peak_shaving:
            floor = max(floor, projection_settings.peak_shaving_soc_threshold_pct / 100 * capacity)
        refill_day = dt_util.as_local(until).date() if until is not None else None
        day_consumption = sum(
            wh for hour, wh in consumption_hourly.items() if dt_util.as_local(hour).date() == refill_day
        )
        floor += self.night_reserve_pct(settings) / 100 * day_consumption
        floor += self.secured_buffer_wh(settings, *self._next_day_energy(snapshot, wall_now))
        return support_budget_wh(
            battery.soc_pct / 100 * capacity, projection.soc_pct, capacity, until, floor
        )

    @staticmethod
    def _pv_native(snapshot: SystemSnapshot, wall_now: datetime) -> PvForecast:
        """PV forecast in its own periods; today corrected (weighted), tomorrow raw."""
        return corrected_forecast(
            snapshot.pv_forecast or {}, wall_now, snapshot.pv_correction, snapshot.pv_elapsed_share
        )

    def _feed_in_cap(
        self,
        snapshot: SystemSnapshot,
        battery: BatteryGroup | None,
        wall_now: datetime,
        settings: ControlSettings,
        power_w: tuple[float, float] | None = None,
        *,
        live: bool = False,
    ) -> CapPlan | None:
        """Plan of the feed-in cap; also sets the buffer in effect in ``snapshot``.

        ``live``: the plan of the control, which keeps the hysteresis (not a
        simulation)."""
        snapshot.feed_in_cap_buffer_pct = None
        snapshot.feed_in_cap_buffer_source = None
        snapshot.feed_in_cap_buffer_days = 0
        consumption = snapshot.consumption_forecast
        if (
            not settings.feed_in_cap
            or battery is None
            or snapshot.pv_forecast is None
            or consumption is None
        ):
            return None
        buffer_pct = settings.feed_in_cap_buffer_pct
        pv_factor = 1.0
        source = "manual"
        if settings.feed_in_cap_auto_buffer:
            learned, days = auto_buffer(self.pv_accuracy.days)
            snapshot.feed_in_cap_buffer_days = days
            if learned is not None:
                # The learned underestimation raises the PV forecast instead.
                pv_factor, buffer_pct, source = 1 + learned, learned * 100, "auto"
        snapshot.feed_in_cap_buffer_pct = buffer_pct
        snapshot.feed_in_cap_buffer_source = source
        pv = self._pv_native(snapshot, wall_now)
        charge_w = discharge_w = 0.0
        for runtime in self.batteries if power_w is None else ():
            telemetry = snapshot.batteries.get(runtime.subentry_id)
            if runtime.plannable and telemetry is not None:
                # Without the SoC window: the power when the peak comes.
                limits = self._power_limits(runtime, telemetry, use_soc_window=False, plan=True)
                charge_w += limits.charge_w
                discharge_w += limits.discharge_w
        if power_w is not None:
            charge_w, discharge_w = power_w
        support: list[CapConsumer] = []
        normal: list[CapConsumer] = []
        consumers = sorted(
            map(self.effective_consumer, self.consumers), key=lambda c: (c.priority, c.subentry_id)
        )
        for consumer in consumers:
            if not snapshot.is_controllable_now(consumer.subentry_id):
                continue
            power = self._full_power_w(consumer)
            mode = self.cap_mode(consumer.subentry_id)
            if mode is CapMode.SUPPORT:
                support.append(self.cap_consumer(consumer, power))
            elif mode is CapMode.NORMAL:
                normal.append(
                    CapConsumer(power_w=power, switch=consumer.control_mode.on_off)
                )
        plan = plan_cap(
            wall_now,
            battery,
            charge_w,
            discharge_w,
            pv,
            self._with_hot_water(consumption.total),
            CapSettings(
                limit_w=settings.feed_in_cap_limit_w,
                buffer_pct=0.0 if source == "auto" else buffer_pct,
                min_buffer_wh=(
                    settings.pv_peak_power_kwp * 1000 * FEED_IN_CAP_MIN_BUFFER_PCT / 100
                ),
                pv_factor=pv_factor,
            ),
            support,
            normal,
            charge_limit=self._own_pv_charge_limit(snapshot, wall_now, charge_w) if power_w is None else None,
            holding=live and self._cap_holding,
            exporting=live and self._cap_exporting,
        )
        if live:
            self._cap_holding = plan.hold_charging
            self._cap_exporting = plan.export_needed_wh > 0
        return plan

    def _own_pv_batteries(self, snapshot: SystemSnapshot, wall_now: datetime) -> list[OwnPvBattery]:
        """The plannable batteries with own PV and without an input from the
        grid, with the forecast of their modules (corrected like the PV forecast)."""
        result = []
        for battery in self.batteries:
            caps = battery.driver.capabilities
            telemetry = snapshot.batteries.get(battery.subentry_id)
            if (
                not caps.own_pv
                or caps.ac_charge
                or not battery.plannable
                or telemetry is None
                or telemetry.soc_pct is None
            ):
                continue
            capacity = battery.capacity_wh
            maximum = (
                100.0
                if battery.subentry_id == self.full_charge_battery or not caps.controllable
                else battery.limits.max_soc_pct
            )
            minimum = battery.limits.min_soc_pct if caps.controllable else 0.0
            forecast = snapshot.own_pv_forecasts.get(battery.subentry_id)
            result.append(
                OwnPvBattery(
                    stored_wh=telemetry.soc_pct / 100 * capacity,
                    full_wh=maximum / 100 * capacity,
                    floor_wh=minimum / 100 * capacity,
                    max_charge_w=self._power_limits(battery, telemetry, use_soc_window=False, plan=True).charge_w,
                    pv=corrected_forecast(forecast, wall_now, snapshot.pv_correction, snapshot.pv_elapsed_share)
                    if forecast
                    else {},
                )
            )
        return result

    def _own_pv_charge_limit(
        self, snapshot: SystemSnapshot, wall_now: datetime, charge_w: float
    ) -> Callable[[datetime], float] | None:
        """Charge power of the batteries at a moment: those with own PV at
        most the forecast of their modules (None without such batteries)."""
        own = self._own_pv_batteries(snapshot, wall_now)
        if not own:
            return None
        others_w = max(0.0, charge_w - sum(b.max_charge_w for b in own))
        lookups = [(b.max_charge_w, power_lookup(b.pv) if b.pv else None) for b in own]

        def limit(moment: datetime) -> float:
            return others_w + sum(
                min(max_w, lookup(moment)) for max_w, lookup in lookups if lookup is not None
            )

        return limit

    def _run_surplus(
        self,
        pv_forecast: PvForecast | None,
        consumption: ConsumptionForecast | None,
        load: float | None,
        wall_now: datetime,
    ) -> Callable[[float], float] | None:
        """Mean forecast surplus (W) of the next ``seconds``; None without a PV forecast."""
        if pv_forecast is None:
            return None
        total = consumption.total if consumption is not None else None

        def mean(seconds: float) -> float:
            until = wall_now + timedelta(seconds=seconds)
            energy = 0.0
            for start, surplus_w, _ in remaining_surplus_by_hour(pv_forecast, total, load, wall_now, until):
                overlap = (min(start + timedelta(hours=1), until) - max(start, wall_now)).total_seconds()
                energy += surplus_w * max(0.0, overlap)
            return energy / seconds if seconds > 0 else 0.0

        return mean

    def _cycling_holds(
        self,
        consumer: ConsumerConfig,
        now: float,
        mode: TargetMode,
        available_w: float | None,
        run_surplus: Callable[[float], float] | None,
        drawing_w: float | None = None,
    ) -> tuple[bool, bool]:
        """(keep on, keep off) of a consumer that avoids short runs (see
        consumers.cycling_holds); a run is the minimum runtime, or what its
        daily target still needs if less. ``drawing_w`` is its power, None if
        unknown."""
        subentry_id = consumer.subentry_id
        if not consumer.avoid_cycling or mode in (
            TargetMode.FORCED, TargetMode.WINDOW, TargetMode.PLANNED, TargetMode.BOOST
        ):
            self._short_since.pop(subentry_id, None)
            return False, False
        power = self._full_power_w(consumer)
        run_s = consumer.min_on_s or AVOID_CYCLING_RUN_S
        settings = self.consumer_targets[subentry_id]
        if settings.type in (TargetType.RUNTIME, TargetType.ENABLED, TargetType.ENERGY) and power > 0:
            missing = remaining(settings, self.target_progress[subentry_id])
            needed = missing if settings.type is not TargetType.ENERGY else missing / power * 3600
            if needed > 0:
                run_s = min(run_s, needed)
        elif settings.type in (TargetType.TEMPERATURE, TargetType.SOC) and power > 0:
            # Until the target temperature (the energy per kelvin learned, or
            # the daily energy of the last days) or the target state of charge.
            energy = self.target_energy_wh.get(subentry_id)
            if energy:
                run_s = min(run_s, energy / power * 3600)
        keep_on, keep_off, since = cycling_holds(
            self._runtime.is_on(subentry_id),
            power,
            now,
            self._short_since.get(subentry_id),
            available_w,
            run_surplus,
            run_s,
            drawing=drawing_w is None or drawing_w >= RUNNING_W,
        )
        if since is None:
            self._short_since.pop(subentry_id, None)
        else:
            self._short_since[subentry_id] = since
        return keep_on, keep_off

    def _request(
        self,
        consumer: ConsumerConfig,
        now: float,
        battery: BatteryGroup | None,
        available_w: float | None = None,
        run_surplus: Callable[[float], float] | None = None,
        drawing_w: float | None = None,
    ) -> ConsumerRequest:
        """Allocation request of a consumer, with its daily target; ``drawing_w``
        is its power in the energy balance."""
        target = self.target_states.get(consumer.subentry_id, TargetState(TargetMode.NONE))
        mode = target.mode
        # Charging now: full power regardless of the surplus and its daily target.
        charge_now = consumer.subentry_id in self.charge_now
        keep_on, keep_off = (
            (False, False)
            if charge_now
            else self._cycling_holds(consumer, now, mode, available_w, run_surplus, drawing_w)
        )
        must_stay_on = self._runtime.must_stay_on(consumer, now) or keep_on or self._window_holds(consumer, now, mode, drawing_w)
        forced = charge_now or mode in (TargetMode.FORCED, TargetMode.WINDOW, TargetMode.PLANNED)
        forced_max_w = None
        if forced and not charge_now:
            if battery is not None and self.consumer_targets[consumer.subentry_id].source is TargetSource.BATTERY:
                forced_max_w = battery.max_discharge_w
            elif target.within_limit and self._forced_limit_w is not None and available_w is not None:
                # A run planned with the import limit takes what is left below
                # it, so the batteries do not cover its full power; at least
                # its minimum power, which gives way as any forced consumer
                # (see allocation) if that is still too much.
                forced_max_w = max(consumer.min_power_w or 0, self._forced_limit_w + available_w)
        return ConsumerRequest(
            subentry_id=consumer.subentry_id,
            priority=consumer.priority,
            control_mode=consumer.control_mode,
            nominal_power_w=consumer.nominal_power_w or 0,
            min_power_w=consumer.min_power_w or 0,
            max_power_w=consumer.max_power_w or 0,
            must_stay_on=must_stay_on,
            running=self._runtime.is_on(consumer.subentry_id),
            drawing_w=drawing_w,
            # A met target or one before its earliest start keeps it off
            # (after its minimum runtime).
            must_stay_off=self._runtime.must_stay_off(consumer, now)
            or keep_off
            or (mode in (TargetMode.DONE, TargetMode.WAITING) and not must_stay_on and not charge_now)
            # Its own control would not start a charge from the surplus (see _await_start).
            or (target.awaits_start and mode is TargetMode.SURPLUS and not must_stay_on and not charge_now),
            cap_mode=self.cap_mode(consumer.subentry_id),
            boost=mode is TargetMode.BOOST,
            forced=forced,
            forced_max_w=forced_max_w,
        )

    def _surplus_window(
        self,
        consumer: ConsumerConfig,
        settings: TargetSettings,
        state: TargetState,
        wall_now: datetime,
        *,
        hourly_surplus: Mapping[datetime, float] | None,
        power_w: float,
    ) -> TargetState:
        """Planned window of a release consumer for its run from the surplus
        (see consumer_targets.plan_surplus_cover), released for it
        (*planned*) unless its source is the surplus only.

        Before the window opens it follows the forecast, moving only to a
        clearly better covered one; once open it is kept until it closes, so
        the automation gets one window.
        """
        subentry_id = consumer.subentry_id
        if (
            consumer.control_mode is not ControlMode.RELEASE
            or settings.surplus_window is SurplusWindow.OFF
            or state.mode in (TargetMode.NONE, TargetMode.DONE)
            or state.end is None
            or power_w <= 0
        ):
            self.surplus_windows.pop(subentry_id, None)
            return state
        local_now = dt_util.as_local(wall_now)
        kept = self.surplus_windows.get(subentry_id)
        if kept is not None and kept[2] == state.end and kept[0] <= local_now < kept[1]:
            window = kept[:2]
        else:
            period_start = None if state.net_since is not None else window_start(settings, state.end)
            start = max(local_now, period_start or local_now)
            # Up to the forced run: from then on it runs anyway.
            end = state.end
            if settings.source is not TargetSource.SURPLUS and state.latest_start is not None:
                end = min(end, state.latest_start)
            energy = self.target_energy_wh.get(subentry_id)
            min_run = timedelta(seconds=consumer.min_on_s)
            run = (
                timedelta(hours=energy / power_w)
                if energy
                else max(timedelta(minutes=settings.release_window_min or 60), min_run)
            )
            plan = (
                plan_surplus_cover(
                    hourly_surplus,
                    start,
                    end,
                    run=run,
                    power_w=power_w,
                    window=timedelta(minutes=settings.release_window_min),
                    # A hot water charge goes on after the release closes.
                    runs_on=run if consumer.hot_water_release else min_run,
                    keep=kept[0] if kept is not None and kept[2] == state.end else None,
                )
                if hourly_surplus is not None and end > start
                else None
            )
            if plan is None:
                self.surplus_windows.pop(subentry_id, None)
                self._surplus_window_cover.pop(subentry_id, None)
                return state
            window = plan[:2]
            self.surplus_windows[subentry_id] = (*window, state.end)
            self._surplus_window_cover[subentry_id] = plan[2:]
        if (
            settings.source is not TargetSource.SURPLUS
            and window[0] <= local_now < window[1]
            and state.mode in (TargetMode.SURPLUS, TargetMode.BOOST)
        ):
            return replace(state, mode=TargetMode.PLANNED)
        return state

    def _window_holds(
        self, consumer: ConsumerConfig, now: float, mode: TargetMode, drawing_w: float | None = None
    ) -> bool:
        """A release stays open for its window (see consumer_targets), unless
        its daily target is met or waits for its period. With the source
        "surplus only" this keeps a run going but starts none: ``drawing_w`` is
        its power, None if unknown."""
        settings = self.consumer_targets[consumer.subentry_id]
        window_s = settings.release_window_min * 60
        if consumer.control_mode is not ControlMode.RELEASE or window_s <= 0:
            return False
        if mode in (TargetMode.DONE, TargetMode.WAITING):
            return False
        if (
            mode is not TargetMode.NONE
            and settings.source is TargetSource.SURPLUS
            and drawing_w is not None
            and drawing_w < RUNNING_W
        ):
            return False
        on_for = self._runtime.on_for(consumer.subentry_id, now)
        return on_for is not None and on_for < window_s

    def _update_charge_now(self, consumer: ConsumerConfig, state: ConsumerState) -> None:
        """Charging now ends when the car that was plugged in is unplugged, or
        at its state of charge for it; switched on without a car it waits for one."""
        subentry_id = consumer.subentry_id
        if subentry_id not in self.charge_now:
            self._charge_now_plugged.discard(subentry_id)
            return
        if state.plugged:
            self._charge_now_plugged.add(subentry_id)
        limit = self.consumer_targets[subentry_id].charge_now_soc_pct
        if (state.unplugged and subentry_id in self._charge_now_plugged) or (
            state.vehicle_soc_pct is not None and state.vehicle_soc_pct >= limit
        ):
            self.charge_now.discard(subentry_id)
            self._charge_now_plugged.discard(subentry_id)

    def _waits_without_surplus(self, consumer: ConsumerConfig, available_w: float | None) -> bool:
        """A release with the source "surplus only" whose power the surplus does not cover."""
        return (
            consumer.control_mode is ControlMode.RELEASE
            and self.consumer_targets[consumer.subentry_id].source is TargetSource.SURPLUS
            and available_w is not None
            and available_w < self._full_power_w(self.effective_consumer(consumer))
        )

    def _end_needless_saturation(self, now: float, available_w: float | None = None) -> None:
        """A saturated consumer keeps its command (see controller), a release its
        release; once its daily target is met or waits for its period, or it may
        not start without the surplus now short, it is controlled again after
        its minimum runtime, so it is switched off."""
        for consumer in self.consumers:
            subentry_id = consumer.subentry_id
            state = self.target_states.get(subentry_id)
            if (
                subentry_id in self.controller.saturated
                and state is not None
                and (
                    state.mode in (TargetMode.DONE, TargetMode.WAITING)
                    or self._waits_without_surplus(consumer, available_w)
                )
                and not self._runtime.must_stay_on(consumer, now)
            ):
                self.controller.end_saturation(subentry_id)

    def _count_target(
        self, consumer: ConsumerConfig, state: ConsumerState, now: float, commanded_on: bool
    ) -> None:
        """Progress of the consumer's daily target; a missed one is notified once
        (not when SLEMS could not control the consumer at some time of the
        period or the consumer declined power)."""
        settings = self.consumer_targets[consumer.subentry_id]
        watch = self.no_power[consumer.subentry_id]
        if settings.type is TargetType.NONE:
            watch.reset()
            return
        watch.update(
            now,
            dt_util.now(),
            commanded_on,
            state.power_w,
            no_power_threshold_s(settings, self._full_power_w(consumer), self.target_progress[consumer.subentry_id].end),
        )
        progress = self.target_progress[consumer.subentry_id]
        goal, unit = self.target_goal(settings)
        got = self.target_got(settings, progress, state.vehicle_soc_pct)
        end = progress.end
        local_now = dt_util.now()
        result = progress.update(
            now,
            local_now,
            settings,
            state.power_w,
            commanded_on,
            controlled=self.settings.operating_mode is OperatingMode.ACTIVE
            and consumer.subentry_id not in self.consumer_control_disabled,
            blocked=state.blocked,
            declined=consumer.subentry_id in self.controller.saturated
            or consumer.subentry_id in self.controller.resting
            # Forced, but its own control does not start the charge (see _await_start).
            or (
                (target := self.target_states.get(consumer.subentry_id)) is not None
                and target.awaits_start
                and target.mode is TargetMode.FORCED
            ),
            unplugged=state.unplugged,
        )
        if result is not None:
            self.control_history.add_target(
                local_now, consumer.subentry_id, consumer.name, result, progress.last_controlled
            )
        if settings.type is TargetType.SOC and state.vehicle_soc_pct is not None:
            progress.track_soc(settings, state.vehicle_soc_pct)
        temperature = target_temperature(settings, state.temperature_c, state.temperatures_c)
        start = window_start(settings, progress.end) if progress.end is not None else None
        # Temperatures between the deadline and midnight belong to no day.
        if settings.type is TargetType.TEMPERATURE:
            progress.use_sensor(settings.sensor)
        if (
            settings.type is TargetType.TEMPERATURE
            and temperature is not None
            and (start is None or local_now >= start)
        ):
            progress.track_temperature(settings, temperature)
        # Safety net: also after the deadline and before the earliest start.
        if (
            progress.track_net(settings, temperature, local_now)
            and not progress.net_uncontrolled
            and not progress.net_declined
            and temperature is not None
            and progress.net_until is not None
        ):
            self.config_entry.async_create_background_task(
                self.hass,
                self.problems.async_notify_net_missed(
                    consumer.subentry_id, consumer.name, temperature, settings.min_temp_c,
                    dt_util.as_local(progress.net_until).strftime("%H:%M"),
                    progress.net_blocked_s,
                ),
                "slems safety net notification",
            )
        # Only if SLEMS could control the consumer all the period and it did
        # not decline power (saturated or resting: it needed no more).
        if result == "missed" and end is not None and progress.last_controlled and not progress.last_declined:
            self.config_entry.async_create_background_task(
                self.hass,
                self.problems.async_notify_target_missed(
                    consumer.subentry_id, consumer.name, got, goal, unit,
                    dt_util.as_local(end).strftime("%H:%M"),
                    progress.last_blocked_s,
                    progress.last_unplugged_s,
                ),
                "slems target notification",
            )

    @staticmethod
    def target_goal(settings: TargetSettings) -> tuple[float, str]:
        if settings.type is TargetType.ENERGY:
            return settings.energy_kwh, "kWh"
        if settings.type is TargetType.TEMPERATURE:
            return settings.min_temp_c, "°C"
        if settings.type is TargetType.SOC:
            return settings.target_soc_pct, "%"
        return settings.hours, "h"

    def target_got(
        self, settings: TargetSettings, progress: TargetProgress, soc_pct: float | None = None
    ) -> float:
        """Progress of the target; of a state of charge target the car's state
        of charge ``soc_pct`` (the target once reached in the period)."""
        if settings.type is TargetType.SOC:
            if progress.soc_done_for(settings) and (soc_pct is None or soc_pct < settings.target_soc_pct):
                return settings.target_soc_pct
            return soc_pct or 0.0
        if settings.type is TargetType.ENERGY:
            return progress.energy_wh / 1000
        if settings.type is TargetType.RUNTIME:
            return progress.runtime_s / 3600
        if settings.type is TargetType.ENABLED:
            return progress.enabled_s / 3600
        return 0.0

    def _target_states(
        self,
        snapshot: SystemSnapshot,
        battery: BatteryGroup | None,
        pv_forecast: PvForecast | None,
        load: float | None,
        wall_now: datetime,
        control: ControlSettings | None = None,
        tariff: Tariff | None = None,
    ) -> None:
        """Mode of every consumer's daily target for this plan, the load of the
        forced runs they may still need and the part expected from the surplus.
        ``control`` / ``tariff``: instead of the real settings and the current
        tariff (the simulation, see simulated_targets)."""
        real = control is None and tariff is None
        control = control or self.settings
        consumption = snapshot.consumption_forecast
        local_now = dt_util.as_local(wall_now)
        self.target_states = {}
        self.target_load = {}
        self.target_moved = {}
        self.target_hot_water = {}
        self.target_load_half = {}
        self.target_load_grid = {}
        self.target_energy_wh = {}
        self.target_energy_next = {}
        self.target_energy_estimated = set()
        self.target_forecast_c = {}
        self.target_start_below_c = {}
        self.target_demands = []
        consumers = sorted(map(self.effective_consumer, self.consumers), key=lambda c: c.priority)
        # A supporting consumer only takes the surplus above the feed-in cap's
        # limit; the cap plan counts it there.
        def supporting(consumer: ConsumerConfig) -> bool:
            return control.feed_in_cap and self.cap_mode(consumer.subentry_id) is CapMode.SUPPORT

        for consumer in consumers:
            settings = self.consumer_targets[consumer.subentry_id]
            # With its control switched off SLEMS runs it never: nothing planned.
            if not consumer.controllable or consumer.subentry_id in self.consumer_control_disabled:
                continue
            estimate = self.target_energy_estimate.get(consumer.subentry_id)
            state = snapshot.consumers.get(consumer.subentry_id)
            # No car at the wallbox: it takes nothing until one is plugged in.
            unplugged = state is not None and state.unplugged
            # Charging now: from now at full power up to its state of charge
            # (nothing planned while that energy is not known); its daily
            # target is shown but plans nothing meanwhile.
            charging_now = consumer.subentry_id in self.charge_now and not unplugged
            if charging_now:
                energy = energy_to_soc_wh(
                    settings.charge_now_soc_pct,
                    state.vehicle_soc_pct if state else None,
                    consumer.vehicle_capacity_kwh * 1000 if consumer.vehicle_capacity_kwh else None,
                )
                if energy:
                    for hour, wh in run_load(local_now, None, energy_wh=energy, power_w=self._full_power_w(consumer)).items():
                        self.target_load[hour] = self.target_load.get(hour, 0.0) + wh
            if settings.type is TargetType.NONE:
                if estimate is not None and _plans_daily_energy(consumer) and not supporting(consumer):
                    self.target_demands += daily_demands(
                        estimate,
                        self._today_wh(consumer.subentry_id, snapshot.consumers.get(consumer.subentry_id)),
                        local_now,
                        power_w=self._full_power_w(consumer),
                    )
                continue
            progress = self.target_progress[consumer.subentry_id]
            power = self._full_power_w(consumer)
            end = progress.end
            thermal = self.thermal_learners.get(consumer.subentry_id)
            temperature = (
                target_temperature(settings, state.temperature_c, state.temperatures_c)
                if state
                else None
            )
            wh_per_k = self._target_wh_per_k(settings, thermal)
            soc = state.vehicle_soc_pct if state else None
            capacity_wh = consumer.vehicle_capacity_kwh * 1000 if consumer.vehicle_capacity_kwh else None
            energy = energy_to_target(
                settings,
                progress,
                power_w=power,
                temperature_c=temperature,
                wh_per_k=wh_per_k,
                soc_pct=soc,
                capacity_wh=capacity_wh,
            )
            if settings.type is TargetType.TEMPERATURE and estimate is not None and energy != 0:
                # Water draws and heat losses: at least the daily energy of the
                # last days minus this period's (also while not learned yet).
                expected = max(0.0, estimate - progress.energy_wh)
                if energy is None or expected > energy:
                    energy = expected
                    self.target_energy_estimated.add(consumer.subentry_id)
            self.target_energy_wh[consumer.subentry_id] = energy
            hourly_surplus = (
                remaining_surplus_by_hour(
                    pv_forecast,
                    (
                        without_own_charge(consumption.total, consumption.heat_pump, energy)
                        if consumption and energy and consumer.consumer_type is ConsumerType.HEAT_PUMP
                        else consumption.total if consumption else None
                    ),
                    load,
                    wall_now,
                    end,
                )
                if pv_forecast is not None and end is not None
                else None
            )
            surplus = sum(power_w * hours for _, power_w, hours in hourly_surplus or ())
            # The batteries must deliver an on/off consumer's full power, a
            # power controlled one at least its minimum (it is then limited).
            needed = power if consumer.control_mode.on_off else max(consumer.min_power_w or 0, 1.0)
            battery_need = battery.energy_to_full_wh if battery else 0.0
            cooling = self.cooling_learners.get(consumer.subentry_id)
            forecast_c = (
                cooling.forecast_c(
                    temperature, local_now, progress.end or period_end(local_now, settings.deadline)
                )
                if settings.type is TargetType.TEMPERATURE and cooling is not None and temperature is not None
                else None
            )
            self.target_forecast_c[consumer.subentry_id] = forecast_c
            room = None if charging_now else self._room_below_limit(consumer, control, consumption, pv_forecast)
            if energy == 0 and progress.end is not None:
                # After a run this period is over for the target: the next one counts.
                next_end = progress.end + timedelta(days=1) if progress.energy_wh > 0 else progress.end
                self.target_energy_next[consumer.subentry_id] = (
                    next_period_energy(
                        settings,
                        power_w=power,
                        forecast_c=cooling.forecast_c(temperature, local_now, next_end)
                        if settings.type is TargetType.TEMPERATURE and cooling is not None and temperature is not None
                        else None,
                        wh_per_k=wh_per_k,
                        estimate_wh=estimate,
                    ),
                    next_end,
                )
            self.target_states[consumer.subentry_id] = self._price_window(
                consumer,
                settings,
                evaluate(
                    settings,
                    progress,
                    dt_util.as_local(wall_now),
                    power_w=power,
                    temperature_c=temperature,
                    wh_per_k=wh_per_k,
                    expected_surplus_wh=surplus,
                    battery_need_wh=battery_need,
                    battery_can_supply=battery is not None and battery.max_discharge_w >= needed,
                    temperature_at_end_c=forecast_c,
                    soc_pct=soc,
                    capacity_wh=capacity_wh,
                    room_w=room,
                    min_power_w=consumer.min_power_w or 0,
                ),
                wall_now,
                short=energy is not None and surplus < energy + battery_need,
                still_short=energy is not None
                and surplus
                < energy
                + battery_need
                + max((energy + battery_need) * SURPLUS_WINDOW_KEEP, SURPLUS_WINDOW_KEEP_WH),
                power_w=power,
                pv_forecast=pv_forecast,
                consumption=consumption,
                control=control,
                tariff=tariff,
                real=real,
            )
            self.target_states[consumer.subentry_id] = self._surplus_window(
                consumer,
                settings,
                self.target_states[consumer.subentry_id],
                wall_now,
                hourly_surplus=(
                    {start: surplus_w for start, surplus_w, _ in hourly_surplus}
                    if hourly_surplus is not None
                    else None
                ),
                power_w=power,
            )
            self.target_states[consumer.subentry_id] = self._keep_forced(
                consumer,
                self.target_states[consumer.subentry_id],
                local_now,
                can_force=settings.source is TargetSource.GRID
                or (
                    settings.source is TargetSource.BATTERY
                    and battery is not None
                    and battery.max_discharge_w >= needed
                ),
                idle=unplugged,
                real=real,
            )
            self.target_states[consumer.subentry_id], forced_starts = self._await_start(
                consumer, settings, self.target_states[consumer.subentry_id], temperature, local_now, real=real
            )
            if real:
                self._log_target(consumer, self.target_states[consumer.subentry_id], temperature)
                self._warn_target_limit(
                    consumer, self.target_states[consumer.subentry_id], battery, unplugged or charging_now
                )
            # A heat pump's consumption is already in its own forecast model;
            # only its hot water run moves to where it is expected.
            if consumer.consumer_type is ConsumerType.HEAT_PUMP:
                if consumer.hot_water_release and not unplugged and not charging_now:
                    self._move_hot_water(
                        consumer,
                        settings,
                        self.target_states[consumer.subentry_id],
                        local_now,
                        power_w=power,
                        energy_wh=energy,
                        drawn_w=state.power_w if state else None,
                        forced_starts=forced_starts,
                    )
                continue
            if unplugged or charging_now:
                continue
            forced_w = power
            if settings.source is TargetSource.BATTERY:
                forced_w = min(power, battery.max_discharge_w) if battery is not None else 0.0
            # A forced run its own control would not start is not planned.
            forced = forced_load(
                settings,
                self.target_states[consumer.subentry_id],
                local_now,
                power_w=forced_w,
                wh_per_k=wh_per_k,
                room_w=room,
                min_power_w=consumer.min_power_w or 0,
            ) if forced_starts else {}
            for hour, wh in forced.items():
                self.target_load[hour] = self.target_load.get(hour, 0.0) + wh
            if forced and settings.source is TargetSource.GRID:
                self.target_load_grid[consumer.subentry_id] = forced
            demand = surplus_demand(
                settings,
                self.target_states[consumer.subentry_id],
                local_now,
                energy_wh=energy,
                forced_wh=sum(forced.values()),
                power_w=power,
            )
            if supporting(consumer):
                continue
            if demand is not None:
                self.target_demands.append(demand)
            normal_end = end or period_end(local_now, settings.deadline)
            following = next_period_demand(settings, normal_end, power_w=power, estimate_wh=estimate)
            if following is not None:
                self.target_demands.append(following)
            # Under the safety net before its period: the period itself too.
            if (
                self.target_states[consumer.subentry_id].net_since is not None
                and local_now < (window_start(settings, normal_end) or local_now)
                and (current := next_period_demand(
                    settings, normal_end - timedelta(days=1), power_w=power, estimate_wh=estimate
                )) is not None
            ):
                self.target_demands.append(current)

    def _due_runs(self, snapshot: SystemSnapshot) -> list[tuple[float, float, float]]:
        """Runs of consumers with a daily target that are still due or under
        way and count at the grid meter: (power W, energy still to take Wh,
        power drawn now W)."""
        runs = []
        for consumer in map(self.effective_consumer, self.consumers):
            state = self.target_states.get(consumer.subentry_id)
            energy = self.target_energy_wh.get(consumer.subentry_id) or 0.0
            if state is None or state.mode in (TargetMode.NONE, TargetMode.DONE) or energy <= 0:
                continue
            if not consumer.included_in_meter:
                continue
            measured = snapshot.consumers.get(consumer.subentry_id)
            drawn = (measured.power_w or 0.0) if measured is not None else 0.0
            # Not what only runs from the surplus: without a latest start nothing is forced.
            if drawn < RUNNING_W and state.latest_start is None:
                continue
            # Starting up, a heat pump draws a quarter of its power for minutes:
            # the time left would come out several times too long.
            power = max(drawn, self._full_power_w(consumer))
            if power > 0:
                runs.append((power, energy, drawn))
        return runs

    def _observe_control_history(
        self,
        snapshot: SystemSnapshot,
        settings: ControlSettings,
        battery: BatteryGroup | None,
        allocation: Allocation,
        wall_now: datetime,
        cushion_wh: float | None = None,
        price_floor_pct: float | None = None,
    ) -> None:
        """Add this control cycle to the record of the day (see control_history);
        ``cushion_wh``: the cushion of peak shaving, None when off;
        ``price_floor_pct``: the threshold below which a running price plan
        does not discharge, None without one."""
        history = self.control_history
        enabled = [
            name
            for name, on in (
                ("peak_shaving", settings.peak_shaving),
                ("price_control", settings.price_control),
                ("feed_in_cap", settings.feed_in_cap),
                ("grid_friendly", settings.grid_friendly_charging),
                ("night_discharge", settings.night_discharge),
            )
            if on
        ]
        local_now = dt_util.as_local(wall_now)
        if snapshot.consumption_forecast is not None and local_now.hour < FORECAST_UNTIL_HOUR:
            history.set_forecast(wall_now, snapshot.consumption_forecast.energy_on_day(wall_now.date()))
        cap = snapshot.feed_in_cap
        if settings.feed_in_cap and cap is not None and local_now.hour < FORECAST_UNTIL_HOUR:
            history.set_cap_forecast(
                wall_now,
                sum(hour.excess_wh for start, hour in cap.hourly.items() if start.date() == local_now.date()),
            )
        if history.observe(
            wall_now,
            strategy=allocation.strategy.value if settings.operating_mode is OperatingMode.ACTIVE else None,
            enabled=enabled,
            soc_pct=battery.soc_pct if battery is not None else None,
            capacity_wh=battery.capacity_wh if battery is not None else None,
            min_soc_pct=battery.min_soc_pct if battery is not None else None,
            full_soc_pct=battery.full_soc_pct if battery is not None else None,
            full=battery is not None and battery.is_full,
            battery_w=allocation.battery_power_w,
            grid_w=snapshot.grid_power_w,
            cap_limit_w=settings.feed_in_cap_limit_w if settings.feed_in_cap else None,
            cap_excess_w=allocation.cap_excess_w,
            cap_charge_w=allocation.cap_charge_w,
            morning_planned=self.morning_gap.planned,
            consumers={
                subentry_id: (snapshot.consumer_configs[subentry_id].name, state.power_w)
                for subentry_id, state in snapshot.consumers.items()
                if state.power_w and subentry_id in snapshot.consumer_configs
            },
            peak_cushion_wh=cushion_wh,
            protecting=self._protecting_now(snapshot),
            price_floor_pct=price_floor_pct,
        ):
            self._save_control_history()

    def _judge_peak_day(self, wall_now: datetime, limit_w: float) -> bool:
        """Judges yesterday in the record of peak shaving once its statistics
        are complete (see peak_history); returns whether it did."""
        local = dt_util.as_local(wall_now)
        yesterday = local.date() - timedelta(days=1)
        if local.hour < 1 or not self.peak_history.needs_judging(yesterday):
            return False
        profile = self.forecaster.peak_profile
        if profile is None:
            return False
        energies = profile.day_energies(limit_w)
        before = [energy for day, energy in energies.items() if day < yesterday]
        if yesterday not in energies or not before:
            return False
        self.peak_history.judge(yesterday, energies[yesterday], max(before), limit_w, len(before))
        return True

    def _threshold_with_due_runs(
        self, threshold_pct: float, battery: BatteryGroup, snapshot: SystemSnapshot
    ) -> float:
        """The threshold of peak shaving does not fall while a run of a
        consumer is still due (see power_peak.threshold_with_run); only with a power price."""
        # The import without the batteries and without what the consumers draw themselves now.
        drawn_now = sum(
            (state.total_power_w if state.total_power_w is not None else state.power_w) or 0.0
            for subentry_id, state in snapshot.consumers.items()
            if subentry_id in self.target_energy_wh
        )
        import_w = snapshot.grid_without_batteries_filtered_w
        other_w = self._run_load.add(time.time(), None if import_w is None else import_w - drawn_now)
        month = self.peak_state()
        runs = self._due_runs(snapshot) if month is not None else []
        if not runs:
            self._run_threshold_pct = None
            self._log_run("threshold", None, "Peak shaving threshold: no run of a consumer due any more")
            return threshold_pct
        reserve_wh = sum(run_reserve_wh(power, energy, other_w, month.hold_limit_w) for power, energy, _ in runs)
        self._run_threshold_pct = max(self._run_threshold_pct or threshold_pct, threshold_pct)
        reserve_pct = reserve_wh / (battery.charge_efficiency or 1.0) / battery.capacity_wh * 100
        kept = threshold_with_run(threshold_pct, self._run_threshold_pct, reserve_pct, battery.full_soc_pct)
        self._log_run(
            "threshold",
            (round(kept), kept > threshold_pct + 0.05),
            "Peak shaving threshold with a run of a consumer due: %.1f %% (computed %.1f %%, highest since it is due "
            "%.1f %%, the run needs %.0f Wh above the month's peak, %.1f %%)",
            kept, threshold_pct, self._run_threshold_pct, reserve_wh, reserve_pct,
        )
        return kept

    def _run_hold_w(self, snapshot: SystemSnapshot, battery: BatteryGroup | None, month: PeakState | None) -> float | None:
        """While a consumer with a daily target runs: the import the batteries
        keep evenly over the rest of its run (see power_peak.sustainable_hold_w); None otherwise."""
        if battery is None or month is None:
            return None
        running = [(power, energy) for power, energy, drawn in self._due_runs(snapshot) if drawn >= RUNNING_W]
        if not running:
            self._log_run("hold", None, "Peak shaving: the run of the consumer is over")
            return None
        remaining_h = max(energy / power for power, energy in running)
        spare_wh = (
            max(0.0, battery.soc_pct - battery.min_soc_pct) / 100 * battery.capacity_wh * (battery.charge_efficiency or 1.0)
        )
        available_wh = spare_wh - KEEP_CUSHION_SHARE * peak_cushion_wh(battery.max_discharge_w, month.interval_s)
        import_w = snapshot.grid_without_batteries_filtered_w or 0.0
        level = sustainable_hold_w(import_w, remaining_h, available_wh, month.hold_limit_w)
        self._log_run(
            "hold",
            (None if math.isinf(level) else round(level, -2),),
            "Peak shaving while a consumer runs: keeping %s W (this month's peak from %.0f W; import without the "
            "batteries %.0f W, %.2f h of the run left, %.0f Wh available above the cushion kept)",
            "no" if math.isinf(level) else f"{level:.0f}", month.hold_limit_w, import_w, remaining_h, available_wh,
        )
        return level

    def _log_price_quarter(
        self,
        wall_now: datetime,
        battery: BatteryGroup,
        allocation: Allocation,
        plan: GridChargePlan | None,
        limit_w: float | None,
        charge_w: float,
        export_w: float,
        cap_w: float | None,
    ) -> None:
        """Debug log: a line per quarter hour of the price aware control: the
        prices, what the plan decided for it (kept for the quarter hour) and
        what the batteries did, so a log shows whether the planned charge
        arrived and what the control did instead."""
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            return
        prices = self._prices_now(wall_now)
        done = self._price_trace.observe_values(
            wall_now,
            {"soc_pct": battery.soc_pct},
            battery_w=allocation.battery_power_w,
            strategy=allocation.strategy.value,
            powers={"planned_charge": charge_w, "planned_export": export_w},
            first={
                "import_ct": None if prices is None else round(prices.import_price, 2),
                "export_ct": None if prices is None else round(prices.export_price, 2),
                "charge_w": round(charge_w),
                "keep_w": None if limit_w is None else round(limit_w),
                "export_w": round(export_w),
                "cap_w": None if cap_w is None else round(cap_w),
                "raised_w": None if plan is None or plan.raised_limit_w is None else round(plan.raised_limit_w),
                "raised_gain": None if plan is None or plan.raised_gain is None else round(plan.raised_gain, 2),
                "saving_ct": None if plan is None else round(plan.saving_ct, 1),
            },
        )
        if done is None:
            return
        start = done["start"]
        slot = int(start.timestamp())
        imported, exported = self.grid_quarters.imported.get(slot), self.grid_quarters.exported.get(slot)
        first = done["first"]
        _LOGGER.debug(
            "Price plan quarter %s: prices %s / %s ct, plan: charge %s W, keep above %s W, export %s W, charge cap "
            "%s W, raised limit %s W (gain %s), saving %s ct; planned charge %d Wh, export %d Wh; charged %.0f Wh, "
            "discharged %.0f Wh, %d changes of direction, SoC %.1f-%.1f %%, import %s Wh, export %s Wh, "
            "strategies (s) %s",
            start.strftime("%H:%M"), first.get("import_ct"), first.get("export_ct"), first.get("charge_w"),
            first.get("keep_w"), first.get("export_w"), first.get("cap_w"), first.get("raised_w"),
            first.get("raised_gain"), first.get("saving_ct"),
            done["energies"].get("planned_charge", 0), done["energies"].get("planned_export", 0),
            done["charged_wh"], done["discharged_wh"], done["changes"], done["soc_pct_min"], done["soc_pct_max"],
            "-" if imported is None else round(imported), "-" if exported is None else round(exported),
            done["strategies"],
        )

    def _log_run(self, what: str, key: tuple | None, message: str, *args: Any) -> None:
        """Debug log of what peak shaving does for a run of a consumer, when it changes."""
        if self._run_logged.get(what, None) == key and what in self._run_logged:
            return
        first = what not in self._run_logged
        self._run_logged[what] = key
        # Nothing due from the start is nothing to say.
        if not (first and key is None):
            _LOGGER.debug(message, *args)

    def _log_peak_quarter(
        self,
        wall_now: datetime,
        month: PeakState,
        battery: BatteryGroup,
        limit_w: float,
        threshold_pct: float,
        allocation: Allocation,
    ) -> None:
        """Debug log: a line per quarter hour of peak shaving with a power
        price, so a log shows how often threshold and limit moved and whether
        the batteries charged and discharged in turns."""
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            return
        done = self._peak_trace.observe(
            wall_now,
            limit_w=limit_w,
            threshold_pct=threshold_pct,
            soc_pct=battery.soc_pct,
            battery_w=allocation.battery_power_w,
            strategy=allocation.strategy.value,
        )
        if done is None:
            return
        start = done["start"]
        imported = self.grid_quarters.imported.get(int(start.timestamp()))
        _LOGGER.debug(
            "Peak shaving quarter %s: import %s kW (month's peak %.2f kW, kept below %.0f W), limit %.0f-%.0f W, "
            "threshold %.1f-%.1f %%, SoC %.1f-%.1f %%, charged %.0f Wh, discharged %.0f Wh, %d changes of "
            "direction, strategies (s) %s",
            start.strftime("%H:%M"),
            "-" if imported is None else f"{imported * 4 / 1000:.2f}",
            month.billed_kw, month.limit_w,
            done["limit_w_min"], done["limit_w_max"], done["threshold_pct_min"], done["threshold_pct_max"],
            done["soc_pct_min"], done["soc_pct_max"], done["charged_wh"], done["discharged_wh"], done["changes"],
            done["strategies"],
        )

    def _log_target(self, consumer: ConsumerConfig, state: TargetState, temperature_c: float | None) -> None:
        """Debug log: a change of a consumer's daily target (waiting, released
        for the surplus or a window, forced, done), of its planned surplus
        window or of the operating mode of a heat pump with a hot water release,
        so a log shows when and why a run started."""
        if not _LOGGER.isEnabledFor(logging.DEBUG):
            return
        operation = None
        if consumer.hot_water_release and (mode := self.hass.states.get(consumer.mode_entity_id)) is not None:
            operation = mode.state
        window = self.surplus_windows.get(consumer.subentry_id)
        # A cheaper start lies on a quarter hour until its run is forced.
        cheaper = (
            state.latest_start if state.price_window and state.mode is not TargetMode.FORCED else None
        )
        key = (
            state.mode, state.net_since is not None, window[:2] if window else None, operation,
            state.limited, state.price_window, cheaper,
        )
        if self._target_logged.get(consumer.subentry_id) == key:
            return
        cover = self._surplus_window_cover.get(consumer.subentry_id) if window else None
        cost = self._price_start_cost.get(consumer.subentry_id) if state.price_window else None
        self._target_logged[consumer.subentry_id] = key

        def clock(moment: datetime | None) -> str:
            return dt_util.as_local(moment).strftime("%d.%m. %H:%M") if moment else "-"

        _LOGGER.debug(
            "Consumer %s target %s%s: missing %.0f, latest start %s%s, until %s, surplus window %s, "
            "temperature %s, operating mode %s",
            consumer.subentry_id,
            state.mode.value,
            " (below the minimum)" if state.net_since is not None else "",
            state.missing,
            clock(state.latest_start),
            (
                (
                    f" (cheaper window, {cost[0]:.2f} ct/kWh, the cheapest {cost[1]:.2f}, "
                    f"at the latest start {cost[2]:.2f})"
                    if cost
                    else " (cheaper window)"
                )
                if state.price_window
                else ""
            )
            + (" (below the import limit)" if state.limited else ""),
            clock(state.end),
            (
                f"{clock(window[0])}-{clock(window[1])}"
                + (f" (covers {cover[0]:.0f} Wh of a run, the best {cover[1]:.0f} Wh)" if cover else "")
                if window
                else "-"
            ),
            "-" if temperature_c is None else f"{temperature_c:.1f} °C",
            operation or "-",
        )

    def _live_outdoor_c(self, snapshot: SystemSnapshot) -> float | None:
        """Outdoor temperature now: the configured sensor, else the weather entity."""
        if entity := self._config.get(CONF_OUTDOOR_TEMPERATURE_ENTITY):
            value = temperature_c_of(self.hass.states.get(entity))
            if value is not None:
                return value
        return snapshot.outdoor_temperature_c

    def _run_prices(
        self,
        consumer: ConsumerConfig,
        power_w: float,
        wall_now: datetime,
        end: datetime,
        pv_forecast: PvForecast | None,
        consumption: ConsumptionForecast | None,
        tariff: Tariff | None = None,
    ) -> dict[datetime, float | None] | None:
        """Cost (ct) of a run per kWh of the consumer's power, per quarter hour:
        its power at the forecast outdoor temperature (see OutdoorPowerLearner),
        the part the forecast surplus covers at the feed-in credit, the rest at
        the import price. Without a learned dependency and surplus the import
        price."""
        prices = self._import_prices(wall_now, end, tariff=tariff)
        if prices is None or power_w <= 0:
            return prices
        credits = self._import_prices(wall_now, end, Side.EXPORT, tariff=tariff) or {}
        nets = _quarter_nets(wall_now, end, pv_forecast, consumption.total if consumption else {}, {})
        learner = self.outdoor_power.get(consumer.subentry_id)
        temperatures = self.forecaster.forecast_temperatures
        result: dict[datetime, float | None] = {}
        for start, price in prices.items():
            if price is None:
                result[start] = None
                continue
            power = power_w
            if learner is not None:
                expected = learner.power_at(_temperature_near(temperatures, start.replace(minute=0)))
                if expected is not None:
                    power = expected
            surplus_w = max(0.0, -nets.get(start, 0.0)) / (QUARTER / timedelta(hours=1))
            covered = min(power, surplus_w)
            result[start] = ((power - covered) * price + covered * (credits.get(start) or 0.0)) / power_w
        return result

    _TARGET_FIELDS = (
        "target_states", "target_load", "target_moved", "target_hot_water", "target_load_half", "target_load_grid",
        "target_energy_wh",
        "target_energy_next", "target_energy_estimated", "target_forecast_c", "target_start_below_c",
        "target_demands",
    )

    @contextmanager
    def simulated_targets(
        self,
        snapshot: SystemSnapshot,
        battery: BatteryGroup | None,
        load: float | None,
        wall_now: datetime,
        control: ControlSettings,
        tariff: Tariff | None,
    ) -> Iterator[None]:
        """The daily targets planned with the settings and tariff of a simulation
        while it runs, the real ones again afterwards.

        Only for code that runs at once in the event loop (the simulation): the
        control cannot run in between.
        """
        saved = {name: getattr(self, name) for name in self._TARGET_FIELDS}
        # Changed in place, and the real plan keeps its window from cycle to cycle.
        windows, cover = dict(self.surplus_windows), dict(self._surplus_window_cover)
        try:
            self._target_states(snapshot, battery, snapshot.pv_forecast, load, wall_now, control, tariff)
            yield
        finally:
            for name, value in saved.items():
                setattr(self, name, value)
            self.surplus_windows, self._surplus_window_cover = windows, cover

    def _keep_forced(
        self,
        consumer: ConsumerConfig,
        state: TargetState,
        local_now: datetime,
        *,
        can_force: bool,
        idle: bool,
        real: bool,
    ) -> TargetState:
        """A forced run that has begun stays forced until the target is
        reached, its deadline has passed or no car is plugged in (``idle``).

        The latest start is computed again in every plan: while the consumer
        runs it moves later faster than the clock (its margin,
        ``consumer_targets.TIME_FACTOR``), and a new hour of the forecasts or
        new prices move it as well. Without this the run stopped and started
        again after the minimum pause. ``can_force``: the source still allows
        a forced run now (the batteries can deliver); ``real``: not the
        simulation, which reads the runs but does not change them.
        """
        subentry_id = consumer.subentry_id
        kept = self._forced_runs.get(subentry_id)
        due = (
            not idle
            and state.end is not None
            and state.missing > 0
            and state.mode not in (TargetMode.NONE, TargetMode.DONE, TargetMode.WAITING)
        )
        if kept is not None and (not due or kept[0] != state.end):
            kept = None
            if real:
                del self._forced_runs[subentry_id]
        if not due:
            return state
        if state.mode is TargetMode.FORCED:
            if kept is None and real:
                began = local_now if state.latest_start is None else min(state.latest_start, local_now)
                self._forced_runs[subentry_id] = (state.end, began)
            return state
        if kept is None or not can_force:
            return state
        began = kept[1] if state.latest_start is None else min(state.latest_start, kept[1])
        return replace(state, mode=TargetMode.FORCED, latest_start=began)

    def _planning_peak_limit_w(self, control: ControlSettings) -> float | None:
        """Import limit of peak shaving the daily targets are planned with:
        the one in effect in the last plan (the targets come first in a plan),
        the set one until there is a plan; None without peak shaving."""
        if not control.peak_shaving:
            return None
        limit = self.data.peak_shaving_limit_w if self.data is not None else None
        return control.peak_shaving_grid_limit_w if limit is None else limit

    def _room_below_limit(
        self,
        consumer: ConsumerConfig,
        control: ControlSettings,
        consumption: ConsumptionForecast | None,
        pv_forecast: PvForecast | None,
    ) -> dict[datetime, float] | None:
        """Import (W) left below the limit of peak shaving per local hour for
        the forced run of a power controlled consumer at the grid meter: the
        limit minus the forecast consumption with the forced runs of the
        consumers before it, plus the forecast PV. The batteries are not
        counted, they may be empty by then. None without a limit."""
        limit = self._planning_peak_limit_w(control)
        if (
            limit is None
            or consumption is None
            or consumer.control_mode not in (ControlMode.POWER, ControlMode.CURRENT)
            or not consumer.included_in_meter
        ):
            return None
        pv = hourly(pv_forecast) if pv_forecast is not None else {}
        return {
            hour: limit - wh + pv.get(hour, 0.0)
            for hour, wh in self._with_target_load(consumption.total).items()
        }

    def _warn_target_limit(
        self, consumer: ConsumerConfig, state: TargetState, battery: BatteryGroup | None, idle: bool
    ) -> None:
        """Notification while the daily target of a consumer does not fit
        below the import limit of peak shaving before its deadline, once per
        deadline; dismissed when it fits again, is reached or the consumer
        takes nothing for it (``idle``: no car plugged in, charging now)."""
        subentry_id = consumer.subentry_id
        spare_wh = (
            max(0.0, battery.soc_pct - battery.min_soc_pct) / 100 * battery.capacity_wh
            * (battery.charge_efficiency or 1.0)
            if battery is not None
            else 0.0
        )
        active = not idle and state.end is not None and state.mode not in (TargetMode.NONE, TargetMode.DONE)
        warned = self._limit_warned.get(subentry_id)
        if warned is not None and (not active or warned != state.end or state.short_wh <= spare_wh):
            self.problems.dismiss_target_limit(subentry_id)
            del self._limit_warned[subentry_id]
            warned = None
        short_wh = limit_shortfall_wh(state, spare_wh) if active else 0.0
        limit = self._planning_peak_limit_w(self.settings)
        if warned is not None or short_wh <= 0 or limit is None:
            return
        self._limit_warned[subentry_id] = state.end
        _LOGGER.debug(
            "Consumer %s target does not fit below the import limit of %.0f W: %.0f Wh short "
            "(%.0f Wh without the batteries, they hold %.0f Wh)",
            subentry_id, limit, short_wh, state.short_wh, spare_wh,
        )
        self.config_entry.async_create_background_task(
            self.hass,
            self.problems.async_notify_target_limit(
                subentry_id, consumer.name, short_wh, limit, dt_util.as_local(state.end).strftime("%H:%M")
            ),
            "slems target limit notification",
        )

    def _price_window(
        self,
        consumer: ConsumerConfig,
        settings: TargetSettings,
        state: TargetState,
        wall_now: datetime,
        *,
        short: bool,
        still_short: bool,
        power_w: float,
        pv_forecast: PvForecast | None,
        consumption: ConsumptionForecast | None,
        control: ControlSettings | None = None,
        tariff: Tariff | None = None,
        real: bool = True,
    ) -> TargetState:
        """Move the forced run of a target with the source "grid" into a cheaper
        window if the surplus is short for it anyway (see price_hold); a
        window's cost from ``_run_prices``.

        A chosen start is kept for its period (``real`` only): it stays while
        the surplus is ``still_short``, nearly enough, and moves only to a
        clearly cheaper one (see cheapest_start). Both follow the PV forecast
        corrected every cycle, where a bare threshold takes turns."""
        control = control or self.settings
        subentry_id = consumer.subentry_id
        kept = self._price_starts.get(subentry_id) if real else None
        if kept is not None and kept[1] != state.end:
            kept = None
        start = None
        cost: tuple[float, ...] = ()
        local_now = dt_util.as_local(wall_now)
        if (
            control.price_control
            and (short or (kept is not None and still_short))
            and settings.source is TargetSource.GRID
            and state.mode in (TargetMode.SURPLUS, TargetMode.BOOST, TargetMode.WINDOW)
            and state.latest_start is not None
            and state.end is not None
        ):
            prices = self._run_prices(consumer, power_w, wall_now, state.end, pv_forecast, consumption, tariff)
            if prices is not None:
                plan = plan_cheapest_start(
                    prices,
                    local_now,
                    state.latest_start,
                    state.end - START_MARGIN - state.latest_start,
                    control.price_min_gain_ct,
                    keep=kept[0] if kept is not None else None,
                )
                if plan is not None:
                    start, cost = plan[0], plan[1:]
        if real:
            if start is None or state.end is None:
                self._price_starts.pop(subentry_id, None)
                self._price_start_cost.pop(subentry_id, None)
            else:
                self._price_starts[subentry_id] = (start, state.end)
                self._price_start_cost[subentry_id] = cost
        if start is None:
            return state
        opens = window_opens(settings, start, state.end, net_since=state.net_since)
        if local_now >= start:
            mode = TargetMode.FORCED
        elif opens is not None and local_now >= opens:
            mode = TargetMode.WINDOW
        else:
            mode = state.mode
        return replace(state, latest_start=start, mode=mode, price_window=True)

    def consumer_full_power_w(self, consumer: ConsumerConfig) -> float:
        """Power of the consumer when it runs at full power (learned or configured)."""
        return self._full_power_w(self.effective_consumer(consumer))

    def consumer_released(self, subentry_id: str) -> bool:
        """A release consumer may run now (SLEMS would switch it on)."""
        if self.settings.operating_mode is not OperatingMode.ACTIVE:
            return False
        command = self.controller.consumer_command(subentry_id)
        return command is not None and command > 0

    def _cooling_until_end_k(
        self, subentry_id: str, target: TargetState | None, local_now: datetime
    ) -> float | None:
        """Drop of the storage expected from now to the target's deadline,
        None while not learned."""
        cooling = self.cooling_learners.get(subentry_id)
        if cooling is None or target is None or target.end is None:
            return None
        # The drop does not depend on the temperature it starts from.
        minimum = self.consumer_targets[subentry_id].min_temp_c
        forecast = cooling.forecast_c(minimum, local_now, target.end)
        return None if forecast is None else minimum - forecast

    def consumer_charge_target_c(self, subentry_id: str, local_now: datetime) -> float | None:
        """Temperature the user's automation heats a released consumer's storage
        to (see consumer_targets.charge_target_c), None while not released."""
        if not self.consumer_released(subentry_id):
            return None
        settings = self.consumer_targets[subentry_id]
        target = self.target_states.get(subentry_id)
        consumer = next((c for c in self.consumers if c.subentry_id == subentry_id), None)
        lowest = self._release_lowest_c.get(subentry_id)
        if lowest is None and (state := self.data.consumers.get(subentry_id) if self.data else None) is not None:
            # Just opened: the temperature now.
            lowest = target_temperature(settings, state.temperature_c, state.temperatures_c)
        return charge_target_c(
            settings,
            target,
            self._cooling_until_end_k(subentry_id, target, local_now),
            switch_diff_k=consumer.switch_diff_k if consumer is not None else 0.0,
            lowest_c=lowest,
        )

    def _await_start(
        self,
        consumer: ConsumerConfig,
        settings: TargetSettings,
        state: TargetState,
        temperature_c: float | None,
        local_now: datetime,
        *,
        real: bool,
    ) -> tuple[TargetState, bool]:
        """A release consumer whose own control starts a charge only its
        switching differential below the charge target (see consumer_targets):
        the state, and whether it would start a forced run.

        From the surplus it is released only once it would start, as a release
        above that starts nothing: the automation gets the release when a
        charge can follow, and no surplus is planned for it. An open release
        stays open. A forced run and the release before it stay as they are
        (the automation keeps the charge target set), but are not planned
        while the charge would not start. Counted with the lowest temperature
        since the release opened: a charge under way has started.
        """
        subentry_id = consumer.subentry_id
        released = self._runtime.is_on(subentry_id)
        if real:
            if released and temperature_c is not None:
                self._release_lowest_c[subentry_id] = min(
                    self._release_lowest_c.get(subentry_id, temperature_c), temperature_c
                )
            elif not released:
                self._release_lowest_c.pop(subentry_id, None)
        diff = consumer.switch_diff_k
        if (
            diff <= 0
            or settings.type is not TargetType.TEMPERATURE
            or temperature_c is None
            or state.mode in (TargetMode.NONE, TargetMode.DONE, TargetMode.WAITING)
        ):
            if real:
                self._start_ready.pop(subentry_id, None)
            return state, True
        lowest = min(self._release_lowest_c.get(subentry_id, temperature_c), temperature_c)
        cooling_k = self._cooling_until_end_k(subentry_id, state, local_now)
        minimum = state.mode in (TargetMode.FORCED, TargetMode.WINDOW)
        forced = state if minimum else replace(state, mode=TargetMode.FORCED)
        # Once it would start, it does until the storage is clearly warmer
        # again: a sensor that wavers at the threshold must not switch the
        # plan back and forth.
        was_surplus, was_forced = self._start_ready.get(subentry_id, (False, False))

        def starts(target: TargetState, reference_c: float, was: bool) -> bool:
            return charge_starts(
                settings, target, reference_c - (START_HOLD_K if was else 0.0), cooling_k, diff
            )

        forced_starts = starts(forced, lowest, was_forced)
        surplus_starts = minimum or starts(state, temperature_c, was_surplus)
        if real:
            self._start_ready[subentry_id] = (was_surplus if minimum else surplus_starts, forced_starts)

        def waits(target: TargetState, reference_c: float) -> TargetState:
            charge_c = charge_target_c(settings, target, cooling_k, switch_diff_k=diff, lowest_c=reference_c)
            if charge_c is not None:
                self.target_start_below_c[subentry_id] = charge_c - diff
            return replace(target, awaits_start=True)

        if minimum:
            return (state if forced_starts else waits(state, lowest)), forced_starts
        if released or surplus_starts:
            return state, forced_starts
        # Not released: no window is planned for a run that would not start.
        self.surplus_windows.pop(subentry_id, None)
        return waits(replace(state, mode=TargetMode.SURPLUS), temperature_c), forced_starts

    @staticmethod
    def _target_wh_per_k(settings: TargetSettings, thermal: ThermalLearner | None) -> float | None:
        """Energy per kelvin of the temperature the target applies to (the mean
        until the chosen sensor's own value is learned)."""
        if thermal is None:
            return None
        index = {TargetSensor.FIRST: 0, TargetSensor.SECOND: 1}.get(settings.sensor)
        own = thermal.sensor_energy_per_k(index) if index is not None else None
        return own if own is not None else thermal.energy_per_k

    def _fine_load(self, consumption_hourly: dict[datetime, float] | None) -> dict[datetime, tuple[float, float]]:
        """Consumption (mean W) of each half of the hours with a run whose
        start is known to the minute (``target_load_half``): the hour without
        the run, plus the part of the run in the half."""
        result: dict[datetime, tuple[float, float]] = {}
        for half in self.target_load_half:
            hour = half.replace(minute=0)
            if hour in result or consumption_hourly is None or hour not in consumption_hourly:
                continue
            parts = [self.target_load_half.get(hour + HALF_HOUR * index, 0.0) for index in range(2)]
            rest = consumption_hourly[hour] - sum(parts)
            result[hour] = (max(0.0, rest + 2 * parts[0]), max(0.0, rest + 2 * parts[1]))
        return result

    def _with_target_load(self, consumption: dict[datetime, float]) -> dict[datetime, float]:
        """Hourly consumption forecast plus the forced runs of the daily targets."""
        result = hourly(consumption)
        for load in (self.target_load, self.target_moved):
            for hour, wh in load.items():
                result[hour] = max(0.0, result.get(hour, 0.0) + wh)
        return result

    def _with_hot_water(self, consumption: dict[datetime, float]) -> dict[datetime, float]:
        """Hourly consumption forecast with the hot water runs of heat pumps
        where they are expected, without the forced runs of the other targets:
        the feed-in cap. A forced run counted at noon that the surplus already
        did would hide surplus above the limit."""
        result = hourly(consumption)
        for load in (self.target_hot_water, self.target_moved):
            for hour, wh in load.items():
                result[hour] = max(0.0, result.get(hour, 0.0) + wh)
        return result

    def _move_hot_water(
        self,
        consumer: ConsumerConfig,
        settings: TargetSettings,
        target: TargetState,
        local_now: datetime,
        *,
        power_w: float,
        energy_wh: float | None,
        drawn_w: float | None,
        forced_starts: bool = True,
    ) -> None:
        """The hot water run of a heat pump in the forecast where it is
        expected instead of where it ran in the last days (see
        hot_water_history). ``forced_starts``: the heat pump would start the
        forced run (see _await_start); otherwise it is not expected there."""
        profile = self.hot_water_profile.get(consumer.subentry_id)
        forecast = self.forecaster.forecast
        until = target.end
        if not profile or forecast is None or until is None or power_w <= 0:
            return
        heat_pump = hourly(forecast.heat_pump)
        self._move_next_hot_water(profile, heat_pump, settings, target, until, power_w)
        window = self.surplus_windows.get(consumer.subentry_id)
        running = drawn_w is not None and drawn_w >= RUNNING_W
        latest = target.latest_start if forced_starts else None
        if latest is not None:
            opens = window[0] if window else window_opens(settings, latest, until, net_since=target.net_since)
            start = expected_start(local_now, opens, latest, running)
        elif window is not None:
            start = expected_start(local_now, window[0], window[1], running)
        elif energy_wh:
            # Not reached and nothing planned: when it runs is not known.
            return
        else:
            start = None
        for hour, wh in moved_load(profile, heat_pump, local_now, until).items():
            self.target_moved[hour] = self.target_moved.get(hour, 0.0) + wh
        if start is None:
            return
        # A run takes what the runs of the last days took, or what the storage
        # misses now if that is more (the forecast of its temperature knows
        # no hot water drawn until the run); under way, what is left of it.
        run_wh = energy_wh if running and energy_wh else max(energy_wh or 0.0, sum(profile.values()))
        self._add_hot_water_run(start, run_wh, power_w)

    def _add_hot_water_run(self, start: datetime, energy_wh: float, power_w: float) -> None:
        for hour, wh in run_load(start, None, energy_wh=energy_wh, power_w=power_w).items():
            self.target_load[hour] = self.target_load.get(hour, 0.0) + wh
            self.target_hot_water[hour] = self.target_hot_water.get(hour, 0.0) + wh
        for half, wh in run_load(start, None, energy_wh=energy_wh, power_w=power_w, period=HALF_HOUR).items():
            self.target_load_half[half] = self.target_load_half.get(half, 0.0) + wh

    def _move_next_hot_water(
        self,
        profile: dict[int, float],
        heat_pump: dict[datetime, float],
        settings: TargetSettings,
        target: TargetState,
        until: datetime,
        power_w: float,
    ) -> None:
        """The run of the day after the deadline ``until``, as far as the
        forecast reaches: the target of that day does not exist yet, so its
        run is a mean one (the energy of the last days) that ends at the same
        deadline, expected at the opening of the release before it. Not with
        the source "surplus only" (no forced run, the surplus window of that
        day is not planned yet) and not for a replacement target."""
        if settings.source is TargetSource.SURPLUS or target.net_since is not None:
            return
        next_end = until + timedelta(days=1)
        run_wh = sum(profile.values())
        latest = next_end - timedelta(hours=run_wh / power_w)
        start = window_opens(settings, latest, next_end) or latest
        if start.replace(minute=0, second=0, microsecond=0) not in heat_pump:
            return
        for hour, wh in moved_load(profile, heat_pump, until, next_end).items():
            if hour in heat_pump:
                self.target_moved[hour] = self.target_moved.get(hour, 0.0) + wh
        self._add_hot_water_run(start, run_wh, power_w)

    @staticmethod
    def _full_power_w(consumer: ConsumerConfig) -> float:
        """Power at full command: the nominal power (on/off, or the learned one of
        a power controlled consumer), else its maximum power."""
        if consumer.control_mode.on_off:
            return float(consumer.nominal_power_w or 0)
        return float(consumer.nominal_power_w or consumer.max_power_w or 0)

    def thermal_capacity(self, subentry_id: str) -> tuple[float, float] | None:
        """(energy until it cycles, until it is full) in Wh from the temperatures now."""
        learner = self.thermal_learners.get(subentry_id)
        state = self.data.consumers.get(subentry_id) if self.data is not None else None
        if learner is None or state is None:
            return None
        return learner.capacity(state.temperature_c)

    def cap_consumer(self, consumer: ConsumerConfig, power_w: float) -> CapConsumer:
        """Supporting consumer for the cap planning (capacity from the temperatures)."""
        switch = consumer.control_mode.on_off
        capacity = self.thermal_capacity(consumer.subentry_id)
        if capacity is None:
            return CapConsumer(power_w=power_w, switch=switch)
        until_pause, until_full = capacity
        return CapConsumer(
            power_w=power_w,
            switch=switch,
            capacity_wh=until_full * THERMAL_SAFETY,
            full_power_wh=until_pause * THERMAL_SAFETY,
            cycling_power_w=self.thermal_learners[consumer.subentry_id].cycling_w,
        )

    def takeover_consumers(self, snapshot: SystemSnapshot) -> list[str]:
        """Names of the consumers taking surplus above the limit, supporting ones first."""
        consumers = [c for c in self.consumers if snapshot.is_controllable_now(c.subentry_id)]
        return [
            consumer.name
            for mode in (CapMode.SUPPORT, CapMode.NORMAL)
            for consumer in consumers
            if self.cap_mode(consumer.subentry_id) is mode
        ]

    def cap_mode(self, subentry_id: str) -> CapMode:
        return self.consumer_cap_modes.get(subentry_id, CapMode.NORMAL)

    def missing_batteries(self, snapshot: SystemSnapshot) -> list[tuple[str, str]]:
        """(name, reason) of the batteries that are not planned with right now."""
        missing = []
        for battery in self.batteries:
            if battery.plannable and battery.subentry_id in snapshot.batteries:
                continue
            if battery.communication_paused:
                reason = "paused"
            elif not battery.enabled:
                reason = "disabled"
            elif battery.balancing_requested:
                reason = "balancing"
            elif battery.not_responding:
                reason = "not_responding"
            elif battery.in_trial and battery.subentry_id in snapshot.batteries:
                reason = "trial"
            else:
                reason = "unreadable"
            missing.append((battery.name, reason))
        return missing

    @property
    def min_soc_pct(self) -> float:
        """Capacity weighted minimum SoC of the controllable batteries."""
        weighted = capacity = 0.0
        for battery in self.batteries:
            caps = battery.driver.capabilities
            if caps.controllable:
                weighted += battery.limits.min_soc_pct * caps.capacity_wh
                capacity += caps.capacity_wh
        return weighted / capacity if capacity else 0.0

    def _peak_shaving(
        self,
        battery: BatteryGroup | None,
        wall_now: datetime,
        pv_hourly: dict[datetime, float] | None,
        consumption_hourly: dict[datetime, float] | None,
        settings: ControlSettings,
        own: Sequence[OwnPvBattery] = (),
        tariff: Tariff | None = None,
        live: bool = False,
    ) -> tuple[float, float, bool, str | None, float | None]:
        """SoC threshold and import limit of peak shaving in effect, whether
        the automatic threshold reached the highest SoC, why the economic
        mode works as the automatic limit and, with a power price outside the
        manual mode, the share of the capacity the bad day needs above the
        limit (see ForecastPlan).

        The threshold never lies below the minimum SoC of the batteries. With
        the automatic limit (see peak_shaving) the usable energy above the
        minimum SoC has to last until PV refills the batteries. It is
        calculated from the SoC capped at the threshold: above it peak shaving
        is not active, and the limit shows what applies once it is reached.
        The automatic threshold keeps the energy for the peaks above the set
        limit until the refill. The economic mode chooses the limit with the
        lowest expected cost of power price and energy held back (see
        peak_shaving.economic_limit). With a power price the limit is never
        below what this month's peak already costs (see power_peak).
        ``tariff``: instead of the current one (the simulation).
        """
        threshold = settings.peak_shaving_soc_threshold_pct
        limit = settings.peak_shaving_grid_limit_w
        peak = self.peak_state(tariff=tariff)
        floor = peak.limit_w if peak is not None else 0.0
        mode = settings.peak_shaving_mode
        fallback = None
        if mode is PeakShavingMode.ECONOMIC and peak is None:
            mode, fallback = PeakShavingMode.AUTO_LIMIT, "no_power_price"
        expected = None
        if battery is None:
            return threshold, max(limit, floor), False, fallback, expected
        threshold = max(threshold, battery.min_soc_pct)
        profile = self.forecaster.peak_profile
        worst = None
        cushion = 0.0
        if profile is not None and peak is not None:
            # A missed interval costs the whole month: plan for a bad day, keep
            # energy for the worst one and a cushion for an unexpected peak.
            worst = profile.with_worst_day()
            profile = profile.with_quantile()
            cushion = peak_cushion_wh(battery.max_discharge_w, peak.interval_s) if battery is not None else 0.0
        full = False
        if live:
            self.peak_block = None
        if (
            mode is not PeakShavingMode.MANUAL
            and profile is not None
            and not profile.is_empty
            and pv_hourly is not None
            and consumption_hourly is not None
        ):
            charge_limit = own_charge_limit(own, battery.max_charge_w)

            block_profile = worst or profile

            def hours_for(level_pct: float, limit_w: float) -> list[tuple[int, float]]:
                # AC energy that charges the batteries from the minimum back to the threshold.
                refill_wh = (
                    max(0.0, level_pct - battery.min_soc_pct)
                    / 100
                    * battery.capacity_wh
                    / battery.charge_efficiency
                )
                if not topped_up:
                    return hours_until_refill(wall_now, pv_hourly, consumption_hourly, refill_wh, charge_limit)
                # Topped up from the grid between the blocks of peaks: only the
                # largest block of peaks above this limit counts (of any day),
                # in the day from now on.
                hours = hours_until_refill(
                    wall_now, pv_hourly, consumption_hourly, refill_wh, charge_limit, timedelta(days=1)
                )
                return largest_block(block_profile, hours, limit_w)

            topped_up = settings.peak_grid_charge and peak is not None
            reserve = settings.peak_shaving_reserve_pct / 100
            if mode is PeakShavingMode.ECONOMIC and peak is not None:
                surplus = day_surplus_wh(wall_now, pv_hourly, consumption_hourly, charge_limit)
                # Without charging from the grid a limit must do with what the
                # batteries have and get from the PV surplus.
                available = (
                    None
                    if topped_up
                    else battery.soc_pct + surplus * battery.charge_efficiency / battery.capacity_wh * 100
                )
                economic = self._economic_limit(
                    battery, wall_now, peak, profile, hours_for, floor, reserve, threshold, topped_up, tariff, surplus,
                    worst, cushion, available, deficit_hours(wall_now, pv_hourly, consumption_hourly), live,
                )
                limit, threshold = economic.limit_w, economic.threshold_pct
            if mode is PeakShavingMode.AUTO_LIMIT:
                usable_wh = (
                    max(0.0, min(battery.soc_pct, threshold) - battery.min_soc_pct)
                    / 100
                    * battery.capacity_wh
                    * battery.charge_efficiency
                )
                limit = auto_limit(profile, hours_for(threshold, floor), usable_wh - cushion, reserve)
            elif mode is PeakShavingMode.AUTO_THRESHOLD:
                threshold, full = auto_threshold(
                    worst or profile,
                    hours_for,
                    max(limit, floor),
                    battery.min_soc_pct,
                    battery.full_soc_pct,
                    battery.capacity_wh,
                    battery.charge_efficiency,
                    reserve,
                    threshold,
                    cushion,
                )
            if peak is not None:
                # The share (% of the capacity) the bad day needs above the
                # limit, which the economic calculation counts on: only that
                # may raise the month's peak when charging (see peak_charge).
                expected = (
                    auto_threshold(
                        profile, hours_for, max(limit, floor), battery.min_soc_pct, battery.full_soc_pct,
                        battery.capacity_wh, battery.charge_efficiency, reserve, threshold,
                    )[0]
                    - battery.min_soc_pct
                )
            if live:
                self.peak_block = block = block_profile.block(hours_for(threshold, max(limit, floor)), max(limit, floor))
                if block is not None:
                    self._log_run(
                        "block",
                        (block.hours, round(block.energy_wh, -2), block.day),
                        "Peak shaving threshold %.1f %% covers %.0f Wh above %.0f W in the hours %s (highest 5 minute "
                        "mean %.0f W, day %s)",
                        threshold, block.energy_wh, max(limit, floor),
                        ",".join(str(hour) for hour in block.hours), block.highest_w, block.day or "-",
                    )
            if live and topped_up:
                threshold = self._held_threshold(
                    wall_now, threshold, battery, settings,
                    day_surplus_wh(wall_now, pv_hourly, consumption_hourly, charge_limit),
                )
        return threshold, max(limit, floor), full, fallback, expected

    def _held_threshold(
        self, wall_now: datetime, computed_pct: float, battery: BatteryGroup, settings: ControlSettings, surplus_wh: float
    ) -> float:
        """The computed threshold of peak shaving, falling only after a while
        (see peak_shaving.ThresholdHold): charged from the grid, what lies above
        a lower threshold would go into the house and be charged back. Not
        while the energy kept that way takes room from the day's PV surplus."""
        key = (
            settings.peak_shaving_mode,
            settings.peak_shaving_soc_threshold_pct,
            settings.peak_shaving_grid_limit_w,
            settings.peak_shaving_reserve_pct,
        )
        held = self._threshold_hold.apply(wall_now, computed_pct, key)
        if held > computed_pct:
            room_wh = max(0.0, battery.full_soc_pct - battery.min_soc_pct) / 100 * battery.capacity_wh

            def displaced(level_pct: float) -> float:
                kept_wh = max(0.0, level_pct - battery.min_soc_pct) / 100 * battery.capacity_wh
                return displaced_wh(kept_wh, surplus_wh, room_wh, battery.charge_efficiency)

            if displaced(held) > displaced(computed_pct) + 1.0:
                self._threshold_hold.reset()
                held = self._threshold_hold.apply(wall_now, computed_pct, key)
        self._log_run(
            "held",
            (round(held), held > computed_pct + 0.05),
            "Peak shaving threshold: %.1f %% (computed %.1f %%, it falls only after %.0f h without a higher value)",
            held, computed_pct, THRESHOLD_HOLD.total_seconds() / 3600,
        )
        return held

    def _economic_limit(
        self,
        battery: BatteryGroup,
        wall_now: datetime,
        peak: PeakState,
        profile: PeakProfile,
        hours_for: Callable[[float, float], list[tuple[int, float]]],
        floor_w: float,
        reserve: float,
        start_pct: float,
        topped_up: bool = False,
        tariff: Tariff | None = None,
        surplus_wh: float | None = None,
        worst: PeakProfile | None = None,
        cushion_wh: float = 0.0,
        available_pct: float | None = None,
        daily_hours: list[tuple[int, float]] | None = None,
        live: bool = False,
    ) -> EconomicLimit:
        """The economic limit (see peak_shaving.economic_limit); ``live``: of the
        control, kept for a minute, logged and holding on to the limit in
        effect (not a simulation); ``topped_up``: the peak energy is charged back
        from the grid; ``tariff``: instead of the current one (the simulation);
        ``surplus_wh``: forecast PV surplus of a day (see day_surplus_wh);
        ``worst``: the statistics the threshold covers; ``cushion_wh``: energy
        for an unexpected peak (see peak_shaving.cushion_wh); ``available_pct``:
        the state of charge reachable without charging from the grid;
        ``daily_hours``: the hours of a day without PV surplus."""
        price = self._current_power_price(dt_util.as_local(wall_now).date(), tariff)
        days_left = _days_left_in_month(dt_util.as_local(wall_now))
        horizon = wall_now + timedelta(days=1)

        def mean(prices: dict[datetime, float | None] | None) -> float | None:
            values = [value for value in (prices or {}).values() if value is not None]
            return sum(values) / len(values) if values else None

        bought = mean(self._import_prices(wall_now, horizon, tariff=tariff))
        sold = mean(self._import_prices(wall_now, horizon, Side.EXPORT, tariff=tariff)) or 0.0
        # Import price minus feed-in credit (€/kWh); unknown: nothing lost.
        spread = max(0.0, (bought - sold) / 100) if bought is not None else 0.0
        efficiency = battery.charge_efficiency or 1.0
        # Charged back from the grid: both conversion losses and the wear.
        cycle_cost = (
            ((bought or 0.0) * (1 / efficiency**2 - 1) + self._wear_ct()) / 100 if topped_up else 0.0
        )
        key = (
            int(wall_now.timestamp() // 60), round(battery.soc_pct), round(battery.capacity_wh),
            round(battery.max_discharge_w), round(floor_w), reserve, round(start_pct, 1), round(spread, 4),
            round(cycle_cost, 4), None if surplus_wh is None else round(surplus_wh, -2),
            None if available_pct is None else round(available_pct),
        )
        previous = self._economic_cache[1] if live and self._economic_cache is not None else None
        if previous is not None and self._economic_cache[0] == key:
            return previous

        def power_cost(limit_w: float) -> float:
            # The import held below the limit on average, with the buffer below the billed power.
            return price.cost(max(peak.billed_kw, price.base.billed_kw((limit_w + POWER_BUFFER_W) / 1000)))

        result = economic_limit(
            profile,
            hours_for,
            power_cost,
            floor_w,
            days_left,
            spread,
            battery.max_discharge_w,
            battery.min_soc_pct,
            battery.full_soc_pct,
            battery.capacity_wh,
            battery.charge_efficiency,
            reserve,
            start_pct,
            cycle_cost,
            surplus_wh,
            worst,
            cushion_wh,
            available_pct,
            daily_hours,
            previous.limit_w if previous is not None else None,
        )
        if not live:
            return result
        if previous is None or (previous.limit_w, round(previous.threshold_pct)) != (result.limit_w, round(result.threshold_pct)):
            _LOGGER.debug(
                "Economic peak shaving: limit %.0f W, threshold %.1f %%, expected cost %.2f (floor %.0f W, "
                "%.1f days left, spread %.3f, cycle cost %.3f per kWh, PV surplus %s Wh)",
                result.limit_w, result.threshold_pct, result.cost, floor_w, days_left, spread, cycle_cost,
                None if surplus_wh is None else round(surplus_wh),
            )
        self._economic_cache = (key, result)
        return result

    @property
    def economic_peak(self) -> EconomicLimit | None:
        """The last economic limit (see _economic_limit), for the diagnostics."""
        return self._economic_cache[1] if self._economic_cache is not None else None

    def _current_power_price(self, day: date, tariff: Tariff | None = None) -> PowerPrice | None:
        """Power price of the current tariff on ``day`` (see power_peak), kept per
        day; with ``tariff`` (the simulation) its power price."""
        if tariff is not None:
            return power_price(tariff, day)
        cached = self._power_price_cache
        if cached is None or cached[0] != day:
            tariffs = configured_tariffs(self.config_entry)
            current = next((tariff for tariff in tariffs.values() if tariff.role is Role.CURRENT), None)
            cached = self._power_price_cache = (day, power_price(current, day))
        return cached[1]

    def peak_state(self, now: float | None = None, tariff: Tariff | None = None) -> PeakState | None:
        """Peak power of this month and the running interval; None without a power price.

        The month part is computed once per interval (it changes only when one
        ends); with ``tariff`` (the simulation) with its power price, not kept.
        """
        now = time.time() if now is None else now
        price = self._current_power_price(dt_util.as_local(dt_util.utc_from_timestamp(now)).date(), tariff)
        if price is None:
            return None
        if tariff is not None:
            return compute_peak_state(price, self.grid_quarters, now)
        key = (now - now % price.interval_s, price)
        cached = self._peak_month
        if cached is None or cached[0] != key:
            state = compute_peak_state(price, self.grid_quarters, now)
            self._peak_month = (key, state)
            return state
        return cached[1].running(self.grid_quarters, now)

    @staticmethod
    def _day_plan(
        pv_hourly: dict[datetime, float],
        consumption_hourly: dict[datetime, float] | None,
        projection: SocProjection | None,
        wall_now: datetime,
        day_offset: int = 0,
        cap: CapPlan | None = None,
        pv_power=None,
        battery: BatteryGroup | None = None,
        target_load: dict[datetime, float] | None = None,
        target_half: dict[datetime, float] | None = None,
        grid_charge: GridChargePlan | None = None,
    ) -> list[dict]:
        """Hours of a day for the dashboard.

        Forecasts in Wh; planned charge power (W), expected grid power (W)
        and projected total SoC at the end of the hour (%) for the hours from
        now on. With the feed-in
        cap: PV level above which is capped (consumption + limit) and the
        energy above it, of which the curtailed part, from the fine periods.
        Per half hour: mean PV power from the native forecast periods
        (``pv_half_w``) and the feed-in cap energies (``cap_*_half_wh``);
        around a run whose start is known to the minute (``target_half``)
        and an hour the price plan charges from the grid in one half of
        (``grid_charge``) also the consumption and the consumers (``consumption_half_w``,
        ``consumer_half_w``, mean W) and what the projection expects in each
        half (``grid_half_w``, ``planned_charge_half_w``,
        ``planned_grid_charge_half_w``, ``planned_discharge_half_w``,
        ``soc_half_pct``; the hour's value twice in the hours next to the run).
        ``grid_peak_w``: the highest import of a quarter hour of the hour,
        where the price plan charges from the grid in single quarter hours.
        ``cap_lost_wh`` is the energy the projection expects above the limit
        (curtailed by the inverter), with the reason: batteries "full" or
        their "charge_power" too low.
        """
        day_start = dt_util.start_of_local_day(dt_util.as_local(wall_now))
        day_start += timedelta(days=day_offset)
        consumption_hourly = consumption_hourly or {}
        planned = projection.planned_charge_w if projection else {}
        planned_grid = projection.planned_grid_charge_w if projection else {}
        planned_discharge = projection.planned_discharge_w if projection else {}
        soc = projection.soc_pct if projection else {}
        grid = projection.grid_w if projection else {}
        from_surplus = projection.consumer_w if projection else {}
        projected = projection.halves if projection else {}
        target_half = target_half or {}

        def fine_wh(hour_start: datetime) -> float:
            return target_half.get(hour_start, 0.0) + target_half.get(hour_start + HALF_HOUR, 0.0)

        def in_halves(hour_start: datetime) -> bool:
            return bool(fine_wh(hour_start)) or hour_start in projected or hour_start + HALF_HOUR in projected

        rows = []
        for hour in range(24):
            start = day_start + timedelta(hours=hour)
            # Daily targets: forced runs (already in the consumption) and the
            # part the projection expects from the surplus.
            consumers = (target_load or {}).get(start, 0.0) + from_surplus.get(start, 0.0)
            rows.append(
                {
                    "start": start.isoformat(),
                    "pv_wh": round(pv_hourly.get(start, 0.0)),
                    "consumption_wh": (
                        round(consumption_hourly[start] + from_surplus.get(start, 0.0))
                        if start in consumption_hourly
                        else None
                    ),
                    # Part of it: planned load of the consumers' daily targets.
                    "consumer_wh": round(consumers) if consumers else None,
                    "planned_charge_w": round(planned[start]) if start in planned else None,
                    # Part of it from the grid.
                    "planned_grid_charge_w": (
                        round(planned_grid[start]) if start in planned_grid else None
                    ),
                    "planned_discharge_w": (
                        round(planned_discharge[start]) if start in planned_discharge else None
                    ),
                    "soc_pct": round(soc[start], 1) if start in soc else None,
                    # Expected grid power (+ import / − export) from the projection.
                    "grid_w": round(grid[start]) if start in grid else None,
                }
            )
            # The hour before and after too: a line from an hourly value would start the run early.
            if start in consumption_hourly and any(in_halves(start + timedelta(hours=o)) for o in (-1, 0, 1)):
                fine = fine_wh(start)
                halves = [2 * target_half.get(start + HALF_HOUR * i, 0.0) for i in range(2)]
                total = consumption_hourly[start] + from_surplus.get(start, 0.0)
                parts = [projected.get(start + HALF_HOUR * i) for i in range(2)]
                if any(parts):
                    # From the surplus as the projection expects it in each half.
                    total -= from_surplus.get(start, 0.0)
                    surplus = [part.consumer_w if part else 0.0 for part in parts]
                    consumers -= from_surplus.get(start, 0.0)
                else:
                    surplus = [0.0, 0.0]
                rows[-1]["consumption_half_w"] = [
                    round(max(0.0, total - fine + half + extra)) for half, extra in zip(halves, surplus, strict=True)
                ]
                rows[-1]["consumer_half_w"] = [
                    round(max(0.0, consumers - fine + half + extra)) for half, extra in zip(halves, surplus, strict=True)
                ]
                if start in grid:
                    row = rows[-1]
                    for key, name, value in (
                        ("grid_half_w", "grid_w", row["grid_w"]),
                        ("planned_charge_half_w", "planned_charge_w", row["planned_charge_w"]),
                        ("planned_grid_charge_half_w", "planned_grid_charge_w", row["planned_grid_charge_w"]),
                        ("planned_discharge_half_w", "planned_discharge_w", row["planned_discharge_w"]),
                    ):
                        # The hour's value twice next to the run; a half that is over has none.
                        row[key] = (
                            [
                                None if part is None or (name != "grid_w" and not getattr(part, name))
                                else round(getattr(part, name))
                                for part in parts
                            ]
                            if any(parts)
                            else [value, value]
                        )
                    if any(parts):
                        row["soc_half_pct"] = [None if part is None else round(part.soc_pct, 1) for part in parts]
            if grid_charge is not None and (peak_w := _charge_peak_w(rows[-1], start, grid_charge)) is not None:
                rows[-1]["grid_peak_w"] = round(peak_w)
            if pv_power is not None:
                rows[-1]["pv_half_w"] = [
                    round(mean_power(pv_power, start + HALF_HOUR * i, HALF_HOUR))
                    for i in range(2)
                ]
            if cap is not None:
                halves = [cap.half_hourly.get(start + HALF_HOUR * i) for i in range(2)]
                rows[-1]["cap_excess_half_wh"] = [round(h.excess_wh) if h else None for h in halves]
                rows[-1]["cap_curtailed_half_wh"] = [
                    round(h.curtailed_wh) if h else None for h in halves
                ]
                hour_cap = cap.hourly.get(start)
                rows[-1].update(
                    {
                        "cap_line_wh": round(consumption_hourly.get(start, 0.0) + cap.limit_w),
                        "cap_excess_wh": round(hour_cap.excess_wh) if hour_cap else None,
                        "cap_curtailed_wh": round(hour_cap.curtailed_wh) if hour_cap else None,
                    }
                )
                if start in grid:
                    # The projection has no consumers: those taking surplus
                    # above the limit reduce what is lost.
                    lost = max(0.0, -grid[start] - cap.limit_w - cap.consumers_w)
                    rows[-1]["cap_lost_wh"] = round(lost)
                    if lost > 0 and battery is not None:
                        full = start in soc and soc[start] >= battery.full_soc_pct - 0.5
                        rows[-1]["cap_lost_reason"] = "full" if full else "charge_power"
        return rows

    def fast_snapshot(
        self,
        battery_power_w: dict[str, float],
        saturated: frozenset[str],
        *,
        previous_total_w: float | None,
        gain: float,
    ) -> SystemSnapshot | None:
        """Snapshot for the real-time controller without polling the batteries.

        Measurements come from the current HA states. ``battery_power_w`` are
        the battery powers the grid meter currently reflects (commands older
        than the response time); batteries without one use their telemetry.
        The planned total battery power moves from ``previous_total_w`` by
        ``gain`` of the difference.
        """
        if self.data is None:
            return None
        config = self._config
        now = time.monotonic()
        grid = self.grid_power_w()
        batteries = {
            battery_id: replace(
                telemetry,
                ac_power_w=battery_power_w.get(battery_id, telemetry.grid_side_power_w),
            )
            for battery_id, telemetry in self.data.batteries.items()
        }
        snapshot = replace(
            self.data,
            grid_power_w=grid,
            batteries=batteries,
            consumers={
                consumer.subentry_id: read_consumer_state(self.hass, consumer)
                for consumer in self.consumers
            },
            saturated=saturated,
            resting=self.controller.resting,
            running_on_its_own=self.controller.running_on_its_own,
            control_disabled=frozenset(self.consumer_control_disabled),
            allocation=None,
            distribution=None,
        )
        self._filter_grid(snapshot, now, battery_power_w)
        # The own PV of the batteries as last read.
        self._set_pv_power(snapshot)
        self._house_hold.check(snapshot, now)
        self.plan(snapshot, dt_util.now(), now, previous_total_w=previous_total_w, gain=gain)
        return snapshot

    @callback
    def publish(self, snapshot: SystemSnapshot) -> None:
        """Show a snapshot of the controller without rescheduling the polling."""
        self.data = snapshot
        self.async_update_listeners()

    def _charge_targets(
        self, snapshot: SystemSnapshot, threshold_pct: float | None, limit_w: float, interval_s: float
    ) -> dict[str, ChargeTarget]:
        """Base and target SoC per battery (see charge_targets); ``threshold_pct``:
        of peak shaving with a power price, None otherwise."""
        batteries = [
            TargetBattery(
                battery_id=battery.subentry_id,
                capacity_wh=battery.capacity_wh,
                min_soc_pct=battery.limits.min_soc_pct,
                max_soc_pct=100.0 if battery.subentry_id == self.full_charge_battery else battery.limits.max_soc_pct,
                max_discharge_w=battery.driver.capabilities.max_discharge_power_w or 0.0,
                efficiency=battery.efficiency.one_way or 1.0,
            )
            for battery in self.batteries
            if battery.participating
            and (telemetry := snapshot.batteries.get(battery.subentry_id)) is not None
            and telemetry.soc_pct is not None
            and battery.capacity_wh
        ]
        profile = self.forecaster.peak_profile
        peak_w = max(0.0, profile.max_power_w - limit_w) if profile is not None else 0.0
        self.charge_targets = charge_targets(batteries, threshold_pct, peak_w, interval_s, self.full_charge_battery)
        return self.charge_targets

    def _battery_units(
        self, snapshot: SystemSnapshot, targets: Mapping[str, ChargeTarget] | None = None
    ) -> list[BatteryUnit]:
        units = []
        targets = targets or {}
        for battery in self.batteries:
            telemetry = snapshot.batteries.get(battery.subentry_id)
            if not battery.participating or telemetry is None or telemetry.soc_pct is None:
                continue
            limits = battery.power_limits or self._power_limits(battery, telemetry)
            resting = battery.subentry_id in self._full_charge_rest
            units.append(
                BatteryUnit(
                    battery_id=battery.subentry_id,
                    soc_pct=telemetry.soc_pct,
                    max_charge_w=0.0 if resting else limits.charge_w,
                    max_discharge_w=0.0 if resting else limits.discharge_w,
                    loss_model=battery.loss_curve.model(LossModel()),
                    response_s=self.controller.battery_responses.learned(battery.subentry_id),
                    min_charge_w=limits.min_charge_w,
                    below_min_soc=telemetry.soc_pct < battery.limits.min_soc_pct,
                    base_pct=target.base_pct if (target := targets.get(battery.subentry_id)) else None,
                    target_pct=target.target_pct if target else None,
                    bms_stopped=battery.delivery.bms_stop_soc is not None,
                    leaving_fraction=(
                        None
                        if battery.plannable
                        else max(0.0, (battery.leaving_until or 0) - time.monotonic())
                        / LEAVE_RAMP_S
                    ),
                )
            )
        return units

    def _protecting_now(self, snapshot: SystemSnapshot) -> dict[str, tuple[str, float | None]]:
        """Batteries in their protection charge: subentry id -> (name, measured
        AC power, the DC one where the battery gives none)."""
        result: dict[str, tuple[str, float | None]] = {}
        for battery in self.batteries:
            if battery.subentry_id not in self.protect_charging:
                continue
            telemetry = snapshot.batteries.get(battery.subentry_id)
            power = None
            if telemetry is not None:
                power = telemetry.ac_power_w if telemetry.ac_power_w is not None else telemetry.power_w
            result[battery.subentry_id] = (battery.name, power)
        return result

    def _protect_charge_w(self, snapshot: SystemSnapshot) -> float:
        """Grid charge power of the protection charge (see PROTECT_CHARGE_BELOW_PCT).

        A battery starts it once it is ``PROTECT_CHARGE_BELOW_PCT`` below its
        minimum SoC and keeps it until it is back at the minimum.
        """
        protecting = set()
        power = 0.0
        for battery in self.batteries:
            telemetry = snapshot.batteries.get(battery.subentry_id)
            caps = battery.driver.capabilities
            if (
                telemetry is None
                or telemetry.soc_pct is None
                or not (battery.participating and battery.plannable)
                or not (caps.controllable and caps.ac_charge)
            ):
                continue
            minimum = battery.limits.min_soc_pct
            if telemetry.soc_pct >= minimum:
                continue
            if (
                battery.subentry_id in self.protect_charging
                or telemetry.soc_pct <= minimum - PROTECT_CHARGE_BELOW_PCT
            ):
                protecting.add(battery.subentry_id)
                power += PROTECT_CHARGE_W
        if protecting != self.protect_charging:
            _LOGGER.info(
                "Protection charge from the grid: %s",
                ", ".join(b.name for b in self.batteries if b.subentry_id in protecting) or "ended",
            )
        self.protect_charging = frozenset(protecting)
        return power

    async def async_release_batteries(self) -> None:
        """Hand all controllable batteries back to their internal logic."""
        for battery in self.batteries:
            await self.async_release_battery(battery)

    async def async_release_battery(self, battery: BatteryRuntime) -> bool:
        """Hand one battery back to its internal logic; True if that is confirmed.

        A failed release stays outstanding and is tried again with every
        update while SLEMS does not control the battery (see
        ``release_pending_since``).
        """
        if not battery.driver.capabilities.controllable or (
            battery.trial is not None and battery.trial.in_trial and not battery.trial.wrote
        ):
            # A battery in its trial is written only by its test: the release
            # would write the registers under trial.
            battery.release_pending_since = None
            return True
        if battery.communication_paused:
            # Nothing is sent while paused; a manual pause released the battery
            # before it began. Connecting would also take the battery's only
            # connection slot until the pause ends.
            return True
        try:
            await battery.driver.release_control()
        except BatteryDriverError as err:
            if battery.release_pending_since is None:
                battery.release_pending_since = time.monotonic()
                _LOGGER.warning("Battery %s not released, trying again: %s", battery.name, err)
            else:
                _LOGGER.debug("Battery %s still not released: %s", battery.name, err)
            return False
        if battery.release_pending_since is not None:
            _LOGGER.info("Battery %s released", battery.name)
        battery.release_pending_since = None
        if battery.trial is not None and battery.trial.wrote:
            battery.trial.wrote = False
            self._schedule_save(BALANCING_SAVE_DELAY_S)
        if battery.trial is not None and battery.trial.observation is not None:
            battery.trial.observation.released(time.monotonic())
        return True

    def trial_writing(self, battery: BatteryRuntime) -> None:
        """The test of a battery in its trial writes: from now on it is to be released."""
        if battery.trial is not None and battery.trial.in_trial and not battery.trial.wrote:
            battery.trial.wrote = True
            self._schedule_save(BALANCING_SAVE_DELAY_S)

    @callback
    def confirm_trial(self, battery: BatteryRuntime) -> bool:
        """The user takes an unclear trial as passed; False if it cannot be confirmed."""
        if battery.trial is None or battery.self_test is not None or not battery.trial.confirm():
            return False
        _LOGGER.info("Trial of %s confirmed by the user", battery.name)
        self.controller.request()
        self._schedule_save(BALANCING_SAVE_DELAY_S)
        self.async_update_listeners()
        return True

    def controls(self, battery: BatteryRuntime) -> bool:
        """Whether SLEMS sends set points to the battery right now."""
        return (
            self.settings.operating_mode is OperatingMode.ACTIVE
            and self.controller.status is ControlStatus.ACTIVE
            and battery.driver.capabilities.controllable
            and not battery.communication_paused
            and (battery.participating or battery.balancing_requested)
        )

    async def async_shutdown(self) -> None:
        """Save learned data and close all battery connections.

        Runs once: the unload calls it before it returns, so the release is
        awaited with its retries; Home Assistant calls it again afterwards (it
        registers every coordinator of an entry for the unload), which must
        not connect to the released batteries once more.
        """
        if self._shut_down:
            return
        self._shut_down = True
        self.controller.shutdown()
        await super().async_shutdown()
        await self.market_prices.async_stop()
        await self._quarters_store.async_save(self._quarters_to_store())
        await self._pv_forecast_log_store.async_save(self.pv_forecast_log.as_dict())
        await self._control_history_store.async_save(self.control_history.as_dict())
        await self._store.async_save(self._data_to_store())
        if self.settings.operating_mode is OperatingMode.ACTIVE:
            await self.controller.async_release(self.batteries)
            # After the unload nothing tries again: a few attempts now.
            for _ in range(SHUTDOWN_RELEASE_ATTEMPTS - 1):
                pending = [b for b in self.batteries if b.release_pending_since is not None]
                if not pending:
                    break
                await asyncio.sleep(SHUTDOWN_RELEASE_WAIT_S)
                for battery in pending:
                    await self.async_release_battery(battery)
            for battery in self.batteries:
                if battery.release_pending_since is not None:
                    _LOGGER.warning(
                        "Battery %s could not be handed back to its own logic", battery.name
                    )
        for battery in self.batteries:
            await battery.driver.close()


def _price_keep(
    grid_charge: GridChargePlan | None, price_hold: PriceHold | None, battery: BatteryGroup
) -> Callable[[datetime], float | None] | None:
    """Stored energy the price plan keeps at a moment (None: outside the plan),
    for the night discharge: the grid charge plan's level, or for the price
    hold the minimum plus what the batteries deliver after the moment."""
    if grid_charge is not None:
        return grid_charge.kept_wh
    if price_hold is None:
        return None
    floor = battery.min_soc_pct / 100 * battery.capacity_wh
    efficiency = battery.charge_efficiency or 1.0

    def kept(moment: datetime) -> float | None:
        if moment >= price_hold.until:
            return None
        return floor + price_hold.delivered_from(moment) / efficiency

    return kept


def _plan_key_battery(battery: ChargeBattery, step_wh: float) -> ChargeBattery:
    """The battery as far as a price plan is kept for it: the stored energy in
    steps and the efficiency in per cent. An efficiency learned from the
    energy counters moves in its last digits with every reading."""
    return replace(battery, stored_wh=round(battery.stored_wh / step_wh), efficiency=round(battery.efficiency, 2))


def _days_left_in_month(local: datetime) -> float:
    """Days from ``local`` until the end of its month (the power price counts per month)."""
    month_end = dt_util.start_of_local_day((local.replace(day=28) + timedelta(days=4)).replace(day=1))
    return max(0.0, (month_end - local).total_seconds() / 86400)


def _with_peak_charge(
    hourly: Mapping[datetime, float] | None, peak_charge: Mapping[datetime, float]
) -> Mapping[datetime, float] | None:
    """The hourly grid charge of the price plan with the charging for peak shaving
    (per quarter hour) as mean power per hour, the larger of both."""
    if not peak_charge:
        return hourly
    result = dict(hourly or {})
    sums: dict[datetime, float] = {}
    for start, power in peak_charge.items():
        hour = start.replace(minute=0)
        sums[hour] = sums.get(hour, 0.0) + power * (QUARTER / timedelta(hours=1))
    for hour, mean in sums.items():
        result[hour] = max(result.get(hour, 0.0), mean)
    return result


def _charge_peak_w(row: Mapping, start: datetime, plan: GridChargePlan) -> float | None:
    """Highest import (W) of a quarter hour of the day plan's hour from
    ``start`` in which the price plan charges from the grid, None if it
    charges in none or evenly: the projected mean import of the hour or half
    hour, with the projected charging from the grid at the power of the
    quarter hour instead of its mean."""
    if row.get("grid_w") is None:
        return None
    halves = row.get("grid_half_w")
    if halves:
        charged = row.get("planned_grid_charge_half_w") or [None, None]
        parts = [(start + HALF_HOUR * i, HALF_HOUR, halves[i], charged[i]) for i in range(2)]
    else:
        parts = [(start, timedelta(hours=1), row["grid_w"], row.get("planned_grid_charge_w"))]
    peak = None
    for begin, span, grid_w, charged_w in parts:
        quarters = [begin + QUARTER * i for i in range(round(span / QUARTER))]
        planned = [plan.charge_w.get(quarter, 0.0) for quarter in quarters if quarter in plan.keep_wh]
        if grid_w is None or not charged_w or not planned or max(planned) <= 0:
            continue
        mean = sum(planned) / len(planned)
        if max(planned) - mean < 1.0:
            continue
        peak = max(peak or 0.0, grid_w + charged_w * (max(planned) / mean - 1))
    return peak


def _charge_halves(
    plan: GridChargePlan | None, peak_charge: Mapping[datetime, float]
) -> Mapping[datetime, float] | None:
    """The grid charge of the price plan per half hour (see
    ``GridChargePlan.half_charge_w``), without the hours the charging for
    peak shaving falls in: those keep the hourly mean of both."""
    if plan is None or not plan.half_charge_w:
        return None
    taken = {start.replace(minute=0) for start in peak_charge}
    return {half: power for half, power in plan.half_charge_w.items() if half.replace(minute=0) not in taken}


def _temperature_near(temperatures: Mapping[datetime, float], hour: datetime) -> float | None:
    """Forecast temperature of ``hour``, else that of the nearest hour forecast:
    a weather forecast leaves out the hour that runs and ends somewhere, and
    hours compared with each other need the same footing."""
    if not temperatures:
        return None
    value = temperatures.get(hour)
    if value is not None:
        return value
    return temperatures[min(temperatures, key=lambda known: abs(known - hour))]


def _quarter_nets(
    wall_now: datetime,
    end: datetime,
    pv_forecast: PvForecast | None,
    consumption_hourly: Mapping[datetime, float],
    grid_load: Mapping[datetime, float],
) -> dict[datetime, float]:
    """Consumption minus PV (Wh) per local quarter hour start until ``end``:
    the hourly consumption forecast spread evenly, PV from the forecast's own
    periods. ``grid_load`` (per hour) is covered by the grid, not the batteries."""
    power = power_lookup(pv_forecast) if pv_forecast else (lambda _moment: 0.0)
    share = QUARTER / timedelta(hours=1)
    nets: dict[datetime, float] = {}
    start = slot_start(wall_now)
    end = dt_util.as_local(end)
    while start < end:
        hour = start.replace(minute=0)
        if hour in consumption_hourly:
            load = (consumption_hourly[hour] - grid_load.get(hour, 0.0)) * share
            nets[start] = load - mean_power(power, start, QUARTER) * share
        start = next_start(start, QUARTER)
    return nets


def _plans_daily_energy(consumer: ConsumerConfig) -> bool:
    """Its usual daily energy is planned (heat pumps have their own forecast
    model, a wallbox charges when a car is there)."""
    return consumer.controllable and consumer.consumer_type not in (
        ConsumerType.HEAT_PUMP,
        ConsumerType.WALLBOX,
    )


def _weather_temperature(state) -> float | None:
    """Current temperature of a weather entity in °C."""
    if state is None:
        return None
    try:
        temperature = float(state.attributes.get("temperature"))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(temperature):
        return None
    unit = state.attributes.get("temperature_unit", UnitOfTemperature.CELSIUS)
    return TemperatureConverter.convert(temperature, unit, UnitOfTemperature.CELSIUS)


def _history_series(rows: list, factor: float) -> list[tuple[float, float | None]]:
    """(time, value × factor) of recorder rows in the compressed format; None if not a number."""
    series: list[tuple[float, float | None]] = []
    for row in rows:
        try:
            value: float | None = float(row["s"]) * factor
        except (KeyError, TypeError, ValueError):
            value = None
        if value is not None and not math.isfinite(value):
            value = None
        series.append((float(row["lu"]), value))
    return series
