"""Projected total state of charge and planned charging for today and tomorrow.

Hour by hour from now until the end of tomorrow, with the corrected PV
forecast and the consumption forecast, following the allocation in a
simplified way. An hour whose consumption is known per half hour (a run that
starts within it) is projected in two parts with the same rules; an hourly
mean would hide what such a run takes from the batteries or the grid:

* Hours with PV surplus: planned charging. With grid friendly charging only
  the surplus above the feed-in limit, until the batteries are full plus the
  safety buffer (see ``grid_friendly``). Below the battery priority SoC,
  as in the allocation, the whole surplus until it is reached. Like the controller, the charging is
  planned again every hour from the projected state of charge, so charging
  held back (feed-in cap) is made up later. The feed-in limit is the
  controller's in the current hour and, like the controller does later, from
  the projected state of charge in the hours after (e.g. lower after a night
  discharge).
* Hours with planned charging from the grid (see grid_charge): the batteries
  charge with it, the grid covers the house.
* Hours with planned feed-in from the batteries: on top of the deficit.
* Surplus hours of a price plan: charging at most up to its cap (room kept for
  cheaper hours), or the planned charging including import from the grid.
* Hours with a deficit: the batteries cover it. With import peak shaving at
  low state of charge only the import above the limit; with night discharge
  at least the planned night discharge, the extra part not below its target
  and not above the maximum grid export while discharging.
* Charge and discharge losses with the one-way efficiency; maximum charge and
  discharge power; the SoC window of the batteries (minimum and maximum SoC).

* Feed-in cap (see feed_in_cap): the surplus above the limit is charged in
  any case; charging below it only as long as the space the cap needs later
  stays free. From the planned export start the batteries feed in until they
  have that space; the night discharge target leaves it free.

* Daily targets of consumers (see consumer_targets): forced runs are part of
  the consumption; the part expected from the surplus takes what is left
  after charging, in order of priority, within its window and at most at the
  consumer's power, before it is exported.

* Batteries with own PV modules and without an input from the grid (see
  own_pv): their stored energy is kept apart. Of the planned charging they
  take at most the forecast of their own modules (none without a forecast
  entry), never from the grid; the other batteries take the rest as far as
  their power and room allow. A decrease of the stored energy (discharging,
  feeding in) is shared by the usable energy of each part.

Other controllable consumers (they run on surplus), grid targets and batteries
in active cell balancing are left out.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from homeassistant.util import dt as dt_util

from .allocation import BatteryGroup
from .consumer_targets import SurplusDemand
from .feed_in_cap import CapPlan
from .grid_friendly import feed_in_limit, planned_charging, remaining_surplus_by_hour
from .local_time import next_start
from .night_discharge import plan_night_discharge
from .pv_forecast import PvForecast, hourly

PERIOD = timedelta(hours=1)
HALF = timedelta(minutes=30)


@dataclass(frozen=True)
class ProjectionSettings:
    grid_friendly_charging: bool
    # Reserve of the charge planning (grid friendly charging).
    charge_buffer_wh: float
    # Safety buffer of the night discharge target.
    night_buffer_wh: float
    peak_shaving: bool
    peak_shaving_grid_limit_w: float
    peak_shaving_soc_threshold_pct: float
    night_discharge: bool
    night_reserve_pct: float
    # Grid export caused by discharging (night discharge) at most.
    discharge_max_grid_export_w: float = math.inf
    # Until then neither grid friendly charging nor night discharge (bad weather mode).
    bad_weather_until: datetime | None = None
    # Below it the whole surplus is charged, without the feed-in limit.
    battery_priority_soc_pct: float = 0.0
    # Other thresholds per local day (automatic battery priority of tomorrow).
    battery_priority_days: tuple[tuple[date, float], ...] = ()


@dataclass(frozen=True)
class OwnPvBattery:
    """A battery of the group that charges only from its own PV modules."""

    stored_wh: float
    full_wh: float
    floor_wh: float
    # Charge power apart from the PV (W).
    max_charge_w: float
    # Forecast of its modules in its native periods (Wh); empty: none.
    pv: PvForecast = field(default_factory=dict)


def own_charge_limit(own: Sequence[OwnPvBattery], max_charge_w: float) -> Callable[[datetime], float] | None:
    """Charge power of the batteries in a local hour (start): those with own
    PV at most the forecast of their modules (None without such batteries)."""
    if not own:
        return None
    others_w = max(0.0, max_charge_w - sum(b.max_charge_w for b in own))
    parts = [(b.max_charge_w, hourly(b.pv) if b.pv else {}) for b in own]

    def limit(hour: datetime) -> float:
        return others_w + sum(min(max_w, pv.get(hour, 0.0)) for max_w, pv in parts)

    return limit


class _OwnSplit:
    """Stored energy of the batteries with own PV and of the others."""

    def __init__(self, own: Sequence[OwnPvBattery], battery: BatteryGroup, stored: float) -> None:
        self._own = list(own)
        self._pv = [hourly(b.pv) if b.pv else {} for b in own]
        self.stored = [b.stored_wh for b in own]
        capacity = battery.capacity_wh
        self._others_full = battery.full_soc_pct / 100 * capacity - sum(b.full_wh for b in own)
        self._others_floor = battery.min_soc_pct / 100 * capacity - sum(b.floor_wh for b in own)
        self._others_max_w = max(0.0, battery.max_charge_w - sum(b.max_charge_w for b in own))
        self.others = stored - sum(self.stored)

    def charge(self, hour: datetime, charge_w: float, share: float, efficiency: float, *, grid: bool) -> float:
        """Part of ``charge_w`` the batteries take (the own ones not from the grid)."""
        if charge_w <= 0 or share <= 0:
            return charge_w
        left = charge_w * share * efficiency
        taken = 0.0
        for index, own in enumerate(self._own if not grid else ()):
            power = min(own.max_charge_w, self._pv[index].get(hour, 0.0))
            energy = min(left, power * share * efficiency, max(0.0, own.full_wh - self.stored[index]))
            self.stored[index] += energy
            left -= energy
            taken += energy
        others = min(
            left, self._others_max_w * share * efficiency, max(0.0, self._others_full - self.others)
        )
        self.others += others
        return (taken + others) / (share * efficiency)

    def settle(self, stored: float) -> None:
        """Share a decrease to ``stored`` by the usable energy of each part."""
        decrease = self.others + sum(self.stored) - stored
        if decrease <= 0:
            self.others -= decrease
            return
        usable = [max(0.0, s - own.floor_wh) for s, own in zip(self.stored, self._own, strict=True)]
        others_usable = max(0.0, self.others - self._others_floor)
        whole = sum(usable) + others_usable
        if whole <= 0:
            self.others -= decrease
            return
        for index, part in enumerate(usable):
            self.stored[index] -= decrease * part / whole
        self.others -= decrease * others_usable / whole


@dataclass(frozen=True)
class HalfHour:
    """Mean powers (W) of a half hour and the state of charge at its end."""

    soc_pct: float
    grid_w: float
    planned_charge_w: float = 0.0
    planned_grid_charge_w: float = 0.0
    planned_discharge_w: float = 0.0
    consumer_w: float = 0.0


@dataclass
class SocProjection:
    """Per local hour start: SoC at the end of the hour, planned charge power and
    the expected grid power (+ import / − export, mean W over the projected part
    of the hour)."""

    soc_pct: dict[datetime, float] = field(default_factory=dict)
    planned_charge_w: dict[datetime, float] = field(default_factory=dict)
    # Part of it from the grid (planned grid charging beyond the surplus).
    planned_grid_charge_w: dict[datetime, float] = field(default_factory=dict)
    # AC power the batteries are expected to deliver (hours with any).
    planned_discharge_w: dict[datetime, float] = field(default_factory=dict)
    grid_w: dict[datetime, float] = field(default_factory=dict)
    # Mean power of the consumers' daily targets taken from the surplus.
    consumer_w: dict[datetime, float] = field(default_factory=dict)
    # Local half hour start -> the same values for the half hours of the
    # hours projected in two parts (``fine_load`` of project_soc).
    halves: dict[datetime, HalfHour] = field(default_factory=dict)


def project_soc(
    now: datetime,
    battery: BatteryGroup,
    pv: Mapping[datetime, float],
    consumption: Mapping[datetime, float] | None,
    load_w: float | None,
    settings: ProjectionSettings,
    today_limit_w: float | None,
    today_extra_wh: float = 0.0,
    cap: CapPlan | None = None,
    demands: Sequence[SurplusDemand] = (),
    grid_load: Mapping[datetime, float] | None = None,
    budget_load: Mapping[datetime, float] | None = None,
    budget_wh: float | None = None,
    budget_until: datetime | None = None,
    grid_charge: Mapping[datetime, float] | None = None,
    battery_export: Mapping[datetime, float] | None = None,
    charge_caps: Mapping[datetime, float] | None = None,
    night_keep: Callable[[datetime], float | None] | None = None,
    own: Sequence[OwnPvBattery] = (),
    fine_load: Mapping[datetime, tuple[float, float]] | None = None,
    discharge_limits: Mapping[datetime, float] | None = None,
    grid_charge_half: Mapping[datetime, float] | None = None,
) -> SocProjection:
    """Project until the end of tomorrow.

    ``pv`` and ``consumption`` are hourly local buckets (Wh). Without a
    consumption forecast ``load_w`` is assumed to stay. ``today_extra_wh`` is
    charged today by batteries outside the group (it lowers the surplus left
    for the group). ``cap`` is the plan of the feed-in cap, None when off.
    ``demands`` are the parts of the daily targets expected from the surplus,
    in order of priority. Battery support (see battery_support): in a deficit
    ``grid_load`` (Wh per hour, part of ``consumption``) comes from the grid,
    ``budget_load`` from the batteries only while ``budget_wh`` (stored
    energy) lasts, until ``budget_until``; later, or without a budget, the
    batteries cover it. ``night_keep``: stored energy the price plan keeps at
    a moment, the night discharge stays above it (see night_discharge).
    ``own``: the batteries of the group with own PV and without an input.
    ``fine_load``: hours whose consumption is known per half hour (mean W of
    each half, in place of ``consumption``, e.g. around a run that starts
    within the hour): they are projected in two parts with the same rules, the
    values of the hour are those of its parts together and ``halves`` has
    each part. ``discharge_limits``: mean power (W) per hour the batteries
    deliver to the house at most (the price plans keep the rest), in each
    part of the hour. ``grid_charge_half``: the planned charging from the
    grid (mean W) per half hour start, both halves of the hours it differs
    within, in place of ``grid_charge``: those hours are projected in two
    parts as well.
    """
    result = SocProjection()
    capacity = battery.capacity_wh
    efficiency = battery.charge_efficiency or 1.0
    if capacity <= 0:
        return result
    local_now = dt_util.as_local(now)
    today = local_now.date()
    end = dt_util.start_of_local_day(local_now) + timedelta(days=2)
    stored = battery.soc_pct / 100 * capacity
    full = battery.full_soc_pct / 100 * capacity
    # Energy each demand still takes.
    left = [demand.energy_wh for demand in demands]
    budget_left = budget_wh
    split = _OwnSplit(own, battery, stored) if own else None
    own_limit = own_charge_limit(own, battery.max_charge_w)

    def charge_plan(hour: datetime, start: datetime) -> dict[datetime, float]:
        day_end = dt_util.start_of_local_day(hour) + timedelta(days=1)
        by_hour = remaining_surplus_by_hour(pv, consumption, load_w, start, day_end)
        if fine:
            by_hour = [entry for entry in by_hour if entry[0] not in fine]
            for fine_hour, loads in fine.items():
                for index, half_load in enumerate(loads):
                    begin = fine_hour + HALF * index
                    hours = (begin + HALF - max(begin, start)) / PERIOD
                    surplus_w = pv.get(fine_hour, 0.0) - half_load
                    if hours > 0 and begin < day_end and surplus_w > 0:
                        by_hour.append((begin, surplus_w, hours))
            by_hour.sort(key=lambda entry: entry[0])
        needed = max(0.0, full - stored) / efficiency + settings.charge_buffer_wh
        surplus = [(power, hours) for _, power, hours in by_hour]
        if hour.date() == today:
            needed += today_extra_wh
        if hour == first_hour:
            # Still the current state of charge: the controller's limit.
            limit = today_limit_w
        elif settings.grid_friendly_charging and not _bad_weather(settings, hour):
            # Like the controller later: from the state of charge of that hour.
            limit = feed_in_limit(surplus, needed, battery.max_charge_w)
            if limit is not None and cap is not None:
                limit = min(limit, cap.limit_w)
        else:
            limit = None
        charges = planned_charging(surplus, limit, battery.max_charge_w, needed)
        return {start: charge for (start, _, _), charge in zip(by_hour, charges, strict=True)}

    fine = dict(fine_load or {})
    charge_half = grid_charge_half or {}
    for half in charge_half:
        half_hour = half.replace(minute=0)
        if half_hour not in fine:
            whole = consumption.get(half_hour, load_w or 0.0) if consumption is not None else load_w or 0.0
            fine[half_hour] = (whole, whole)

    def charge_from_grid(hour: datetime, begin: datetime) -> float | None:
        """Planned charging from the grid in the part of the hour from ``begin``."""
        if hour in charge_half or hour + HALF in charge_half:
            return charge_half.get(begin, 0.0)
        return (grid_charge or {}).get(hour)
    hour = first_hour = local_now.replace(minute=0, second=0, microsecond=0)
    while hour < end:
        hour_end = next_start(hour, PERIOD)
        hour_share = (hour + PERIOD - max(hour, local_now)) / PERIOD
        pv_w = pv.get(hour, 0.0)
        if hour in fine:
            parts = [(hour + HALF * index, hour + HALF * (index + 1), load) for index, load in enumerate(fine[hour])]
            parts = [part for part in parts if part[1] > local_now]
        else:
            load = consumption.get(hour, load_w or 0.0) if consumption is not None else load_w or 0.0
            parts = [(hour, hour + PERIOD, load)]
        # The charging of the hour is planned once, for all its parts.
        plan: dict[datetime, float] | None = None
        done: list[tuple[float, _Part]] = []
        for begin, part_end, load in parts:
            start = max(begin, local_now)
            share = (part_end - start) / PERIOD
            part = _Part()
            stored_before = stored
            # Highest stored energy that leaves the space the feed-in cap needs.
            allowed = full - cap.space_needed_at(min(part_end, hour_end)) if cap is not None else full
            if pv_w > load:
                if plan is None:
                    plan = charge_plan(hour, start)
                charge = plan.get(begin, 0.0)
                priority_pct = dict(settings.battery_priority_days).get(hour.date(), settings.battery_priority_soc_pct)
                priority_wh = priority_pct / 100 * capacity - stored
                surplus_w = min(pv_w - load, battery.max_charge_w)
                if priority_wh > 0 and surplus_w > charge:
                    # Battery priority: the whole surplus until its SoC is reached,
                    # the planned charging for the rest of the hour.
                    hours = min(share, priority_wh / (surplus_w * efficiency))
                    charge = (surplus_w * hours + charge * (share - hours)) / share
                # The plan includes the buffer (it lowers the feed-in limit); only
                # what still fits into the batteries is charged.
                room = max(0.0, min(full, allowed) - stored)
                charge = min(charge, room / (share * efficiency))
                if (cap_w := (charge_caps or {}).get(hour)) is not None:
                    # Room kept for cheaper hours (see grid_charge).
                    charge = min(charge, cap_w)
                if (planned_w := charge_from_grid(hour, begin)) and planned_w > charge:
                    # Charging from the grid on top of the surplus.
                    charge = min(planned_w, max(0.0, full - stored) / (share * efficiency))
                if cap is not None and hour in cap.hourly:
                    charge = max(charge, cap.hourly[hour].absorbed_wh / hour_share)
                    charge = min(charge, max(0.0, full - stored) / (share * efficiency))
                if split is not None:
                    charge = split.charge(hour, charge, share, efficiency, grid=False)
                part.charge_w = charge
                if charge > pv_w - load:
                    part.grid_charge_w = charge - (pv_w - load)
                stored = min(max(stored, full), stored + charge * share * efficiency)
                consumers = _take_surplus(demands, left, max(0.0, pv_w - load - charge) * share, start, part_end)
                if consumers > 0:
                    part.consumer_w = consumers / share
            elif charge := charge_from_grid(hour, begin):
                # Planned charging from the grid (see grid_charge): the grid
                # covers the house, the batteries charge.
                room = max(0.0, full - stored)
                charge = min(charge, room / (share * efficiency))
                if split is not None:
                    charge = split.charge(hour, charge, share, efficiency, grid=True)
                part.charge_w = charge
                if charge > 0:
                    part.grid_charge_w = charge
                stored += charge * share * efficiency
            else:
                deficit = load - pv_w
                unsupported = (grid_load or {}).get(hour, 0.0)
                auto = (budget_load or {}).get(hour, 0.0)
                if auto and budget_left is not None and (budget_until is None or hour < budget_until):
                    covered = min(auto, budget_left * efficiency / share)
                    budget_left -= covered * share / efficiency
                    unsupported += auto - covered
                supported = deficit - min(deficit, unsupported)
                if (limit := (discharge_limits or {}).get(hour)) is not None:
                    supported = min(supported, limit)
                stored = _discharge(
                    stored,
                    supported,
                    share,
                    start,
                    battery,
                    pv,
                    consumption,
                    settings,
                    cap,
                    demands,
                    night_keep,
                    own_limit,
                )
                if (export := (battery_export or {}).get(hour)):
                    # Planned feed-in from the batteries on top (see grid_charge).
                    floor = battery.min_soc_pct / 100 * capacity
                    stored = max(floor, stored - export * share / efficiency)
            if (
                cap is not None
                and cap.export_start is not None
                and cap.next_block is not None
                and part_end > cap.export_start
                and begin < cap.next_block.start
                and stored > allowed
            ):
                export_w = max(0.0, min(battery.max_discharge_w, cap.limit_w - max(0.0, pv_w - load)))
                floor = battery.min_soc_pct / 100 * capacity
                stored = max(floor, allowed, stored - export_w * share / efficiency)
            if split is not None:
                split.settle(stored)
            # Battery AC power from the change of the stored energy (losses on the AC side).
            change = (stored - stored_before) / share
            battery_ac = change / efficiency if change > 0 else change * efficiency
            part.discharge_w = max(0.0, -battery_ac)
            part.grid_w = load + (part.consumer_w or 0.0) - pv_w + battery_ac
            done.append((share, part))
            if hour in fine:
                result.halves[begin] = HalfHour(
                    soc_pct=stored / capacity * 100,
                    grid_w=part.grid_w,
                    planned_charge_w=part.charge_w or 0.0,
                    planned_grid_charge_w=part.grid_charge_w or 0.0,
                    planned_discharge_w=part.discharge_w,
                    consumer_w=part.consumer_w or 0.0,
                )
        result.soc_pct[hour] = stored / capacity * 100

        if (charge_w := _mean(done, "charge_w")) is not None:
            result.planned_charge_w[hour] = charge_w
        if (grid_charge_w := _mean(done, "grid_charge_w")) is not None:
            result.planned_grid_charge_w[hour] = grid_charge_w
        if (consumer_w := _mean(done, "consumer_w")) is not None:
            result.consumer_w[hour] = consumer_w
        if discharge_w := _mean(done, "discharge_w"):
            result.planned_discharge_w[hour] = discharge_w
        result.grid_w[hour] = _mean(done, "grid_w")
        hour = hour_end
    return result


def _mean(done: Sequence[tuple[float, _Part]], name: str) -> float | None:
    """Mean of a value over the parts of an hour, None if none has it."""
    if len(done) == 1:
        return getattr(done[0][1], name)
    values = [(share, getattr(part, name)) for share, part in done]
    if all(value is None for _, value in values):
        return None
    return sum(share * (value or 0.0) for share, value in values) / sum(share for share, _ in values)


@dataclass
class _Part:
    """A projected hour, or a half hour of one projected in two parts
    (mean W; None: not planned in it)."""

    charge_w: float | None = None
    grid_charge_w: float | None = None
    consumer_w: float | None = None
    discharge_w: float = 0.0
    grid_w: float = 0.0


def _take_surplus(
    demands: Sequence[SurplusDemand],
    left: list[float],
    surplus_wh: float,
    start: datetime,
    end: datetime,
) -> float:
    """Energy the demands take from ``surplus_wh`` between ``start`` and ``end``."""
    taken = 0.0
    for index, demand in enumerate(demands):
        overlap = (min(end, demand.end) - max(start, demand.start)) / PERIOD
        if overlap <= 0 or left[index] <= 0:
            continue
        wh = min(surplus_wh - taken, demand.power_w * overlap, left[index])
        if wh <= 0:
            break
        left[index] -= wh
        taken += wh
    return taken


def _bad_weather(settings: ProjectionSettings, moment: datetime) -> bool:
    return settings.bad_weather_until is not None and moment < settings.bad_weather_until


def _discharge(
    stored: float,
    deficit_w: float,
    share: float,
    start: datetime,
    battery: BatteryGroup,
    pv: Mapping[datetime, float],
    consumption: Mapping[datetime, float] | None,
    settings: ProjectionSettings,
    cap: CapPlan | None = None,
    demands: Sequence[SurplusDemand] = (),
    night_keep: Callable[[datetime], float | None] | None = None,
    charge_limit: Callable[[datetime], float] | None = None,
) -> float:
    """Stored energy after covering ``deficit_w`` for ``share`` of an hour;
    ``charge_limit``: see night_discharge."""
    capacity = battery.capacity_wh
    efficiency = battery.charge_efficiency or 1.0
    floor = battery.min_soc_pct / 100 * capacity
    soc = stored / capacity * 100
    if settings.peak_shaving and soc <= settings.peak_shaving_soc_threshold_pct:
        power = min(max(0.0, deficit_w - settings.peak_shaving_grid_limit_w), battery.max_discharge_w)
        return min(stored, max(floor, stored - power * share / efficiency))
    power = min(deficit_w, battery.max_discharge_w)
    after = min(stored, max(floor, stored - power * share / efficiency))
    threshold = settings.peak_shaving_soc_threshold_pct / 100 * capacity
    if settings.peak_shaving and after < threshold and power > 0:
        # Down to the threshold of peak shaving the whole deficit, for the
        # rest of the time only what lies above the import limit.
        rest = share - (stored - threshold) * efficiency / power
        above = min(max(0.0, deficit_w - settings.peak_shaving_grid_limit_w), battery.max_discharge_w)
        return max(floor, threshold - above * rest / efficiency)
    if not settings.night_discharge or consumption is None or _bad_weather(settings, start):
        return after
    plan = plan_night_discharge(
        start,
        soc,
        capacity,
        efficiency,
        efficiency,
        pv,
        consumption,
        settings.night_reserve_pct,
        settings.night_buffer_wh,
        # As in the control: below the threshold of peak shaving only peaks.
        max(floor, threshold) if settings.peak_shaving else floor,
        (lambda moment: battery.full_soc_pct / 100 * capacity - cap.space_needed_at(moment))
        if cap is not None
        else None,
        full_wh=battery.full_soc_pct / 100 * capacity,
        max_charge_w=battery.max_charge_w,
        demands=demands,
        keep=night_keep,
        charge_limit=charge_limit,
    )
    if plan is None:
        return after
    # As in the allocation: at least the night discharge; the part beyond the
    # deficit stops at the target.
    extra = min(
        max(0.0, plan.power_w - power),
        battery.max_discharge_w - power,
        settings.discharge_max_grid_export_w,
    )
    return max(min(after, plan.target_wh), after - extra * share / efficiency)
