"""Hot water of a heat pump in the consumption forecast.

The forecast of a heat pump (forecast.models.HeatPumpModel) spreads the
energy of a day over the hours by the profile of the last days. That holds
for heating. A hot water charge is one run of about an hour at the full
power, at another time every day: in the profile it becomes a flat bump over
the hours it ran in, a run SLEMS has planned shows at no time, and the bump
stays after the run has happened.

For a heat pump with a hot water release SLEMS knows when it heats hot water
(its mode entity). From the history of that entity and the 5 minute
statistics of its power comes the hot water energy per hour of the day
(``hour_profile``). In the hours until the deadline of the daily target that
share is taken out of the forecast (``moved_load``) and the run is put where
it is expected (``expected_start``): the energy moves, the total of the day
stays about the same. The target of the day after does not exist yet; its
run is a mean one before the same deadline (the profile of the hours between
the two deadlines is taken out for it). Beyond that the forecast is left as
it is.

The run starts when the heat pump takes the release, which SLEMS does not
decide. In the days seen it started within minutes of the release or only
when forced, rarely in between: before the window the opening of the
release is expected, with the window open and no run yet the moment now,
at the latest the forced start.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from datetime import date, datetime, timedelta

from homeassistant.util import dt as dt_util

SLOT = timedelta(minutes=5)
HOUR = timedelta(hours=1)
# Days of history the profile is taken from (the 5 minute statistics are kept for about ten).
PROFILE_DAYS = 10
# Fewer days with data give no profile: one run would stand for every day.
MIN_DAYS = 3


def hot_water_spans(
    changes: Iterable[tuple[datetime, str]], states: Collection[str], end: datetime
) -> list[tuple[datetime, datetime]]:
    """Periods in which the mode entity was in one of the hot water ``states``.

    ``changes``: (moment, state) in order of time; the last state lasts until ``end``.
    """
    spans: list[tuple[datetime, datetime]] = []
    since: datetime | None = None
    for moment, state in changes:
        if state in states:
            since = since or moment
        elif since is not None:
            spans.append((since, moment))
            since = None
    if since is not None and since < end:
        spans.append((since, end))
    return spans


def hourly_energy(
    spans: Iterable[tuple[datetime, datetime]], means: Mapping[datetime, float]
) -> dict[datetime, float]:
    """Hot water energy (Wh) per hour (UTC start): the 5 minute mean powers
    (``means``: slot start -> W) for the share of each slot inside ``spans``."""
    covered: dict[datetime, float] = {}
    for start, end in spans:
        slot = dt_util.as_utc(start).replace(second=0, microsecond=0)
        slot -= timedelta(minutes=slot.minute % 5)
        while slot < end:
            share = (min(end, slot + SLOT) - max(start, slot)) / SLOT
            if share > 0:
                covered[slot] = covered.get(slot, 0.0) + share
            slot += SLOT
    result: dict[datetime, float] = {}
    for slot, share in covered.items():
        power = means.get(slot)
        if power is None or power <= 0:
            continue
        hour = slot.replace(minute=0)
        result[hour] = result.get(hour, 0.0) + min(1.0, share) * power * (SLOT / HOUR)
    return result


def hour_profile(
    energy: Mapping[datetime, float],
    means: Mapping[datetime, float],
    excluded: Collection[date] = (),
) -> dict[int, float]:
    """Mean hot water energy (Wh) per local hour of the day.

    Over the local days the power statistics (``means``) have values for,
    without the ``excluded`` ones; empty with fewer than ``MIN_DAYS`` days.
    """
    days = {dt_util.as_local(slot).date() for slot in means} - set(excluded)
    if len(days) < MIN_DAYS:
        return {}
    sums: dict[int, float] = {}
    for hour, wh in energy.items():
        local = dt_util.as_local(hour)
        if local.date() in days:
            sums[local.hour] = sums.get(local.hour, 0.0) + wh
    return {hour: wh / len(days) for hour, wh in sums.items() if wh > 0}


def moved_load(
    profile: Mapping[int, float],
    forecast: Mapping[datetime, float],
    now: datetime,
    until: datetime,
) -> dict[datetime, float]:
    """Energy (Wh, negative) to take out of the forecast per local hour from
    ``now`` to ``until``: the hot water share of the hour, the running hour
    with the part still ahead, and never more than ``forecast`` has for it
    (hour start -> Wh of the heat pump)."""
    result: dict[datetime, float] = {}
    hour = dt_util.as_local(now).replace(minute=0, second=0, microsecond=0)
    while hour < until:
        ahead = (min(until, hour + HOUR) - max(now, hour)) / HOUR
        share = profile.get(hour.hour, 0.0) * ahead
        if hour in forecast:
            share = min(share, max(0.0, forecast[hour]) * ahead)
        if share > 0:
            result[hour] = -share
        hour += HOUR
    return result


def expected_start(now: datetime, opens: datetime | None, latest: datetime, running: bool) -> datetime:
    """Moment the run of a release consumer is expected to start (see the module text)."""
    if running:
        return now
    return min(latest, max(now, opens or latest))
