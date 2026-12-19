"""Tests for corrections, newer price levels and successors of tariff templates (made-up templates)."""

from datetime import date
from pathlib import Path

from custom_components.slems.tariff import tariff_from_data
from custom_components.slems.tariff_templates import combine, load_templates
from custom_components.slems.tariff_updates import (
    apply_updates,
    expired,
    find_candidates,
    issue_date,
    reset_to_templates,
    template_differences,
)


def origins(data: dict) -> list[tuple[str, str]]:
    return [(o["family"], o["valid_from"]) for o in data["meta"]["templates"]]


def level(valid_from: str, energy: float, extra: str = "", valid_to: str | None = None) -> str:
    end = f"valid_to: {valid_to}\n" if valid_to else ""
    return (
        "format: slems-tariff\nversion: 1\nname: Fix\nsupplier: Example Energy\ncountry: AT\nyear: "
        f"{valid_from[:4]}\nparts: [energy]\nvalid_from: {valid_from}\n{end}source: price sheet\nitems:\n"
        f"  - {{name: Energy, side: import, group: energy, unit: kwh, price: {energy}}}\n"
        "  - {name: Base fee, side: import, group: energy, unit: year, price: 30}\n" + extra
    )


def test_update_to_a_newer_price_level(tmp_path: Path) -> None:
    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    (folder / "2026-01-01_fix.yaml").write_text(
        level("2026-01-01", 10, "  - {name: Bonus, side: import, group: energy, unit: kwh, price: -1}\n", "2026-06-30")
    )
    templates = load_templates([("shipped", tmp_path)])
    name, data = combine(templates)
    assert origins(data) == [("shipped/at/energy/example/fix.yaml", "2026-01-01")]
    assert find_candidates(data, templates) == {}
    assert expired(data, date(2026, 6, 30)) is None
    assert expired(data, date(2026, 7, 1)) == date(2026, 6, 30)
    # The user lowered the base fee and added an own line.
    next(item for item in data["items"] if item["name"] == "Base fee")["price"] = 25
    data["items"].append({"name": "Own", "side": "import", "group": "grid", "unit": "kwh", "price": 5})

    (folder / "2026-07-01_fix.yaml").write_text(level("2026-07-01", 12))
    templates = load_templates([("shipped", tmp_path)])
    candidates = find_candidates(data, templates)["shipped/at/energy/example/fix.yaml"]
    assert [(c.family, c.starts, c.kind) for c in candidates] == [
        ("shipped/at/energy/example/fix.yaml", date(2026, 7, 1), "update")
    ]
    updated, changes = apply_updates(data, candidates, [], templates)
    assert changes.prices == {"Energy": (10, 12, "kwh"), "Base fee": (25, 30, "year")}
    assert changes.removed == ["Bonus"] and changes.own_changes == ["Base fee"]
    assert updated["meta"]["templates"][0]["valid_from"] == "2026-07-01"
    assert "valid_to" not in updated["meta"]
    tariff = tariff_from_data(name, updated)

    def prices(day: date) -> dict[str, float]:
        return {item.name: item.price for item in tariff.active_items(day)}

    # The old prices stay for the past, the new ones apply from the new level on.
    assert prices(date(2026, 6, 30)) == {"Energy": 10, "Bonus": -1, "Base fee": 25, "Own": 5}
    assert prices(date(2026, 7, 1)) == {"Energy": 12, "Base fee": 30, "Own": 5}
    assert find_candidates(updated, templates) == {}


