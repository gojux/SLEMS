"""Daily targets of consumers (pure computations, no Home Assistant access).

A consumer may have a target per period, from one deadline to the next (also
across midnight): a runtime (time it draws power), an enabled time (time SLEMS
has it switched on, for devices with their own control such as a
dehumidifier with a hygrostat), an energy, a minimum and a target
temperature of its storage (temperature sensors), or a state of charge of the
car at a wallbox (its sensor and battery capacity; the energy still missing
includes the charging losses, ``VEHICLE_CHARGE_EFFICIENCY``).

The target is met from the surplus first. What may cover the rest in time
(``TargetSource``): only the surplus, also the batteries (as long as they can
deliver), also the batteries and the grid. From the latest start
(deadline − remaining time × ``TIME_FACTOR`` − ``START_MARGIN``) on the
consumer runs regardless of the surplus (*forced*).

With peak shaving a forced consumer gives way to the import limit (see
allocation): a run at full power may not fit below it. For an energy or state
of charge target of a power controlled consumer with the source "grid" the
latest start therefore counts hour by hour with the power left below the
limit (``start_below_limit``; *limited* if that is earlier than at full
power), and the run takes only that power (*within_limit*). What does not fit
before the deadline even from now on is ``TargetState.short_wh``: the limit
holds, the target is warned about.

A consumer with a release (started by the user's automation) may keep its
release open for a window (``release_window_min``), e.g. so the automation
can wait for a heat pump's compressor run. Optionally the window lies before
the latest start (*window*): released without surplus from latest start −
window on, forced only from the latest start. A planned surplus window
(``surplus_window``) is the time the forecast surplus covers the run best
(``plan_surplus_window``): released for it too (*planned*), with the source
"surplus only" just shown.

An earliest start (optional) restricts the period to the time from the last
earliest start before the deadline: before it SLEMS keeps the consumer off,
also with surplus (*waiting*). A temperature target starts at midnight
without one: after its deadline the consumer waits for the next day (or its
earliest start).

*Safety net* (temperature target, optional ``min_again_h``): if the
temperature falls below the minimum while the next deadline is further away
than ``min_again_h`` (after the deadline or early in the period), a
replacement target "minimum by then" applies from that moment on
(``TargetProgress.net_until``, fixed, also across midnight): first
the surplus, a cheaper window of the price aware control, the forced run
before it as for a deadline, following the source. It ends once the minimum
is reached; if it is not reached in time, it stays forced and is notified
once. The daily target itself (met, missed, done) is not affected.

*Charge target* of a released temperature target (``charge_target_c``): the
temperature the user's automation heats the storage to. From the surplus the
target temperature. For the minimum (forced, or released before the latest
start) the minimum plus the cooling expected from now to the deadline: the
minimum has to hold at the deadline, and a storage that stopped right at it
would cool below it, while a heat pump usually declines a second start for a
few kelvin. Under the safety net exactly the minimum, as the net ends once it
is reached; the same while the target waits for its earliest start and a
release is still open from before.

*Forced up to the target temperature* (temperature target, optional
``force_to_target``, with a source beyond the surplus): the forced run, the
release before it and their planning count up to the target temperature
instead of the minimum, until it was reached once in the period
(``TargetState.to_target``): a full charge every day, also without surplus.
The charge target is the target temperature then. Whether the target counts
as met stays with the minimum, and the safety net is not affected.

*Switching differential* of a release consumer (``switch_diff_k``, its own
control starts a charge only that far below its set temperature; 0: none):
SLEMS releases from the surplus only once the storage is that far below the
charge target, as a release above it starts nothing (``charge_starts``,
``TargetState.awaits_start``); an open release stays open. With
``compensate_switch_diff`` the charge target for the minimum is at least the
lowest temperature since the release opened plus the differential (at most
the target temperature), so the charge starts and the minimum holds; without
it the consumer's control decides and the storage may fall below the minimum
by the differential.

The planning (day chart, SoC projection, night discharge) counts the forced
run as an extra load from the latest start on (``forced_load``): the worst
case, as if no surplus covered any of the rest; it shrinks as the surplus
does. The rest of the target and the target of the following period are
expected from the surplus (``surplus_demand``, ``next_period_demand``); a
controllable consumer without a target takes its usual daily energy from the
surplus (``daily_demands``).

*Boost*: the consumer gets the surplus before the batteries. For runtime,
enabled time and energy only with its priority option and when the forecast
surplus until the deadline is short for the rest of the target plus filling
the batteries. Below the minimum temperature always. From the target
temperature on the consumer is off for the rest of the day (*done*), unless
the temperature falls below the minimum again: then the target is open again.
The target counts for the sensor chosen when it was reached. A state of
charge target is done once the car reached it, also for the rest of the
period.

Without a car at the wallbox (*unplugged*) the consumer is not controlled;
the time is counted (``unplugged_s``) and named when the target is missed.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from homeassistant.util import dt as dt_util

from .const import SurplusWindow, TargetSensor, TargetSource, TargetType
from .local_time import HOUR, next_start, real_duration

TIME_FACTOR = 1.2
START_MARGIN = timedelta(minutes=10)
# Latest start of a storage below its minimum temperature while its energy
# per kelvin is not learned yet.
TEMPERATURE_FALLBACK = timedelta(hours=2)
# Samples further apart are not integrated (missed polls, restart).
MAX_GAP_S = 120.0
# Draws power: at least this much (as the consumer learner).
RUNNING_W = 50.0
# Share of the energy from the grid that ends up in the car's battery (AC
# charging: charger and battery losses).
VEHICLE_CHARGE_EFFICIENCY = 0.9


class TargetMode(StrEnum):
    NONE = "none"
    WAITING = "waiting"
    DONE = "done"
    SURPLUS = "surplus"
    BOOST = "boost"
    # Released for the planned window of the run from the surplus.
    PLANNED = "planned"
    # Released before the latest start (window before the forced run).
    WINDOW = "window"
    FORCED = "forced"


@dataclass
class TargetSettings:
    """Set on the consumer card (restored entities)."""

    type: TargetType = TargetType.NONE
    hours: float = 2.0
    energy_kwh: float = 2.0
    min_temp_c: float = 40.0
    target_temp_c: float = 55.0
    target_soc_pct: float = 80.0
    deadline: time = time(22, 0)
    source: TargetSource = TargetSource.SURPLUS
    priority: bool = False
    # Temperature target with two sensors: the mean or one of them.
    sensor: TargetSensor = TargetSensor.MEAN
    # Not switched on before this time of the period (runtime, enabled time, energy).
    earliest_enabled: bool = False
    earliest: time = time(8, 0)
    # Release consumers: a release stays open at least this long (0: off), and
    # optionally opens this long before the latest start.
    release_window_min: float = 0.0
    window_before_forced: bool = False
    surplus_window: SurplusWindow = SurplusWindow.OFF
    # Temperature target: below the minimum it is reached again within this
    # many hours at the latest (safety net, 0: off).
    min_again_h: float = 0.0
    # Release consumer with a switching differential: the charge target for
    # the minimum is raised so its charge starts (see the module docstring).
    compensate_switch_diff: bool = False
    # Temperature target with a source beyond the surplus: the forced run
    # heats up to the target temperature instead of the minimum.
    force_to_target: bool = False
    # Wallbox: charging now ends at this state of charge of the car (not a
    # daily target; kept here with the other settings of its card).
    charge_now_soc_pct: float = 100.0


def window_start(settings: TargetSettings, end: datetime) -> datetime | None:
    """Earliest start before the deadline ``end``, None without one.

    A temperature target without one applies to the calendar day: from
    midnight to the deadline, off after the deadline until midnight.
    """
    if settings.earliest_enabled:
        start = end.replace(hour=settings.earliest.hour, minute=settings.earliest.minute, second=0, microsecond=0)
    elif settings.type is TargetType.TEMPERATURE:
        start = end.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        return None
    return start if start < end else start - timedelta(days=1)


def target_temperature(
    settings: TargetSettings, mean_c: float | None, temperatures_c: tuple[float | None, ...]
) -> float | None:
    """Temperature the temperature target applies to."""
    if settings.sensor is TargetSensor.FIRST and len(temperatures_c) >= 1:
        return temperatures_c[0]
    if settings.sensor is TargetSensor.SECOND and len(temperatures_c) >= 2:
        return temperatures_c[1]
    return mean_c


def period_end(now: datetime, deadline: time) -> datetime:
    """End of the period ``now`` (local, aware) falls in: the next deadline."""
    end = now.replace(hour=deadline.hour, minute=deadline.minute, second=0, microsecond=0)
    return end if end > now else end + timedelta(days=1)


@dataclass
class TargetProgress:
    """What the consumer got in the current period; stored."""

    end: datetime | None = None
    runtime_s: float = 0.0
    enabled_s: float = 0.0
    energy_wh: float = 0.0
    # Temperature target: reached the minimum / the target in this period,
    # and the target temperature it was reached with (a higher one set later
    # in the period is not reached yet).
    min_reached: bool = False
    done: bool = False
    done_target_c: float | None = None
    # Sensor choice (``TargetSensor`` value) the temperature flags apply to.
    temperature_sensor: str | None = None
    # State of charge target: the highest target reached in this period (a
    # higher one set later in the period is not reached yet).
    done_soc_pct: float | None = None
    # "met" / "missed" of the last period.
    last_result: str | None = None
    # SLEMS could not control the consumer at some time of the period
    # (operating mode not active, its control switched off).
    uncontrolled: bool = False
    # The same for the last period: a missed target is only notified if SLEMS
    # controlled the consumer all the time.
    last_controlled: bool = True
    # Time the consumer was blocked externally in the period, and in the last
    # one (the notification of a missed target names it).
    blocked_s: float = 0.0
    last_blocked_s: float = 0.0
    # The consumer declined power in the period although commanded (saturated
    # or resting: its own thermostat is satisfied); a missed target is then
    # not notified, the device did not need more.
    declined: bool = False
    last_declined: bool = False
    # Time no car was plugged in at the wallbox in the period, and in the last one.
    unplugged_s: float = 0.0
    last_unplugged_s: float = 0.0
    # Safety net: below the minimum since, the minimum again by (local, aware;
    # None while it does not apply); notified once when missed, with what the
    # target notification names (not controlled, declined, blocked).
    net_since: datetime | None = None
    net_until: datetime | None = None
    net_missed: bool = False
    net_uncontrolled: bool = False
    net_declined: bool = False
    net_blocked_s: float = 0.0
    # The previous sample: its state applies until this one.
    _last: tuple[float, float | None, bool, bool, bool] | None = field(default=None, repr=False)

    def update(
        self,
        now: float,
        local_now: datetime,
        settings: TargetSettings,
        power_w: float | None,
        commanded_on: bool,
        controlled: bool = True,
        blocked: bool = False,
        declined: bool = False,
        unplugged: bool = False,
    ) -> str | None:
        """Count one poll; returns the result when a period ended.

        ``controlled``: SLEMS may control the consumer right now (operating
        mode, its control switch), ``blocked``: it is blocked externally,
        ``declined``: it is saturated or resting, ``unplugged``: no car is
        plugged in at the wallbox.
        """
        result = None
        end = period_end(local_now, settings.deadline)
        if self.end is None:
            self.end = end
        elif local_now >= self.end:
            result = "met" if self.met(settings) else "missed"
            self.last_result = result
            self.last_controlled = not self.uncontrolled
            self.last_blocked_s = self.blocked_s
            self.last_declined = self.declined
            self.last_unplugged_s = self.unplugged_s
            self._reset(end)
        net = self.net_until is not None
        if not controlled:
            self.uncontrolled = True
            self.net_uncontrolled = self.net_uncontrolled or net
        if declined:
            self.declined = True
            self.net_declined = self.net_declined or net
        if end != self.end:
            # The deadline was changed: the counters stay.
            self.end = end
        previous, self._last = self._last, (now, power_w, commanded_on, blocked, unplugged)
        if previous is None:
            return result
        last_time, last_power, last_on, last_blocked, last_unplugged = previous
        elapsed = now - last_time
        if elapsed > MAX_GAP_S or elapsed <= 0:
            return result
        if last_power is not None and last_power >= RUNNING_W:
            self.runtime_s += elapsed
        if last_on:
            self.enabled_s += elapsed
        if last_blocked:
            self.blocked_s += elapsed
            if net:
                self.net_blocked_s += elapsed
        if last_unplugged:
            self.unplugged_s += elapsed
        if last_power is not None:
            self.energy_wh += max(0.0, last_power) * elapsed / 3600
        return result

    def _reset(self, end: datetime) -> None:
        self.end = end
        self.uncontrolled = self.declined = False
        self.runtime_s = self.enabled_s = self.energy_wh = self.blocked_s = self.unplugged_s = 0.0
        self.min_reached = self.done = False
        self.done_target_c = None
        self.done_soc_pct = None

    def use_sensor(self, sensor: TargetSensor) -> None:
        """Temperature flags of another sensor do not count: a new choice starts open."""
        if self.temperature_sensor is not None and self.temperature_sensor != sensor.value:
            self.min_reached = self.done = False
            self.done_target_c = None
        self.temperature_sensor = sensor.value

    def track_temperature(self, settings: TargetSettings, temperature_c: float) -> None:
        """Note a temperature of the period: minimum and target reached.

        Below the minimum again (e.g. after drawing hot water) the target is
        open again, so the surplus fills the storage up to it once more.
        """
        if temperature_c < settings.min_temp_c:
            self.done = False
            self.done_target_c = None
            return
        self.min_reached = True
        if temperature_c >= settings.target_temp_c:
            self.mark_done(settings.target_temp_c)

    def track_net(self, settings: TargetSettings, temperature_c: float | None, local_now: datetime) -> bool:
        """Safety net: start, end or miss the replacement target; True when
        it was missed just now (notified once)."""
        if settings.type is not TargetType.TEMPERATURE or settings.min_again_h <= 0:
            self.end_net()
            return False
        if temperature_c is None:
            return False
        if temperature_c >= settings.min_temp_c:
            self.end_net()
            return False
        until = self.net_until or local_now + timedelta(hours=settings.min_again_h)
        end = self.end or period_end(local_now, settings.deadline)
        # The deadline of the period comes first: the target itself brings the
        # minimum back in time, also while it still waits for its earliest start.
        if local_now < end <= until:
            self.end_net()
            return False
        if self.net_until is None:
            self.net_since, self.net_until = local_now, until
            self.net_missed = self.net_uncontrolled = self.net_declined = False
            self.net_blocked_s = 0.0
            return False
        if not self.net_missed and local_now >= self.net_until:
            self.net_missed = True
            return True
        return False

    def end_net(self) -> None:
        self.net_since = self.net_until = None
        self.net_missed = self.net_uncontrolled = self.net_declined = False
        self.net_blocked_s = 0.0

    def mark_done(self, target_c: float) -> None:
        """The target temperature ``target_c`` was reached in this period."""
        self.done = True
        self.done_target_c = max(target_c, self.done_target_c or target_c)

    def done_for(self, settings: TargetSettings) -> bool:
        """Reached the target temperature that is set now, with the sensor chosen now."""
        return (
            self.done
            and (self.done_target_c is None or settings.target_temp_c <= self.done_target_c)
            and self.temperature_sensor in (None, settings.sensor.value)
        )

    def track_soc(self, settings: TargetSettings, soc_pct: float) -> None:
        """Note a state of charge of the car: the target reached."""
        if soc_pct >= settings.target_soc_pct:
            self.done_soc_pct = max(settings.target_soc_pct, self.done_soc_pct or 0.0)

    def soc_done_for(self, settings: TargetSettings) -> bool:
        """Reached the state of charge target that is set now."""
        return self.done_soc_pct is not None and settings.target_soc_pct <= self.done_soc_pct

    def met(self, settings: TargetSettings) -> bool:
        if settings.type is TargetType.TEMPERATURE:
            return self.done_for(settings) or self.min_reached
        if settings.type is TargetType.SOC:
            return self.soc_done_for(settings)
        return remaining(settings, self) <= 0

    def as_dict(self) -> dict:
        return {
            "end": self.end.isoformat() if self.end else None,
            "runtime_s": self.runtime_s,
            "enabled_s": self.enabled_s,
            "energy_wh": self.energy_wh,
            "min_reached": self.min_reached,
            "done": self.done,
            "done_target_c": self.done_target_c,
            "temperature_sensor": self.temperature_sensor,
            "done_soc_pct": self.done_soc_pct,
            "last_result": self.last_result,
            "uncontrolled": self.uncontrolled,
            "last_controlled": self.last_controlled,
            "blocked_s": self.blocked_s,
            "last_blocked_s": self.last_blocked_s,
            "declined": self.declined,
            "last_declined": self.last_declined,
            "unplugged_s": self.unplugged_s,
            "last_unplugged_s": self.last_unplugged_s,
            "net_since": self.net_since.isoformat() if self.net_since else None,
            "net_until": self.net_until.isoformat() if self.net_until else None,
            "net_missed": self.net_missed,
            "net_uncontrolled": self.net_uncontrolled,
            "net_declined": self.net_declined,
            "net_blocked_s": self.net_blocked_s,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> TargetProgress:
        data = data or {}
        end = data.get("end")
        net_since, net_until = data.get("net_since"), data.get("net_until")
        return cls(
            end=datetime.fromisoformat(end) if end else None,
            runtime_s=data.get("runtime_s", 0.0),
            enabled_s=data.get("enabled_s", 0.0),
            energy_wh=data.get("energy_wh", 0.0),
            min_reached=data.get("min_reached", False),
            done=data.get("done", False),
            done_target_c=data.get("done_target_c"),
            temperature_sensor=data.get("temperature_sensor"),
            done_soc_pct=data.get("done_soc_pct"),
            last_result=data.get("last_result"),
            uncontrolled=data.get("uncontrolled", False),
            last_controlled=data.get("last_controlled", True),
            blocked_s=data.get("blocked_s", 0.0),
            last_blocked_s=data.get("last_blocked_s", 0.0),
            declined=data.get("declined", False),
            last_declined=data.get("last_declined", False),
            unplugged_s=data.get("unplugged_s", 0.0),
            last_unplugged_s=data.get("last_unplugged_s", 0.0),
            net_since=datetime.fromisoformat(net_since) if net_since else None,
            net_until=datetime.fromisoformat(net_until) if net_until else None,
            net_missed=data.get("net_missed", False),
            net_uncontrolled=data.get("net_uncontrolled", False),
            net_declined=data.get("net_declined", False),
            net_blocked_s=data.get("net_blocked_s", 0.0),
        )


def soc_energy_wh(settings: TargetSettings, soc_pct: float | None, capacity_wh: float | None) -> float | None:
    """Energy (Wh) from the grid that brings the car to its target state of
    charge, None without its state of charge or capacity."""
    return energy_to_soc_wh(settings.target_soc_pct, soc_pct, capacity_wh)


def energy_to_soc_wh(target_pct: float, soc_pct: float | None, capacity_wh: float | None) -> float | None:
    """Energy (Wh) from the grid that brings the car from ``soc_pct`` to
    ``target_pct``, None without its state of charge or capacity."""
    if soc_pct is None or not capacity_wh:
        return None
    return max(0.0, target_pct - soc_pct) / 100 * capacity_wh / VEHICLE_CHARGE_EFFICIENCY


def remaining(settings: TargetSettings, progress: TargetProgress) -> float:
    """What is still missing: seconds (runtime, enabled time) or Wh (energy);
    a state of charge target needs the car's state (``soc_energy_wh``)."""
    if settings.type is TargetType.RUNTIME:
        return settings.hours * 3600 - progress.runtime_s
    if settings.type is TargetType.ENABLED:
        return settings.hours * 3600 - progress.enabled_s
    if settings.type is TargetType.ENERGY:
        return settings.energy_kwh * 1000 - progress.energy_wh
    return 0.0


