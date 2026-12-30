"""Charging the batteries from the grid and feeding in from them when it pays
(both optional, price aware).

Planned quarter hour by quarter hour (the backtest: hour by hour) until PV
refills the batteries, at most until the end of the prices (known or
estimated, see market_prices.estimate_prices), with
dynamic programming over the stored energy (steps of ``STEP_PCT`` of the
capacity). In each period with a deficit the batteries may
cover all of it (exactly, levels in between interpolated), a part of it in steps, nothing
(*hold*), or charge from the grid. Costs:

* import price × grid import of the period,
* per kWh charged from the grid: the wear costs and the minimum gain (so a
  charge must save more than that, after both conversion losses),
* per kWh the batteries could have delivered but kept: the minimum gain (as
  the price hold, a shift must be worth it). It decides in its period only
  and is no cost of the plan before it: energy kept over many periods is
  shifted once, and the house draws far more from the grid meanwhile than
  the batteries hold,
* a tiny amount per hour of earlier charging, so of equal plans the one that
  charges later wins: home storage ages mostly with time at a high state of
  charge, not with the cycle itself,
* feeding in from the batteries beyond the deficit (optional): the credit of
  the period is a gain, the minimum gain and the wear costs a cost (the
  energy is mostly refilled later, an extra cycle; it would rarely pay
  instead of covering the house later, so this hardly holds back an export
  without one); not below the export floor (morning reserve) and at most the
  export power.

Energy left at the refill is worth nothing (PV fills the batteries anyway);
if the plan ends before (prices unknown), it is worth the lowest import
price of the plan (at least 0), after the discharge losses.

The plan is made again with every new state of charge, so deviations of the
forecast correct themselves; only its first period is acted on, and what it
decides there stays for the running quarter hour (``QuarterDecision``). The SoC
projection works with hours and gets the plan summed up per hour
(``GridChargePlan.hourly_*``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import math

from homeassistant.util import dt as dt_util

from .local_time import next_start

HOUR = timedelta(hours=1)
HALF = timedelta(minutes=30)
QUARTER = timedelta(minutes=15)
STEP_PCT = 1.0
MIN_STEP_WH = 25.0
# Cost (ct) per kWh and hour of charging earlier than needed (tie breaker).
EARLY_CT = 0.01
# Import limits above this month's peak tried with a power price (shares of
# the batteries' power above it, closer together at the low end where the
# gain changes most), the share of the days left today's saving counts for
# while it cannot be learned from the prices, and what a higher limit must
# gain at least (currency); see choose_import_limit.
RAISE_SHARES = (0.15, 0.3, 0.5, 0.75, 1.0)
RAISE_DAY_SHARE = 0.5
RAISE_MIN_GAIN = 1.0
# Days of prices the share of the days is learned from, and how many of them
# it needs (see raise_day_share).
RAISE_HISTORY_DAYS = 28
RAISE_MIN_HISTORY_DAYS = 14


@dataclass(frozen=True)
class ChargeBattery:
    capacity_wh: float
    stored_wh: float
    floor_wh: float
    # Highest stored energy reached by charging from the grid.
    grid_max_wh: float
    # Charge power of the batteries (from the grid only up to ``grid_charge_w``).
    max_charge_w: float
    max_discharge_w: float
    # One way efficiency (AC to stored and back).
    efficiency: float
    wear_ct: float
    # Highest stored energy (PV surplus); None: the capacity.
    full_wh: float | None = None
    # AC power charged from the grid at most; None: ``max_charge_w``.
    grid_charge_w: float | None = None


@dataclass(frozen=True)
class GridChargePlan:
    # Per local period start: AC power the batteries charge (W) in periods they
    # charge from the grid (in a surplus period including the PV surplus).
    charge_w: Mapping[datetime, float]
    # Per local period start: the mean power the batteries may deliver (W),
    # only for periods in which they deliver less than the deficit.
    limits_w: Mapping[datetime, float]
    until: datetime
    # Expected saving against the batteries working as usual (ct).
    saving_ct: float
    # Per local period start: AC power fed in from the batteries beyond the deficit (W).
    export_w: Mapping[datetime, float] = field(default_factory=dict)
    # Per local period start of a surplus period: the batteries take at most
    # this (W) of the PV surplus, the rest is fed in (room kept for cheaper periods).
    charge_caps_w: Mapping[datetime, float] = field(default_factory=dict)
    period: timedelta = QUARTER
    # The same as mean power per local hour start, for the SoC projection: in
    # an hour with a limit the batteries deliver ``hourly_limits_w`` in total.
    hourly_charge_w: Mapping[datetime, float] = field(default_factory=dict)
    hourly_limits_w: Mapping[datetime, float] = field(default_factory=dict)
    hourly_export_w: Mapping[datetime, float] = field(default_factory=dict)
    hourly_caps_w: Mapping[datetime, float] = field(default_factory=dict)
    # The charging as mean power per local half hour start, of the hours it
    # differs within (a plan by quarter hours): the projection shows a quarter
    # hour charged in where it is, not spread over its hour.
    half_charge_w: Mapping[datetime, float] = field(default_factory=dict)
    # Per local period start: the stored energy (Wh) the plan needs at its
    # start, the minimum plus what it still uses later (the stored energy
    # above the lowest level after it is not needed until the end).
    keep_wh: Mapping[datetime, float] = field(default_factory=dict)
    # With a power price: the import the plan was made for when that is above
    # this month's peak (see choose_import_limit), and what raising the peak
    # to it is expected to gain until the end of the month (currency).
    raised_limit_w: float | None = None
    raised_gain: float | None = None

    def charge_at(self, moment: datetime) -> float:
        return self.charge_w.get(slot_start(moment, self.period), 0.0)

    def charge_left_wh(self, moment: datetime) -> float:
        """Energy (AC Wh) the plan charges from the period of ``moment`` on
        without a break (0 if it does not charge then)."""
        start = slot_start(moment, self.period)
        total = 0.0
        while self.charge_w.get(start, 0.0) > 0:
            total += self.charge_w[start] * (self.period / HOUR)
            start = next_start(start, self.period)
        return total

    def export_at(self, moment: datetime) -> float:
        return self.export_w.get(slot_start(moment, self.period), 0.0)

    def limit_w(self, moment: datetime) -> float | None:
        return self.limits_w.get(slot_start(moment, self.period))

    def acts_from(self, moment: datetime) -> datetime | None:
        """Start of the first period from ``moment`` on in which the plan charges
        from the grid or keeps the energy (None: in none)."""
        first = slot_start(moment, self.period)
        starts = [
            start
            for start in (*(s for s, power in self.charge_w.items() if power > 0), *self.limits_w)
            if start >= first
        ]
        return min(starts, default=None)

    def charge_cap_at(self, moment: datetime) -> float | None:
        return self.charge_caps_w.get(slot_start(moment, self.period))

    def kept_wh(self, moment: datetime) -> float | None:
        """Stored energy the plan needs at ``moment`` (None: outside the plan)."""
        return self.keep_wh.get(slot_start(moment, self.period))


@dataclass
class PlanTiming:
    """How long the price plans take (diagnostics: whether a slow host needs
    a coarser plan)."""

    plans: int = 0
    last_s: float | None = None
    max_s: float = 0.0
    total_s: float = 0.0
    # Periods of the last plan.
    periods: int = 0

    def add(self, seconds: float, periods: int) -> None:
        self.plans += 1
        self.last_s = seconds
        self.max_s = max(self.max_s, seconds)
        self.total_s += seconds
        self.periods = periods

    def as_dict(self) -> dict:
        return {
            "plans": self.plans,
            "last_s": None if self.last_s is None else round(self.last_s, 3),
            "mean_s": round(self.total_s / self.plans, 3) if self.plans else None,
            "max_s": round(self.max_s, 3),
            "periods": self.periods,
        }


# Days kept by PlanChanges.
PLAN_CHANGE_DAYS = 14


def price_decision(
    limit_w: float | None, charge_w: float, export_w: float, charge_cap_w: float | None
) -> str:
    """What the price plans decide for the batteries right now."""
    if charge_w > 0:
        return "charge"
    if export_w > 0:
        return "export"
    if limit_w is not None:
        return "hold" if limit_w <= 0 else "limit"
    if charge_cap_w is not None:
        return "room"
    return "normal"


@dataclass
class QuarterDecision:
    """What the price plans decide for the batteries, kept for the running quarter hour.

    The plan is made again every minute for what is left of the quarter hour:
    its charge power then rises in steps as the time shrinks and drops out
    for the last minutes, and between keeping the energy and covering the
    house it changes back and forth, which starts and stops the batteries.
    The first decision of a quarter hour stays until it ends; the following
    quarter hours take up what that leaves over. A new one at once when what
    the plans rest on changes (``token``: settings, new prices).
    """

    _slot: datetime | None = None
    _token: object = None
    _values: tuple = ()

    def keep(self, moment: datetime, token: object, values: tuple) -> tuple:
        """``values`` for the quarter hour of ``moment``: those of its first call."""
        slot = slot_start(moment)
        if slot != self._slot or token != self._token:
            self._slot, self._token, self._values = slot, token, values
        return self._values


def shown_charge_w(
    plan: GridChargePlan | None, running: tuple[datetime, float] | None
) -> dict[datetime, float]:
    """Charging from the grid to show (W per period start): that of ``plan``,
    and before it the power kept for the running quarter hour (its start and
    W, see QuarterDecision) where the plan made for its last minutes has
    dropped it while the batteries still charge."""
    planned = dict(plan.charge_w) if plan is not None else {}
    if running is None or planned.get(running[0], 0.0) > 0:
        return planned
    return {running[0]: running[1], **planned}


@dataclass
class PlanChanges:
    """How often the price plans change their decision (diagnostics: whether a
    steadier plan with a hysteresis is needed). Per local day: changes within
    the same quarter hour (back and forth), changes at the start of a quarter
    hour, quarter hours with a decision other than normal."""

    days: dict[str, list[int]] = field(default_factory=dict)
    _slot: datetime | None = None
    _decision: str | None = None
    _counted_slot: datetime | None = None

    def add(self, moment: datetime, decision: str) -> None:
        slot = slot_start(moment)
        day = self.days.setdefault(slot.date().isoformat(), [0, 0, 0])
        if self._decision is not None and decision != self._decision:
            day[0 if slot == self._slot else 1] += 1
        if decision != "normal" and slot != self._counted_slot:
            day[2] += 1
            self._counted_slot = slot
        self._slot, self._decision = slot, decision
        for old in sorted(self.days)[:-PLAN_CHANGE_DAYS]:
            del self.days[old]

    def as_dict(self) -> dict:
        return {
            day: {"within_quarter": values[0], "at_new_quarter": values[1], "planned_quarters": values[2]}
            for day, values in sorted(self.days.items())
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> PlanChanges:
        changes = cls()
        for day, values in (data or {}).items():
            changes.days[day] = [
                int(values.get("within_quarter", 0)),
                int(values.get("at_new_quarter", 0)),
                int(values.get("planned_quarters", 0)),
            ]
        return changes


def slot_start(moment: datetime, period: timedelta = QUARTER) -> datetime:
    """Local start of the period (a quarter hour or an hour) ``moment`` falls in."""
    local = dt_util.as_local(moment)
    minutes = int(period.total_seconds() // 60)
    return local.replace(minute=local.minute - local.minute % minutes, second=0, microsecond=0)


def hourly_means(
    values: Mapping[datetime, float],
    starts: list[datetime],
    default: Mapping[datetime, float] | None = None,
    span: timedelta = HOUR,
) -> dict[datetime, float]:
    """Mean power (W) per local hour start of power per period (W), over the
    planned periods ``starts`` of the hours with a value; a period without a
    value counts ``default`` or 0. ``span``: per half hour instead."""
    hours: dict[datetime, list[float]] = {}
    for start in starts:
        power = values.get(start)
        if power is None:
            power = (default or {}).get(start, 0.0)
        hours.setdefault(slot_start(start, span), []).append(power)
    wanted = {slot_start(start, span) for start in values}
    return {hour: sum(powers) / len(powers) for hour, powers in hours.items() if hour in wanted}


def half_hour_means(values: Mapping[datetime, float], starts: list[datetime]) -> dict[datetime, float]:
    """Mean power (W) per local half hour start of power per quarter hour,
    both halves of every hour whose halves differ (see ``hourly_means``)."""
    halves = hourly_means(values, starts, span=HALF)
    result: dict[datetime, float] = {}
    for hour in {slot_start(start, HOUR) for start in halves}:
        pair = [halves.get(hour + HALF * index, 0.0) for index in range(2)]
        if abs(pair[0] - pair[1]) > 1e-6:
            result.update({hour + HALF * index: power for index, power in enumerate(pair)})
    return result


def plan_grid_charge(
    now: datetime,
    battery: ChargeBattery,
    deficits: Mapping[datetime, float],
    prices: Mapping[datetime, float | None],
    until: datetime | None,
    min_gain_ct: float,
    import_limit_w: float = math.inf,
    export_prices: Mapping[datetime, float | None] | None = None,
    export_floor_wh: float = 0.0,
    export_max_w: float = math.inf,
    battery_export: bool = True,
    period: timedelta = QUARTER,
    grid_loads: Mapping[datetime, float] | None = None,
    hold_limit_w: float = math.inf,
) -> GridChargePlan | None:
    """Plan of the periods from now until ``until`` (refill) or the last known price.

    ``deficits``: consumption minus PV per local period start (Wh of the whole
    period); negative is a PV surplus: the batteries take it (or part of it,
    the rest is fed in at the period's credit) and may charge from the grid
    on top. ``prices``: import price, ``export_prices``: feed-in credit
    (ct/kWh), per local period start. ``battery_export``: feeding in from the
    batteries beyond the deficit is allowed. ``grid_loads``: import (Wh per
    period) the batteries do not cover and ``deficits`` leave out, counted
    against ``import_limit_w``. ``hold_limit_w``: import the house may reach
    while the batteries keep their energy (with a power price this month's
    peak: a few cents saved per kWh are not worth a higher peak for the whole
    month); beyond it they cover the deficit. None without a price for the
    current period or if the plan does not differ from the batteries working
    as usual.
    """
    local_now = dt_util.as_local(now)
    first = slot_start(local_now, period)
    hours: list[tuple[datetime, float, float]] = []  # (period start, share, price)
    hour = first
    end = until or first + timedelta(hours=36)
    while hour < end and prices.get(hour) is not None:
        share = (hour + period - local_now) / period if hour == first else 1.0
        hours.append((hour, share, prices[hour]))
        hour = next_start(hour, period)
    if not hours:
        return None
    refilled = until is not None and hour >= until
    # Power (W) to energy (Wh) of a whole period.
    length = period / HOUR
    step = max(MIN_STEP_WH, battery.capacity_wh * STEP_PCT / 100)
    eff = battery.efficiency or 1.0
    levels = int(battery.capacity_wh // step) + 1
    floor = min(levels - 1, math.ceil(battery.floor_wh / step - 1e-9))
    grid_top = int(battery.grid_max_wh // step + 1e-9)
    full_top = (battery.full_wh if battery.full_wh is not None else battery.capacity_wh) / step
    grid_power = battery.max_charge_w if battery.grid_charge_w is None else battery.grid_charge_w
    # Energy left at the end replaces later import; never worth less than nothing
    # (a negative price in the plan says nothing about later hours).
    left_value = 0.0 if refilled else max(0.0, min(price for _, _, price in hours)) * eff
    credits = export_prices or {}

    stored = battery.stored_wh / step
    export_floor = export_floor_wh / step
    position, early_block = _charge_positions(hours, deficits, import_limit_w)

    # An option: (kind, stored level after, AC Wh delivered / charged, cost of
    # the hour incl. penalties, money of the hour in ct, what keeping energy
    # costs in it: part of the cost, decides in this hour only).
    def options(x: float, index: int) -> list[tuple[str, float, float, float, float, float]]:
        hour, share, price = hours[index]
        net = deficits.get(hour, 0.0) * share
        credit = credits.get(hour) or 0.0
        early = (battery.wear_ct + min_gain_ct + EARLY_CT * (len(hours) - position[index]) * length) / 1000
        span = share * length
        # Keeping the energy where the plan charges early is no shift to judge (see _charge_positions).
        kept_ct = EARLY_CT / 100 if index in early_block else min_gain_ct
        # Import the batteries do not cover counts against the import limit.
        uncovered = (grid_loads or {}).get(hour, 0.0) * share
        import_room = import_limit_w * span - uncovered
        hold_room = hold_limit_w * span - uncovered
        if net < 0:
            surplus = -net
            room = max(0.0, full_top - x) * step / eff
            pv_max = min(surplus, battery.max_charge_w * span, room)
            money = -credit * (surplus - pv_max) / 1000
            result = [("absorb", x + pv_max * eff / step, pv_max, money, money, 0.0)]
            # Less than the surplus: the rest is fed in now, room kept for later.
            k = 0
            while k * step / eff < pv_max - 1e-6:
                part = k * step / eff
                money = -credit * (surplus - part) / 1000
                result.append(("cap", x + k, part, money + min_gain_ct * (pv_max - part) / 1000, money, 0.0))
                k += 1
            # The whole surplus and more from the grid.
            grid_max = min(
                battery.max_charge_w * span - pv_max, grid_power * span, max(0.0, import_room)
            )
            level = x + pv_max * eff / step
            k = 1
            while k * step / eff <= grid_max + 1e-6 and level + k <= grid_top + 1e-9:
                charged = k * step / eff
                money = -credit * (surplus - pv_max) / 1000 + price * charged / 1000
                result.append(("charge", level + k, pv_max + charged, money + early * k * step, money, 0.0))
                k += 1
            return result
        deficit = net
        # The whole deficit as far as the batteries can deliver it.
        full = min(deficit, battery.max_discharge_w * span, max(0.0, x - floor) * step * eff)
        money = price * (deficit - full) / 1000
        result = [("full", x - full / eff / step, full, money, money, 0.0)]
        # Less than that (hold or part): the energy kept costs the minimum gain.
        k = 0
        while k * step * eff < full - 1e-6:
            part = k * step * eff
            if deficit - part > hold_room + 1e-6:
                # Keeping that much would raise this month's peak.
                k += 1
                continue
            money = price * (deficit - part) / 1000
            kept = kept_ct * (full - part) / 1000
            result.append(("part" if k else "hold", x - k, part, money + kept, money, kept))
            k += 1
        # Feeding in beyond the deficit, with a credit of the hour.
        hour_credit = credits.get(hour)
        if battery_export and hour_credit is not None and full >= deficit - 1e-6:
            room = min(battery.max_discharge_w * span - full, export_max_w * span)
            level = x - full / eff / step
            k = 1
            while k * step * eff <= room + 1e-6 and level - k >= max(export_floor, floor) - 1e-9:
                fed = k * step * eff
                money = price * (deficit - full) / 1000 - hour_credit * fed / 1000
                # The wear: energy fed in is mostly refilled later (an extra cycle).
                cost = money + (min_gain_ct + battery.wear_ct) * fed / 1000
                result.append(("export", level - k, fed, cost, money, 0.0))
                k += 1
        # Charging from the grid (the house from the grid too).
        charge_ac_max = min(
            battery.max_charge_w * span, grid_power * span, max(0.0, import_room - deficit)
        )
        k = 1
        while x + k <= grid_top + 1e-9 and k * step / eff <= charge_ac_max + 1e-6:
            charged = k * step / eff
            money = price * (deficit + charged) / 1000
            kept = kept_ct * full / 1000
            result.append(("charge", x + k, charged, money + early * k * step + kept, money, kept))
            k += 1
        return result

    def after(costs: list[float], x: float) -> float:
        """Cost to go at a fractional level (linear between the levels)."""
        x = min(max(x, 0.0), levels - 1)
        low = int(x)
        high = min(low + 1, levels - 1)
        return costs[low] + (costs[high] - costs[low]) * (x - low)

    # stages[i][s]: cost from hour i on with stored level s, of the option
    # that costs least there, without what keeping energy costs in it.
    stages: list[list[float]] = [
        [-max(0.0, s - floor) * step / 1000 * left_value for s in range(levels)]
    ]
    for index in range(len(hours) - 1, -1, -1):
        following = stages[0]
        stage = []
        for s in range(levels):
            _, target, _, cost, _, kept = min(
                options(s, index), key=lambda option: option[3] + after(following, option[1])
            )
            stage.append(cost - kept + after(following, target))
        stages.insert(0, stage)

    charge: dict[datetime, float] = {}
    limits: dict[datetime, float] = {}
    exports: dict[datetime, float] = {}
    caps: dict[datetime, float] = {}
    levels_wh: dict[datetime, float] = {}
    # Per period: what the batteries would deliver to the house or take of
    # the PV surplus as usual (W), for the hourly sums of the limits and caps.
    delivered: dict[datetime, float] = {}
    absorbed: dict[datetime, float] = {}
    planned_money = 0.0
    level = stored
    for index, (hour, share, _) in enumerate(hours):
        chosen = options(level, index)
        kind, target, energy, _, money, _ = min(
            chosen, key=lambda option: option[3] + after(stages[index + 1], option[1])
        )
        span = share * length
        levels_wh[hour] = level * step
        # The first option covers the whole deficit or takes the whole surplus.
        usual_kind, _, usual_energy, _, _, _ = chosen[0]
        (absorbed if usual_kind == "absorb" else delivered)[hour] = usual_energy / span
        planned_money += money
        if kind == "charge":
            charge[hour] = energy / span
            limits[hour] = 0.0
        elif kind in ("hold", "part"):
            limits[hour] = energy / span
        elif kind == "export":
            exports[hour] = energy / span
        elif kind == "cap":
            caps[hour] = energy / span
        level = target
    if not charge and not limits and not exports and not caps:
        return None
    # From the end backwards: the lowest level from each period on.
    keep: dict[datetime, float] = {}
    lowest = level
    for hour in reversed(list(levels_wh)):
        lowest = min(lowest, levels_wh[hour] / step)
        keep[hour] = (levels_wh[hour] / step - lowest + floor) * step
    usual = _usual_money(battery, hours, deficits, credits, step, eff, floor, full_top, stored, length)
    starts = [hour for hour, _, _ in hours]
    return GridChargePlan(
        charge_w=charge,
        limits_w=limits,
        until=hours[-1][0] + period,
        saving_ct=max(0.0, usual - planned_money),
        export_w=exports,
        charge_caps_w=caps,
        period=period,
        hourly_charge_w=hourly_means(charge, starts),
        hourly_limits_w=hourly_means(limits, starts, delivered),
        hourly_export_w=hourly_means(exports, starts),
        hourly_caps_w=hourly_means(caps, starts, absorbed),
        half_charge_w=half_hour_means(charge, starts) if period < HALF else {},
        keep_wh=keep,
    )


def day_value(prices: Sequence[float], efficiency: float, cost_ct: float) -> float:
    """What a kWh from the batteries gains on a day with these import prices
    (ct): charged in the cheapest sixth of its periods and used in the most
    expensive sixth, after both conversion losses and ``cost_ct`` (wear,
    minimum gain); 0 on a day whose spread does not cover them."""
    if not prices:
        return 0.0
    ordered = sorted(prices)
    count = max(1, len(ordered) // 6)
    low = sum(ordered[:count]) / count
    high = sum(ordered[-count:]) / count
    return max(0.0, high - low / (efficiency or 1.0) ** 2 - cost_ct)


def raise_day_share(
    history: Sequence[Sequence[float]], today: Sequence[float], efficiency: float, cost_ct: float
) -> float:
    """Share of the days left today's saving counts for (see choose_import_limit).

    Learned from the prices of the last days: what a day gains on average
    (``day_value``) against what today gains, at most 1. An unusually good
    day counts for little, a usual one for nearly all. With fewer than
    ``RAISE_MIN_HISTORY_DAYS`` days of prices, or nothing to gain today:
    ``RAISE_DAY_SHARE``.
    """
    now = day_value(today, efficiency, cost_ct)
    if len(history) < RAISE_MIN_HISTORY_DAYS or now <= 0:
        return RAISE_DAY_SHARE
    usual = sum(day_value(day, efficiency, cost_ct) for day in history) / len(history)
    return min(1.0, usual / now)


def _charge_positions(
    hours: list[tuple[datetime, float, float]], deficits: Mapping[datetime, float], import_limit_w: float
) -> tuple[list[int], set[int]]:
    """Position of each period for the cost of charging early (see EARLY_CT):
    its index, so of equal periods the later one wins; and the periods of a
    block charged early in.

    With an import limit a block of periods at the same price without a
    forecast PV surplus is turned round, the earlier one wins there: below
    the limit only the limit less the house fits per period, and at the end
    of the block nothing is left to make up for a quarter hour the house
    drew more in (replayed with a night tariff and two real houses, 3 and
    4 kW: 1.52 / 3.72 and 0.53 / 3.09 € a week late, 2.02 / 3.73 and 0.60 /
    4.27 € early). With a PV surplus in the block it stays late: the plan
    then sees what the PV really delivered before it charges from the grid.

    Only the cheapest block of the plan: what is charged early there is kept
    for the rest of the block, and keeping energy costs the minimum gain
    (a shift must be worth it). Within that block it is no shift, the same
    energy would be charged later at the same price, so keeping costs next to
    nothing there; in a dearer block the minimum gain still decides whether
    energy is kept for a later one.
    """
    position = list(range(len(hours)))
    early_block: set[int] = set()
    if not math.isfinite(import_limit_w) or not hours:
        return position, early_block
    cheapest = min(price for _, _, price in hours)
    start = 0
    while start < len(hours):
        end = start + 1
        while end < len(hours) and abs(hours[end][2] - hours[start][2]) < 1e-9:
            end += 1
        if (
            end - start > 1
            and abs(hours[start][2] - cheapest) < 1e-9
            and all(deficits.get(hours[index][0], 0.0) >= 0 for index in range(start, end))
        ):
            for index in range(start, end):
                position[index] = start + end - 1 - index
                early_block.add(index)
        start = end
    return position, early_block


def filled_charge_w(planned_w: float, left_wh: float, max_charge_w: float, period_h: float = QUARTER / HOUR) -> float:
    """Charge power of a period the plan charges in, with an import limit:
    all the batteries take (the control keeps the limit, see allocation), so
    a quiet quarter hour makes up for one the house drew more in; at most
    what the plan still charges in this block (``left_wh``) within one period."""
    if planned_w <= 0:
        return planned_w
    return max(planned_w, min(max_charge_w, left_wh / period_h))


def choose_import_limit(
    plan_for: Callable[[float], GridChargePlan | None],
    now: datetime,
    month_peak_w: float,
    highest_w: float,
    extra_cost: Callable[[float], float],
    days_left: float,
    span_w: float,
    day_share: float = RAISE_DAY_SHARE,
) -> GridChargePlan | None:
    """The price plan with the import limit that pays best over the rest of the month.

    Below this month's peak the import costs no power price; charging (and
    leaving the house to the grid) above it saves energy costs every day but
    raises the power price of the month once. Tried: this month's peak and
    ``RAISE_SHARES`` of ``span_w`` above it (what the batteries can add to or
    take off the import, so the steps fit small and large plants), up to
    ``highest_w``. Each plan's expected
    saving, per day, counts for ``day_share`` of the days left (the price
    spread of today does not come every day, see raise_day_share); a higher
    limit must gain ``RAISE_MIN_GAIN`` more than staying below the peak.

    ``plan_for``: the plan for an import limit (W); ``extra_cost``: power
    price of the month for importing up to a limit, less what the month costs
    anyway (currency).
    """

    def per_day(plan: GridChargePlan | None) -> float:
        if plan is None:
            return 0.0
        hours = max(1.0, (plan.until - dt_util.as_local(now)) / HOUR)
        return plan.saving_ct / 100 * 24 / hours

    base = plan_for(month_peak_w)
    best, best_gain = base, 0.0
    base_value = per_day(base) * days_left * day_share
    for share in RAISE_SHARES:
        limit = min(month_peak_w + share * span_w, highest_w)
        if limit <= month_peak_w + 1:
            break
        plan = plan_for(limit)
        gain = per_day(plan) * days_left * day_share - extra_cost(limit) - base_value
        if plan is not None and gain > max(best_gain, RAISE_MIN_GAIN):
            best, best_gain = replace(plan, raised_limit_w=limit, raised_gain=gain), gain
        if limit >= highest_w:
            break
    return best


def _usual_money(battery, hours, deficits, credits, step, eff, floor, full_top, start, length) -> float:
    """Costs (ct) if the batteries work as usual: cover deficits as they come
    and take the PV surplus as far as they can."""
    stored = (start - floor) * step
    full = (full_top - floor) * step
    total = 0.0
    for hour, share, price in hours:
        net = deficits.get(hour, 0.0) * share
        if net < 0:
            taken = min(-net, battery.max_charge_w * share * length, max(0.0, full - stored) / eff)
            stored += taken * eff
            total -= (credits.get(hour) or 0.0) * (-net - taken) / 1000
            continue
        delivered = min(net, battery.max_discharge_w * share * length, max(0.0, stored) * eff)
        stored -= delivered / eff
        total += price * (net - delivered) / 1000
    return total
