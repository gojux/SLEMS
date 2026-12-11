"""Automatic import limit or threshold for peak shaving (pure computations).

Below the state of charge threshold the batteries only cover the consumption
above the import limit. The automatic limit is the lowest one for which the
energy above it, expected until the batteries are refilled, still fits into
the usable energy (above the minimum state of charge, minus a safety reserve).
The automatic threshold is the other way round: for a set limit, the lowest
threshold that keeps that energy (plus the reserve) above the minimum.

With a power price the economic limit weighs both: a lower limit saves power
price for the rest of the month (once, if the month's peak would otherwise
rise), but needs a higher threshold, and the energy held back that is still
there when PV refills the batteries (the reserve and the losses) takes room
from the PV surplus, which is then fed in instead of replacing import later:
per day until the end of the month that energy × (import price − feed-in
credit). Only the part of the day's forecast surplus that no longer fits
counts (``day_surplus_wh``): in winter, with a small surplus, energy held
back costs (almost) nothing, it stays in the batteries for the next peaks. A
limit the batteries cannot hold (the highest expected peak above
it is more than their discharge power, or the threshold would reach the
highest state of charge) is left out; the highest expected peak itself needs
no energy, so there is always one.

With charging from the grid for peak shaving (see peak_charge) the batteries
are topped up below the limit between the peaks, so the energy only has to
last for one block of peaks: the largest of the next day (``largest_block``),
and each day's peak energy costs the losses of that charge (``cycle_cost``).
Only the next block made the threshold follow the time of day: it fell after
a block and rose again for the next one, the energy above it went into the
house and was charged back from the grid hours later. For the same reason a
threshold that fell stays for ``THRESHOLD_HOLD`` (``ThresholdHold``): each new
PV forecast moves it by some points, up and down.

The hourly consumption forecast averages short peaks (oven, kettle) away, so
the expected energy above a limit comes from the 5 minute statistics of the
house consumption of the last days (``PeakProfile``): per local hour of the
day, how much energy was above a power level on average. With a power price
a single missed quarter hour costs the whole month, so there it is a bad day
instead (``with_quantile``: per hour the ``PEAK_QUANTILE`` of the days, e.g.
the second worst of 10); summed over the hours this is on the safe side, as
the bad hours rarely fall on one day. The threshold covers even the worst of
the days (``with_worst_day``: the single day with the most energy above the
limit, not each hour's worst value added up), while the energy used each day
(the losses of charging it back) comes from the bad day. Without charging
from the grid a limit must do with what the batteries have and get from the
PV surplus (``available_pct``). On top the batteries keep a
cushion for a peak no statistics expect (``cushion_wh``): ``CUSHION_SHARE``
of a measuring interval at their full discharge power, with every limit, so
it does not change which limit is cheapest. The limit is
recalculated with every plan, so it rises by itself when more is used than
expected.

"Refilled" is the moment the forecast PV surplus adds up to the energy that
charges the batteries back to the threshold, at most ``MAX_HORIZON`` ahead; a
short, small surplus on a rainy day does not count. During a PV surplus the
limit is calculated for the following period without surplus (evening and
night), because peak shaving only acts then.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from itertools import accumulate
import math

from homeassistant.util import dt as dt_util

from .local_time import next_start

PERIOD = timedelta(hours=1)
MAX_HORIZON = timedelta(hours=36)
SAMPLE_HOURS = 5 / 60
RESOLUTION_W = 50.0
# Days of 5 minute statistics used (Home Assistant keeps them about 10 days).
PROFILE_DAYS = 10
# Rounds of threshold and refill horizon (see auto_threshold).
THRESHOLD_ROUNDS = 3
# Steps of the economic limit (W).
ECONOMIC_STEP_W = 100.0
# Share of the days the energy above a limit stays below with a power price (nearest rank).
PEAK_QUANTILE = 0.9
# The economic limit in effect stays while its cost is at most this share above
# the lowest, and the lowest limit (no new peak) wins up to it.
KEEP_COST_SHARE = 0.02
# Hours without an expected peak that end a block of peaks (see first_block).
BLOCK_GAP_H = 2.0
# Share of a measuring interval at the full discharge power kept as the
# cushion (see cushion_wh). A whole interval was twice the largest surprise in
# 17 days of a house (2026-11-24 to 2026-12-10, limits of 3.5 to 6 kW): the
# day needed at most 0.93 kWh more than the worst of the 5 days before with
# the reserve, the cushion of a quarter hour at 7.5 kW was 1.9 kWh.
CUSHION_SHARE = 2 / 3
# A threshold that fell stays this long (see ThresholdHold).
THRESHOLD_HOLD = timedelta(hours=6)


@dataclass(frozen=True)
class PeakBlock:
    """What a threshold covers: the hours of the day of a block of peaks, the
    energy above the limit in them (Wh), the highest 5 minute mean (W) and,
    for the worst day (see PeakProfile.with_worst_day), the day it is from."""

    hours: tuple[int, ...]
    energy_wh: float
    highest_w: float
    day: date | None = None


@dataclass
class PeakProfile:
    """5 minute mean powers per local hour of the day."""

    # hour -> sorted powers (W) and their prefix sums
    powers: dict[int, list[float]] = field(default_factory=dict)
    prefix: dict[int, list[float]] = field(default_factory=dict)
    # hour -> number of days the hour was observed
    days: dict[int, int] = field(default_factory=dict)
    # hour -> per day its sorted powers and their prefix sums (for the quantile)
    day_powers: dict[int, list[tuple[list[float], list[float]]]] = field(default_factory=dict)
    # hour -> the days of ``day_powers``, in its order
    day_dates: dict[int, list[date]] = field(default_factory=dict)
    # None: the mean of the days; else this share of the days (see with_quantile).
    quantile: float | None = None
    # The energy above a limit over several hours is that of the worst single
    # day (see with_worst_day).
    worst_day: bool = False

    @classmethod
    def from_means(cls, means: Mapping[datetime, float]) -> PeakProfile:
        profile = cls()
        by_day: dict[int, dict[date, list[float]]] = {}
        for start, power in means.items():
            local = dt_util.as_local(start)
            profile.powers.setdefault(local.hour, []).append(max(0.0, power))
            by_day.setdefault(local.hour, {}).setdefault(local.date(), []).append(max(0.0, power))
        for hour, values in profile.powers.items():
            values.sort()
            profile.prefix[hour] = [0.0, *accumulate(values)]
            profile.days[hour] = len(by_day[hour])
            profile.day_dates[hour] = list(by_day[hour])
            profile.day_powers[hour] = [
                (day_values, [0.0, *accumulate(day_values)])
                for day_values in (sorted(values_of_day) for values_of_day in by_day[hour].values())
            ]
        return profile

    def with_quantile(self, quantile: float = PEAK_QUANTILE) -> PeakProfile:
        """The same statistics, the energy above a limit of a bad day instead of the mean."""
        return replace(self, quantile=quantile)

    def with_worst_day(self) -> PeakProfile:
        """The same statistics for the worst of the days: per hour the highest
        energy above a limit of any day, over several hours (``energy_in``) that
        of the single day with the most. Adding up each hour's worst value
        would mix the days and give far more than any day ever had."""
        return replace(self, quantile=1.0, worst_day=True)

    def energy_in(self, hours: list[tuple[int, float]], limit_w: float) -> float:
        """Energy (Wh) above ``limit_w`` in ``hours`` (hour of the day, share)."""
        if not self.worst_day:
            return sum(share * self.energy_above(hour, limit_w) for hour, share in hours)
        days: dict[date, float] = {}
        for hour, share in hours:
            for day, (values, prefix) in zip(self.day_dates.get(hour, ()), self.day_powers.get(hour, ()), strict=False):
                days[day] = days.get(day, 0.0) + share * _above(values, prefix, limit_w)
        return max(days.values(), default=0.0)

    def block(self, hours: list[tuple[int, float]], limit_w: float) -> PeakBlock | None:
        """``hours`` as the block of peaks a threshold covers (None: no hours)."""
        if not hours:
            return None
        day = None
        if self.worst_day:
            days: dict[date, float] = {}
            highest: dict[date, float] = {}
            for hour, share in hours:
                for of_day, (values, prefix) in zip(
                    self.day_dates.get(hour, ()), self.day_powers.get(hour, ()), strict=False
                ):
                    days[of_day] = days.get(of_day, 0.0) + share * _above(values, prefix, limit_w)
                    highest[of_day] = max(highest.get(of_day, 0.0), values[-1] if values else 0.0)
            day = max(days, key=days.__getitem__, default=None)
            highest_w = highest.get(day, 0.0)
        else:
            highest_w = max((self.powers[hour][-1] for hour, _ in hours if self.powers.get(hour)), default=0.0)
        return PeakBlock(tuple(hour for hour, _ in hours), self.energy_in(hours, limit_w), highest_w, day)

    def day_energies(self, limit_w: float) -> dict[date, float]:
        """Energy (Wh) above ``limit_w`` of each day of the statistics, all hours."""
        days: dict[date, float] = {}
        for hour, dates in self.day_dates.items():
            for day, (values, prefix) in zip(dates, self.day_powers.get(hour, ()), strict=False):
                days[day] = days.get(day, 0.0) + _above(values, prefix, limit_w)
        return days

    @property
    def is_empty(self) -> bool:
        return not self.powers

    def energy_above(self, hour: int, limit_w: float) -> float:
        """Energy (Wh) above ``limit_w`` in this hour of the day: the mean of the
        days, or with ``quantile`` the energy that share of the days stays below."""
        values = self.powers.get(hour)
        if not values:
            return 0.0
        if self.quantile is not None:
            energies = sorted(_above(day_values, prefix, limit_w) for day_values, prefix in self.day_powers[hour])
            return energies[max(0, math.ceil(self.quantile * len(energies)) - 1)]
        index = bisect_right(values, limit_w)
        above = self.prefix[hour][-1] - self.prefix[hour][index]
        count = len(values) - index
        return (above - count * limit_w) * SAMPLE_HOURS / self.days[hour]

    @property
    def max_power_w(self) -> float:
        return max((values[-1] for values in self.powers.values()), default=0.0)


def _above(values: list[float], prefix: list[float], limit_w: float) -> float:
    """Energy (Wh) of sorted 5 minute powers above ``limit_w``."""
    index = bisect_right(values, limit_w)
    return (prefix[-1] - prefix[index] - (len(values) - index) * limit_w) * SAMPLE_HOURS


def uncovered_share(pv_wh: float, consumption_wh: float) -> float:
    """Share of an hour without PV surplus that counts for peaks: what the PV
    forecast leaves of the consumption.

    An hour counted whole as soon as the forecast lies a few Wh below the
    consumption, and not at all a few Wh above: a small change of a forecast
    then moved the threshold by the peaks of a whole hour (and made the
    batteries charge from the grid just before the PV surplus began). PV
    takes more off the peaks above a limit than off the consumption, so the
    share is on the safe side.
    """
    if pv_wh <= 0 or consumption_wh <= 0:
        return 1.0
    return min(1.0, max(0.0, 1 - pv_wh / consumption_wh))


def hours_until_refill(
    now: datetime,
    pv: Mapping[datetime, float],
    consumption: Mapping[datetime, float],
    refill_wh: float,
    charge_limit: Callable[[datetime], float] | None = None,
    horizon: timedelta = MAX_HORIZON,
) -> list[tuple[int, float]]:
    """(local hour of the day, share of the hour) without PV surplus until the refill.

    ``pv`` and ``consumption`` are hourly local buckets (Wh). The batteries
    count as refilled once the forecast surplus adds up to ``refill_wh`` (AC
    energy to charge them back to the threshold): a short, small surplus on a
    rainy day does not end the period, at most ``horizon`` ahead (the hour it
    ends in counts with the part before it). Hours with surplus are not included
    (the batteries charge then), an hour the PV covers in part counts with the
    rest (see uncovered_share). During a surplus right now the period starts
    when it ends, e.g. in the evening, because peak shaving only acts then.
    ``charge_limit``: charge power of the batteries per hour start, with
    batteries with own PV (see soc_projection.own_charge_limit).
    """
    local_now = dt_util.as_local(now)
    end = local_now + horizon
    hour = local_now.replace(minute=0, second=0, microsecond=0)

    def share(start: datetime) -> float:
        return (min(start + PERIOD, end) - max(start, local_now)) / PERIOD

    def surplus_wh(start: datetime) -> float:
        return pv.get(start, 0.0) - consumption.get(start, 0.0)

    while hour < end and surplus_wh(hour) > 0:
        hour = next_start(hour, PERIOD)
    result: list[tuple[int, float]] = []
    charged = 0.0
    while hour < end:
        surplus = surplus_wh(hour)
        if surplus > 0:
            if charge_limit is not None:
                surplus = min(surplus, charge_limit(hour))
            charged += surplus * share(hour)
            if charged >= refill_wh:
                break
        elif (part := share(hour) * uncovered_share(pv.get(hour, 0.0), consumption.get(hour, 0.0))) > 0:
            result.append((hour.hour, part))
        hour = next_start(hour, PERIOD)
    return result


def day_surplus_wh(
    now: datetime,
    pv: Mapping[datetime, float],
    consumption: Mapping[datetime, float],
    charge_limit: Callable[[datetime], float] | None = None,
) -> float:
    """Forecast PV surplus (AC Wh) the batteries can charge in the 24 hours from ``now``.

    ``pv`` and ``consumption`` are hourly local buckets (Wh), ``charge_limit``
    as in hours_until_refill.
    """
    local_now = dt_util.as_local(now)
    end = local_now + timedelta(days=1)
    hour = local_now.replace(minute=0, second=0, microsecond=0)
    total = 0.0
    while hour < end:
        surplus = pv.get(hour, 0.0) - consumption.get(hour, 0.0)
        if surplus > 0:
            if charge_limit is not None:
                surplus = min(surplus, charge_limit(hour))
            share = (min(hour + PERIOD, end) - max(hour, local_now)) / PERIOD
            total += surplus * share
        hour = next_start(hour, PERIOD)
    return total


def cushion_wh(max_discharge_w: float, interval_s: float) -> float:
    """Energy (AC Wh) for one unexpected peak: ``CUSHION_SHARE`` of a measuring
    interval of the power price at the full discharge power of the batteries."""
    return CUSHION_SHARE * max(0.0, max_discharge_w) * max(0.0, interval_s) / 3600


def deficit_hours(
    now: datetime, pv: Mapping[datetime, float], consumption: Mapping[datetime, float]
) -> list[tuple[int, float]]:
    """(local hour of the day, share) of the 24 hours from ``now`` without a
    forecast PV surplus; an hour the PV covers in part with the rest (see uncovered_share)."""
    local_now = dt_util.as_local(now)
    end = local_now + timedelta(days=1)
    hour = local_now.replace(minute=0, second=0, microsecond=0)
    result: list[tuple[int, float]] = []
    while hour < end:
        part = (min(hour + PERIOD, end) - max(hour, local_now)) / PERIOD
        part *= uncovered_share(pv.get(hour, 0.0), consumption.get(hour, 0.0))
        if pv.get(hour, 0.0) - consumption.get(hour, 0.0) <= 0 and part > 0:
            result.append((hour.hour, part))
        hour = next_start(hour, PERIOD)
    return result


def displaced_wh(held_wh: float, surplus_wh: float | None, room_wh: float, efficiency: float) -> float:
    """Energy held back (Wh in the batteries) that takes room from the PV surplus of a day.

    Compared with batteries at the minimum when the surplus starts: what
    charges ``surplus_wh`` (AC) beyond the ``room_wh`` left above
    ``held_wh``, less what would not have fitted anyway. Without a forecast
    (None) all of it.
    """
    if surplus_wh is None:
        return held_wh
    stored = max(0.0, surplus_wh) * efficiency
    return max(0.0, stored - (room_wh - held_wh)) - max(0.0, stored - room_wh)


def auto_limit(
    profile: PeakProfile,
    hours: list[tuple[int, float]],
    usable_wh: float,
    reserve: float,
) -> float:
    """Lowest import limit whose expected energy above it fits into the budget."""
    budget = max(0.0, usable_wh) * (1 - reserve)

    def needed(limit: float) -> float:
        return needed_wh(profile, hours, limit)

    if needed(0.0) <= budget:
        return 0.0
    low, high = 0.0, profile.max_power_w
    while high - low > RESOLUTION_W:
        middle = (low + high) / 2
        if needed(middle) <= budget:
            high = middle
        else:
            low = middle
    return high


def first_block(
    profile: PeakProfile, hours: list[tuple[int, float]], limit_w: float
) -> list[tuple[int, float]]:
    """``hours`` until the end of their first block of peaks above ``limit_w``
    (``BLOCK_GAP_H`` hours without one end it)."""
    result: list[tuple[int, float]] = []
    started = False
    quiet = 0.0
    for hour, share in hours:
        if profile.energy_above(hour, limit_w) > 0:
            started = True
            quiet = 0.0
        elif started:
            quiet += share
            if quiet >= BLOCK_GAP_H:
                break
        result.append((hour, share))
    return result


def within_a_day(hours: list[tuple[int, float]]) -> list[tuple[int, float]]:
    """``hours`` up to the first hour of the day that comes a second time.

    The running hour comes first with what is left of it; when it is also the
    one that comes again (its part of tomorrow), both parts count together.
    Cut off, the energy above the limit of the running hour shrank to nothing
    while it passed and was back in full with the next hour: the threshold
    fell by 10 points within the hour of the day's peak, every day.
    """
    seen: set[int] = set()
    result: list[tuple[int, float]] = []
    for hour, share in hours:
        if hour in seen:
            if hour == result[0][0]:
                result[0] = (hour, min(1.0, result[0][1] + share))
            break
        seen.add(hour)
        result.append((hour, share))
    return result


def largest_block(
    profile: PeakProfile, hours: list[tuple[int, float]], limit_w: float
) -> list[tuple[int, float]]:
    """The block of peaks above ``limit_w`` (see first_block) with the most
    energy in the next day of ``hours``; the first one if several need the same."""
    rest = within_a_day(hours)
    best: list[tuple[int, float]] = []
    best_wh = -1.0
    while rest:
        block = first_block(profile, rest, limit_w)
        if not block:
            break
        energy = profile.energy_in(block, limit_w)
        if energy > best_wh:
            best, best_wh = block, energy
        rest = rest[len(block):]
    return best


class ThresholdHold:
    """A computed threshold that falls only after ``THRESHOLD_HOLD`` without a higher value.

    The threshold moves with every new forecast; what lies above a lower one
    goes into the house and is charged back from the grid when it rises
    again. On 2026-12-05 it went 38 → 28 → 38 → 31 → 39 → 27 → 34 % within 15
    hours: 6.4 kWh charged from the grid, 4.8 kWh discharged, 71 Wh of it for
    a peak. ``key``: what the values depend on besides the forecasts (the
    settings); another key starts over.
    """

    def __init__(self) -> None:
        self._values: list[tuple[datetime, float]] = []
        self._key: object = None

    def reset(self) -> None:
        self._values = []

    def apply(self, now: datetime, computed_pct: float, key: object = None) -> float:
        if key != self._key:
            self._key = key
            self._values = []
        # Only values no later one reaches can still be the highest: falling by time.
        values = [
            (at, value)
            for at, value in self._values
            if now - THRESHOLD_HOLD < at <= now and value > computed_pct
        ]
        values.append((now, computed_pct))
        self._values = values
        return values[0][1]


def needed_wh(profile: PeakProfile, hours: list[tuple[int, float]], limit_w: float) -> float:
    """Expected energy above ``limit_w`` in ``hours``."""
    return profile.energy_in(hours, limit_w)


def auto_threshold(
    profile: PeakProfile,
    hours_for: Callable[[float, float], list[tuple[int, float]]],
    limit_w: float,
    min_soc_pct: float,
    max_soc_pct: float,
    capacity_wh: float,
    efficiency: float,
    reserve: float,
    start_pct: float,
    cushion_wh: float = 0.0,
) -> tuple[float, bool]:
    """Lowest threshold whose energy above the minimum covers the peaks above
    ``limit_w`` until the refill, and whether it reached ``max_soc_pct``.

    ``hours_for``: the hours until the refill for a threshold and the limit
    (the refill depends on how much has to be charged back, see
    hours_until_refill; topped up from the grid only the next block of peaks
    above the limit counts);
    ``efficiency``: of charging and discharging, ``start_pct``: the threshold
    to start from (a few rounds settle it); ``cushion_wh``: energy kept on top
    for an unexpected peak (see cushion_wh).
    """
    threshold = max(min_soc_pct, min(start_pct, max_soc_pct))
    if capacity_wh <= 0:
        return threshold, False
    for _ in range(THRESHOLD_ROUNDS):
        needed = needed_wh(profile, hours_for(threshold, limit_w), limit_w) / max(1e-6, 1 - reserve)
        energy = (needed + cushion_wh) / efficiency
        threshold = min(max_soc_pct, min_soc_pct + energy / capacity_wh * 100)
    return threshold, threshold >= max_soc_pct - 0.5


@dataclass(frozen=True)
class EconomicLimit:
    limit_w: float
    threshold_pct: float
    # Expected costs for the rest of the month (power price, energy held back).
    cost: float
    # The limits tried: (limit, threshold, cost) for the diagnostics.
    candidates: tuple[tuple[float, float, float], ...] = ()


def economic_limit(
    profile: PeakProfile,
    hours_for: Callable[[float, float], list[tuple[int, float]]],
    power_cost: Callable[[float], float],
    floor_w: float,
    days_left: float,
    spread: float,
    max_discharge_w: float,
    min_soc_pct: float,
    max_soc_pct: float,
    capacity_wh: float,
    efficiency: float,
    reserve: float,
    start_pct: float,
    cycle_cost: float = 0.0,
    surplus_wh: float | None = None,
    worst: PeakProfile | None = None,
    cushion_wh: float = 0.0,
    available_pct: float | None = None,
    daily_hours: list[tuple[int, float]] | None = None,
    keep_w: float | None = None,
) -> EconomicLimit:
    """The limit from ``floor_w`` up with the lowest expected cost.

    ``power_cost``: power price of the month when the import stays below a
    limit (W); ``spread``: import price minus feed-in credit (per kWh);
    ``days_left``: days until the end of the month; ``cycle_cost``: cost per
    kWh of peak energy charged back from the grid (losses, wear);
    ``surplus_wh``: forecast PV surplus of a day (see day_surplus_wh), None:
    all energy held back takes room from it; ``worst``: the statistics the
    threshold covers (the worst day, see with_worst_day), ``profile`` gives
    the energy used each day; ``cushion_wh``: energy kept on top for an
    unexpected peak (see cushion_wh), with every limit; ``available_pct``:
    the state of charge the batteries have or reach from the PV surplus,
    without charging from the grid (None: they are topped up): a limit whose
    peaks need more is left out, the batteries could not hold it;
    ``daily_hours``: the hours of a day without PV surplus (see
    deficit_hours), in which peaks take energy from the batteries (None: all
    24); ``keep_w``: the limit in effect, kept while its cost is within
    ``KEEP_COST_SHARE`` of the lowest. Before that, the lowest limit
    (``floor_w``: below what is billed already) wins while its cost is within
    that share: a new peak is a certain cost, the energy held and cycled an
    estimate, and the costs between 4.1 and 4.5 kW lay within 1 %, a limit
    0.2 kW above the month's peak won by 0.1 %.
    """
    cushion_pct = cushion_wh / (efficiency or 1.0) / capacity_wh * 100 if capacity_wh > 0 else 0.0
    room_wh = max(0.0, max_soc_pct - min_soc_pct) / 100 * capacity_wh
    covered = worst or profile
    limit = max(0.0, floor_w)
    hours = hours_for(start_pct, limit)
    highest = max((profile.powers[hour][-1] for hour, _ in hours if profile.powers.get(hour)), default=0.0)

    def threshold_for(limit_w: float) -> tuple[float, bool]:
        return auto_threshold(
            covered, hours_for, limit_w, min_soc_pct, max_soc_pct, capacity_wh, efficiency, reserve, start_pct,
            cushion_wh,
        )

    def held_cost(threshold: float, used_wh: float, daily_wh: float) -> float:
        """``used_wh``: drawn until the refill, ``daily_wh``: drawn in a day (charged back each day)."""
        held_wh = (threshold - min_soc_pct) / 100 * capacity_wh
        left_wh = displaced_wh(max(0.0, held_wh - used_wh), surplus_wh, room_wh, efficiency)
        return days_left * (left_wh * spread + daily_wh * cycle_cost) / 1000

    def daily_wh(limit_w: float) -> float:
        # Every hour of the day once: the hours until the refill may be more
        # (up to 36) or fewer than a day. Not the hours with a PV surplus:
        # the batteries charge then, a peak takes nothing from them.
        hours = daily_hours if daily_hours is not None else [(hour, 1.0) for hour in range(24)]
        return sum(share * profile.energy_above(hour, limit_w) for hour, share in hours)

    top = max(limit, highest)
    top_threshold = threshold_for(top)[0] if cushion_wh > 0 else min_soc_pct
    best = EconomicLimit(top, top_threshold, power_cost(top) + held_cost(top_threshold, 0.0, 0.0))
    candidates = [(best.limit_w, best.threshold_pct, best.cost)]
    while limit < highest:
        if highest - limit <= max_discharge_w:
            threshold, full = threshold_for(limit)
            reachable = available_pct is None or threshold - cushion_pct <= available_pct + 0.5
            if not full and reachable:
                used_wh = needed_wh(profile, hours_for(threshold, limit), limit)
                cost = power_cost(limit) + held_cost(threshold, used_wh, daily_wh(limit))
                candidates.append((limit, threshold, cost))
                if cost < best.cost - 1e-9:
                    best = EconomicLimit(limit, threshold, cost)
        limit += ECONOMIC_STEP_W
    lowest = candidates[1] if len(candidates) > 1 and candidates[1][0] == max(0.0, floor_w) else None
    if lowest is not None and lowest[2] <= best.cost * (1 + KEEP_COST_SHARE):
        best = EconomicLimit(*lowest)
    elif keep_w is not None:
        # The limit in effect stays while it costs about the same: the costs
        # around the best limit are flat, and it would follow every forecast.
        near = min(candidates, key=lambda candidate: abs(candidate[0] - keep_w))
        if abs(near[0] - keep_w) <= ECONOMIC_STEP_W / 2 and near[2] <= best.cost * (1 + KEEP_COST_SHARE):
            best = EconomicLimit(*near)
    return replace(best, candidates=tuple(sorted(candidates)))