@dataclass(frozen=True)
class TargetState:
    mode: TargetMode
    # Seconds, Wh (energy, state of charge) or K still missing (0 when met
    # or without a target).
    missing: float = 0.0
    latest_start: datetime | None = None
    end: datetime | None = None
    # The latest start was moved to a cheaper window (see price_hold).
    price_window: bool = False
    # Safety net: below the minimum since then, ``end`` is the replacement target.
    net_since: datetime | None = None
    # The forced run is planned with the import limit of peak shaving: it
    # takes only the power left below it (see start_below_limit).
    within_limit: bool = False
    # The latest start is earlier than at full power for that.
    limited: bool = False
    # Energy (Wh) that does not fit below that limit before the deadline.
    short_wh: float = 0.0
    # The consumer's own control would not start a charge now (switching
    # differential): not released from the surplus, a forced run waits for it.
    awaits_start: bool = False
    # Temperature target: the forced run heats up to the target temperature
    # (``TargetSettings.force_to_target``, not reached yet in this period).
    to_target: bool = False


def usable_power_w(hour: datetime, power_w: float, min_power_w: float, room_w: Mapping[datetime, float]) -> float:
    """Power a power controlled consumer can take in the local ``hour`` below
    an import limit: what is left below it (``room_w``, start of the hour ->
    W; a missing hour limits nothing), at most ``power_w``, nothing below
    ``min_power_w``."""
    power = min(power_w, room_w.get(hour, power_w))
    return power if power > 0 and power >= min_power_w else 0.0


