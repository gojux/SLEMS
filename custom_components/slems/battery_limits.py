"""Operating limits of one battery: SoC window, power limits and temperature.

* SoC window: no discharge at or below the minimum SoC and no charge at or
  above the maximum SoC (a maximum of 100 % leaves the end of charge to the
  BMS). After reaching a limit the battery is released again only
  ``SOC_REENTRY_MARGIN_PCT`` away from it: the resting SoC rebounds after a
  load, which would otherwise switch the battery on and off in quick
  succession (as in Omnibattery).
* Power limits: user limits of the AC charge and discharge power, e.g. 800 W
  for a plug-in system; never above the capability of the battery.
* Top of the charge (after Omnibattery's full charge voltage taper): once the
  highest cell reaches ``TOP_TAPER_ON_V`` the battery charges with at most
  ``TOP_TAPER_W`` until the cell falls below ``TOP_TAPER_OFF_V``, then with
  half the power it had reached the voltage at. The voltage of a cell rises
  with the current: released to the whole power it was back at the limit
  within seconds. The whole power returns ``SOC_REENTRY_MARGIN_PCT`` below the
  highest SoC reached. At a low current the BMS balances the cells passively
  before the highest one ends the charge, and the cells see less voltage peak
  and heat. Batteries without cell voltages are not limited.
* Own PV modules (batteries that feed the house only through their output):
  without charging from the grid the battery charges at most what its
  modules produce, and it discharges at most the highest output minus that
  production (the output is shared). Both change with the sun. PV above the
  highest output charges the battery in any case unless it is full (the
  device curtails it then): a minimum charge, also beyond the SoC window.
* Temperature (optional; the high limit after Omnibattery's temperature charge
  limit): above the high limit the charge power ramps linearly down to the
  floor at high limit + band. Below the low limit no charging; above it the
  power ramps back to full within ``LOW_TEMPERATURE_BAND_C``. The Venus
  reports its internal temperature, not the cell temperature; the BMS keeps
  its own protection.
"""

from __future__ import annotations

from dataclasses import dataclass

from .min_power import MinPowerMode

SOC_REENTRY_MARGIN_PCT = 2.0
TOP_TAPER_ON_V = 3.48
TOP_TAPER_OFF_V = 3.44
TOP_TAPER_W = 200.0
LOW_TEMPERATURE_BAND_C = 5.0


@dataclass
class BatteryLimitSettings:
    """User settings of one battery (restored after a restart)."""

    min_soc_pct: float = 12.0
    max_soc_pct: float = 100.0
    # None: the maximum power of the battery.
    charge_limit_w: float | None = None
    discharge_limit_w: float | None = None
    # Minimum power (see min_power): mode and the value of MinPowerMode.MANUAL.
    min_power_mode: MinPowerMode = MinPowerMode.AUTO_ECONOMIC
    min_power_w: float = 60.0


@dataclass(frozen=True)
class TemperatureLimit:
    enabled: bool = False
    high_c: float = 40.0
    band_c: float = 10.0
    floor_pct: float = 40.0
    low_c: float = 0.0


def temperature_factor(temperature_c: float | None, limit: TemperatureLimit) -> float:
    """Share (0..1) of the charge power allowed at ``temperature_c``.

    Without a temperature or when disabled: 1 (a sensor gap never throttles).
    """
    if not limit.enabled or temperature_c is None:
        return 1.0
    if temperature_c <= limit.low_c:
        return 0.0
    if temperature_c < limit.low_c + LOW_TEMPERATURE_BAND_C:
        return (temperature_c - limit.low_c) / LOW_TEMPERATURE_BAND_C
    if temperature_c <= limit.high_c:
        return 1.0
    floor = limit.floor_pct / 100
    if limit.band_c <= 0 or temperature_c >= limit.high_c + limit.band_c:
        return floor
    return 1.0 - (temperature_c - limit.high_c) / limit.band_c * (1.0 - floor)


class SocWindow:
    """Charge/discharge blocked by the SoC window, with re-entry margin."""

    def __init__(self) -> None:
        self.charge_blocked = False
        self.discharge_blocked = False

    def update(self, soc_pct: float | None, settings: BatteryLimitSettings) -> None:
        if soc_pct is None:
            return
        minimum, maximum = settings.min_soc_pct, settings.max_soc_pct
        if minimum > 0 and soc_pct <= minimum:
            self.discharge_blocked = True
        elif minimum <= 0 or soc_pct >= minimum + SOC_REENTRY_MARGIN_PCT:
            self.discharge_blocked = False
        if maximum < 100 and soc_pct >= maximum:
            self.charge_blocked = True
        elif maximum >= 100 or soc_pct <= maximum - SOC_REENTRY_MARGIN_PCT:
            self.charge_blocked = False


