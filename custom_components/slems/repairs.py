"""Dialogs of the repair issues that ask something: the phase of a battery or
consumer, whether an unclear trial of a battery is taken as passed, whether
the sign of a battery's power sensor is changed, and which newer prices of
its templates a tariff takes over."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir, selector

from .const import DOMAIN
from .currency import currency_code
from .phases import Phase, label
from .tariff_updates import Candidate, apply_updates, async_tariff_levels, find_candidates
from .trial import TrialStatus


class _Dialog(RepairsFlow):
    """A repair dialog whose form is the step ``confirm``: Home Assistant starts
    ``init`` with the issue id as input, which is no answer."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        raise NotImplementedError


class PhaseFlow(_Dialog):
    """Which phase a battery or consumer is connected to: the measured one is preselected."""

    def __init__(self, subentry_id: str) -> None:
        self._subentry_id = subentry_id

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        entries = self.hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return self.async_abort(reason="not_loaded")
        coordinator = entries[0].runtime_data
        learner = coordinator.phase_learner(self._subentry_id)
        if user_input is not None:
            coordinator.choose_phase(self._subentry_id, Phase(user_input["phase"]))
            return self.async_create_entry(data={})
        measured = learner.changed_to or learner.confirm or learner.phase
        if measured is None:
            # Answered meanwhile (e.g. learned anew).
            return self.async_abort(reason="not_needed")
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema(
                {
                    vol.Required("phase", default=measured.value): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=[p.value for p in Phase], translation_key="phase")
                    )
                }
            ),
            description_placeholders={
                "name": coordinator.phase_devices.get(self._subentry_id, "–"),
                "phase": label(learner.phase) if learner.phase else "–",
                "measured": label(measured),
            },
        )


class TrialFlow(_Dialog):
    """Take the unclear trial of a battery as passed (not possible for a failed one)."""

    def __init__(self, subentry_id: str) -> None:
        self._subentry_id = subentry_id

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        entries = self.hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return self.async_abort(reason="not_loaded")
        coordinator = entries[0].runtime_data
        battery = next((b for b in coordinator.batteries if b.subentry_id == self._subentry_id), None)
        if battery is None or battery.trial is None or battery.trial.status is not TrialStatus.UNCLEAR:
            return self.async_abort(reason="not_needed")
        if user_input is not None:
            if not coordinator.confirm_trial(battery):
                return self.async_abort(reason="not_needed")
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"name": battery.name, "details": battery.trial.details or "–"},
        )


class SignFlow(_Dialog):
    """Change the sign of a power sensor of a battery from entities (the
    battery is set up again with it)."""

    def __init__(self, issue_id: str, subentry_id: str, key: str) -> None:
        self._issue_id = issue_id
        self._subentry_id = subentry_id
        self._key = key

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        entry = next((e for e in entries if self._subentry_id in e.subentries), None)
        if entry is None:
            return self.async_abort(reason="not_needed")
        subentry = entry.subentries[self._subentry_id]
        if user_input is not None:
            data = {**subentry.data, self._key: not subentry.data.get(self._key, False)}
            self.hass.config_entries.async_update_subentry(entry, subentry, data=data)
            return self.async_create_entry(data={})
        issue = ir.async_get(self.hass).async_get_issue(DOMAIN, self._issue_id)
        placeholders = dict(issue.translation_placeholders or {}) if issue is not None else {}
        placeholders.setdefault("name", subentry.title)
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({}), description_placeholders=placeholders)


class TariffFlow(RepairsFlow):
    """Take over corrected or newer prices or a successor of the templates of a
    tariff: one choice per template, then the changes to confirm (as
    "Update to the new prices" when reconfiguring the tariff)."""

    def __init__(self, subentry_id: str) -> None:
        self._subentry_id = subentry_id
        self._templates: list = []
        self._candidates: dict[str, list[Candidate]] = {}
        self._queue: list[str] = []
        self._chosen: list[Candidate] = []
        self._declined: list[Candidate] = []

    def _tariff(self):
        """(entry, subentry) of the tariff, None if it is gone."""
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if self._subentry_id in entry.subentries:
                return entry, entry.subentries[self._subentry_id]
        return None

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        found = self._tariff()
        if found is None:
            return self.async_abort(reason="not_needed")
        entry, subentry = found
        self._templates = await async_tariff_levels(self.hass, entry, subentry.data)
        self._candidates = find_candidates(subentry.data, self._templates)
        if not self._candidates:
            return self.async_abort(reason="not_needed")
        self._queue = list(self._candidates)
        self._chosen, self._declined = [], []
        return await self.async_step_choose()

    async def async_step_choose(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        """For one template: its newer price levels or a successor, or none of them."""
        # The form builds its labels like the tariff's own dialog.
        from .config_flow import update_options

        found = self._tariff()
        if found is None:
            return self.async_abort(reason="not_needed")
        if not self._queue:
            return await self.async_step_confirm()
        origin = self._queue[0]
        candidates = self._candidates[origin]
        if user_input is not None:
            picked = next((c for c in candidates if f"{c.kind}:{c.family}" == user_input["candidate"]), None)
            if picked is None:
                self._declined += candidates
            else:
                self._chosen.append(picked)
            self._queue.pop(0)
            return await self.async_step_choose()
        taken = next(
            (o for o in (found[1].data.get("meta") or {}).get("templates") or [] if o["family"] == origin), {}
        )
        level = next(
            (t for t in self._templates if t.family == origin and t.meta.get("valid_from") == taken.get("valid_from")),
            None,
        )
        return self.async_show_form(
            step_id="choose",
            data_schema=vol.Schema(
                {
                    vol.Required("candidate", default=f"{candidates[0].kind}:{candidates[0].family}"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=update_options(candidates, self.hass.config.language),
                            mode=selector.SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
            description_placeholders={"name": found[1].title, "template": level.name if level is not None else origin},
        )

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        """The changes of the chosen candidates; with none chosen they are only
        not offered again."""
        from .config_flow import describe_changes

        found = self._tariff()
        if found is None:
            return self.async_abort(reason="not_needed")
        entry, subentry = found
        data, changes = apply_updates(subentry.data, self._chosen, self._declined, self._templates)
        if user_input is not None or not self._chosen:
            self.hass.config_entries.async_update_subentry(entry, subentry, data=data)
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={
                "name": subentry.title,
                "date": ", ".join(sorted({c.starts.isoformat() for c in self._chosen})),
                "changes": describe_changes(changes, self.hass.config.language, currency_code(self.hass)),
            },
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str | int | float | None] | None
) -> RepairsFlow:
    """The dialog of a SLEMS repair issue."""
    data = data or {}
    if data.get("kind") == "trial":
        return TrialFlow(str(data["subentry_id"]))
    if data.get("kind") == "tariff":
        return TariffFlow(str(data["subentry_id"]))
    if data.get("kind") == "sign":
        return SignFlow(issue_id, str(data["subentry_id"]), str(data["key"]))
    return PhaseFlow(str(data["subentry_id"]))