def start_below_limit(
    end: datetime,
    energy_wh: float,
    *,
    power_w: float,
    min_power_w: float,
    room_w: Mapping[datetime, float],
    not_before: datetime,
) -> tuple[datetime, float]:
    """Latest start of a run that stays below an import limit, and the energy
    (Wh) that does not fit before ``end`` even from ``not_before`` on.

    Backwards from the deadline with the power of each hour (see
    ``usable_power_w``) and the margins of a run at full power
    (``TIME_FACTOR``, ``START_MARGIN``); without a limiting hour the result is
    the latest start at full power.
    """
    segments = []
    moment = not_before
    while moment < end:
        hour = moment.replace(minute=0, second=0, microsecond=0)
        until = min(next_start(hour, HOUR), end)
        segments.append((moment, until, usable_power_w(hour, power_w, min_power_w, room_w)))
        moment = until
    fits_wh = sum(power * (real_duration(begin, until) / HOUR) for begin, until, power in segments)
    short_wh = max(0.0, energy_wh - fits_wh)
    needed_wh = energy_wh * TIME_FACTOR
    last = end - START_MARGIN
    for begin, until, power in reversed(segments):
        until = min(until, last)
        if until <= begin or power <= 0:
            continue
        wh = power * (real_duration(begin, until) / HOUR)
        if wh >= needed_wh:
            return until - timedelta(hours=needed_wh / power), short_wh
        needed_wh -= wh
    return not_before, short_wh


