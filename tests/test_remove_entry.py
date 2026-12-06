"""Removing the entry deletes its stored data: every store of an entry is named in
STORE_NAMES, and each of them is removed."""

import asyncio
from pathlib import Path
import re
from unittest.mock import patch

from custom_components.slems import coordinator
from custom_components.slems.const import DOMAIN


def test_every_store_of_an_entry_is_named() -> None:
    names: set[str] = set()
    for path in Path(coordinator.__file__).parent.rglob("*.py"):
        names.update(re.findall(r'\{entry(?:\.entry)?_id\}\.(\w+)"', path.read_text()))
    assert names == set(coordinator.STORE_NAMES)


def test_the_stores_of_a_removed_entry_are_deleted() -> None:
    removed: list[str] = []

    class FakeStore:
        def __init__(self, hass, version, key) -> None:
            self.key = key

        async def async_remove(self) -> None:
            removed.append(self.key)

    with patch.object(coordinator, "Store", FakeStore):
        asyncio.run(coordinator.async_remove_stores(None, "abc"))
    assert removed == [f"{DOMAIN}.abc.{name}" for name in coordinator.STORE_NAMES]