def test_successors_levels_in_between_and_declining(tmp_path: Path) -> None:
    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    ident = "id: at/example/fix\n"
    (folder / "2026-01-01_fix.yaml").write_text(level("2026-01-01", 10).replace("parts:", ident + "parts:"))
    templates = load_templates([("shipped", tmp_path)])
    _, data = combine(templates)
    assert origins(data) == [("at/example/fix", "2026-01-01")]
    # Renamed file, same id: two more price levels; and two successors from 2027.
    (folder / "2026-04-01_fix-renamed.yaml").write_text(level("2026-04-01", 11).replace("parts:", ident + "parts:"))
    (folder / "2026-07-01_fix-renamed.yaml").write_text(level("2026-07-01", 12).replace("parts:", ident + "parts:"))
    for name, price in (("fix-12", 13), ("fix-24", 14)):
        (folder / f"2027-01-01_{name}.yaml").write_text(
            level("2027-01-01", price).replace("parts:", f"id: at/example/{name}\nreplaces: [at/example/fix]\nparts:")
        )
    templates = load_templates([("shipped", tmp_path)])
    candidates = find_candidates(data, templates)["at/example/fix"]
    assert [(c.family, c.kind, len(c.levels)) for c in candidates] == [
        ("at/example/fix", "update", 2),
        ("at/example/fix-12", "successor", 1),
        ("at/example/fix-24", "successor", 1),
    ]
    # Taking over the newer levels of the same tariff: both in turn.
    updated, changes = apply_updates(data, candidates[:1], [], templates)
    assert changes.prices["Energy"] == (10, 12, "kwh")
    tariff = tariff_from_data("Fix", updated)
    assert [i.price for i in tariff.active_items(date(2026, 5, 1)) if i.name == "Energy"] == [11]
    # The successors are still offered (they replace the tariff from 2027).
    assert [c.family for c in find_candidates(updated, templates)["at/example/fix"]] == [
        "at/example/fix-12", "at/example/fix-24"
    ]
    # Taking over a successor: the tariff follows it from then on.
    following, _ = apply_updates(updated, find_candidates(updated, templates)["at/example/fix"][1:2], [], templates)
    assert origins(following) == [("at/example/fix-24", "2027-01-01")]
    assert find_candidates(following, templates) == {}
    # Declining: not offered again until a newer level comes.
    declined, _ = apply_updates(updated, [], find_candidates(updated, templates)["at/example/fix"], templates)
    assert declined["meta"]["declined"] == {"at/example/fix-12": "2027-01-01", "at/example/fix-24": "2027-01-01"}
    assert find_candidates(declined, templates) == {}
    (folder / "2027-07-01_fix-12.yaml").write_text(
        level("2027-07-01", 15).replace("parts:", "id: at/example/fix-12\nparts:")
    )
    again = find_candidates(declined, load_templates([("shipped", tmp_path)]))["at/example/fix"]
    assert [(c.family, len(c.levels)) for c in again] == [("at/example/fix-12", 2)]


def test_correction_reset_and_declining_a_correction(tmp_path: Path) -> None:
    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    path = folder / "2026-01-01_fix.yaml"
    path.write_text(level("2026-01-01", 1.05).replace("parts:", "id: at/example/fix\nparts:"))
    _, data = combine(load_templates([("shipped", tmp_path)]))
    assert template_differences(data) == []
    # The user corrected the base fee himself and removed nothing.
    next(item for item in data["items"] if item["name"] == "Base fee")["price"] = 31
    assert template_differences(data) == ["Base fee"]
    # The template is corrected: misplaced decimal point, wrong base fee, an item added.
    path.write_text(
        level("2026-01-01", 10.5, "  - {name: Levy, side: import, group: levies, unit: kwh, price: 1}\n").replace(
            "parts:", "id: at/example/fix\nparts:"
        ).replace("price: 30}", "price: 32}")
    )
    templates = load_templates([("shipped", tmp_path)])
    candidates = find_candidates(data, templates)["at/example/fix"]
    assert [(c.kind, c.starts) for c in candidates] == [("correction", date(2026, 1, 1))]
    corrected, changes = apply_updates(data, candidates, [], templates)
    assert changes.prices == {"Energy": (1.05, 10.5, "kwh"), "Levy": (None, 1, "kwh")}
    assert changes.own_kept == ["Base fee"]
    prices = {item["name"]: (item["price"], item["valid_from"]) for item in corrected["items"]}
    # The dates stay (the correction applies to the past as well); own change kept.
    assert prices == {"Energy": (10.5, None), "Base fee": (31, None), "Levy": (1, None)}
    assert find_candidates(corrected, templates) == {}
    # Reset: the base fee back to the template value; own items would stay.
    assert template_differences(corrected) == ["Base fee"]
    corrected["items"].append({"name": "Own", "side": "import", "group": "grid", "unit": "kwh", "price": 5})
    reset = reset_to_templates(corrected)
    assert {item["name"]: item["price"] for item in reset["items"]} == {
        "Energy": 10.5, "Base fee": 32, "Levy": 1, "Own": 5
    }
    assert template_differences(reset) == []
    # Declining a correction: not offered again until the template changes once more.
    declined, _ = apply_updates(data, [], candidates, templates)
    assert find_candidates(declined, templates) == {}
    path.write_text(level("2026-01-01", 10.6).replace("parts:", "id: at/example/fix\nparts:"))
    assert [c.kind for c in find_candidates(declined, load_templates([("shipped", tmp_path)]))["at/example/fix"]] == [
        "correction"
    ]