# A target that does not fit below the import limit is notified once more
# than this is missing, of its rest and in Wh: the forecast of the house's
# consumption the room comes from moves by a few hundred Wh from plan to plan.
LIMIT_SHORT_SHARE = 0.1
LIMIT_SHORT_MIN_WH = 200.0


def limit_shortfall_wh(state: TargetState, spare_wh: float) -> float:
    """Energy (Wh) of the target that neither fits below the import limit
    before the deadline nor can come from the batteries (``spare_wh``: what
    they hold above their minimum now, AC), 0 if little (see
    ``LIMIT_SHORT_SHARE``)."""
    short_wh = state.short_wh - spare_wh
    return short_wh if short_wh > max(LIMIT_SHORT_MIN_WH, LIMIT_SHORT_SHARE * state.missing) else 0.0


def evaluate(
    settings: TargetSettings,
    progress: TargetProgress,
    local_now: datetime,
    *,
    power_w: float,
    temperature_c: float | None,
    wh_per_k: float | None,
    expected_surplus_wh: float,
    battery_need_wh: float,
    battery_can_supply: bool,
    temperature_at_end_c: float | None = None,
    soc_pct: float | None = None,
    capacity_wh: float | None = None,
    room_w: Mapping[datetime, float] | None = None,
    min_power_w: float = 0.0,
) -> TargetState:
    """Mode of the consumer right now.

    ``power_w`` is its power while on, ``expected_surplus_wh`` the forecast
    surplus until the deadline, ``battery_need_wh`` the energy that fills the
    batteries, ``battery_can_supply`` whether the batteries can deliver its
    power now, ``temperature_at_end_c`` the forecast temperature of a storage
    at the deadline without heating (see learning.CoolingLearner),
    ``soc_pct`` and ``capacity_wh`` the state of charge and the battery
    capacity of the car at a wallbox, ``room_w`` the import left below the
    limit of peak shaving per local hour for a power controlled consumer
    (None: no limit) and ``min_power_w`` its minimum power.
    """
    if settings.type is TargetType.NONE:
        return TargetState(TargetMode.NONE)
    end = progress.end or period_end(local_now, settings.deadline)
    may_force = settings.source is TargetSource.GRID or (
        settings.source is TargetSource.BATTERY and battery_can_supply
    )

    if settings.type is TargetType.TEMPERATURE:
        earliest = window_start(settings, end)
        waiting = earliest is not None and local_now < earliest
        if temperature_c is None:
            return TargetState(TargetMode.WAITING if waiting else TargetMode.SURPLUS, end=end)
        if (
            settings.min_again_h > 0
            and progress.net_until is not None
            and progress.net_since is not None
            and temperature_c < settings.min_temp_c
        ):
            return _net_state(settings, progress, local_now, temperature_c, wh_per_k, power_w, may_force)
        # What the storage misses at the deadline: by then it cools down (as
        # forecast), heated late it has to make up for that.
        lowest = temperature_c if temperature_at_end_c is None else min(temperature_c, temperature_at_end_c)
        missing_k = settings.min_temp_c - lowest
        reached = progress.done_for(settings) or temperature_c >= settings.target_temp_c
        to_target = (
            settings.force_to_target and settings.source is not TargetSource.SURPLUS and not reached
        )
        if to_target:
            missing_k = max(missing_k, settings.target_temp_c - lowest)
        if missing_k <= 0:
            if waiting:
                return TargetState(TargetMode.WAITING, end=end)
            return TargetState(TargetMode.DONE if reached else TargetMode.SURPLUS, end=end)
        duration = _heating_time(missing_k, wh_per_k, power_w)
        latest = max(end - duration - START_MARGIN, earliest) if earliest is not None else end - duration - START_MARGIN
        if waiting:
            return TargetState(TargetMode.WAITING, missing_k, latest, end, to_target=to_target)
        if may_force and local_now >= latest:
            mode = TargetMode.FORCED
        elif may_force and _in_window(settings, latest, end, local_now):
            mode = TargetMode.WINDOW
        elif temperature_c < settings.min_temp_c:
            # Below the minimum it heats in any case; a reached target is open
            # again then (see TargetProgress.track_temperature).
            mode = TargetMode.BOOST
        else:
            mode = TargetMode.DONE if reached else TargetMode.SURPLUS
        return TargetState(mode, missing_k, latest, end, to_target=to_target)

    earliest = window_start(settings, end)
    if settings.type is TargetType.SOC:
        if progress.soc_done_for(settings) or (soc_pct is not None and soc_pct >= settings.target_soc_pct):
            return TargetState(TargetMode.DONE, end=end)
        soc_missing = soc_energy_wh(settings, soc_pct, capacity_wh)
        if soc_missing is None:
            waiting = earliest is not None and local_now < earliest
            return TargetState(TargetMode.WAITING if waiting else TargetMode.SURPLUS, end=end)
        missing = soc_missing
    else:
        missing = remaining(settings, progress)
        if missing <= 0:
            return TargetState(TargetMode.DONE, end=end)
    if settings.type in (TargetType.ENERGY, TargetType.SOC):
        energy = missing
        seconds = missing / power_w * 3600 if power_w > 0 else None
    else:
        seconds = missing
        energy = missing / 3600 * power_w
    latest = (
        end - timedelta(seconds=seconds * TIME_FACTOR) - START_MARGIN if seconds is not None else None
    )
    limited, short_wh = False, 0.0
    within_limit = (
        room_w is not None
        and latest is not None
        and settings.source is TargetSource.GRID
        and settings.type in (TargetType.ENERGY, TargetType.SOC)
    )
    if within_limit:
        not_before = local_now if earliest is None else max(local_now, earliest)
        start, short_wh = start_below_limit(
            end, energy, power_w=power_w, min_power_w=min_power_w, room_w=room_w, not_before=not_before
        )
        if start < latest - timedelta(seconds=1):
            latest, limited = start, True
    if earliest is not None and latest is not None:
        latest = max(latest, earliest)

    def state(mode: TargetMode) -> TargetState:
        return TargetState(
            mode, missing, latest, end, within_limit=within_limit, limited=limited, short_wh=short_wh
        )

    if earliest is not None and local_now < earliest:
        return state(TargetMode.WAITING)
    if may_force and latest is not None and local_now >= latest:
        return state(TargetMode.FORCED)
    if may_force and latest is not None and _in_window(settings, latest, end, local_now):
        return state(TargetMode.WINDOW)
    if settings.priority and expected_surplus_wh < energy + battery_need_wh:
        return state(TargetMode.BOOST)
    return state(TargetMode.SURPLUS)


