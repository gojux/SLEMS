"""Peak power with a power price (pure computations, see tariff, unit ``kw_month``).

What counts this month: the power billed if the month ended now (the
measured peak of the finished intervals, at least the minimum, rounded up to
the step) and the interval mean up to which a new interval adds nothing
(``free_kw``). Peak shaving never needs to keep the import below that, so
its limit is at least ``free_kw`` minus ``BUFFER_W`` (the meter of Home
Assistant and the smart meter differ a little, the control reacts late).

The running interval (quarter hour or hour, on the wall clock as the smart
meter counts it) has a budget: the energy at the limit. The import still
allowed for the rest of it is the budget left over the time left, so a short
peak (a battery at its power limit, a kettle) is made up for in the rest of
the interval, and the import may rise above the limit while budget is left.
Feed-in does not count against import, so the allowed import is never below
0. ``MIN_REST_S`` keeps the allowed import from jumping at the end of an
interval, where the batteries could not follow anyway. An interval outside
the time window of the power price does not count: it has no budget.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
import math

from homeassistant.util import dt as dt_util

from .grid_quarters import SLOT_S, GridQuarters
from .tariff import Side, Tariff, TariffItem, Unit

BUFFER_W = 200.0
# Keeping this month's peak (see PeakState.hold_w) starts this close below it:
# this share of it, at least this power. Two meters differ by their accuracy
# (class B about 1 %, a meter with current transformers 1 to 2 %) and their
# clocks (some seconds at a load step), together 2 to 3 %. Between this and
# the buffer above, which the charging keeps, the batteries do neither: at
# most half the buffer, so that band stays (above a peak of 3.3 kW the margin
# is less than the 3 % then; the buffer does not grow with the peak yet).
HOLD_MARGIN_SHARE = 0.03
HOLD_MARGIN_MIN_W = 50.0
HOLD_MARGIN_MAX_W = BUFFER_W / 2
MIN_REST_S = 120.0
# Keeping this month's peak (see PeakState.hold_w): at most this share of the
# cushion per interval, and at least this share of it stays. A quarter of the
# cushion covers a quarter hour 1.9 kW above the limit with 7.5 kW of
# batteries; with half of it kept, a new month's peak of 4.30 instead of
# 3.34 kW came with 1 kWh left of which 240 Wh were needed.
HOLD_CUSHION_SHARE = 0.25
KEEP_CUSHION_SHARE = 0.25
# Mean of the house load and how long its highest value counts (see SmoothedLoad).
LOAD_MEAN_S = 900.0
LOAD_HOLD_S = 900.0
# Resolution of the search for the free interval mean (kW).
FREE_RESOLUTION_KW = 0.005
# The mean import of an interval counts when values cover this share of it; a
# longer pause between two values is not bridged (s).
COVERED_SHARE = 0.8
MAX_GAP_S = 60.0


@dataclass(frozen=True)
class PowerPrice:
    """The power price lines of a tariff in effect on a day."""

    items: tuple[TariffItem, ...]
    # VAT of the grid group and the percent levies of its group (%).
    vat_pct: float
    percent_pct: float

    @property
    def base(self) -> TariffItem:
        """The line of the lowest tier: it defines how the power is measured."""
        return min(self.items, key=lambda item: item.kw_from or 0.0)

    @property
    def interval_s(self) -> int:
        return self.base.peak_minutes * 60

    def counts(self, start: datetime) -> bool:
        """Whether the interval starting at ``start`` counts (the time window of the power price)."""
        return self.base.in_window(dt_util.as_local(start))

    def billed_kw(self, powers: dict[datetime, float]) -> float:
        """Billed power for the interval powers (kW) that count."""
        values = sorted(powers.values(), reverse=True)[: max(1, self.base.peak_count)]
        return self.base.billed_kw(sum(values) / len(values) if values else 0.0)

    def cost(self, billed_kw: float) -> float:
        """Power price of a month for ``billed_kw``, with levies and VAT."""
        net = sum(item.charged_kw(billed_kw) * item.price for item in self.items)
        return net * (1 + self.percent_pct / 100) * (1 + self.vat_pct / 100)

    @property
    def minimum_cost(self) -> float:
        """Power price of a month without any import: the minimum power."""
        return self.cost(self.base.billed_kw(0.0))


def interval_limits(
    month: PeakState | None,
    peak_shaving: bool,
    limit_w: float,
    charge_w: float,
    charge_limit_w: float,
    import_w: float,
    spare_wh: float,
    max_discharge_w: float,
    cushion_wh: float,
    raised_w: float = 0.0,
    recent_import_w: float | None = None,
    run_hold_w: float | None = None,
) -> tuple[float, float]:
    """Import limit of peak shaving and import limit of the charging for peak
    shaving for the control now.

    ``month``: the peak state (None without a power price); ``limit_w``: the
    limit of peak shaving; ``charge_w`` / ``charge_limit_w``: planned charging
    from the grid for peak shaving and the import it may reach (infinite
    without one); ``import_w``, ``spare_wh``, ``max_discharge_w``,
    ``cushion_wh``: see PeakState.hold_w.

    With a power price both hold on average over the running interval: what
    is left of the budget over the time left, so charging goes on with less
    after a run of the heat pump in the same interval. A short peak above
    this month's peak is held (see PeakState.hold_w), but not in an interval
    the plan charges above the month's peak in, nor while the price plan acts
    with an import limit above it (``raised_w``, see
    grid_charge.choose_import_limit).

    ``recent_import_w``: with charging ahead of the plan (see
    peak_charge.eager_quarters) the mean import without the batteries of the
    last full interval. The charge leaves room for the house drawing that
    much again for the rest of the interval: in a short pause of a heat pump
    it does not start, in a longer one it starts with what the interval has
    left over by then. Charging with all the room at once had to be
    discharged again as soon as the heat pump ran on.

    ``run_hold_w``: while a consumer with a daily target runs, the import
    the batteries can keep evenly over the rest of its run (see
    sustainable_hold_w); it replaces the judging of the single interval.
    """
    if month is None:
        return limit_w, charge_limit_w
    budget_w = month.allowed_w(charge_limit_w)
    if recent_import_w is None:
        charge_limit_w = min(charge_limit_w, budget_w)
    else:
        # What the interval has left over may be used at once, up to the limit of peak shaving.
        charge_limit_w = max(0.0, min(limit_w, budget_w) - max(0.0, recent_import_w - import_w))
    if not peak_shaving:
        return limit_w, charge_limit_w
    control_w = month.allowed_w(limit_w)
    planned_above = (charge_w > 0 and charge_limit_w > month.limit_w) or raised_w > month.limit_w
    if planned_above:
        return control_w, charge_limit_w
    if run_hold_w is not None:
        return min(control_w, month.allowed_w(run_hold_w)), charge_limit_w
    hold = month.hold_w(import_w, spare_wh, max_discharge_w, cushion_wh)
    if hold is not None:
        control_w = min(control_w, hold)
    return control_w, charge_limit_w


def run_reserve_wh(power_w: float, energy_wh: float, other_import_w: float, hold_limit_w: float) -> float:
    """Energy (AC) the batteries deliver to keep this month's peak over a run
    of a consumer still due: ``power_w`` of the consumer, ``energy_wh`` it
    still takes, ``other_import_w`` the import without the batteries and
    without the consumer, ``hold_limit_w`` see PeakState.hold_limit_w."""
    if power_w <= 0 or energy_wh <= 0:
        return 0.0
    return max(0.0, power_w + other_import_w - hold_limit_w) * energy_wh / power_w


def threshold_with_run(computed_pct: float, highest_pct: float, reserve_pct: float, full_pct: float) -> float:
    """Threshold of peak shaving while a run of a consumer is still due.

    The threshold falls once the peaks of the statistics lie behind, which
    says nothing about a run that has not happened yet today: it stays at
    the highest value since the run became due (``highest_pct``), but not
    more than ``reserve_pct`` (what the run needs, see run_reserve_wh) above
    the value computed now. On 2026-12-04 it fell from 38 to 30 % half an
    hour before the hot water run, 600 Wh went into the house, and the
    batteries were short of about that when keeping the month's peak.
    """
    return min(max(highest_pct, computed_pct), computed_pct + max(0.0, reserve_pct), full_pct)


def sustainable_hold_w(import_w: float, remaining_h: float, available_wh: float, hold_limit_w: float) -> float:
    """Import the batteries can keep evenly over the rest of a run.

    ``import_w``: import without the batteries now, ``remaining_h``: the
    run's time left, ``available_wh``: what the batteries may deliver for it
    (AC). If that covers the run at ``hold_limit_w``, this month's peak is
    kept; otherwise the level at which it lasts for all of the run, instead
    of keeping the peak until the batteries are down and importing all of
    the load after that (infinite: nothing to keep with).
    """
    if remaining_h <= 0:
        return hold_limit_w
    if available_wh <= 0:
        return math.inf
    return max(hold_limit_w, import_w - available_wh / remaining_h)


class SmoothedLoad:
    """Load of the house for what a run still due needs (see run_reserve_wh).

    The mean over about ``LOAD_MEAN_S``, and of it the highest value of the
    last ``LOAD_HOLD_S``. With the load of the moment each defrosting or
    kettle moved the threshold by more than the batteries need to start
    charging from the grid, and what they charged went into the house again
    as soon as the load was gone."""

    def __init__(self) -> None:
        self._mean: float | None = None
        self._last = 0.0
        self._seconds = 0.0
        self._highest: list[tuple[float, float]] = []

    def add(self, now: float, load_w: float | None) -> float:
        """A value at unix time ``now`` (None: unknown right now); returns the load to count with."""
        if load_w is None:
            return self._highest[0][1] if self._highest else 0.0
        gap = now - self._last
        if self._mean is None or not 0 <= gap <= LOAD_MEAN_S:
            self._mean, self._seconds, self._highest = load_w, 0.0, []
        else:
            # The plain mean until a whole period is covered, then a moving one.
            self._seconds = min(LOAD_MEAN_S, self._seconds + gap)
            if self._seconds > 0:
                self._mean += (load_w - self._mean) * min(1.0, gap / self._seconds)
        self._last = now
        self._highest = [(at, w) for at, w in self._highest if at > now - LOAD_HOLD_S and w > self._mean]
        self._highest.append((now, self._mean))
        return self._highest[0][1]


class RecentImport:
    """Mean import without the batteries (W) of the last full interval."""

    def __init__(self) -> None:
        self._slot: int | None = None
        self._last: float | None = None
        self._energy = 0.0
        self._seconds = 0.0
        self.mean_w: float | None = None

    def add(self, now: float, import_w: float, interval_s: int) -> float | None:
        """A value at unix time ``now``; returns the mean of the last full
        interval (None until one was covered by ``COVERED_SHARE``)."""
        slot = int(now - now % interval_s)
        if self._slot is not None and slot != self._slot:
            covered = slot - self._slot == interval_s and self._seconds >= COVERED_SHARE * interval_s
            self.mean_w = self._energy / self._seconds if covered else None
            self._energy = self._seconds = 0.0
            self._last = None
        self._slot = slot
        if self._last is not None and 0 < now - self._last <= MAX_GAP_S:
            self._energy += max(0.0, import_w) * (now - self._last)
            self._seconds += now - self._last
        self._last = now
        return self.mean_w


def power_price(tariff: Tariff | None, day: date) -> PowerPrice | None:
    """The power price of ``tariff`` on ``day``, None without one."""
    if tariff is None:
        return None
    active = tariff.active_items(day)
    items = tuple(
        item
        for item in active
        if item.unit is Unit.KW_MONTH and item.side is Side.IMPORT and (not item.months or day.month in item.months)
    )
    if not items:
        return None
    group = items[0].group
    percent = sum(item.price for item in active if item.unit is Unit.PERCENT and item.side is Side.IMPORT and item.group is group)
    return PowerPrice(items, tariff.vat(Side.IMPORT, group), percent)


@dataclass(frozen=True)
class PeakState:
    """Peak power of the current month and the running interval.

    The month part changes only when an interval ends (see ``peak_state``);
    ``running`` updates the running interval.
    """

    billed_kw: float
    # Highest measured interval mean of the month (0 without any) and its start.
    measured_kw: float
    peak_start: datetime | None
    min_kw: float
    free_kw: float
    # Power price of the month for ``billed_kw`` and the part above the minimum.
    cost: float
    extra_cost: float
    interval_start: datetime
    interval_s: int
    # The running interval counts (inside the time window of the power price).
    counted: bool = True
    elapsed_s: float = 0.0
    imported_wh: float = 0.0

    @property
    def limit_w(self) -> float:
        """Import limit below which a new interval adds nothing (minus the buffer)."""
        return max(0.0, self.free_kw * 1000 - BUFFER_W)

    @property
    def hold_limit_w(self) -> float:
        """Import above which an interval is kept below this month's peak (see hold_w)."""
        free_w = self.free_kw * 1000
        margin = min(max(HOLD_MARGIN_MIN_W, HOLD_MARGIN_SHARE * free_w), HOLD_MARGIN_MAX_W)
        return max(self.limit_w, free_w - margin)

    def allowed_w(self, limit_w: float) -> float:
        """Import allowed for the rest of the running interval to stay within ``limit_w`` on average.

        What is left of the budget over the time left. Budget left over
        (more than ``limit_w`` would fit) counts over at least ``MIN_REST_S``,
        so the last seconds do not allow any power; on or behind the budget
        the time left counts as it is: counted over ``MIN_REST_S`` there too,
        the last two minutes of an interval kept on its budget allowed less
        and less, and each ended about 100 W below it.
        """
        if not self.counted:
            return math.inf
        left_wh = limit_w * self.interval_s / 3600 - self.imported_wh
        rest_s = self.interval_s - self.elapsed_s
        exact = left_wh * 3600 / max(rest_s, 1.0)
        if exact <= limit_w:
            return max(0.0, exact)
        return max(limit_w, left_wh * 3600 / max(rest_s, MIN_REST_S))

    def hold_w(self, import_w: float, spare_wh: float, max_discharge_w: float, cushion_wh: float) -> float | None:
        """Import allowed for the rest of the running interval to keep this
        month's peak (``hold_limit_w``, closer to the peak than ``limit_w``:
        an interval between the two does not raise the peak, and holding it
        down to ``limit_w`` took 863 Wh in a night of which 83 Wh were
        needed), if that takes little battery energy; None otherwise (the
        limit of peak shaving applies).

        ``import_w``: import without the batteries now, ``spare_wh``: what the
        batteries can deliver above their minimum, ``cushion_wh``: the cushion
        for an unexpected peak (see peak_shaving.cushion_wh). Little is: the
        rest of the interval at the import now needs at most
        ``HOLD_CUSHION_SHARE`` of the cushion, within the discharge power, and
        at least ``KEEP_CUSHION_SHARE`` of it stays. A peak of a few minutes
        then costs a few Wh instead of the power price of a higher peak for the
        whole month.
        """
        if not self.counted:
            return None
        allowed = self.allowed_w(self.hold_limit_w)
        excess = import_w - allowed
        if excess <= 0:
            return allowed
        needed_wh = excess * max(self.interval_s - self.elapsed_s, MIN_REST_S) / 3600
        if (
            excess > max_discharge_w
            or needed_wh > HOLD_CUSHION_SHARE * cushion_wh
            or spare_wh - needed_wh < KEEP_CUSHION_SHARE * cushion_wh
        ):
            return None
        return allowed

    def running(self, quarters: GridQuarters, now: float) -> PeakState:
        """With the import of the running interval until ``now`` (same interval)."""
        start = int(self.interval_start.timestamp())
        imported = sum(quarters.imported.get(slot, 0.0) for slot in range(start, start + self.interval_s, SLOT_S))
        return replace(self, elapsed_s=max(0.0, now - start), imported_wh=imported)

    @property
    def mean_kw(self) -> float:
        """Mean import of the running interval so far."""
        return self.imported_wh / 1000 * 3600 / self.elapsed_s if self.elapsed_s > 0 else 0.0