def test_offers_get_corrections_but_no_newer_offers(tmp_path: Path) -> None:
    from custom_components.slems.tariff_templates import label

    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    offer = "id: at/example/offer\noffer: true\nparts:"
    (folder / "2026-10-01_offer.yaml").write_text(level("2026-10-01", 10).replace("parts:", offer))
    templates = load_templates([("shipped", tmp_path)])
    assert label(templates[0], {"energy": "Energy"}, "own", "offer {month}").endswith("(offer 10/2026)")
    _, data = combine(templates)
    # The November offer is for new contracts.
    (folder / "2026-11-01_offer.yaml").write_text(level("2026-11-01", 11).replace("parts:", offer))
    assert find_candidates(data, load_templates([("shipped", tmp_path)])) == {}
    # A correction of the October offer is offered.
    (folder / "2026-10-01_offer.yaml").write_text(level("2026-10-01", 10.1).replace("parts:", offer))
    candidates = find_candidates(data, load_templates([("shipped", tmp_path)]))["at/example/offer"]
    assert [c.kind for c in candidates] == ["correction"]


def test_optional_items_are_chosen_and_kept_through_updates(tmp_path: Path) -> None:
    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    extra = "  - {name: Upgrade, side: import, group: energy, unit: kwh, price: 0.7, optional: true}\n"
    (folder / "2026-01-01_fix.yaml").write_text(level("2026-01-01", 10, extra).replace("parts:", "id: at/example/fix\nparts:"))
    templates = load_templates([("shipped", tmp_path)])
    assert [item["name"] for item in templates[0].optional_items] == ["Upgrade"]
    # Without the option the item is left out; with it, it is taken over.
    _, plain = combine(templates)
    assert "Upgrade" not in {item["name"] for item in plain["items"]}
    _, chosen = combine(templates, {templates[0].key: ["Upgrade"]})
    assert {item["name"] for item in chosen["items"]} == {"Energy", "Base fee", "Upgrade"}
    assert "optional" not in next(item for item in chosen["items"] if item["name"] == "Upgrade")
    # A newer level keeps the choice.
    (folder / "2026-07-01_fix.yaml").write_text(
        level("2026-07-01", 11, extra.replace("0.7", "0.8")).replace("parts:", "id: at/example/fix\nparts:")
    )
    templates = load_templates([("shipped", tmp_path)])
    for data, upgrade in ((plain, None), (chosen, 0.8)):
        updated, _ = apply_updates(data, find_candidates(data, templates)["at/example/fix"], [], templates)
        tariff = tariff_from_data("Fix", updated)
        prices = {i.name: i.price for i in tariff.active_items(date(2026, 8, 1))}
        assert prices.get("Upgrade") == upgrade


def test_feed_in_templates(tmp_path: Path) -> None:
    from custom_components.slems.tariff_templates import label

    (tmp_path / "feed.yaml").write_text(
        "format: slems-tariff\nversion: 1\nname: PV\nsupplier: Example Energy\ncountry: AT\nyear: 2026\nparts: [energy]\n"
        "valid_from: 2026-01-01\nsource: price sheet\nitems:\n"
        "  - {name: Credit, side: export, group: energy, unit: kwh, price: 7}\n"
    )
    template = load_templates([("own", tmp_path)])[0]
    assert template.feed_in
    names = {"energy": "Energy", "grid": "Grid", "levies": "Levies", "feed_in": "Feed-in"}
    assert label(template, names, "own").startswith("Feed-in · Example Energy – PV")


def test_a_chosen_option_names_the_tariff(tmp_path: Path) -> None:
    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    extra = "  - {name: Upgrade, side: import, group: energy, unit: kwh, price: 0.7, optional: true, suffix: Öko+}\n"
    (folder / "2026-01-01_fix.yaml").write_text(level("2026-01-01", 10, extra))
    templates = load_templates([("shipped", tmp_path)])
    assert combine(templates)[0] == "Fix"
    assert combine(templates, {templates[0].key: ["Upgrade"]})[0] == "Fix Öko+"