def _heating_time(missing_k: float, wh_per_k: float | None, power_w: float) -> timedelta:
    """Time that heats the storage by ``missing_k`` (with margin)."""
    if wh_per_k and power_w > 0:
        return timedelta(hours=missing_k * wh_per_k / power_w * TIME_FACTOR)
    return TEMPERATURE_FALLBACK


# Reserve of the charge target over the minimum: rounded up to this step (a
# new recorder row only when it crosses one), this much while the cooling of
# the storage is not learned yet.
CHARGE_RESERVE_STEP_K = 0.5
CHARGE_RESERVE_FALLBACK_K = 1.0


def _charge_step_up(value: float) -> float:
    """Rounded up to the step; rounded first, so a float just above a step
    does not add a whole one."""
    return math.ceil(round(value / CHARGE_RESERVE_STEP_K, 6)) * CHARGE_RESERVE_STEP_K


def charge_target_c(
    settings: TargetSettings,
    target: TargetState | None,
    cooling_k: float | None,
    *,
    switch_diff_k: float = 0.0,
    lowest_c: float | None = None,
) -> float | None:
    """Temperature a released consumer is to be heated to now (see the module
    docstring), None without a temperature target. ``cooling_k``: the drop
    expected from now to the deadline, None while not learned;
    ``switch_diff_k``: the switching differential of the consumer's own
    control, ``lowest_c`` the lowest temperature since the release opened."""
    if settings.type is not TargetType.TEMPERATURE or target is None:
        return None
    if target.mode is TargetMode.WAITING:
        # A release still open outside the period (after a safety net or the
        # deadline): the target temperature belongs to the period only.
        return settings.min_temp_c
    if target.net_since is not None:
        charge_c = settings.min_temp_c
    elif target.mode not in (TargetMode.FORCED, TargetMode.WINDOW) or target.to_target:
        return settings.target_temp_c
    else:
        reserve = CHARGE_RESERVE_FALLBACK_K if cooling_k is None else max(0.0, cooling_k)
        charge_c = max(settings.min_temp_c, min(settings.min_temp_c + _charge_step_up(reserve), settings.target_temp_c))
    if settings.compensate_switch_diff and switch_diff_k > 0 and lowest_c is not None:
        charge_c = max(charge_c, min(_charge_step_up(lowest_c + switch_diff_k), settings.target_temp_c))
    return charge_c


# A charge that would start still counts as starting until the storage is
# this much warmer than the threshold again (sensor noise at the threshold).
START_HOLD_K = 0.5


def charge_starts(
    settings: TargetSettings,
    target: TargetState,
    temperature_c: float,
    cooling_k: float | None,
    switch_diff_k: float,
) -> bool:
    """Whether the consumer's own control starts a charge when released at
    ``temperature_c``: only that far below the charge target."""
    if switch_diff_k <= 0:
        return True
    charge_c = charge_target_c(settings, target, cooling_k, switch_diff_k=switch_diff_k, lowest_c=temperature_c)
    return charge_c is None or temperature_c <= charge_c - switch_diff_k + 1e-6


