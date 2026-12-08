"""Problems reported to the user outside the dashboard.

Repairs (Settings → Repairs) for ongoing problems; they disappear by
themselves when the problem is gone:

* a battery does not deliver the commanded power and is excluded
  (``delivery_monitor``),
* a battery could not be read for ``UNREADABLE_AFTER_S``,
* a disabled battery released to its own logic could not be read for
  ``UNREADABLE_AFTER_S``: it counts 0 W, the house consumption is inaccurate,
* a battery could not be handed back to its own logic for
  ``RELEASE_FAILED_AFTER_S`` (it may still run with the last set point),
* the grid meter is stale in operating mode active (the batteries follow their
  own logic meanwhile),
* the grid power over Modbus is configured but has not been available for
  ``GRID_MODBUS_AFTER_S`` (SLEMS uses the entity meanwhile),
* a current tariff has newer prices or is no longer valid (kept by
  ``tariff_updates``),
* the phase of a battery or consumer seems to have changed, or learning it
  anew gave the same phase (both with a dialog to answer, see ``repairs``),
* the smart meter's energy counters do not net the phases (``netting``),
* a cost sensor is enabled but its energy counter is not chosen (``grid_costs``),
* problems a battery driver reports (``BatteryDriver.issues``, e.g. a profile
  register outside its range at rest, or a power sensor of a battery from
  entities with the opposite sign, with a dialog to change it, see ``repairs``),
* a battery from a Modbus profile in its trial (new, profile changed or
  after a finding of its observation), observed after a firmware update, its
  trial unclear (with a dialog to take it as passed, see ``repairs``) or
  failed; the problems of the last test come from its notification
  (``TrialState.details``).

Notifications (bell) for events: the end of an active cell balancing run,
except when the user cancelled it, and a battery behaving differently after a
firmware update (its observation found something). The problems of the feed-in cap come from
the forecast and are notifications as well; each one is created when the
problem appears and dismissed when it is gone: the batteries are too small for
the space needed, there is not enough time or power left to feed in before
the peak, their charge power is too low (energy would be curtailed), or the
export has been above the limit for ``CAP_EXCEEDED_AFTER_S``. The same goes
for a daily target that does not fit below the import limit of peak shaving
before its deadline (the coordinator decides when, see
``SlemsCoordinator._warn_target_limit``).

Issues are stored by Home Assistant across restarts; the first update after a
start (also after a reload, e.g. when a battery was removed) removes every
SLEMS issue that no longer applies, including those of removed batteries.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import DOMAIN, OperatingMode
from .currency import currency_code, market_prices_usable
from .tariff_comparison import configured_tariffs
from .tariff_updates import TARIFF_ISSUE_PREFIX
from .controller import ControlStatus
from .drivers.ha_entities import SIGN_ISSUES
from .drivers.profile import ISSUES as PROFILE_ISSUES
from .phases import label
from .self_test import Check, Outcome
from .tariff import Side
from .trial import TrialStatus

if TYPE_CHECKING:
    from .coordinator import BatteryRuntime, SlemsCoordinator, SystemSnapshot
    from .self_test import SelfTest

UNREADABLE_AFTER_S = 300.0
RELEASE_FAILED_AFTER_S = 300.0
CAP_EXCEEDED_AFTER_S = 300.0
GRID_STALE_ISSUE = "grid_meter_stale"
GRID_MODBUS_ISSUE = "grid_modbus_unavailable"
GRID_MODBUS_AFTER_S = 300.0
MARKET_CURRENCY_ISSUE = "market_price_currency"
CONSUMERS_EXCEED_ISSUE = "consumers_exceed_house"
# Phase issues: the subentry id and, for a change, the new phase follow.
PHASE_ISSUE_PREFIX = "phase_"
NOT_NETTED_ISSUE = "grid_counters_not_netted"
NETTING_URL = "https://github.com/gojux/shelly_phase_netting"
# An enabled cost sensor without its energy counter (issue id and translation key).
COST_COUNTER_ISSUES = {
    Side.IMPORT: "import_cost_no_counter",
    Side.EXPORT: "export_compensation_no_counter",
}
# The consumers behind the meter draw more than the whole house: impossible for
# longer than the different delays of the sensors, so one of them measures
# wrong or is not behind the meter.
CONSUMERS_EXCEED_MIN_W = 300.0
CONSUMERS_EXCEED_SHARE = 0.2
CONSUMERS_EXCEED_AFTER_S = 900.0
CONSUMERS_EXCEED_CLEAR_S = 300.0
# Feed-in cap problem -> translation key of its notification.
CAP_NOTIFICATIONS = {
    "battery_too_small": "feed_in_cap_battery_too_small",
    "too_late": "feed_in_cap_too_late",
    "charge_power_too_low": "feed_in_cap_charge_power",
    "limit_exceeded": "feed_in_cap_exceeded",
}


@callback
def async_remove_issues(hass: HomeAssistant) -> None:
    """Remove all SLEMS repair issues (the integration is removed)."""
    registry = ir.async_get(hass)
    for domain, issue_id in list(registry.issues):
        if domain == DOMAIN:
            ir.async_delete_issue(hass, DOMAIN, issue_id)


def _not_responding_issue(battery: BatteryRuntime) -> str:
    return f"battery_not_responding_{battery.subentry_id}"


def _unreadable_issue(battery: BatteryRuntime) -> str:
    return f"battery_unreadable_{battery.subentry_id}"


def _release_issue(battery: BatteryRuntime) -> str:
    return f"battery_release_failed_{battery.subentry_id}"


def _house_inaccurate_issue(battery: BatteryRuntime) -> str:
    return f"house_power_inaccurate_{battery.subentry_id}"


# Trial issues: the subentry id follows.
UNUSABLE_PROFILE_ISSUE = "profile_unusable_"
TRIAL_ISSUE = "profile_trial_"
TRIAL_UNCLEAR_ISSUE = "profile_trial_unclear_"
TRIAL_FAILED_ISSUE = "profile_trial_failed_"


def _trial_issues(battery: BatteryRuntime) -> dict[str, tuple[str, dict[str, str]]]:
    trial = battery.trial
    if trial is None:
        return {}
    placeholders = {"name": battery.name}
    details = {**placeholders, "details": trial.details or "–"}
    if trial.status is TrialStatus.TRIAL:
        changes = ", ".join(f"{key} {old} → {new}" for key, (old, new) in trial.firmware_change.items())
        # The reason is a placeholder as well: a new reason creates the issue anew.
        return {
            f"{TRIAL_ISSUE}{battery.subentry_id}": (
                f"profile_trial_{trial.reason.value}", {**placeholders, "reason": trial.reason.value, "changes": changes or "–"}
            )
        }
    if trial.status is TrialStatus.OBSERVING:
        changes = ", ".join(f"{key} {old} → {new}" for key, (old, new) in trial.firmware_change.items())
        return {f"{TRIAL_ISSUE}{battery.subentry_id}": ("profile_trial_observing", {**placeholders, "changes": changes or "–"})}
    if trial.status is TrialStatus.UNCLEAR:
        return {f"{TRIAL_UNCLEAR_ISSUE}{battery.subentry_id}": ("profile_trial_unclear", details)}
    if trial.status is TrialStatus.FAILED:
        return {f"{TRIAL_FAILED_ISSUE}{battery.subentry_id}": ("profile_trial_failed", details)}
    return {}


class ProblemReporter:
    """Keeps the repair issues of one SLEMS entry in line with the current state."""

    def __init__(self, hass: HomeAssistant, coordinator: SlemsCoordinator) -> None:
        self._hass = hass
        self._coordinator = coordinator
        # Issues created by this instance (id -> placeholders); None until the first update.
        self._active: dict[str, dict[str, str]] | None = None
        # Feed-in cap problems with a notification shown.
        self._cap_notified: set[str] = set()
        # Since when the consumers draw more than the house, since when no longer
        # (monotonic time), and the values when it was noticed.
        self._exceed_since: float | None = None
        self._exceed_ok_since: float | None = None
        self._exceed_values: dict[str, str] | None = None

    @callback
    def update(self, now: float, snapshot: SystemSnapshot | None = None) -> None:
        """Create or delete the repair issues (``now``: monotonic time)."""
        coordinator = self._coordinator
        wanted: dict[str, tuple[str, dict[str, str]]] = {}
        # Issues with a dialog: issue id -> data for the repairs flow.
        fixable: dict[str, dict[str, str]] = {}
        # Feed-in cap problems are notifications; issues with their ids are removed.
        possible = {
            GRID_STALE_ISSUE, GRID_MODBUS_ISSUE, MARKET_CURRENCY_ISSUE, CONSUMERS_EXCEED_ISSUE,
            *CAP_NOTIFICATIONS.values(), NOT_NETTED_ISSUE, *COST_COUNTER_ISSUES.values(),
            # Phase issues are named after what they ask about.
            *(issue_id for issue_id in self._active or () if issue_id.startswith(PHASE_ISSUE_PREFIX)),
        }
        for subentry_id, placeholders in coordinator.unusable_profiles.items():
            wanted[f"{UNUSABLE_PROFILE_ISSUE}{subentry_id}"] = ("profile_unusable", placeholders)
        for battery in coordinator.batteries:
            possible |= {
                _not_responding_issue(battery),
                _unreadable_issue(battery),
                _release_issue(battery),
                _house_inaccurate_issue(battery),
                *(f"{key}_{battery.subentry_id}" for key in (*PROFILE_ISSUES, *SIGN_ISSUES)),
                *(f"{prefix}{battery.subentry_id}" for prefix in (TRIAL_ISSUE, TRIAL_UNCLEAR_ISSUE, TRIAL_FAILED_ISSUE)),
            }
            for issue_id, issue in _trial_issues(battery).items():
                wanted[issue_id] = issue
                if issue_id.startswith(TRIAL_UNCLEAR_ISSUE):
                    fixable[issue_id] = {"subentry_id": battery.subentry_id, "kind": "trial"}
            placeholders = {"name": battery.name}
            for key, values in battery.driver.issues().items():
                issue_id = f"{key}_{battery.subentry_id}"
                wanted[issue_id] = (key, {**placeholders, **values})
                if key in SIGN_ISSUES:
                    fixable[issue_id] = {"subentry_id": battery.subentry_id, "kind": "sign", "key": SIGN_ISSUES[key]}
            if battery.not_responding:
                wanted[_not_responding_issue(battery)] = ("battery_not_responding", placeholders)
            since = battery.unreadable_since
            if since is not None and now - since >= UNREADABLE_AFTER_S:
                wanted[_unreadable_issue(battery)] = ("battery_unreadable", placeholders)
                if coordinator.unread_power_unknown(battery):
                    wanted[_house_inaccurate_issue(battery)] = ("house_power_inaccurate", placeholders)
            pending = battery.release_pending_since
            # A paused battery is not talked to on purpose.
            if pending is not None and not battery.communication_paused and now - pending >= RELEASE_FAILED_AFTER_S:
                wanted[_release_issue(battery)] = ("battery_release_failed", placeholders)
        if (
            coordinator.settings.operating_mode is OperatingMode.ACTIVE
            and coordinator.controller.status is ControlStatus.GRID_STALE
        ):
            wanted[GRID_STALE_ISSUE] = ("grid_meter_stale", {})
        meter = coordinator.grid_meter
        if coordinator.grid_meter_error is not None:
            wanted[GRID_MODBUS_ISSUE] = (
                "grid_modbus_unavailable", {"error": coordinator.grid_meter_error}
            )
        elif meter is not None and meter.unavailable_for(now) >= GRID_MODBUS_AFTER_S:
            wanted[GRID_MODBUS_ISSUE] = (
                "grid_modbus_unavailable", {"error": meter.last_error or "–"}
            )

        if coordinator.phases_measured:
            for subentry_id, name in coordinator.phase_devices.items():
                learner = coordinator.phase_learners.get(subentry_id)
                if learner is None:
                    continue
                if learner.changed_to is not None and learner.phase is not None:
                    issue_id = f"{PHASE_ISSUE_PREFIX}changed_{subentry_id}_{learner.changed_to.value}"
                    wanted[issue_id] = (
                        "phase_changed", {"name": name, "phase": label(learner.phase), "measured": label(learner.changed_to)}
                    )
                    fixable[issue_id] = {"subentry_id": subentry_id}
                elif learner.confirm is not None:
                    issue_id = f"{PHASE_ISSUE_PREFIX}confirm_{subentry_id}_{learner.confirm.value}"
                    wanted[issue_id] = ("phase_confirm", {"name": name, "phase": label(learner.confirm)})
                    fixable[issue_id] = {"subentry_id": subentry_id}
        if coordinator.netting.not_netted:
            wanted[NOT_NETTED_ISSUE] = ("grid_counters_not_netted", {})
        for side in coordinator.grid_cost_missing:
            wanted[COST_COUNTER_ISSUES[side]] = (COST_COUNTER_ISSUES[side], {})
        if self._consumers_exceed(now, snapshot):
            wanted[CONSUMERS_EXCEED_ISSUE] = ("consumers_exceed_house", self._exceed_values or {})
        if not market_prices_usable(self._hass) and coordinator.market_prices.enabled:
            # The current contract (several current tariffs together) comes first.
            current = next(iter(configured_tariffs(coordinator.config_entry).values()), None)
            if current is not None and current.market_priced:
                wanted[MARKET_CURRENCY_ISSUE] = (
                    "market_price_currency", {"name": current.name, "currency": currency_code(self._hass)}
                )

        for issue_id, (translation_key, placeholders) in wanted.items():
            # Created again when its values change (e.g. other registers outside their range).
            if self._active is None or self._active.get(issue_id) != placeholders:
                ir.async_create_issue(
                    self._hass,
                    DOMAIN,
                    issue_id,
                    is_fixable=issue_id in fixable,
                    data=fixable.get(issue_id),
                    learn_more_url=NETTING_URL if issue_id == NOT_NETTED_ISSUE else None,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=translation_key,
                    translation_placeholders=placeholders,
                )
        if self._active is None:
            # Also the issues of batteries that are no longer configured
            # (the tariff issues are kept by tariff_updates).
            possible |= {
                issue_id
                for domain, issue_id in ir.async_get(self._hass).issues
                if domain == DOMAIN and not issue_id.startswith(TARIFF_ISSUE_PREFIX)
            }
        for issue_id in possible - wanted.keys():
            if self._active is None or issue_id in self._active:
                ir.async_delete_issue(self._hass, DOMAIN, issue_id)
        self._active = {issue_id: placeholders for issue_id, (_, placeholders) in wanted.items()}
        self._update_cap_notifications(now, snapshot)

    def _consumers_exceed(self, now: float, snapshot: SystemSnapshot | None) -> bool:
        """Whether the consumers behind the meter have drawn clearly more than
        the house for a longer time (cleared after some time without)."""
        if snapshot is None:
            return self._exceed_values is not None
        house = snapshot.house_power_w
        drawing = {
            snapshot.consumer_configs[subentry_id].name: state.power_w
            for subentry_id, state in snapshot.consumers.items()
            if snapshot.consumer_configs[subentry_id].included_in_meter and state.power_w
        }
        consumers = sum(drawing.values())
        exceeds = house is not None and consumers - house > max(
            CONSUMERS_EXCEED_MIN_W, CONSUMERS_EXCEED_SHARE * consumers
        )
        if exceeds:
            self._exceed_ok_since = None
            if self._exceed_since is None:
                self._exceed_since = now
            if self._exceed_values is None and now - self._exceed_since >= CONSUMERS_EXCEED_AFTER_S:
                self._exceed_values = {
                    "consumers": f"{consumers:.0f}",
                    "house": f"{house:.0f}",
                    "names": ", ".join(f"{name} {power:.0f} W" for name, power in drawing.items()),
                }
        else:
            self._exceed_since = None
            if self._exceed_values is not None:
                if self._exceed_ok_since is None:
                    self._exceed_ok_since = now
                if now - self._exceed_ok_since >= CONSUMERS_EXCEED_CLEAR_S:
                    self._exceed_values = None
                    self._exceed_ok_since = None
        return self._exceed_values is not None

    @callback
    def _update_cap_notifications(self, now: float, snapshot: SystemSnapshot | None) -> None:
        coordinator = self._coordinator
        cap = snapshot.feed_in_cap if snapshot is not None else None
        # Decimal comma in the languages that use it (the texts are German or English).
        comma = self._hass.config.language.startswith("de")

        def kwh(wh: float) -> str:
            text = f"{wh / 1000:.1f}"
            return text.replace(".", ",") if comma else text

        placeholders = {"limit": f"{coordinator.settings.feed_in_cap_limit_w:.0f}"}
        problems = set(cap.problems) if cap is not None else set()
        if cap is not None:
            block = cap.next_block
            placeholders |= {
                "peak": _clock(block.start) if block else "–",
                "required": kwh(cap.required_space_wh),
                "needed": kwh(cap.export_needed_wh),
                "possible": kwh(cap.export_possible_wh),
                "curtailed": kwh(cap.curtailed_wh),
            }
        since = coordinator.cap_exceeded_since
        if since is not None and now - since >= CAP_EXCEEDED_AFTER_S:
            problems.add("limit_exceeded")
        for problem in problems - self._cap_notified:
            self._hass.async_create_task(self._async_notify_cap(problem, placeholders))
        for problem in self._cap_notified - problems:
            persistent_notification.async_dismiss(self._hass, _cap_notification_id(problem))
        self._cap_notified = problems

    async def _async_notify_cap(self, problem: str, placeholders: dict[str, str]) -> None:
        key = CAP_NOTIFICATIONS[problem]
        text = await self._texts()
        # Batteries left out of the planning (e.g. cell balancing) explain a lack of room.
        missing = self._coordinator.missing_batteries(self._coordinator.data) if self._coordinator.data else []
        placeholders = placeholders | {
            "missing": text(
                "feed_in_cap_missing",
                batteries=", ".join(
                    text(f"battery_missing_{reason}", name=name) for name, reason in missing
                ),
            )
            if missing
            else ""
        }
        persistent_notification.async_create(
            self._hass,
            text(f"{key}_message", **placeholders),
            title=text(f"{key}_title", **placeholders),
            notification_id=_cap_notification_id(problem),
        )

    async def _texts(self):
        """Formatter for the translated exception strings (used as notification texts)."""
        strings = await async_get_translations(
            self._hass, self._hass.config.language, "exceptions", {DOMAIN}
        )

        def text(key: str, **placeholders: str) -> str:
            template = strings.get(f"component.{DOMAIN}.exceptions.{key}.message", key)
            return template.format(**placeholders)

        return text

    async def async_notify_balancing(
        self,
        battery: BatteryRuntime,
        result: str,
        initial_delta_mv: float | None,
        final_delta_mv: float | None,
        duration_s: float,
        end_reason: str | None = None,
    ) -> None:
        """Notification about the end of a cell balancing run."""
        text = await self._texts()

        def delta(value: float | None) -> str:
            return "–" if value is None else f"{value:.0f}"

        placeholders = {
            "name": battery.name,
            "before": delta(initial_delta_mv),
            "after": delta(final_delta_mv),
            "duration": f"{int(duration_s // 3600)} h {int(duration_s % 3600 // 60)} min",
        }
        if result == "done":
            title = text("balancing_done_title", **placeholders)
            ending = text(f"balancing_end_{end_reason or 'target'}")
            message = text("balancing_done_message", ending=ending, **placeholders)
        else:
            title = text("balancing_stopped_title", **placeholders)
            reason = text(f"balancing_reason_{result}")
            message = text("balancing_stopped_message", reason=reason, **placeholders)
        persistent_notification.async_create(
            self._hass,
            message,
            title=title,
            notification_id=f"{DOMAIN}_balancing_{battery.subentry_id}",
        )


    async def async_notify_self_test(self, battery: BatteryRuntime, test: SelfTest) -> None:
        """Notification about the end of a self-test (not for a cancelled one)."""
        text = await self._texts()
        result = test.result or "failed"
        if result in ("ok", "unclear", "warning", "failed"):
            lines = [
                f"- {text(f'self_test_check_{check.key}')}: {text(f'self_test_outcome_{check.outcome.value}')}"
                for check in test.checks
                if check.outcome.value != "skipped"
            ]
            if test.trial is not None:
                lines += [text("self_test_trial_header")] + [
                    f"- {_check_line(text, check)}" for check in test.trial_checks if check.outcome.value != "skipped"
                ]
            message = text(f"self_test_{result}_message", name=battery.name, checks="\n".join(lines))
            if test.trial is not None and battery.trial is not None:
                # What the repair of an unclear or failed trial lists.
                battery.trial.details = "\n".join(
                    f"- {_check_line(text, check)}"
                    for check in test.checks + test.trial_checks
                    if check.outcome.value in ("failed", "unclear", "warning")
                ) or None
        else:
            message = text("self_test_stopped_message", name=battery.name, reason=text(f"self_test_reason_{result}"))
        persistent_notification.async_create(
            self._hass,
            message,
            title=text("self_test_title", name=battery.name),
            notification_id=f"{DOMAIN}_self_test_{battery.subentry_id}",
        )

    async def async_notify_observation(self, battery: BatteryRuntime, problem: dict) -> None:
        """Notification: the observation after a firmware update found something."""
        text = await self._texts()
        reason = problem["reason"]
        if reason == "quiet":
            check = problem["check"]
            values = {k: v for k, v in check.items() if k not in ("key", "outcome")}
            found = _check_line(text, Check(check["key"], Outcome(check["outcome"]), values))
        else:
            registers = ", ".join(
                f"{r['address']} = {r['value']} ({r['expected']})" for r in problem.get("registers") or ()
            )
            found = text(
                f"observation_problem_{reason}",
                **{key: str(value) for key, value in problem.items() if key != "registers"},
                registers=registers,
            )
        if battery.trial is not None:
            battery.trial.details = f"- {found}"
        key = "observation_quiet" if reason == "quiet" else "observation_found"
        persistent_notification.async_create(
            self._hass,
            text(f"{key}_message", name=battery.name, problem=found),
            title=text("observation_found_title", name=battery.name),
            notification_id=f"{DOMAIN}_observation_{battery.subentry_id}",
        )

    async def async_notify_target_missed(
        self,
        subentry_id: str,
        name: str,
        got: float,
        goal: float,
        unit: str,
        deadline: str,
        blocked_s: float = 0.0,
        unplugged_s: float = 0.0,
    ) -> None:
        """Notification: a consumer did not reach its daily target by the deadline,
        with the time it was blocked externally or no car was plugged in in the period."""
        text = await self._texts()
        comma = self._hass.config.language.startswith("de")

        def number(value: float) -> str:
            formatted = f"{value:.1f}"
            return formatted.replace(".", ",") if comma else formatted

        placeholders = {
            "name": name,
            "got": f"{number(got)} {unit}",
            "goal": f"{number(goal)} {unit}",
            "deadline": deadline,
            "blocked": _duration(blocked_s),
            "unplugged": _duration(unplugged_s),
        }
        # Unplugged or blocked for at least a minute: named as the likely reason.
        if unplugged_s >= 60:
            key = "target_missed_unplugged_message"
        elif blocked_s >= 60:
            key = "target_missed_blocked_message"
        else:
            key = "target_missed_message"
        persistent_notification.async_create(
            self._hass,
            text(key, **placeholders),
            title=text("target_missed_title", **placeholders),
            notification_id=f"{DOMAIN}_target_{subentry_id}",
        )

    async def async_notify_net_missed(
        self,
        subentry_id: str,
        name: str,
        temperature_c: float,
        min_c: float,
        until: str,
        blocked_s: float = 0.0,
    ) -> None:
        """Notification: the safety net of a temperature target did not bring
        the storage back to its minimum in time, with the time it was blocked
        externally meanwhile."""
        text = await self._texts()
        comma = self._hass.config.language.startswith("de")

        def number(value: float) -> str:
            formatted = f"{value:.1f}"
            return formatted.replace(".", ",") if comma else formatted

        placeholders = {
            "name": name,
            "got": f"{number(temperature_c)} °C",
            "goal": f"{number(min_c)} °C",
            "until": until,
            "blocked": _duration(blocked_s),
        }
        key = "net_missed_blocked_message" if blocked_s >= 60 else "net_missed_message"
        persistent_notification.async_create(
            self._hass,
            text(key, **placeholders),
            title=text("net_missed_title", **placeholders),
            notification_id=f"{DOMAIN}_net_{subentry_id}",
        )

    async def async_notify_target_limit(
        self, subentry_id: str, name: str, short_wh: float, limit_w: float, deadline: str
    ) -> None:
        """Notification: the daily target of a consumer does not fit below
        the import limit of peak shaving before its deadline."""
        text = await self._texts()
        short = f"{short_wh / 1000:.1f}"
        if self._hass.config.language.startswith("de"):
            short = short.replace(".", ",")
        placeholders = {"name": name, "short": short, "limit": f"{limit_w:.0f}", "deadline": deadline}
        persistent_notification.async_create(
            self._hass,
            text("target_limit_message", **placeholders),
            title=text("target_limit_title", **placeholders),
            notification_id=target_limit_notification_id(subentry_id),
        )

    def dismiss_target_limit(self, subentry_id: str) -> None:
        """The target fits below the import limit again, or its period is over."""
        persistent_notification.async_dismiss(self._hass, target_limit_notification_id(subentry_id))


def target_limit_notification_id(subentry_id: str) -> str:
    return f"{DOMAIN}_target_limit_{subentry_id}"


def _check_line(text, check: Check) -> str:
    """A check with its outcome and the registers it found, e.g. "42020: 625 → 0 (48 s)"."""
    line = f"{text(f'self_test_check_{check.key}')}: {text(f'self_test_outcome_{check.outcome.value}')}"
    parts = []
    for item in check.values.get("changes") or check.values.get("registers") or []:
        if not isinstance(item, dict):
            parts.append(f"{item} = ?")
        elif "before" in item:
            parts.append(f"{item['address']}: {item['before']} → {item['after']} ({item['after_s']} s)")
        elif item.get("expected") is not None:
            parts.append(f"{item['address']} = {item['value']} ({item['expected']})")
        else:
            parts.append(f"{item['address']} = {item['value']}")
    return f"{line} ({', '.join(parts)})" if parts else line


def _duration(seconds: float) -> str:
    """'3 h 20 min' or '45 min'."""
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _clock(moment: datetime) -> str:
    return dt_util.as_local(moment).strftime("%H:%M")


def _cap_notification_id(problem: str) -> str:
    return f"{DOMAIN}_{CAP_NOTIFICATIONS[problem]}"