def test_a_correction_adding_a_market_price_cap(tmp_path: Path) -> None:
    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    path = folder / "2026-01-01_spot.yaml"
    spot = "  - {name: Energy, side: import, group: energy, unit: spot, price: 1.8, factor_pct: 3%s}\n"
    text = level("2026-01-01", 1.0).replace("parts:", "id: at/example/spot\nparts:").replace(
        "  - {name: Energy, side: import, group: energy, unit: kwh, price: 1.0}\n", spot % ""
    )
    path.write_text(text)
    _, data = combine(load_templates([("shipped", tmp_path)]))
    path.write_text(text.replace(spot % "", spot % ", max_market_ct: 60"))
    templates = load_templates([("shipped", tmp_path)])
    candidates = find_candidates(data, templates)["at/example/spot"]
    corrected, _ = apply_updates(data, candidates, [], templates)
    assert next(item for item in corrected["items"] if item["name"] == "Energy")["max_market_ct"] == 60


def test_a_field_added_to_the_items_is_no_correction(tmp_path: Path) -> None:
    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    path = folder / "2026-01-01_fix.yaml"
    path.write_text(level("2026-01-01", 10))
    templates = load_templates([("shipped", tmp_path)])
    _, data = combine(templates)
    # Taken over before these fields existed.
    for item in [*data["items"], *data["meta"]["templates"][0]["items"]]:
        del item["max_market_ct"], item["zero_when_negative"]
    assert find_candidates(data, templates) == {}
    # A changed price is still a correction.
    path.write_text(level("2026-01-01", 10.5))
    templates = load_templates([("shipped", tmp_path)])
    candidates = find_candidates(data, templates)["shipped/at/energy/example/fix.yaml"]
    assert [c.kind for c in candidates] == ["correction"]
    _, changes = apply_updates(data, candidates, [], templates)
    assert changes.prices == {"Energy": (10, 10.5, "kwh")}
    # Declined: not offered again.
    declined, _ = apply_updates(data, [], candidates, templates)
    assert find_candidates(declined, templates) == {}


def test_the_repair_issue_names_the_start_of_the_new_prices(tmp_path: Path) -> None:
    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    path = folder / "2026-01-01_fix.yaml"
    path.write_text(level("2026-01-01", 10))
    _, data = combine(load_templates([("shipped", tmp_path)]))
    path.write_text(level("2026-01-01", 10.5))
    candidates = find_candidates(data, load_templates([("shipped", tmp_path)]))
    assert issue_date(c for options in candidates.values() for c in options) == date(2026, 1, 1)
    # With newer prices as well, not the date of the correction.
    (folder / "2027-01-01_fix.yaml").write_text(level("2027-01-01", 12))
    candidates = find_candidates(data, load_templates([("shipped", tmp_path)]))["shipped/at/energy/example/fix.yaml"]
    assert [c.kind for c in candidates] == ["correction", "update"]
    assert issue_date(candidates) == date(2027, 1, 1)


def _tariff_dialog(tmp_path: Path, monkeypatch, data: dict):
    """The dialog of the repair issue for a tariff ``data`` and what it stores."""
    import asyncio
    from types import SimpleNamespace

    from custom_components.slems import repairs

    subentry = SimpleNamespace(subentry_id="t1", title="Fix", data=data)
    entry = SimpleNamespace(subentries={"t1": subentry})
    updated: list[dict] = []
    flow = asyncio.run(repairs.async_create_fix_flow(None, "tariff_update_t1", {"kind": "tariff", "subentry_id": "t1"}))
    flow.hass = SimpleNamespace(
        config=SimpleNamespace(language="en", currency="EUR"),
        config_entries=SimpleNamespace(
            async_entries=lambda _domain: [entry],
            async_update_subentry=lambda _entry, _subentry, data: updated.append(data),
        ),
    )
    flow.flow_id, flow.handler = "flow", "slems"

    async def levels(_hass, _entry, _data):
        return load_templates([("shipped", tmp_path)])

    monkeypatch.setattr(repairs, "async_tariff_levels", levels)
    return flow, entry, updated