def month_powers(quarters: GridQuarters, now: float, interval_s: int) -> dict[datetime, float]:
    """Mean import power (kW) of the finished, recorded intervals of the local month of ``now``."""
    local = dt_util.as_local(dt_util.utc_from_timestamp(now))
    first = int(local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp())
    return recorded_powers(quarters, first, int(now - now % interval_s), interval_s)


def month_extra_cost(price: PowerPrice, quarters: GridQuarters, month: date) -> float:
    """Power price above the minimum of the whole local month of ``month``, with
    all its recorded intervals (its last one ends when the next month starts)."""
    first = dt_util.start_of_local_day(month.replace(day=1))
    following = dt_util.start_of_local_day((month.replace(day=28) + timedelta(days=4)).replace(day=1))
    powers = recorded_powers(quarters, int(first.timestamp()), int(following.timestamp()), price.interval_s)
    billed = price.billed_kw({start: power for start, power in powers.items() if price.counts(start)})
    return max(0.0, price.cost(billed) - price.minimum_cost)


def recorded_powers(quarters: GridQuarters, first: int, end: int, interval_s: int) -> dict[datetime, float]:
    """Mean import power (kW) of the recorded intervals from ``first`` until ``end``
    (unix time, ``first`` at the start of an interval); an interval counts with
    all its quarter hours recorded."""
    powers: dict[datetime, float] = {}
    for start in range(first, end, interval_s):
        slots = range(start, start + interval_s, SLOT_S)
        if not all(quarters.complete(slot) for slot in slots):
            continue
        wh = sum(quarters.imported.get(slot, 0.0) for slot in slots)
        powers[dt_util.utc_from_timestamp(start)] = wh / 1000 * 3600 / interval_s
    return powers


