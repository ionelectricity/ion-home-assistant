"""An installer regroups the relay's channels while Home Assistant runs, against the simulated relays."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .conftest import Simulator, relay_entry, set_up
from .test_relay_controls import call, key_of
from .test_relay_sensors import entity_id


def group_keys(hass: HomeAssistant, entry_id: str) -> set[str]:
    """The unique IDs of the group entities, without the serial number."""
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry_id)
    return {e.unique_id.removeprefix("SIM00001_") for e in entries if "_group_" in e.unique_id}


def keys_of(*groups: int) -> set[str]:
    return {f"group_{g}_{key}" for g in groups for key in ("relay", "mode", "reported_mode", "locked", "release")}


async def test_new_groups(hass: HomeAssistant, relay: Simulator, caplog: pytest.LogCaptureFixture) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    assert group_keys(hass, entry.entry_id) == keys_of(1, 2, 3, 4)
    first = entry.runtime_data.coordinator

    # Channels 1 to 3 become group 1, and channel 4 group 2. The next reading notices it, and the
    # entry is set up again, with the entities of the new groups.
    await hass.async_add_executor_job(relay.control, {"groups": [1, 1, 1, 2]})
    await first.async_refresh()
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.coordinator is not first
    assert group_keys(hass, entry.entry_id) == keys_of(1, 2)  # those of groups 3 and 4 are removed
    assert hass.states.get("switch.ion_smart_relay_sim00001_group_3") is None
    switch = entity_id(hass, "switch", "SIM00001_group_1_relay")
    assert switch == "switch.ion_smart_relay_sim00001_group_1"  # the same entity, renamed
    assert hass.states.get(switch).attributes["friendly_name"] == "iON Smart Relay SIM00001 Group 1: channels 1, 2, 3"
    assert hass.states.get(switch).attributes["channels"] == [1, 2, 3]
    assert hass.states.get(switch).state == STATE_ON
    assert "Now Group 1: channels 1, 2, 3; Group 2: channel 4" in caplog.text

    # Back as they were: the groups that come back get their entities again.
    await hass.async_add_executor_job(relay.control, {"groups": [1, 2, 3, 4]})
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert group_keys(hass, entry.entry_id) == keys_of(1, 2, 3, 4)
    assert hass.states.get(entity_id(hass, "switch", "SIM00001_group_3_relay")).attributes["channels"] == [3]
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
    assert group_keys(hass, entry.entry_id) == keys_of(1, 2)
    names = {
        group: hass.states.get(entity_id(hass, "switch", f"SIM00001_group_{group}_relay")).attributes["friendly_name"]
        for group in (1, 2)
    }
    assert names == {
        1: "iON Smart Relay SIM00001 Group 1: channels 1, 2",
        2: "iON Smart Relay SIM00001 Group 2: channels 3, 4",
    }
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_command_for_a_group_that_is_gone(hass: HomeAssistant, relay: Simulator) -> None:
    entry = await set_up(hass, relay_entry(relay.port))
    await call(hass, "select_option", entity_id(hass, "select", "SIM00001_group_3_mode"), option="manual_override")
    # Regrouped since the last reading: group 3 is gone, but Home Assistant doesn't know yet.
    await hass.async_add_executor_job(relay.control, {"groups": [1, 1, 1, 2]})
    with pytest.raises(HomeAssistantError) as failed:
        await call(hass, "turn_on", entity_id(hass, "switch", "SIM00001_group_3_relay"))
    assert key_of(failed) == "group_gone"
    assert failed.value.translation_placeholders == {"group": "3"}
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert group_keys(hass, entry.entry_id) == keys_of(1, 2)
    commands = (await hass.async_add_executor_job(relay.state))["commands"]
    assert not [c for c in commands if c["path"] == "/api/relays"]  # nothing was sent for the old group
    assert await hass.config_entries.async_unload(entry.entry_id)