def _net_state(
    settings: TargetSettings,
    progress: TargetProgress,
    local_now: datetime,
    temperature_c: float,
    wh_per_k: float | None,
    power_w: float,
    may_force: bool,
) -> TargetState:
    """Mode under the safety net: the minimum by ``progress.net_until``."""
    end = progress.net_until
    missing_k = settings.min_temp_c - temperature_c
    latest = end - _heating_time(missing_k, wh_per_k, power_w) - START_MARGIN
    opens = window_opens(settings, latest, end, net_since=progress.net_since)
    if may_force and local_now >= latest:
        mode = TargetMode.FORCED
    elif may_force and opens is not None and local_now >= opens:
        mode = TargetMode.WINDOW
    else:
        mode = TargetMode.BOOST
    return TargetState(mode, missing_k, latest, end, net_since=progress.net_since)


SURPLUS_WINDOW_STEP = timedelta(minutes=15)
# A planned surplus window moves only to one covering this share more of a
# run, and at least this energy: on a day with little surplus a share alone
# is a few Wh.
SURPLUS_WINDOW_KEEP = 0.05
SURPLUS_WINDOW_KEEP_WH = 100.0


def plan_surplus_window(
    surplus_w: Mapping[datetime, float],
    start: datetime,
    end: datetime,
    *,
    run: timedelta,
    power_w: float,
    window: timedelta,
    runs_on: timedelta = timedelta(0),
    keep: datetime | None = None,
) -> tuple[datetime, datetime] | None:
    """The window of ``plan_surplus_cover`` alone."""
    plan = plan_surplus_cover(
        surplus_w, start, end, run=run, power_w=power_w, window=window, runs_on=runs_on, keep=keep
    )
    return None if plan is None else plan[:2]


def plan_surplus_cover(
    surplus_w: Mapping[datetime, float],
    start: datetime,
    end: datetime,
    *,
    run: timedelta,
    power_w: float,
    window: timedelta,
    runs_on: timedelta = timedelta(0),
    keep: datetime | None = None,
) -> tuple[datetime, datetime, float, float] | None:
    """Window between ``start`` and ``end`` whose runs the forecast surplus
    covers best, None without any surplus for them; with the energy (Wh) it
    covers of a run, the mean of all starts in it, and that of the best
    covered window.

    ``surplus_w`` is the mean forecast surplus per hour (start of the hour ->
    W). The automation can start a run anywhere in the window, so all starts
    count: a run of length ``run`` at ``power_w`` covers ``min(surplus, power)``
    per hour and ends when the window closes, unless ``runs_on`` from its start
    is later (a minimum runtime, a charge that goes on). The window is ``window``
    long (at least the run). Of equally covered ones the one with the most
    surplus, as the forecast may be too high; of equal ones the earliest.

    ``keep``: the start planned so far. It stays unless another one covers
    clearly more (``SURPLUS_WINDOW_KEEP``, ``SURPLUS_WINDOW_KEEP_WH``): the
    forecast is corrected with the production of the day every cycle, and two
    starts covered about equally would take turns with it.
    """
    if run <= timedelta(0) or power_w <= 0 or end <= start:
        return None
    length = min(max(window, run), end - start)

    def score(opens: datetime) -> tuple[float, float]:
        covered_wh, surplus_wh, begin, closes, starts = 0.0, 0.0, opens, opens + length, 0
        while begin < closes:
            starts += 1
            moment, until = begin, min(begin + run, max(closes, begin + runs_on))
            while moment < until:
                hour = moment.replace(minute=0, second=0, microsecond=0)
                step = min(next_start(hour, HOUR), until)
                hours = real_duration(moment, step) / HOUR
                forecast = surplus_w.get(hour, 0.0)
                covered_wh += min(forecast, power_w) * hours
                surplus_wh += forecast * hours
                moment = step
            begin += SURPLUS_WINDOW_STEP
        return covered_wh / starts, surplus_wh / starts

    first = start.replace(second=0, microsecond=0)
    first += timedelta(minutes=-first.minute % 15)
    last = end - length
    best, best_covered, best_surplus, moment = None, 0.0, 0.0, min(first, last)
    while moment <= last:
        covered, surplus = score(moment)
        if covered > best_covered + 1e-6 or (covered > best_covered - 1e-6 and surplus > best_surplus + 1e-6):
            best, best_covered, best_surplus = moment, covered, surplus
        moment += SURPLUS_WINDOW_STEP
    if best is None:
        return None
    covered = best_covered
    if keep is not None and keep != best and min(first, last) <= keep <= last:
        kept_covered = score(keep)[0]
        if best_covered <= kept_covered + max(kept_covered * SURPLUS_WINDOW_KEEP, SURPLUS_WINDOW_KEEP_WH):
            best, covered = keep, kept_covered
    return best, best + length, covered, best_covered


def without_own_charge(
    total: Mapping[datetime, float], heat_pump: Mapping[datetime, float], energy_wh: float
) -> dict[datetime, float]:
    """Hourly consumption forecast without a heat pump's charge that is being
    planned: its forecast comes from its whole power, so it holds the charges
    of the past days. ``energy_wh`` of each day's heat pump forecast, in its
    hourly shape, as the forecast does not tell heating and charges apart."""
    daily: dict[date, float] = {}
    for start, wh in heat_pump.items():
        day = dt_util.as_local(start).date()
        daily[day] = daily.get(day, 0.0) + wh
    return {
        start: wh
        - heat_pump.get(start, 0.0)
        * min(1.0, energy_wh / max(daily.get(dt_util.as_local(start).date(), 0.0), 1.0))
        for start, wh in total.items()
    }


def window_opens(
    settings: TargetSettings, latest: datetime, end: datetime, *, net_since: datetime | None = None
) -> datetime | None:
    """Start of the release window before the latest start, not before the
    earliest start of the period ending at ``end`` (of a replacement target:
    not before ``net_since``); None without one (also with the source
    "surplus only": there is no forced run)."""
    if (
        not settings.window_before_forced
        or settings.release_window_min <= 0
        or settings.source is TargetSource.SURPLUS
    ):
        return None
    opens = latest - timedelta(minutes=settings.release_window_min)
    earliest = net_since or window_start(settings, end)
    return max(opens, earliest) if earliest is not None else opens