class TopTaper:
    """Charge power limited near the top of the charge, halved each time the
    highest cell reaches the voltage again."""

    def __init__(self) -> None:
        self.active = False
        # Charge power after the cell fell below the voltage again (None: not limited).
        self._released_w: float | None = None
        self._highest_soc: float | None = None

    @property
    def limit_w(self) -> float | None:
        """Highest charge power right now (None: not limited)."""
        return TOP_TAPER_W if self.active else self._released_w

    def update(self, max_cell_v: float | None, soc_pct: float | None = None, power_w: float | None = None) -> None:
        """``power_w``: measured AC power (+charge)."""
        if max_cell_v is None:
            return
        if self.limit_w is not None and soc_pct is not None:
            self._highest_soc = max(self._highest_soc or 0.0, soc_pct)
            if soc_pct <= self._highest_soc - SOC_REENTRY_MARGIN_PCT:
                self._released_w = self._highest_soc = None
        if max_cell_v >= TOP_TAPER_ON_V:
            if not self.active:
                reached_w = max(0.0, power_w or 0.0)
                if self._released_w is not None:
                    reached_w = min(reached_w or self._released_w, self._released_w)
                self._released_w = max(TOP_TAPER_W, reached_w / 2) if reached_w else None
            self.active = True
        elif max_cell_v < TOP_TAPER_OFF_V:
            self.active = False


@dataclass(frozen=True)
class PowerLimits:
    """Allowed AC power of one battery right now (W, both ≥ 0)."""

    charge_w: float
    discharge_w: float
    # Why charging/discharging is limited: "soc", "power", "temperature", "top",
    # "pv" (own PV modules), "bms" (the BMS stopped discharging, see
    # delivery_monitor).
    charge_reason: str | None = None
    discharge_reason: str | None = None
    # Charging that happens in any case (own PV above the highest output).
    min_charge_w: float = 0.0


def power_limits(
    max_charge_w: float,
    max_discharge_w: float,
    settings: BatteryLimitSettings,
    window: SocWindow,
    temperature_c: float | None,
    temperature: TemperatureLimit,
    *,
    use_soc_window: bool = True,
    full_charge: bool = False,
    top_taper_w: float | None = None,
    bms_limit_w: float | None = None,
    bms_full: bool = False,
    own_pv_w: float | None = None,
    ac_charge: bool = True,
    max_output_w: float | None = None,
    full: bool = False,
) -> PowerLimits:
    """Combine capability, user power limits, SoC window and temperature.

    ``full_charge``: the battery is due for its regular full charge and may
    charge above its maximum SoC. ``top_taper_w``: see TopTaper. ``bms_limit_w``: allowed discharge power
    after the BMS stopped discharging (0: blocked). ``bms_full``: the BMS
    ended the charge below the maximum SoC (no charging). ``own_pv_w``:
    production of the battery's own PV modules (None: it has none), with
    ``ac_charge`` (it may charge from the grid as well) and ``max_output_w``;
    ``full``: the battery takes nothing (no minimum charge).
    """
    charge, charge_reason = max_charge_w, None
    if settings.charge_limit_w is not None and settings.charge_limit_w < charge:
        charge, charge_reason = settings.charge_limit_w, "power"
    factor = temperature_factor(temperature_c, temperature)
    if factor < 1.0:
        charge, charge_reason = charge * factor, "temperature"
    if top_taper_w is not None and charge > top_taper_w:
        charge, charge_reason = top_taper_w, "top"
    pv = max(0.0, own_pv_w) if own_pv_w is not None else None
    if pv is not None and not ac_charge and pv < charge:
        charge, charge_reason = pv, "pv"
    forced = 0.0
    if pv is not None and max_output_w is not None and not full and not bms_full:
        forced = min(charge, max(0.0, pv - max_output_w))
    if use_soc_window and window.charge_blocked and not full_charge:
        charge, charge_reason = 0.0, "soc"
    elif use_soc_window and bms_full:
        charge, charge_reason = 0.0, "bms"
    if charge < forced:
        charge, charge_reason = forced, "pv"

    discharge, discharge_reason = max_discharge_w, None
    if settings.discharge_limit_w is not None and settings.discharge_limit_w < discharge:
        discharge, discharge_reason = settings.discharge_limit_w, "power"
    if pv is not None and max_output_w is not None and max_output_w - pv < discharge:
        discharge, discharge_reason = max(0.0, max_output_w - pv), "pv"
    if use_soc_window and window.discharge_blocked:
        discharge, discharge_reason = 0.0, "soc"
    elif use_soc_window and bms_limit_w is not None and bms_limit_w < discharge:
        discharge, discharge_reason = bms_limit_w, "bms"
    return PowerLimits(max(0.0, charge), max(0.0, discharge), charge_reason, discharge_reason, forced)