def test_the_repair_dialog_takes_over_new_prices(tmp_path: Path, monkeypatch) -> None:
    import asyncio

    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    (folder / "2026-01-01_fix.yaml").write_text(level("2026-01-01", 10))
    name, data = combine(load_templates([("shipped", tmp_path)]))
    (folder / "2027-01-01_fix.yaml").write_text(level("2027-01-01", 12))
    family = "shipped/at/energy/example/fix.yaml"

    flow, entry, updated = _tariff_dialog(tmp_path, monkeypatch, data)
    # Home Assistant starts the dialog with the issue id as input: nothing changes yet.
    form = asyncio.run(flow.async_step_init({"issue_id": "tariff_update_t1"}))
    assert form["type"] == "form" and form["step_id"] == "choose" and updated == []
    assert form["description_placeholders"] == {"name": "Fix", "template": "Fix"}
    options = form["data_schema"].schema["candidate"].config["options"]
    assert [option["value"] for option in options] == [f"update:{family}", "-"]
    assert options[0]["label"] == "New prices from 2027-01-01 (Fix)"
    # The changes are shown before anything is stored.
    form = asyncio.run(flow.async_step_choose({"candidate": f"update:{family}"}))
    assert form["step_id"] == "confirm" and updated == []
    assert form["description_placeholders"]["date"] == "2027-01-01"
    assert form["description_placeholders"]["changes"].startswith("- Energy: 10 → 12 ct/kWh")
    assert asyncio.run(flow.async_step_confirm({}))["type"] == "create_entry"
    tariff = tariff_from_data(name, updated[0])
    assert {i.name: i.price for i in tariff.active_items(date(2026, 12, 31))}["Energy"] == 10
    assert {i.name: i.price for i in tariff.active_items(date(2027, 1, 1))}["Energy"] == 12
    assert find_candidates(updated[0], load_templates([("shipped", tmp_path)])) == {}

    # None of them: stored as declined without a confirmation, not offered again.
    flow, entry, updated = _tariff_dialog(tmp_path, monkeypatch, data)
    asyncio.run(flow.async_step_init({"issue_id": "tariff_update_t1"}))
    assert asyncio.run(flow.async_step_choose({"candidate": "-"}))["type"] == "create_entry"
    assert updated[0]["meta"]["declined"] == {family: "2027-01-01"} and updated[0]["items"] == data["items"]
    # Nothing to take over any more, or the tariff is gone.
    flow, entry, _ = _tariff_dialog(tmp_path, monkeypatch, updated[0])
    assert asyncio.run(flow.async_step_init({"issue_id": "tariff_update_t1"}))["type"] == "abort"
    flow, entry, _ = _tariff_dialog(tmp_path, monkeypatch, data)
    entry.subentries.clear()
    assert asyncio.run(flow.async_step_init({"issue_id": "tariff_update_t1"}))["type"] == "abort"


def test_issues_with_prices_to_take_over_open_the_dialog(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    from types import SimpleNamespace

    from custom_components.slems import tariff_updates

    folder = tmp_path / "at" / "energy" / "example"
    folder.mkdir(parents=True)
    (folder / "2026-01-01_fix.yaml").write_text(level("2026-01-01", 10, valid_to="2026-12-31"))
    _, data = combine(load_templates([("shipped", tmp_path)]))
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "2026-01-01_old.yaml").write_text(level("2026-01-01", 9, valid_to="2026-06-30"))
    _, ended = combine(load_templates([("shipped", tmp_path / "other")]))
    (folder / "2027-01-01_fix.yaml").write_text(level("2027-01-01", 12))

    def tariff(subentry_id: str, tariff_data: dict) -> SimpleNamespace:
        return SimpleNamespace(subentry_id=subentry_id, subentry_type="tariff", title=subentry_id, data=tariff_data)

    entry = SimpleNamespace(subentries={"new": tariff("new", data), "old": tariff("old", ended)}, runtime_data=None)

    async def job(function, *args):
        return function(*args)

    hass = SimpleNamespace(async_add_executor_job=job)
    created: dict[str, dict] = {}
    registry = SimpleNamespace(
        IssueSeverity=tariff_updates.ir.IssueSeverity,
        async_create_issue=lambda _hass, _domain, issue_id, **kwargs: created.update({issue_id: kwargs}),
        async_get=lambda _hass: SimpleNamespace(issues={}),
        async_delete_issue=lambda *_args: None,
    )
    monkeypatch.setattr(tariff_updates, "ir", registry)
    monkeypatch.setattr(tariff_updates, "template_directories", lambda _hass: [("shipped", tmp_path)])
    monkeypatch.setattr(tariff_updates.dt_util, "now", lambda: SimpleNamespace(date=lambda: date(2026, 12, 19)))
    asyncio.run(tariff_updates.async_check_tariff_updates(hass, entry))
    update = created["tariff_update_new"]
    assert update["is_fixable"] and update["data"] == {"kind": "tariff", "subentry_id": "new"}
    assert update["translation_key"] == "tariff_update" and update["translation_placeholders"]["date"] == "2027-01-01"
    # A tariff past its end has nothing to take over: the prices are entered by hand.
    expired_issue = created["tariff_expired_old"]
    assert not expired_issue["is_fixable"] and expired_issue["data"] is None