def _in_window(settings: TargetSettings, latest: datetime, end: datetime, local_now: datetime) -> bool:
    opens = window_opens(settings, latest, end)
    return opens is not None and local_now >= opens


def energy_to_target(
    settings: TargetSettings,
    progress: TargetProgress,
    *,
    power_w: float,
    temperature_c: float | None,
    wh_per_k: float | None,
    soc_pct: float | None = None,
    capacity_wh: float | None = None,
) -> float | None:
    """Energy (Wh) the consumer still needs for its target, None when not known.

    Exact for an energy target; for a runtime or enabled time the remaining
    time at ``power_w`` (less if its own thermostat stops it earlier); for a
    temperature target up to the target temperature with the learned energy
    per kelvin (heat losses left out); for a state of charge target from the
    car's state of charge and capacity with the charging losses.
    """
    if settings.type is TargetType.NONE:
        return None
    if settings.type is TargetType.SOC:
        if progress.soc_done_for(settings):
            return 0.0
        return soc_energy_wh(settings, soc_pct, capacity_wh)
    if settings.type is TargetType.TEMPERATURE:
        # Reached and not below the minimum again (see track_temperature).
        if temperature_c is not None and (
            temperature_c >= settings.target_temp_c
            or (progress.done_for(settings) and temperature_c >= settings.min_temp_c)
        ):
            return 0.0
        if temperature_c is None or not wh_per_k:
            return None
        return (settings.target_temp_c - temperature_c) * wh_per_k
    missing = max(0.0, remaining(settings, progress))
    if settings.type is TargetType.ENERGY:
        return missing
    return missing / 3600 * power_w if power_w > 0 else None


def next_period_energy(
    settings: TargetSettings,
    *,
    power_w: float,
    forecast_c: float | None,
    wh_per_k: float | None,
    estimate_wh: float | None,
) -> float | None:
    """Energy (Wh) the coming period is expected to need, None when not known.

    For a temperature target up to the target temperature from its forecast at
    that deadline, at least the daily energy of the last days; a state of
    charge target depends on the car then.
    """
    if settings.type is TargetType.TEMPERATURE:
        learned = None if forecast_c is None or not wh_per_k else max(0.0, (settings.target_temp_c - forecast_c) * wh_per_k)
        known = [energy for energy in (learned, estimate_wh) if energy is not None]
        return max(known) if known else None
    if settings.type is TargetType.ENERGY:
        return settings.energy_kwh * 1000
    if settings.type in (TargetType.RUNTIME, TargetType.ENABLED):
        return settings.hours * power_w
    return None


@dataclass(frozen=True)
class SurplusDemand:
    """Energy a daily target takes from the surplus between ``start`` and ``end``."""

    energy_wh: float
    power_w: float
    start: datetime
    end: datetime


def surplus_demand(
    settings: TargetSettings,
    state: TargetState,
    local_now: datetime,
    *,
    energy_wh: float | None,
    forced_wh: float,
    power_w: float,
) -> SurplusDemand | None:
    """Part of the target the planning expects from the surplus.

    What the forced run (``forced_wh``, see ``forced_load``) does not cover,
    from now (or the earliest start) until the deadline at most at ``power_w``.
    """
    if (
        energy_wh is None
        or state.mode in (TargetMode.NONE, TargetMode.DONE)
        or state.end is None
        or power_w <= 0
        # Not released from the surplus: no run is expected from it.
        or (state.awaits_start and state.mode is TargetMode.SURPLUS)
    ):
        return None
    rest = energy_wh - forced_wh
    earliest = None if state.net_since is not None else window_start(settings, state.end)
    start = max(local_now, earliest) if earliest is not None else local_now
    if rest <= 0 or start >= state.end:
        return None
    return SurplusDemand(rest, power_w, start, state.end)


def next_period_demand(
    settings: TargetSettings, end: datetime, *, power_w: float, estimate_wh: float | None
) -> SurplusDemand | None:
    """The target of the period after ``end``, expected from the surplus.

    Energy and runtime as set; a temperature or state of charge target the
    daily energy of the last days (``estimate_wh``), None without it.
    """
    if settings.type is TargetType.NONE or power_w <= 0:
        return None
    if settings.type in (TargetType.TEMPERATURE, TargetType.SOC):
        energy = estimate_wh
    elif settings.type is TargetType.ENERGY:
        energy = settings.energy_kwh * 1000
    else:
        energy = settings.hours * power_w
    if not energy:
        return None
    next_end = period_end(end, settings.deadline)
    return SurplusDemand(energy, power_w, window_start(settings, next_end) or end, next_end)


def daily_demands(
    estimate_wh: float, today_wh: float, local_now: datetime, *, power_w: float
) -> list[SurplusDemand]:
    """A controllable consumer without a target: its daily energy of the last
    days from the surplus, today the rest after ``today_wh``, tomorrow all of it."""
    if power_w <= 0:
        return []
    midnight = dt_util.start_of_local_day(local_now) + timedelta(days=1)
    result = []
    if (rest := estimate_wh - today_wh) > 0:
        result.append(SurplusDemand(rest, power_w, local_now, midnight))
    tomorrow_end = dt_util.start_of_local_day(midnight + timedelta(hours=25))
    result.append(SurplusDemand(estimate_wh, power_w, midnight, tomorrow_end))
    return result


def forced_load(
    settings: TargetSettings,
    state: TargetState,
    local_now: datetime,
    *,
    power_w: float,
    wh_per_k: float | None,
    room_w: Mapping[datetime, float] | None = None,
    min_power_w: float = 0.0,
) -> dict[datetime, float]:
    """Energy (Wh) per local hour of the forced run the target may still need.

    From the latest start (or now) at ``power_w`` until the rest is covered or
    the deadline; nothing with the source "surplus only" or once met. A run
    planned with the import limit (``TargetState.within_limit``) takes the
    power of each hour left below it (``room_w``, see ``usable_power_w``).
    """
    # A reached target with a latest start cools below its minimum by the deadline.
    if (
        settings.source is TargetSource.SURPLUS
        or state.mode is TargetMode.NONE
        or state.latest_start is None
        or state.end is None
        or power_w <= 0
    ):
        return {}
    if settings.type is TargetType.TEMPERATURE:
        energy = (
            state.missing * wh_per_k
            if wh_per_k
            else power_w * TEMPERATURE_FALLBACK / timedelta(hours=1)
        ) if state.missing > 0 else 0.0
    elif settings.type in (TargetType.ENERGY, TargetType.SOC):
        energy = state.missing
    else:
        energy = state.missing / 3600 * power_w
    return run_load(
        max(state.latest_start, local_now),
        state.end,
        energy_wh=energy,
        power_w=power_w,
        room_w=room_w if state.within_limit else None,
        min_power_w=min_power_w,
    )


