"""The English strings in translations/en.json: every one the integration uses is there, and none is left over."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import Simulator, hanblue_entry, relay_entry, set_up

PACKAGE = Path(__file__).parent.parent / "custom_components" / "ion"
STRINGS: dict[str, Any] = json.loads((PACKAGE / "translations" / "en.json").read_text(encoding="utf-8"))
# The causes the relay's firmware gives after managed_ and fault_.
CAUSES = {
    "energycredit", "demandcontrol", "highfrequency", "lowfrequency", "highve", "lowve", "overvoltage",
    "undervoltage", "currentuserlimit", "apparentpoweruserlimit", "maxcurrent", "maxapparentpower", "maxtemperature",
}


def test_every_message_is_used_and_every_key_has_one() -> None:
    source = "\n".join(path.read_text(encoding="utf-8") for path in PACKAGE.glob("*.py"))
    literals = set(re.findall(r'"([a-z_]+)"', source))
    messages = set(STRINGS["exceptions"])
    assert messages <= literals, f"messages that nothing raises: {sorted(messages - literals)}"
    entity_keys = {key for platform in STRINGS["entity"].values() for key in platform}
    used = set(re.findall(r'translation_key="([a-z_]+)"', source))
    assert used <= messages | entity_keys, f"keys without a string: {sorted(used - messages - entity_keys)}"


async def test_every_entity_has_its_strings(hass: HomeAssistant, grouped_relay: Simulator, hanblue: Simulator) -> None:
    entries = [await set_up(hass, relay_entry(grouped_relay.port)), await set_up(hass, hanblue_entry(hanblue.port))]
    registry = er.async_get(hass)
    found: dict[str, set[str]] = {}
    for entry in entries:
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            strings = STRINGS["entity"][entity.domain][entity.translation_key]
            found.setdefault(entity.domain, set()).add(entity.translation_key)
            state = hass.states.get(entity.entity_id)
            if state is None:  # disabled at first
                continue
            assert "{" not in state.attributes["friendly_name"], entity.entity_id
            for option in state.attributes.get("options", []):
                assert option in strings["state"], f"{entity.entity_id}: no string for {option}"
    # One name for every group's switch, with one channel or several: "group2 (channel4)",
    # "group1 (channel1, channel2, channel3)".
    assert found["switch"] == {"group_relay"}
    unused = {
        (platform, key) for platform, keys in STRINGS["entity"].items() for key in keys
        if key not in found.get(platform, set())
    }
    # The simulated meter reports no neutral current; other meters do.
    assert unused == {("sensor", "neutral_current")}, f"entity strings that no entity uses: {sorted(unused)}"

    reported_mode = STRINGS["entity"]["sensor"]["group_reported_mode"]["state_attributes"]
    assert set(reported_mode["cause"]["state"]) == CAUSES
    assert set(reported_mode["pending_mode"]["state"]) == {"schedule", "manual_override", "managed", "unknown"}
    for entry in entries:
        assert await hass.config_entries.async_unload(entry.entry_id)


def texts(strings: Any) -> Iterator[str]:
    """Every string in en.json."""
    if isinstance(strings, dict):
        for value in strings.values():
            yield from texts(value)
    elif isinstance(strings, str):
        yield strings


def test_names_use_ids_and_the_product_names() -> None:
    # Channels and groups are named by id, through placeholders: "{group} mode" is "group1 mode",
    # never "Group {group} mode" (ion-lan#7). The products are iON Circuits and HANblue®, and a
    # channel or a group is never a circuit.
    for text in texts(STRINGS):
        assert not re.search(r"(?i)\b(channel|group)s? *[{\d]", text), text
        assert "circuit" not in text.replace("iON Circuits", "").lower(), text
        assert "Smart Relay" not in text, text
        assert not re.search(r"HANblue(?!®)", text), text
    assert STRINGS["config"]["step"]["user"]["menu_options"] == {
        "relay": "iON Circuits", "hanblue": "HANblue® meter reader",
    }
    names = {key: strings["name"] for platform in STRINGS["entity"].values() for key, strings in platform.items()}
    assert names["group_relay"] == "{group} ({channels})"
    assert names["channel_voltage"] == "{channel} voltage"
    assert names["group_release"] == "Release {group}"