def free_kw(price: PowerPrice, powers: dict[datetime, float], at: datetime) -> float:
    """Highest mean of a new interval at ``at`` that leaves the billed power as it is."""
    billed = price.billed_kw(powers)
    if price.billed_kw({**powers, at: billed}) > billed + FREE_RESOLUTION_KW:
        # Mean of several highest intervals: even the billed level raises it.
        low, high = 0.0, billed
    else:
        low, high = billed, billed * 2 + 100.0
    if price.billed_kw({**powers, at: low}) > billed + FREE_RESOLUTION_KW:
        return 0.0
    while high - low > FREE_RESOLUTION_KW:
        middle = (low + high) / 2
        if price.billed_kw({**powers, at: middle}) > billed + FREE_RESOLUTION_KW:
            high = middle
        else:
            low = middle
    return low


def peak_state(price: PowerPrice, quarters: GridQuarters, now: float) -> PeakState:
    """The month part for the interval of ``now``, with the running interval until ``now``."""
    interval_s = price.interval_s
    powers = {start: power for start, power in month_powers(quarters, now, interval_s).items() if price.counts(start)}
    start = int(now - now % interval_s)
    interval_start = dt_util.utc_from_timestamp(start)
    billed = price.billed_kw(powers)
    peak = max(powers.items(), key=lambda entry: entry[1], default=(None, 0.0))
    cost = price.cost(billed)
    return PeakState(
        billed_kw=billed,
        measured_kw=peak[1],
        peak_start=peak[0],
        min_kw=price.base.min_kw or 0.0,
        free_kw=free_kw(price, powers, interval_start),
        cost=cost,
        extra_cost=max(0.0, cost - price.minimum_cost),
        interval_start=interval_start,
        interval_s=interval_s,
        counted=price.counts(interval_start),
    ).running(quarters, now)