def run_load(
    start: datetime,
    end: datetime | None,
    *,
    energy_wh: float,
    power_w: float,
    period: timedelta = HOUR,
    room_w: Mapping[datetime, float] | None = None,
    min_power_w: float = 0.0,
) -> dict[datetime, float]:
    """Energy (Wh) per local hour (or ``period``, which divides an hour) of a
    run at ``power_w`` from ``start`` until ``energy_wh`` is covered, at most
    until ``end`` (None: no end). With ``room_w`` it takes the power of each
    hour left below an import limit (see ``usable_power_w``)."""
    result: dict[datetime, float] = {}
    moment = start
    minutes = int(period / timedelta(minutes=1))
    while energy_wh > 0 and power_w > 0 and (end is None or moment < end):
        hour = moment.replace(minute=moment.minute - moment.minute % minutes, second=0, microsecond=0)
        until = next_start(hour, period) if end is None else min(next_start(hour, period), end)
        power = (
            power_w
            if room_w is None
            else usable_power_w(hour.replace(minute=0), power_w, min_power_w, room_w)
        )
        wh = min(energy_wh, power * real_duration(moment, until) / HOUR)
        result[hour] = result.get(hour, 0.0) + wh
        energy_wh -= wh
        moment = until
    return result


# A consumer with a daily target that SLEMS switched on for at least
# NO_POWER_COMMANDED_S a day (or the target's own duration, if shorter) but
# that drew no power for NO_POWER_DAYS days is probably switched off or broken.
NO_POWER_DAYS = 3
NO_POWER_COMMANDED_S = 1800.0


@dataclass
class NoPowerWatch:
    """Days in a row a consumer drew no power although SLEMS switched it on; stored."""

    day: date | None = None
    commanded_s: float = 0.0
    drew: bool = False
    days: int = 0
    since: date | None = None
    _last: tuple[float, bool] | None = field(default=None, repr=False)

    @property
    def active(self) -> bool:
        return self.days >= NO_POWER_DAYS

    def update(
        self, now: float, local_now: datetime, commanded_on: bool, power_w: float | None, min_commanded_s: float
    ) -> None:
        """One poll. A day counts if it was switched on for ``min_commanded_s``."""
        day = local_now.date()
        if self.day is None:
            self.day = day
        elif day != self.day:
            if not self.drew and self.commanded_s >= min_commanded_s:
                self.days += 1
                self.since = self.since or self.day
            self.day, self.commanded_s, self.drew = day, 0.0, False
        previous, self._last = self._last, (now, commanded_on)
        if previous is not None and previous[1] and 0 < now - previous[0] <= MAX_GAP_S:
            self.commanded_s += now - previous[0]
        if power_w is not None and power_w >= RUNNING_W:
            self.drew = True
            self.days, self.since = 0, None

    def reset(self) -> None:
        self.commanded_s, self.drew, self.days, self.since = 0.0, False, 0, None

    def as_dict(self) -> dict:
        return {
            "day": self.day.isoformat() if self.day else None,
            "commanded_s": self.commanded_s,
            "drew": self.drew,
            "days": self.days,
            "since": self.since.isoformat() if self.since else None,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> NoPowerWatch:
        data = data or {}
        try:
            return cls(
                day=date.fromisoformat(data["day"]) if data.get("day") else None,
                commanded_s=float(data.get("commanded_s", 0.0)),
                drew=bool(data.get("drew", False)),
                days=int(data.get("days", 0)),
                since=date.fromisoformat(data["since"]) if data.get("since") else None,
            )
        except (TypeError, ValueError):
            return cls()


def target_duration_s(settings: TargetSettings, power_w: float) -> float | None:
    """Time the target needs: runtime / enabled time, or the energy at full power."""
    if settings.type in (TargetType.RUNTIME, TargetType.ENABLED):
        return settings.hours * 3600
    if settings.type is TargetType.ENERGY and power_w > 0:
        return settings.energy_kwh * 1000 / power_w * 3600
    return None


def target_window_s(settings: TargetSettings, end: datetime) -> float:
    """Length of the period the target may use: from the earliest start (or the
    previous deadline) to the deadline ``end``."""
    start = window_start(settings, end)
    return (end - start).total_seconds() if start is not None else 86400.0


def target_fits(settings: TargetSettings, end: datetime, power_w: float) -> bool:
    """Whether the target fits into its window (runtime, enabled time, energy)."""
    duration = target_duration_s(settings, power_w)
    return duration is None or duration <= target_window_s(settings, end)


def no_power_threshold_s(settings: TargetSettings, power_w: float, end: datetime | None = None) -> float:
    """Time switched on that makes a day count: 30 minutes, or less if the target
    or its window (earliest start to deadline) is shorter."""
    limits = [NO_POWER_COMMANDED_S]
    if (duration := target_duration_s(settings, power_w)) is not None:
        limits.append(duration)
    if end is not None and settings.type is not TargetType.TEMPERATURE:
        limits.append(target_window_s(settings, end))
    return min(limits)


# Daily energy of a consumer over the last days (days without consumption left
# out): a temperature target needs at least that per day (water draws and heat
# losses, which the energy per kelvin leaves out), and it is what a controllable
# consumer without a target is expected to take from the surplus.
ESTIMATE_DAYS = 7
ESTIMATE_MIN_DAYS = 2
ESTIMATE_MIN_DAY_WH = 50.0


def daily_energy_estimate(
    hourly_wh: dict[datetime, float], today: date, excluded: Collection[date] = ()
) -> float | None:
    """Mean energy (Wh) of the last ``ESTIMATE_DAYS`` full days with consumption,
    without the ``excluded`` days (vacation) as long as enough days are left."""
    days: dict[date, float] = {}
    for hour, wh in hourly_wh.items():
        day = dt_util.as_local(hour).date()
        if today - timedelta(days=ESTIMATE_DAYS) <= day < today:
            days[day] = days.get(day, 0.0) + max(0.0, wh)
    used = [wh for wh in days.values() if wh >= ESTIMATE_MIN_DAY_WH]
    kept = [wh for day, wh in days.items() if wh >= ESTIMATE_MIN_DAY_WH and day not in excluded]
    if len(kept) >= ESTIMATE_MIN_DAYS:
        used = kept
    if len(used) < ESTIMATE_MIN_DAYS:
        return None
    return sum(used) / len(used)
