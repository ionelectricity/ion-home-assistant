"""An installer regroups the relay's channels while Home Assistant runs, against the simulated relays."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .conftest import Simulator, relay_entry, set_up
from .test_relay_controls import call, key_of
from .test_relay_sensors import entity_id


def group_keys(hass: HomeAssistant, entry_id: str) -> set[str]:
    """The unique IDs of the group entities, without the serial number: "group1_relay" and so on."""
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry_id)
    return {e.unique_id.removeprefix("SIM00001_") for e in entries if re.match(r"SIM00001_group\d_", e.unique_id)}


def keys_of(*groups: str) -> set[str]:
    return {f"{g}_{key}" for g in groups for key in ("relay", "mode", "reported_mode", "locked", "release")}


def channel_keys(hass: HomeAssistant, entry_id: str) -> set[str]:
    """The unique IDs of the channel entities, without the serial number: "channel1_voltage" and so on."""
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry_id)
    return {e.unique_id.removeprefix("SIM00001_") for e in entries if "_channel" in e.unique_id}


def entity_ids_of(*groups: str) -> set[str]:
    """The entity IDs of the group entities of the relay SIM00001."""
    device = "ion_circuits_sim00001"
    return {
        entity_id
        for g in groups
        for entity_id in (
            f"switch.{device}_{g}", f"select.{device}_{g}_mode", f"sensor.{device}_{g}_reported_mode",
            f"binary_sensor.{device}_{g}_locked", f"button.{device}_release_{g}",
        )
    }


def watch_removals(hass: HomeAssistant) -> tuple[list[str], Callable[[], None]]:
    """The entity IDs that leave the entity registry from now on, and the call that stops watching.

    The entities alone can't show a wrong removal: when the reload adds an entity whose unique ID
    was removed, Home Assistant restores it at once, with its entity ID and settings."""
    removed: list[str] = []

    @callback
    def listen(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] == "remove":
            removed.append(event.data["entity_id"])

    return removed, hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, listen)


async def test_new_groups(hass: HomeAssistant, relay: Simulator, caplog: pytest.LogCaptureFixture) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    assert group_keys(hass, entry.entry_id) == keys_of("group1", "group2", "group3", "group4")
    channels = channel_keys(hass, entry.entry_id)
    assert len(channels) == 4 * 10  # nine sensors and the voltage events, for each channel
    first = entry.runtime_data.coordinator
    assert first.layout == (
        ("group1", ("channel1",)), ("group2", ("channel2",)), ("group3", ("channel3",)), ("group4", ("channel4",)),
    )

    # channel1 to channel3 become group1, and channel4 group2 (in the simulator's terms, the groups
    # 1, 1, 1, 2). The next reading notices it, and the entry is set up again, with the entities of
    # the new groups.
    removed, stop_watching = watch_removals(hass)
    await hass.async_add_executor_job(relay.control, {"groups": [1, 1, 1, 2]})
    await first.async_refresh()
    await hass.async_block_till_done()
    stop_watching()
    assert entry.state is ConfigEntryState.LOADED
    # Exactly the entities of group3 and group4 left the registry: none of a channel, of the relay
    # as a whole, or of a group that stays.
    assert sorted(removed) == sorted(entity_ids_of("group3", "group4"))
    assert entry.runtime_data.coordinator is not first
    assert entry.runtime_data.coordinator.layout == (
        ("group1", ("channel1", "channel2", "channel3")), ("group2", ("channel4",)),
    )
    # Those of group3 and group4 are removed. The channels keep theirs, channel3 and channel4 too.
    assert group_keys(hass, entry.entry_id) == keys_of("group1", "group2")
    assert channel_keys(hass, entry.entry_id) == channels
    assert hass.states.get("switch.ion_circuits_sim00001_group3") is None
    assert hass.states.get("sensor.ion_circuits_sim00001_channel3_voltage") is not None
    switch = entity_id(hass, "switch", "SIM00001_group1_relay")
    assert switch == "switch.ion_circuits_sim00001_group1"  # the same entity, renamed
    assert hass.states.get(switch).attributes["friendly_name"] == (
        "iON Circuits SIM00001 group1 (channel1, channel2, channel3)"
    )
    assert hass.states.get(switch).attributes["channels"] == ["channel1", "channel2", "channel3"]
    assert hass.states.get(switch).state == STATE_ON
    assert (
        "Now group1 (channel1, channel2, channel3); group2 (channel4); "
        "before, group1 (channel1); group2 (channel2); group3 (channel3); group4 (channel4)"
    ) in caplog.text

    # Back as they were: the groups that come back get their entities again, and nothing is removed.
    removed, stop_watching = watch_removals(hass)
    await hass.async_add_executor_job(relay.control, {"groups": [1, 2, 3, 4]})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    stop_watching()
    assert removed == []
    assert group_keys(hass, entry.entry_id) == keys_of("group1", "group2", "group3", "group4")
    group3 = hass.states.get("switch.ion_circuits_sim00001_group3")
    assert (group3.attributes["friendly_name"], group3.attributes["channels"]) == (
        "iON Circuits SIM00001 group3 (channel3)", ["channel3"]
    )
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_channels_move_between_groups(
    hass: HomeAssistant, grouped_relay: Simulator, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The package reads the group map again every minute, or at once when the set of groups
    # changes. Here both groups stay, so let it read the map on every reading.
    monkeypatch.setattr("ion_lan.relay.GROUP_MAP_MAX_AGE", 0.0)
    entry = await set_up(hass, relay_entry(grouped_relay.port))
    await hass.async_add_executor_job(grouped_relay.control, {"groups": [1, 1, 2, 2]})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert group_keys(hass, entry.entry_id) == keys_of("group1", "group2")
    states = {group: hass.states.get(f"switch.ion_circuits_sim00001_{group}") for group in ("group1", "group2")}
    assert {group: (s.attributes["friendly_name"], s.attributes["channels"]) for group, s in states.items()} == {
        "group1": ("iON Circuits SIM00001 group1 (channel1, channel2)", ["channel1", "channel2"]),
        "group2": ("iON Circuits SIM00001 group2 (channel3, channel4)", ["channel3", "channel4"]),
    }
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_command_for_a_group_that_is_gone(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    await call(hass, "select_option", entity_id(hass, "select", "SIM00001_group3_mode"), option="manual_override")
    # Regrouped since the last reading: group3 is gone, but Home Assistant doesn't know yet.
    await hass.async_add_executor_job(relay.control, {"groups": [1, 1, 1, 2]})
    with pytest.raises(HomeAssistantError) as failed:
        await call(hass, "turn_on", entity_id(hass, "switch", "SIM00001_group3_relay"))
    assert key_of(failed) == "group_gone"
    assert failed.value.translation_placeholders == {"group": "group3"}
    assert str(failed.value) == (
        "group3 no longer exists: an installer regrouped the relay's channels. "
        "Home Assistant is making the relay's entities again"  # Home Assistant drops the last full stop
    )
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert group_keys(hass, entry.entry_id) == keys_of("group1", "group2")
    commands = (await hass.async_add_executor_job(relay.state))["commands"]
    assert not [c for c in commands if c["path"] == "/api/relays"]  # nothing was sent for the old group
    assert await hass.config_entries.async_unload(entry.entry_id)
