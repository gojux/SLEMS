"""Rules of the Home Assistant integration quality scale and the Marketplace that can be
checked from the files: parallel updates, icons, the help texts of the setup forms and
the translations."""

import json
from pathlib import Path
import re

from custom_components.slems import PLATFORMS

INTEGRATION = Path(__file__).parent.parent / "custom_components" / "slems"
STRINGS = json.loads((INTEGRATION / "translations" / "en.json").read_text())
ICONS = json.loads((INTEGRATION / "icons.json").read_text())

# Fields of the setup forms without a help text: names and selections their step text
# already explains. A new field gets a help text, or this number is raised on purpose.
FIELDS_WITHOUT_HELP = 33


def _keys(texts: dict, path: str = "") -> set[str]:
    keys = set()
    for key, value in texts.items():
        keys.add(f"{path}/{key}")
        if isinstance(value, dict):
            keys |= _keys(value, f"{path}/{key}")
    return keys


def test_translations_are_the_finished_files_only() -> None:
    # The Marketplace takes a custom integration's texts from translations/ only;
    # strings.json is the source file of core integrations.
    assert not (INTEGRATION / "strings.json").exists()
    german = json.loads((INTEGRATION / "translations" / "de.json").read_text())
    assert _keys(german) == _keys(STRINGS)


def test_every_platform_sets_parallel_updates() -> None:
    for platform in PLATFORMS:
        source = (INTEGRATION / f"{platform.value}.py").read_text()
        assert re.search(r"^PARALLEL_UPDATES = \d+$", source, re.MULTILINE), platform


def test_entity_icons_are_in_icons_json() -> None:
    in_code = [
        f"{path.relative_to(INTEGRATION)}:{number}"
        for path in sorted(INTEGRATION.rglob("*.py"))
        for number, line in enumerate(path.read_text().splitlines(), 1)
        if re.search(r"\b_attr_icon\b|\bicon=", line)
    ]
    assert in_code == []


def test_every_icon_belongs_to_a_translated_entity() -> None:
    unknown = [
        f"{platform}.{key}"
        for platform, entities in ICONS["entity"].items()
        for key in entities
        if key not in STRINGS["entity"].get(platform, {})
    ]
    assert unknown == []


def test_new_form_fields_have_a_help_text() -> None:
    steps = {
        **{f"config/{name}": step for name, step in STRINGS["config"]["step"].items()},
        **{f"options/{name}": step for name, step in STRINGS["options"]["step"].items()},
        **{
            f"{subentry}/{name}": step
            for subentry, flow in STRINGS["config_subentries"].items()
            for name, step in flow.get("step", {}).items()
        },
    }
    without = [
        f"{name}/{field}"
        for name, step in steps.items()
        for field in step.get("data", {})
        if field not in step.get("data_description", {})
    ]
    assert len(without) <= FIELDS_WITHOUT_HELP, without
